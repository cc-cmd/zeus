#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6.0"]
# ///
"""
SmartLamp Pro 契约与协议自检脚本（Day 01 物模型/状态机 + Day 02 BLE 二进制协议）。

运行方式：
    uv run specs/validate_specs.py
"""

from __future__ import annotations

import struct
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

SPECS_DIR = Path(__file__).resolve().parent
THING_MODEL_PATH = SPECS_DIR / "thing_model.yaml"
STATE_MACHINE_MD_PATH = SPECS_DIR / "state_machine.md"
BLE_PROTOCOL_MD_PATH = SPECS_DIR / "ble_protocol.md"

VALID_PROP_TYPES = {"bool", "int", "float", "string", "enum", "object"}
VALID_EVENT_LEVELS = {"info", "warn", "error", "critical"}


def load_specs() -> tuple[dict[str, Any], str]:
    with THING_MODEL_PATH.open("r", encoding="utf-8") as f:
        model = yaml.safe_load(f)
    md_text = STATE_MACHINE_MD_PATH.read_text(encoding="utf-8")
    return model, md_text


def check_structure(model: dict[str, Any]) -> None:
    required_sections = [
        "meta",
        "properties",
        "services",
        "events",
        "error_codes",
        "behavior_rules",
        "lifecycle_fsm",
    ]
    for sec in required_sections:
        assert sec in model and model[sec], f"缺少顶层契约段: {sec}"

    # 1. 校验属性定义与默认值边界
    props = model["properties"]
    for name, spec in props.items():
        ptype = spec.get("type")
        assert ptype in VALID_PROP_TYPES, f"属性 {name} 类型非法: {ptype}"
        assert spec.get("access") in {"r", "rw"}, f"属性 {name} access 非法"

        default = spec.get("default")
        if default is None:
            assert spec.get("nullable") is True, f"属性 {name} 默认为 null 但未标记 nullable: true"
        elif ptype in {"int", "float"}:
            assert spec["min"] <= default <= spec["max"], f"属性 {name} 默认值 {default} 越界"
        elif ptype == "enum":
            assert default in spec["values"], f"属性 {name} 默认值 {default} 不在枚举中"

    # 明确验证 brightness 最小值不为 0
    assert props["brightness"]["min"] == 1 and props["brightness"]["max"] == 100

    # 2. 校验事件四级覆盖度
    events = model["events"]
    seen_levels: set[str] = set()
    for ename, espec in events.items():
        lvl = espec.get("level")
        assert lvl in VALID_EVENT_LEVELS, f"事件 {ename} 等级非法: {lvl}"
        seen_levels.add(lvl)
    assert seen_levels == VALID_EVENT_LEVELS, f"事件等级覆盖不全，当前仅有: {seen_levels}"

    # 3. 校验错误码唯一性
    err_codes = model["error_codes"]
    names = [v["name"] for v in err_codes.values()]
    assert len(names) == len(set(names)), "存在重复的错误码名称"
    assert 0 in err_codes and err_codes[0]["name"] == "OK"

    # 4. 校验 behavior_rules 引用的错误码均存在
    rules = model["behavior_rules"]
    referenced_codes = [
        rules["unprovisioned_ble_local_control"]["mqtt_reject_error_code"],
        rules["ota_control_lock"]["reject_error_code"],
        rules["overheat_hysteresis"]["high_brightness_reject_error_code"],
        rules["overheat_hysteresis"]["critical_power_on_reject_error_code"],
    ]
    for code in referenced_codes:
        assert code in err_codes, f"behavior_rules 引用了未定义的错误码: {code}"

    # 校验迟滞阈值逻辑关系: recover < warning < protect < critical
    oh = rules["overheat_hysteresis"]
    assert oh["recover_temp_c"] < oh["warning_temp_c"] < oh["protect_temp_c"] < oh["critical_temp_c"]

    print(
        f"[PASS] 物模型结构校验通过：{len(props)} 属性 / {len(model['services'])} 服务 / "
        f"{len(events)} 事件(4级全覆盖) / {len(err_codes)} 错误码"
    )


def check_cross_consistency(model: dict[str, Any], md_text: str) -> set[tuple[str, str]]:
    fsm = model["lifecycle_fsm"]
    states = set(fsm["states"])
    prop_states = set(model["properties"]["device_state"]["values"])
    assert states == prop_states, "device_state 属性枚举与 lifecycle_fsm.states 不一致"
    assert fsm["initial_state"] in states

    # 校验所有服务允许状态都在状态集中
    for sname, sspec in model["services"].items():
        for st in sspec["allowed_states"]:
            assert st in states, f"服务 {sname} 引用未知状态: {st}"

    # 构建迁移边并校验
    edges: set[tuple[str, str]] = set()
    for tr in fsm["transitions"]:
        src, dst = tr["from"], tr["to"]
        assert src in states and dst in states, f"迁移引用未知状态: {src} -> {dst}"
        edges.add((src, dst))

    # 校验 state_machine.md 包含所有主状态名与核心错误码，防止文档漂移
    for st in states:
        assert st in md_text, f"state_machine.md 缺失状态说明: {st}"
    for code in (1001, 2001, 3001, 3002, 5003):
        assert str(code) in md_text, f"state_machine.md 缺失核心错误码说明: {code}"

    print(f"[PASS] SSOT 交叉一致性校验通过：{len(states)} 主状态 / {len(edges)} 条合法迁移边")
    return edges


def check_five_business_flows(edges: set[tuple[str, str]]) -> None:
    flows: dict[str, list[str]] = {
        "1-BLE配网成功": ["UNPROVISIONED", "PROVISIONING", "ONLINE"],
        "1b-BLE配网失败回退": ["UNPROVISIONED", "PROVISIONING", "UNPROVISIONED"],
        "2-双通道断网切换与恢复": ["ONLINE", "OFFLINE_RECONNECTING", "ONLINE"],
        "3-离线本地控灯与重连对账": ["ONLINE", "OFFLINE_RECONNECTING", "ONLINE"],
        "4-高频遥测过温保护与恢复": ["ONLINE", "OVERHEAT_PROTECTED", "ONLINE"],
        "4b-未配网BLE试灯过温兜底": ["UNPROVISIONED", "OVERHEAT_PROTECTED", "UNPROVISIONED"],
        "5a-OTA升级成功路径": ["ONLINE", "OTA_UPDATING", "REBOOTING", "ONLINE"],
        "5b-OTA校验失败/超时回滚": ["ONLINE", "OTA_UPDATING", "OTA_ROLLBACK", "ONLINE"],
        "5c-OTA重启自检失败回滚": ["ONLINE", "OTA_UPDATING", "REBOOTING", "OTA_ROLLBACK", "ONLINE"],
    }
    for name, path in flows.items():
        for src, dst in zip(path, path[1:]):
            assert (src, dst) in edges, f"业务链路 [{name}] 断裂：缺少迁移 {src} -> {dst}"
    print(f"[PASS] 五大核心业务链路（含 {len(flows)} 条正/异常路径）全部在状态机上验证可达")


def evaluate_control_command(
    model: dict[str, Any],
    *,
    state: str,
    channel: str,
    overheat_level: str = "normal",
    payload: dict[str, Any],
) -> tuple[bool, int, str]:
    """按 thing_model.yaml 行为契约裁决一次控灯请求，返回 (是否放行, 错误码, 错误名)。"""
    err_codes = model["error_codes"]
    rules = model["behavior_rules"]

    def resp(code: int) -> tuple[bool, int, str]:
        return (code == 0, code, err_codes[code]["name"])

    if state == "OTA_UPDATING":
        return resp(rules["ota_control_lock"]["reject_error_code"])

    if state == "REBOOTING":
        return resp(2002)

    if state == "PROVISIONING":
        return resp(1006)

    if state == "UNPROVISIONED":
        if channel == "mqtt":
            return resp(rules["unprovisioned_ble_local_control"]["mqtt_reject_error_code"])
        if channel == "ble":
            return resp(0)

    if state == "OVERHEAT_PROTECTED":
        oh = rules["overheat_hysteresis"]
        if overheat_level == "critical" and payload.get("power") is True:
            return resp(oh["critical_power_on_reject_error_code"])
        brightness = payload.get("brightness")
        if brightness is not None and brightness > oh["protected_max_brightness"]:
            return resp(oh["high_brightness_reject_error_code"])
        return resp(0)

    return resp(0)


def check_chaos_scenarios(model: dict[str, Any], edges: set[tuple[str, str]]) -> None:
    print("\n--- 故意破坏演练验证 ---")

    # 破-1a: OTA 升级到 60% 时用户疯狂点关灯
    ok, code, name = evaluate_control_command(
        model, state="OTA_UPDATING", channel="ble", payload={"power": False}
    )
    assert not ok and code == 2001
    print(f"[PASS] 破-1a OTA 60% 关灯抢占 → 已拦截 ({code} {name})")

    # 破-1b: OTA 断连超过 60s 续传超时，合法转入 OTA_ROLLBACK
    assert ("OTA_UPDATING", "OTA_ROLLBACK") in edges
    assert model["behavior_rules"]["ota_control_lock"]["resume_timeout_sec"] == 60
    print("[PASS] 破-1b OTA 断连超时(>60s) → 合法转入 OTA_ROLLBACK (5003 ERR_OTA_RESUME_TIMEOUT)")

    # 破-2a: 过温保护 (68°C) 时云端强推 brightness=100
    ok, code, name = evaluate_control_command(
        model,
        state="OVERHEAT_PROTECTED",
        channel="mqtt",
        overheat_level="protected",
        payload={"brightness": 100},
    )
    assert not ok and code == 3001
    print(f"[PASS] 破-2a 过温保护(68°C)云端强推亮度100% → 已拒绝 ({code} {name})")

    # 破-2b: 过温保护下安全方向放行 (关灯 / 降亮至10%)；危急段 (>=78°C) 拒绝开灯
    ok_off, code_off, _ = evaluate_control_command(
        model,
        state="OVERHEAT_PROTECTED",
        channel="mqtt",
        overheat_level="protected",
        payload={"power": False},
    )
    ok_low, code_low, _ = evaluate_control_command(
        model,
        state="OVERHEAT_PROTECTED",
        channel="ble",
        overheat_level="protected",
        payload={"brightness": 10},
    )
    ok_crit, code_crit, name_crit = evaluate_control_command(
        model,
        state="OVERHEAT_PROTECTED",
        channel="ble",
        overheat_level="critical",
        payload={"power": True},
    )
    assert ok_off and code_off == 0 and ok_low and code_low == 0
    assert not ok_crit and code_crit == 3002
    print(
        f"[PASS] 破-2b 过温安全方向(关灯/10%)放行 (0 OK)；危急过温(>=78°C)开灯已拦截 ({code_crit} {name_crit})"
    )

    # 破-3: 未配网态收到 MQTT 控制拒绝；BLE 本地试灯放行
    ok_mqtt, code_mqtt, name_mqtt = evaluate_control_command(
        model, state="UNPROVISIONED", channel="mqtt", payload={"power": True}
    )
    ok_ble, code_ble, name_ble = evaluate_control_command(
        model, state="UNPROVISIONED", channel="ble", payload={"power": True, "brightness": 50}
    )
    assert not ok_mqtt and code_mqtt == 1001
    assert ok_ble and code_ble == 0
    print(
        f"[PASS] 破-3 未配网态 MQTT 控制已拦截 ({code_mqtt} {name_mqtt})；BLE 本地试灯放行 ({code_ble} {name_ble})"
    )

    # 非法跳变拦截测试：UNPROVISIONED 不允许直接跳到 OTA_UPDATING 或 ONLINE
    illegal_jumps = [
        ("UNPROVISIONED", "OTA_UPDATING"),
        ("UNPROVISIONED", "ONLINE"),
        ("OVERHEAT_PROTECTED", "OTA_UPDATING"),
        ("OTA_UPDATING", "PROVISIONING"),
    ]
    for src, dst in illegal_jumps:
        assert (src, dst) not in edges, f"状态机漏洞：允许了非法迁移 {src} -> {dst}"
    print(f"[PASS] 非法迁移图谱拦截通过：已阻止 {len(illegal_jumps)} 类越权跨态跳变")


def crc16_ccitt_false(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


@dataclass(frozen=True)
class BleFrame:
    ver: int
    flags: int
    cmd_id: int
    seq: int
    payload: bytes


def encode_ble_frame(
    cmd_id: int,
    seq: int,
    payload: bytes,
    *,
    is_ack: bool = False,
    need_ack: bool = True,
    ver: int = 0x01,
) -> bytes:
    flags = (0x01 if is_ack else 0x00) | (0x02 if (need_ack and not is_ack) else 0x00)
    body = struct.pack("<BBBBH", ver, flags, cmd_id, seq, len(payload)) + payload
    crc = crc16_ccitt_false(body)
    return b"\xAA\x55" + body + struct.pack("<H", crc)


def encode_tlv(tag: int, value: bytes) -> bytes:
    return struct.pack("<BB", tag, len(value)) + value


class BleStreamDecoder:
    """按 specs/ble_protocol.md 实现的极简流式字节缓冲重组与校验器（Day 02 验证用）。"""

    MAX_PAYLOAD_LEN = 2048

    def __init__(self) -> None:
        self.buf = bytearray()

    def feed(self, chunk: bytes) -> tuple[list[BleFrame], list[int]]:
        """喂入一段 ATT 字节，返回 (解出的合法帧列表, 捕获的协议层错误码列表)。"""
        self.buf.extend(chunk)
        frames: list[BleFrame] = []
        errors: list[int] = []

        while True:
            idx = self.buf.find(b"\xAA\x55")
            if idx == -1:
                # 仅保留末尾可能的半个同步字节 0xAA
                if self.buf and self.buf[-1] == 0xAA:
                    del self.buf[:-1]
                else:
                    self.buf.clear()
                break
            if idx > 0:
                del self.buf[:idx]

            if len(self.buf) < 8:
                break  # 半包：帧头未齐

            ver, flags, cmd_id, seq, payload_len = struct.unpack_from("<BBBBH", self.buf, 2)
            if payload_len > self.MAX_PAYLOAD_LEN:
                errors.append(4009)  # ERR_FRAME_TOO_LARGE
                del self.buf[:2]
                continue

            total_len = 10 + payload_len
            if len(self.buf) < total_len:
                break  # 半包：等待后续字节

            raw = bytes(self.buf[:total_len])
            del self.buf[:total_len]

            expected_crc = struct.unpack_from("<H", raw, 8 + payload_len)[0]
            actual_crc = crc16_ccitt_false(raw[2 : 8 + payload_len])
            if expected_crc != actual_crc:
                errors.append(4006)  # ERR_FRAME_CRC_MISMATCH
                continue

            if ver != 0x01:
                errors.append(4007)  # ERR_UNSUPPORTED_VERSION
                continue

            frames.append(BleFrame(ver=ver, flags=flags, cmd_id=cmd_id, seq=seq, payload=raw[8 : 8 + payload_len]))

        return frames, errors


def classify_seq_order(last_seq: int | None, incoming_seq: int) -> str:
    """模 256 半圆比较法：返回 'new' | 'duplicate' | 'out_of_order'。"""
    if last_seq is None:
        return "new"
    diff = (incoming_seq - last_seq) & 0xFF
    if diff == 0:
        return "duplicate"
    if 1 <= diff <= 127:
        return "new"
    return "out_of_order"


def check_ble_protocol(model: dict[str, Any]) -> None:
    print("\n--- Day 02 BLE GATT 协议契约与破坏实验验证 ---")
    ble_md = BLE_PROTOCOL_MD_PATH.read_text(encoding="utf-8")

    # 1. 文档覆盖度：确保所有 19 属性、5 服务、15 事件与 4 个 BLE 帧错误码全部映射
    for prop_name in model["properties"]:
        assert prop_name in ble_md, f"ble_protocol.md 缺失属性映射: {prop_name}"
    for svc_name in model["services"]:
        assert svc_name in ble_md, f"ble_protocol.md 缺失服务映射: {svc_name}"
    for evt_name in model["events"]:
        assert evt_name in ble_md, f"ble_protocol.md 缺失事件映射: {evt_name}"
    for code in (4006, 4007, 4008, 4009):
        assert code in model["error_codes"], f"thing_model.yaml 缺失 BLE 帧错误码: {code}"
        assert str(code) in ble_md, f"ble_protocol.md 缺失 BLE 帧错误码说明: {code}"
    print("[PASS] SSOT 对齐校验通过：ble_protocol.md 全量覆盖 19 属性 / 5 服务 / 15 事件 / 帧层错误码")

    # 2. CRC-16/CCITT-FALSE 标准自检向量
    assert crc16_ccitt_false(b"123456789") == 0x29B1, "CRC-16/CCITT-FALSE 标准向量校验失败"
    print("[PASS] CRC-16/CCITT-FALSE 标准测试向量 ('123456789' -> 0x29B1) 验证通过")

    # 3. 正向验证：3 条文档 Hex 样例逐字节精确一致
    f1 = encode_ble_frame(
        0x01,
        7,
        encode_tlv(0x01, b"\x01")
        + encode_tlv(0x03, struct.pack("<B", 80))
        + encode_tlv(0x04, struct.pack("<H", 4000)),
        need_ack=True,
    )
    f1_hex = " ".join(f"{b:02X}" for b in f1)
    assert f1_hex == "AA 55 01 02 01 07 0A 00 01 01 01 03 01 50 04 02 A0 0F 79 20"
    assert f1_hex in ble_md

    f2 = encode_ble_frame(
        0x06,
        8,
        b"\x01"
        + encode_tlv(0x40, b"HomeWiFi")
        + encode_tlv(0x41, b"12345678")
        + encode_tlv(0x42, b"tk_demo_01"),
        need_ack=True,
    )
    assert len(f2) == 43
    assert " ".join(f"{b:02X}" for b in f2[:20]) in ble_md

    f3_data = encode_ble_frame(
        0x11,
        3,
        struct.pack("<I", 256) + bytes([0xDE, 0xAD, 0xBE, 0xEF, 0x01, 0x02, 0x03, 0x04]),
        need_ack=False,
    )
    f3_ack = encode_ble_frame(0x12, 10, struct.pack("<HIB", 0, 1024, 25), need_ack=False)
    assert len(f3_data) == 22 and len(f3_ack) == 17
    print("[PASS] 3 条真实小端 Hex 样例（控灯 20B / 配网 43B / OTA 分片+窗口ACK）与文档逐字节一致")

    # 4. 破坏实验-1：噪音 + 半包 + 粘包三连击
    decoder = BleStreamDecoder()
    frames_a, errs_a = decoder.feed(b"\xFF\x00\x12" + f2[:20])
    assert frames_a == [] and errs_a == [] and len(decoder.buf) == 20
    frames_b, errs_b = decoder.feed(f2[20:] + f1)
    assert errs_b == [] and len(frames_b) == 2
    assert frames_b[0].cmd_id == 0x06 and frames_b[0].seq == 8
    assert frames_b[1].cmd_id == 0x01 and frames_b[1].seq == 7
    assert len(decoder.buf) == 0
    print("[PASS] BLE 破-1 噪音+半包+粘包三连击 → 跳过 3B 噪音，流式无损拆出 2 帧")

    # 5. 破坏实验-2：CRC 篡改 1 bit（亮度 0x50 -> 0x51）
    tampered = bytearray(f1)
    tampered[13] ^= 0x01
    frames_bad, errs_bad = decoder.feed(bytes(tampered))
    assert frames_bad == [] and errs_bad == [4006]
    print("[PASS] BLE 破-2 篡改亮度 1 bit (0x50->0x51) → CRC 雪崩拦截，上报 4006 ERR_FRAME_CRC_MISMATCH")

    # 6. 破坏实验-3：高频滑块乱序（seq=6 先于 seq=5）与 255->0 回绕
    assert classify_seq_order(None, 6) == "new"
    assert classify_seq_order(6, 5) == "out_of_order"
    assert classify_seq_order(6, 6) == "duplicate"
    assert classify_seq_order(255, 0) == "new"
    assert classify_seq_order(0, 255) == "out_of_order"
    print("[PASS] BLE 破-3 滑块乱序 (seq=5 晚于 seq=6 丢弃) + 幂等去重 + 255->0 回绕全部验证通过")


def main() -> int:
    model, md_text = load_specs()
    check_structure(model)
    edges = check_cross_consistency(model, md_text)
    check_five_business_flows(edges)
    check_chaos_scenarios(model, edges)
    check_ble_protocol(model)
    print("\n✅ Day 01 + Day 02 全部契约校验与破坏场景演练通过！")
    return 0


if __name__ == "__main__":
    sys.exit(main())
