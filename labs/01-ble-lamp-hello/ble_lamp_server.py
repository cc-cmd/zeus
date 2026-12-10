#!/usr/bin/env python3
"""
Lab 01: 用 Mac 模拟一台真实 BLE 蓝牙智能台灯 (SmartLamp-Lab01)

学习目标：
1. 体感 BLE 广播 (Advertising) —— 手机如何扫描发现这台"假台灯"
2. 体感 GATT 结构 (Service / Characteristic / UUID) —— 手机连上后看到的层级结构
3. 体感 3 种核心通信动作：
   - Read   (手机主动读台灯当前状态)
   - Write  (手机往台灯写入控制指令，如开关 + 亮度)
   - Notify (台灯状态变化时，主动推送给手机，例如按 Mac 回车模拟"物理开关")
4. 体感最底层的字节数据 (Hex 原始字节 <-> 业务含义字段)

运行方式：
    cd labs/01-ble-lamp-hello
    .venv/bin/python ble_lamp_server.py
"""

from __future__ import annotations

import asyncio
import logging
import sys
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Optional

from bless import (
    BlessGATTCharacteristic,
    BlessServer,
    GATTAttributePermissions,
    GATTCharacteristicProperties,
)

# =============================================================================
# 1. BLE 身份与 GATT UUID 定义
# =============================================================================
# 广播名称：手机扫描列表里看到的名字。
# 注意：macOS CoreBluetooth 广播包总空间有限（28 字节），名字超过 10 字符时
# bless 会优先广播设备名，Service UUID 在手机建立连接后通过 GATT 发现获取。
DEVICE_NAME = "SmartLamp-Lab01"

# 自定义 128-bit UUID（刻意设计成 1234xxxx 开头，方便你在 nRF Connect / LightBlue 里一眼认出）
LAMP_SERVICE_UUID = "12340000-1234-5678-1234-56789abcdef0"
LAMP_CONTROL_CHAR_UUID = "12340001-1234-5678-1234-56789abcdef0"  # Read + Write
LAMP_STATE_CHAR_UUID = "12340002-1234-5678-1234-56789abcdef0"    # Read + Notify

# 状态变更来源编码（放在状态报文的第 3 个字节）
SOURCE_INIT = 0x00
SOURCE_BLE_WRITE = 0x01
SOURCE_PHYSICAL_KEY = 0x02

SOURCE_LABELS = {
    SOURCE_INIT: "初始化(INIT)",
    SOURCE_BLE_WRITE: "手机蓝牙写入(BLE)",
    SOURCE_PHYSICAL_KEY: "台灯物理按键(PHYSICAL)",
}


# =============================================================================
# 2. 工具函数：时间与字节格式化
# =============================================================================
def now_ts() -> str:
    return datetime.now().strftime("%H:%M:%S.%f")[:-3]


def fmt_hex(data: bytes | bytearray) -> str:
    """把字节格式化为易读的大写十六进制，例如: '01 32'"""
    if not data:
        return "<empty>"
    return " ".join(f"{b:02X}" for b in data)


def log_event(tag: str, message: str) -> None:
    print(f"[{now_ts()}] [{tag}] {message}", flush=True)


# =============================================================================
# 3. 虚拟台灯内存状态与极简二进制编解码
# =============================================================================
@dataclass
class LampState:
    """
    台灯在内存里的真实状态（最小版"数字孪生"）。

    协议约定（故意设计得极简，方便在手机上直接手输 Hex）：
    - Control Characteristic (2 字节):
        Byte 0: power       (0x00=关, 0x01=开)
        Byte 1: brightness  (0x00~0x64，即十进制 0~100%)
    - State Characteristic (4 字节):
        Byte 0: power       (0x00=关, 0x01=开)
        Byte 1: brightness  (0x00~0x64，即十进制 0~100%)
        Byte 2: source      (0x00=初始化, 0x01=手机蓝牙, 0x02=物理按键)
        Byte 3: seq         (0x00~0xFF 循环递增序号，用来确认每次 Notify 都没丢)
    """

    power: bool = False
    brightness: int = 50
    last_source: int = SOURCE_INIT
    seq: int = 0

    def encode_control(self) -> bytearray:
        return bytearray([1 if self.power else 0, self.brightness])

    def encode_state(self) -> bytearray:
        return bytearray([
            1 if self.power else 0,
            self.brightness,
            self.last_source,
            self.seq & 0xFF,
        ])

    def summary(self) -> str:
        power_text = "ON (开)" if self.power else "OFF (关)"
        source_text = SOURCE_LABELS.get(self.last_source, f"未知(0x{self.last_source:02X})")
        return (
            f"开关={power_text}, 亮度={self.brightness}%, "
            f"来源={source_text}, seq={self.seq}"
        )

    def apply_control_bytes(self, raw: bytes) -> tuple[bool, str]:
        """
        解析手机写过来的原始字节并更新状态。
        返回: (是否合法, 解析说明)
        """
        if len(raw) != 2:
            return (
                False,
                f"长度非法：期望 2 字节 [开关, 亮度]，实际收到 {len(raw)} 字节"
                f"（如果是故意发超长包做破坏实验，恭喜你触发了协议长度校验！）",
            )

        power_byte, brightness_byte = raw[0], raw[1]
        if power_byte not in (0x00, 0x01):
            return (
                False,
                f"Byte 0 (开关) 非法：期望 0x00 或 0x01，实际收到 0x{power_byte:02X}",
            )

        if not (0 <= brightness_byte <= 100):
            return (
                False,
                f"Byte 1 (亮度) 越界：期望 0x00~0x64 (0~100)，"
                f"实际收到 0x{brightness_byte:02X} (十进制 {brightness_byte})",
            )

        self.power = power_byte == 0x01
        self.brightness = brightness_byte
        self.last_source = SOURCE_BLE_WRITE
        self.seq = (self.seq + 1) & 0xFF
        return True, f"解析成功 -> {self.summary()}"

    def toggle_physical_switch(self) -> str:
        """模拟用户在台灯底座上按了一下物理电源键。"""
        self.power = not self.power
        if self.power and self.brightness == 0:
            self.brightness = 50
        self.last_source = SOURCE_PHYSICAL_KEY
        self.seq = (self.seq + 1) & 0xFF
        return self.summary()

    def set_physical_brightness(self, brightness: int) -> str:
        """模拟用户拧动台灯上的物理亮度旋钮。"""
        self.brightness = max(0, min(100, brightness))
        self.power = self.brightness > 0
        self.last_source = SOURCE_PHYSICAL_KEY
        self.seq = (self.seq + 1) & 0xFF
        return self.summary()


# =============================================================================
# 4. macOS 蓝牙权限预检 & 订阅事件观察器
# =============================================================================
def check_macos_bluetooth_permission() -> bool:
    """
    在创建 BlessServer 之前先检查 macOS 蓝牙授权状态。
    原因：如果终端应用在系统设置里被拒绝了蓝牙权限，bless 底层会一直阻塞等待
    Bluetooth PoweredOn 而没有任何提示。提前检查可以给出明确指引。
    """
    if sys.platform != "darwin":
        return True

    try:
        import CoreBluetooth as CB  # type: ignore

        auth = CB.CBManager.authorization()
        # 0=NotDetermined, 1=Restricted, 2=Denied, 3=AllowedAlways
        if auth == 2:
            print(
                "\n[错误] 当前终端应用没有 macOS 蓝牙权限 (CBManagerAuthorizationDenied)。\n"
                "请打开：系统设置 -> 隐私与安全性 -> 蓝牙，勾选你正在使用的终端（如 Terminal / iTerm / VS Code / T3 Code），\n"
                "然后重新运行本脚本。\n",
                flush=True,
            )
            return False
        if auth == 1:
            print(
                "\n[错误] macOS 蓝牙权限受系统策略限制 (CBManagerAuthorizationRestricted)。\n",
                flush=True,
            )
            return False
        if auth == 0:
            log_event(
                "权限提示",
                "首次运行可能会弹出 macOS 蓝牙权限请求窗口，请点击「允许」；"
                "若卡住超过 5 秒，请检查 系统设置 -> 隐私与安全性 -> 蓝牙。",
            )
    except Exception as exc:  # pragma: no cover - defensive fallback
        log_event("权限检查", f"跳过权限预检（{exc}）")
    return True


class SubscriptionLogObserver(logging.Handler):
    """
    监听 bless CoreBluetooth 代理的内部调试日志，把"手机订阅/取消订阅 Notify"
    实时翻译成清晰易懂的中文终端日志（无需修改 bless 源码）。
    """

    def emit(self, record: logging.LogRecord) -> None:
        msg = record.getMessage()
        if "is subscribing to characteristic" in msg:
            log_event(
                "BLE 订阅",
                "手机已开启 State Characteristic 的 Notify 订阅！"
                "现在可以在本终端按【回车】模拟按物理开关，看手机实时弹窗/刷新。",
            )
        elif "is unsubscribing from characteristic" in msg:
            log_event(
                "BLE 取消订阅",
                "手机已取消 Notify 订阅（或已断开 BLE 连接）。",
            )
        elif "Bluetooth powered off" in msg:
            log_event("蓝牙状态", "检测到 Mac 蓝牙已关闭，请在控制中心打开蓝牙！")
        elif "Bluetooth is unauthorized" in msg:
            log_event(
                "蓝牙状态",
                "macOS 拒绝了蓝牙访问，请前往 系统设置 -> 隐私与安全性 -> 蓝牙 授权当前终端。",
            )


def attach_bless_observer() -> None:
    delegate_logger = logging.getLogger(
        "bless.backends.corebluetooth.peripheral_manager_delegate"
    )
    delegate_logger.setLevel(logging.DEBUG)
    delegate_logger.propagate = False
    delegate_logger.addHandler(SubscriptionLogObserver())


# =============================================================================
# 5. BLE 外设主程序
# =============================================================================
class BleLampDemo:
    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop
        self.state = LampState()
        self.server: Optional[BlessServer] = None

    def _char_name(self, uuid: str) -> str:
        u = uuid.lower()
        if u == LAMP_CONTROL_CHAR_UUID.lower():
            return "Control(控制)"
        if u == LAMP_STATE_CHAR_UUID.lower():
            return "State(状态)"
        return uuid

    def on_read(self, characteristic: BlessGATTCharacteristic, **kwargs: Any) -> bytearray:
        """当手机点击 Read 读取某个 Characteristic 时触发。"""
        uuid = characteristic.uuid.lower()
        if uuid == LAMP_CONTROL_CHAR_UUID.lower():
            payload = self.state.encode_control()
        elif uuid == LAMP_STATE_CHAR_UUID.lower():
            payload = self.state.encode_state()
        else:
            payload = bytearray()

        log_event(
            "BLE READ ",
            f"手机读取 {self._char_name(uuid)} | 返回 Hex=[{fmt_hex(payload)}] ({len(payload)}B) "
            f"| 含义: {self.state.summary()}",
        )
        return payload

    def on_write(
        self, characteristic: BlessGATTCharacteristic, value: Any, **kwargs: Any
    ) -> None:
        """当手机点击 Write 写入某个 Characteristic 时触发。"""
        # PyObjC 传进来的 value 通常是 NSData，统一转成 Python bytes 避免兼容性坑
        raw = bytes(value) if value is not None else b""
        uuid = characteristic.uuid.lower()

        log_event(
            "BLE WRITE",
            f"收到手机写入 {self._char_name(uuid)} | 原始 Hex=[{fmt_hex(raw)}] ({len(raw)}B)",
        )

        if uuid != LAMP_CONTROL_CHAR_UUID.lower():
            log_event("BLE WRITE", "该特征不支持业务写入，已忽略。")
            return

        ok, detail = self.state.apply_control_bytes(raw)
        if not ok:
            log_event("协议拒绝 ", f"{detail}（当前台灯状态保持不变：{self.state.summary()}）")
            return

        log_event("状态更新 ", detail)
        # 真实智能硬件在收到写入并改变状态后，通常会立刻通过 Notify 回推最新状态给 APP 确认
        self.push_state_notify(reason="响应手机写入")

    def push_state_notify(self, reason: str) -> bool:
        """把最新 4 字节状态通过 Notify 推送给所有已订阅的手机。"""
        if self.server is None:
            return False

        payload = self.state.encode_state()
        state_char = self.server.get_characteristic(LAMP_STATE_CHAR_UUID)
        if state_char is None:
            return False

        state_char.value = payload
        ok = self.server.update_value(LAMP_SERVICE_UUID, LAMP_STATE_CHAR_UUID)
        log_event(
            "BLE NOTIFY",
            f"主动推送 State ({reason}) | Hex=[{fmt_hex(payload)}] ({len(payload)}B) "
            f"| 含义: {self.state.summary()} | CoreBluetooth发送={'成功' if ok else '未发/队列满(可能尚未订阅)'}",
        )
        return ok

    def push_oversize_notify(self, size: int) -> bool:
        """
        破坏实验专用：故意构造超长 Notify 报文（例如 600 字节），观察 CoreBluetooth
        超出单包 MTU 上限时的真实行为。
        """
        if self.server is None:
            return False

        payload = bytearray((i % 256) for i in range(size))
        state_char = self.server.get_characteristic(LAMP_STATE_CHAR_UUID)
        if state_char is None:
            return False

        state_char.value = payload
        ok = self.server.update_value(LAMP_SERVICE_UUID, LAMP_STATE_CHAR_UUID)
        preview = fmt_hex(payload[:12]) + (" ..." if size > 12 else "")
        log_event(
            "破坏实验 ",
            f"尝试 Notify 发送超长包 {size} 字节 | 前12字节=[{preview}] "
            f"| CoreBluetooth返回={'True(发送成功)' if ok else 'False(发送被拒绝/超MTU或未订阅)'}",
        )
        # 恢复正常状态值，避免下次 Read 读到脏数据
        state_char.value = self.state.encode_state()
        return ok

    def get_subscriber_count(self) -> int:
        if self.server is None:
            return 0
        delegate = getattr(self.server, "peripheral_manager_delegate", None)
        subs = getattr(delegate, "_central_subscriptions", {}) if delegate else {}
        return len(subs)

    def print_banner(self) -> None:
        print("\n" + "=" * 72)
        print(f"  SmartLamp-Lab01 已启动并开始 BLE 广播！")
        print("=" * 72)
        print(f"  广播设备名 (Local Name) : {DEVICE_NAME}")
        print(f"  Service UUID            : {LAMP_SERVICE_UUID}")
        print(f"  ├─ Control (Read/Write) : {LAMP_CONTROL_CHAR_UUID}")
        print(f"  │    写入格式 (2字节)   : [开关 00/01] [亮度 00~64(十进制0~100)]")
        print(f"  │    示例               : 01 32 (开灯 50%) / 01 64 (开灯 100%) / 00 00 (关灯)")
        print(f"  └─ State (Read/Notify)  : {LAMP_STATE_CHAR_UUID}")
        print(f"       状态格式 (4字节)   : [开关] [亮度] [来源 01=BLE/02=物理] [序号seq]")
        print("-" * 72)
        print("  终端交互指令（随时输入）：")
        print("    [直接按回车]     -> 模拟按一下台灯【物理开关】，立刻 Notify 推送给手机")
        print("    b <0~100>        -> 模拟拧动台灯【物理亮度旋钮】，例如: b 80")
        print("    status           -> 查看当前台灯状态 & 已订阅设备数")
        print("    oversize <字节>  -> 破坏实验：尝试 Notify 推送超长包，例如: oversize 600")
        print("    help             -> 再次显示帮助")
        print("    q                -> 退出并停止广播")
        print("=" * 72 + "\n", flush=True)

    async def start(self) -> None:
        attach_bless_observer()
        self.server = BlessServer(name=DEVICE_NAME, loop=self.loop)
        self.server.read_request_func = self.on_read
        self.server.write_request_func = self.on_write

        # 1. 注册 Service
        await self.server.add_new_service(LAMP_SERVICE_UUID)

        # 2. 注册 Control Characteristic (Read + Write + Write Without Response)
        # 注意：在 macOS CoreBluetooth 中，支持 Write 或 Notify 的特征初始 value 必须为 None，
        # 否则系统会把它当成静态只读特征而报错！实时值通过 on_read 动态返回。
        await self.server.add_new_characteristic(
            LAMP_SERVICE_UUID,
            LAMP_CONTROL_CHAR_UUID,
            (
                GATTCharacteristicProperties.read
                | GATTCharacteristicProperties.write
                | GATTCharacteristicProperties.write_without_response
            ),
            None,
            GATTAttributePermissions.readable | GATTAttributePermissions.writeable,
        )

        # 3. 注册 State Characteristic (Read + Notify)
        await self.server.add_new_characteristic(
            LAMP_SERVICE_UUID,
            LAMP_STATE_CHAR_UUID,
            GATTCharacteristicProperties.read | GATTCharacteristicProperties.notify,
            None,
            GATTAttributePermissions.readable,
        )

        # 4. 开始广播
        await self.server.start()
        self.print_banner()
        log_event("初始状态 ", self.state.summary())

    async def interactive_loop(self) -> None:
        while True:
            try:
                line = await asyncio.to_thread(input, "")
            except (EOFError, KeyboardInterrupt):
                break

            cmd = line.strip()
            if cmd == "":
                summary = self.state.toggle_physical_switch()
                log_event("物理按键 ", f"你按下了台灯物理开关 -> {summary}")
                self.push_state_notify(reason="物理开关触发")
            elif cmd.lower() in ("q", "quit", "exit"):
                break
            elif cmd.lower() == "help":
                self.print_banner()
            elif cmd.lower() == "status":
                log_event(
                    "当前状态 ",
                    f"{self.state.summary()} | 已订阅 Notify 的手机数={self.get_subscriber_count()}",
                )
            elif cmd.lower().startswith("b "):
                arg = cmd[2:].strip()
                if not arg.isdigit() or not (0 <= int(arg) <= 100):
                    log_event("命令提示 ", "用法: b <0~100>，例如 b 75")
                    continue
                summary = self.state.set_physical_brightness(int(arg))
                log_event("物理旋钮 ", f"你调节了物理亮度旋钮 -> {summary}")
                self.push_state_notify(reason="物理旋钮触发")
            elif cmd.lower().startswith("oversize "):
                arg = cmd[9:].strip()
                if not arg.isdigit() or int(arg) <= 0:
                    log_event("命令提示 ", "用法: oversize <正整数>，例如 oversize 600")
                    continue
                self.push_oversize_notify(int(arg))
            else:
                log_event(
                    "未知命令 ",
                    f"不认识 '{cmd}'。直接按回车=物理开关，输入 help 查看所有指令。",
                )

    async def stop(self) -> None:
        if self.server is not None:
            log_event("系统退出 ", "正在停止 BLE 广播并清理资源...")
            await self.server.stop()
            log_event("系统退出 ", "已停止广播，再见！")


async def main() -> None:
    if not check_macos_bluetooth_permission():
        sys.exit(1)

    loop = asyncio.get_running_loop()
    demo = BleLampDemo(loop)
    try:
        await demo.start()
        await demo.interactive_loop()
    except KeyboardInterrupt:
        pass
    finally:
        await demo.stop()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n已中断退出。")
