# SmartLamp Pro — BLE GATT 通信协议规范 (v1.0)

> **地位**：本文件与 [specs/thing_model.yaml](thing_model.yaml)、[specs/state_machine.md](state_machine.md) 共同构成 `SmartLamp Pro` 的权威契约（Single Source of Truth）。
> 模拟器（`simulator/`）、Flutter APP（`app/`）、契约与 Fuzzing 测试（`tests/`）以及 Day 18 的 ESP32 固件必须严格遵守本规范。

---

## 1. 核心架构决策总览

| 设计维度                 | 拍板方案                                                                                        | 工程理由                                                            |
| :------------------- | :------------------------------------------------------------------------------------------ | :-------------------------------------------------------------- |
| **GATT 管道模型**        | **1 Service + 4 Characteristic（按职责分职）**                                                     | 控制、响应/事件、高频遥测、高速 OTA 分离，互不阻塞，且遥测支持 APP 按需独立订阅省电                 |
| **二进制帧骨架**           | `Magic(2B) + Ver(1B) + Flags(1B) + CmdID(1B) + Seq(1B) + Len(2B) + Payload(NB) + CRC16(2B)` | 固定开销仅 10B，支持帧头同步、版本演进、请求配对、乱序拦截与比特级校验                           |
| **字节序 (Endianness)** | **小端（Little-Endian）**                                                                       | 对齐 Bluetooth SIG 标准、小米 MIoT BLE 与 ESP32/ARM 硬件原生内存序             |
| **Payload 编码**       | **TLV（Tag 1B + Len 1B + Value NB）**                                                         | 相比 JSON 体积缩小 60%~80%，原生支持变长字符串、多属性批量写与向前兼容跳过未知 Tag              |
| **MTU 分包与重组**        | **普通通道：字节流缓冲重组（Stream Buffer）**<br>**OTA 通道：显式 `offset` 分块 + 滑动窗口 ACK**                     | 兼容最差默认 `MTU=23`（有效 20B）；普通指令零额外分片头开销，大文件 OTA 省 RAM 且支持 60s 断点续传 |
| **错误码体系**            | 全链路复用 [specs/thing_model.yaml](thing_model.yaml)（`0`, `1001~5005`）                          | BLE / MQTT / HTTP / APP / Allure 报告错误码完全一致，无需二次翻译               |

---

## 2. BLE 广播与 GATT 结构规划

### 2.1 广播参数（Advertising）
- **Local Name**：`SLP-<XXXX>`（固定 8 字符，如 `SLP-0001`，`<XXXX>` 为设备 ID 后 4 位十六进制）。
  - *注（Day 00 踩坑沉淀）*：macOS CoreBluetooth 广播包有效空间有限（约 28 字节），设备名控制在 ≤10 字符可保证扫描列表稳定展示设备名；连接后再通过 GATT 服务发现获取完整 128-bit UUID。
- **MTU 协商策略**：
  - 默认保底：`MTU = 23` 字节（ATT 有效载荷 `ATT_PAYLOAD = MTU - 3 = 20` 字节）。
  - 推荐协商：APP 连接后应主动请求 `MTU = 247`（Android 调用 `requestMtu(247)`，iOS 由系统自动协商通常 `185~517`）；无论协商结果如何，收发双方均以**实际生效的 `MTU - 3`** 进行切段发送。

### 2.2 Service 与 Characteristic 规划

主服务采用专属私有 128-bit UUID（前 7 字节 ASCII 编码为 `ZEUSLMP`，方便抓包与 nRF Connect 一眼识别）：
- **Primary Service UUID**：`5A450000-5553-4C4D-5000-000000000001`

| 特征简称 | Characteristic UUID | 权限属性 (Properties) | 描述符 (Descriptors) | 方向 | 职责说明 |
| :--- | :--- | :--- | :--- | :---: | :--- |
| **`CMD_TX`** | `5A450001-5553-4C4D-5000-000000000001` | `Write`, `Write Without Response` | `0x2901`: `"SmartLamp CMD TX"` | APP → Dev | 控制属性、查询状态、服务调用（含配网）、OTA 控制信令 |
| **`RESP_NOTIFY`** | `5A450002-5553-4C4D-5000-000000000001` | `Read`, `Notify` | `0x2901`: `"SmartLamp RESP Notify"`<br>`0x2902`: CCCD | Dev → APP | 所有指令 ACK、状态变更主动同步、分级事件推送、OTA 窗口 ACK；`Read` 返回全量状态快照帧 |
| **`TELEMETRY_NOTIFY`** | `5A450003-5553-4C4D-5000-000000000001` | `Read`, `Notify` | `0x2901`: `"SmartLamp Telemetry"`<br>`0x2902`: CCCD | Dev → APP | 高频传感器遥测（照度/温度/功耗/电量），支持 APP 不在监控页时单独退订 |
| **`OTA_DATA_TX`** | `5A450004-5553-4C4D-5000-000000000001` | `Write Without Response` | `0x2901`: `"SmartLamp OTA Data TX"` | APP → Dev | 高速 OTA 固件分片数据专用通道 |

> **为什么每个特征都挂 `0x2901`（Characteristic User Description）？**
> Day 00 实测验证：私有 128-bit UUID 在 nRF Connect / LightBlue 中默认显示 `Unknown Characteristic`。挂载标准 `0x2901` 可读描述后，联调工具即可直接显示特征用途。

### 2.3 `Write` vs `Write Without Response` 选型矩阵

| 业务场景 | 通道 | BLE 写入类型 | `Flags.NEED_ACK` | 选型理由 |
| :--- | :--- | :--- | :---: | :--- |
| 开关、情景、倒计时、查询、配网、重启、恢复出厂、`OTA_START` / `OTA_FINISH` | `CMD_TX` | **`Write`（带 ATT 确认）** | `1` | 低频关键操作，可靠性优先，需要链路层 + 应用层双确认 |
| 连续拖动亮度 / 色温 / RGB 滑块 | `CMD_TX` | **`Write Without Response`** | `0`（停手最后一帧设 `1`） | 高频实时交互，不等 ATT 往返避免卡顿，靠 `Seq` 防乱序 + 停手帧保最终一致 |
| OTA 固件二进制分片传输 | `OTA_DATA_TX` | **`Write Without Response`** | `0` | 大吞吐传输，每窗口（默认 8 块）由设备在 `RESP_NOTIFY` 统一回 `CMD_OTA_ACK` |

---

## 3. 统一二进制帧结构

### 3.1 帧布局（固定开销 10 字节）

```text
Offset:   0       2     3       4       5     6        8              8+Len
        +-------+-----+-------+-------+-----+--------+--------------+---------+
Field:  | Magic | Ver | Flags | CmdID | Seq |  Len   |   Payload    |  CRC16  |
        +-------+-----+-------+-------+-----+--------+--------------+---------+
Size:      2 B    1 B    1 B     1 B    1 B    2 B        Len B         2 B
Endian:   AA 55   u8    bit8     u8     u8   uint16_le    bytes      uint16_le
```

### 3.2 字段详细定义

| 字段 | 字节偏移 | 长度 | 类型 / 字节序 | 说明 |
| :--- | :---: | :---: | :--- | :--- |
| **`Magic`** | `0..1` | 2B | 固定字节流 `0xAA, 0x55` | 帧同步头（二进制 `10101010 01010101` 0/1 交替，抗噪音误匹配）。按先后顺序发送 `0xAA` 再发 `0x55`。 |
| **`Ver`** | `2` | 1B | `uint8` | 协议版本号，当前固定 `0x01`。收到不支持的版本返回 `4007 ERR_UNSUPPORTED_VERSION`。 |
| **`Flags`** | `3` | 1B | `uint8` 位掩码 | 详见 3.3 节。 |
| **`CmdID`** | `4` | 1B | `uint8` | 命令字，详见第 5 章。未知命令返回 `4008 ERR_UNKNOWN_CMD`。 |
| **`Seq`** | `5` | 1B | `uint8` (`0x00~0xFF`) | 请求流水号，每发一条新指令加 1 模 256 循环。ACK 回复帧**必须原样回填请求帧的 `Seq`**。 |
| **`Len`** | `6..7` | 2B | `uint16_le` | `Payload` 字节长度。上限 `MAX_PAYLOAD_LEN = 2048`，超限立即拒收并返 `4009 ERR_FRAME_TOO_LARGE`。 |
| **`Payload`** | `8..8+Len-1` | `Len` B | TLV / 二进制结构 | 业务载荷，长度可为 `0`。 |
| **`CRC16`** | `8+Len..9+Len` | 2B | `uint16_le` | 校验范围覆盖 **`Ver ~ Payload`**（即 `frame[2 : 8 + Len]`，不含 `Magic` 与 `CRC16` 自身）。 |

### 3.3 `Flags` 位掩码定义

| Bit | 掩码 | 名称 | 含义 |
| :---: | :---: | :--- | :--- |
| `bit 0` | `0x01` | `IS_ACK` | `0` = 请求帧 / 设备主动 Notify 帧；`1` = 对某条请求的 ACK 响应帧 |
| `bit 1` | `0x02` | `NEED_ACK` | 仅当 `IS_ACK=0` 时有效：`1` = 要求对端回复 ACK 帧；`0` = 无需应用层 ACK（如高频滑块中间帧、主动推送、OTA 分片） |
| `bit 2..7` | `0xFC` | `RESERVED` | 保留位，发送端必须填 `0`，接收端忽略 |

常见 `Flags` 组合速查：
- `0x02`：普通请求且需要 ACK（开关、查询、配网、`OTA_START`）
- `0x00`：无需 ACK 的单向帧（滑块中间帧、`OTA_DATA` 分片、设备主动推状态/遥测/事件/OTA 窗口 ACK）
- `0x01`：对请求的 ACK 响应帧（`IS_ACK=1`）

### 3.4 CRC-16 校验算法规范

采用蓝牙与嵌入式领域最标准的 **`CRC-16/CCITT-FALSE`**：
- **多项式 (Poly)**：`0x1021`
- **初始值 (Init)**：`0xFFFF`
- **输入反转 (RefIn)**：`False`
- **输出反转 (RefOut)**：`False`
- **结果异或 (XorOut)**：`0x0000`
- **线上传输序**：算出的 16-bit 整数按 **小端（`uint16_le`）** 写入帧尾（低字节在前，高字节在后）。
- **标准自检向量**：输入 ASCII `"123456789"`（9 字节）→ 结果必须为 `0x29B1`（小端字节序 `B1 29`）。

```python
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
```

---

## 4. 流式分包重组与 `Seq` 防乱序规则

### 4.1 字节流缓冲重组（处理 MTU 拆分 / 半包 / 粘包）

在 `CMD_TX`、`RESP_NOTIFY`、`TELEMETRY_NOTIFY`、`OTA_DATA_TX` 上，接收方均维护独立的字节流缓冲区 `rx_buf`（单连接重置）：

1. **同步帧头（丢弃前置噪音）**：在 `rx_buf` 中查找 `0xAA 0x55`。若开头不是 `0xAA 0x55`，丢弃前置无效字节直至对齐（若末尾仅剩单个 `0xAA` 则保留 1 字节等待下次拼接）。
2. **判断帧头完整性**：若 `len(rx_buf) < 8`，属于**半包**，保留缓冲区并等待下一段 ATT 数据。
3. **检查长度合法性**：以小端解析 `Len = uint16_le(rx_buf[6:8])`。
   - 若 `Len > 2048`：判定伪帧头或恶意超长包，发送 `CMD_PROTOCOL_ERR(4009)`，丢弃 `rx_buf[0:2]`（跳过假 `AA 55`）并从后续字节重新搜寻同步头。
4. **判断整帧完整性**：整帧总长 `total_len = 10 + Len`。
   - 若 `len(rx_buf) < total_len`：属于**半包**，继续等待；若同一半包等待超过 **2000 ms** 仍未收齐，清空 `rx_buf` 并记录 `FRAME_REASSEMBLY_TIMEOUT` 日志，防止永久死锁。
   - 若 `len(rx_buf) >= total_len`：切出 `frame = rx_buf[:total_len]`，剩余字节保留在 `rx_buf[total_len:]` 中继续循环解析（天然处理**粘包**）。
5. **校验 CRC16**：计算 `calc_crc = crc16_ccitt_false(frame[2 : 8 + Len])` 并与 `uint16_le(frame[8+Len : 10+Len])` 比对。
   - **不一致**：整帧丢弃，绝不执行任何业务状态修改！若为 `CMD_TX` 信道，通过 `RESP_NOTIFY` 回复 `CMD_PROTOCOL_ERR(4006 ERR_FRAME_CRC_MISMATCH)`。
   - **一致**：继续校验 `Ver == 0x01` 与合法 `CmdID`，再分发给业务状态机。

### 4.2 `Seq` 模 256 半圆比较法（防滑块乱序与幂等去重）

针对 `CMD_SET_PROPS (0x01)` 的高频下发（尤其是 `Write Without Response` 拖动滑块），设备端维护最近一次执行的序列号 `last_ctrl_seq`（新连接建立时重置为 `None`）：

```python
# diff 落在 [0, 255]
diff = (incoming_seq - last_ctrl_seq) & 0xFF
```

| `diff` 范围 | 判定结论 | 典型场景举例 | 处理动作 |
| :---: | :--- | :--- | :--- |
| **`diff == 0`** | **重复包** | ACK 丢失后 APP 重传同一条 `Seq=7` | 幂等保护：不重复执行业务动作；若 `NEED_ACK=1`，直接重发缓存的上次 ACK |
| **`1 <= diff <= 127`** | **合法新包** | `last=5, in=6 (diff=1)`；<br>**回绕**：`last=255, in=0 (diff=1)` | 正常执行并更新 `last_ctrl_seq = incoming_seq` |
| **`128 <= diff <= 255`** | **乱序旧包** | `last=6, in=5 (diff=255)`；<br>**回绕旧包**：`last=0, in=255 (diff=255)` | **直接静默丢弃**（记录 `DROP_OUT_OF_ORDER` 日志），彻底杜绝滑块回弹！ |

> **注意**：`CMD_GET_PROPS`（只读查询）和 `CMD_OTA_DATA`（由 `offset` 严格保序）不参与 `last_ctrl_seq` 乱序丢弃。

---

## 5. 命令字（`CmdID`）与 TLV 编码词典

### 5.1 命令字全表

| `CmdID` | 名称 | 特征通道 | 方向 | 请求 / 主动推送 Payload 格式 | ACK 响应 Payload 格式（`IS_ACK=1`, 同 `CmdID`, 同 `Seq`） |
| :---: | :--- | :--- | :---: | :--- | :--- |
| `0x01` | `CMD_SET_PROPS` | `CMD_TX` / `RESP_NOTIFY` | APP → Dev | `[TLV 列表]`（1 个或多个 `rw` 属性） | `[err_code: uint16_le]` + 可选 `[实际生效属性 TLV]` |
| `0x02` | `CMD_GET_PROPS` | `CMD_TX` / `RESP_NOTIFY` | APP → Dev | 空（查全量快照）或 `[Tag1, Tag2...]` | `[err_code: uint16_le]` + `[属性 TLV 列表]` |
| `0x03` | `CMD_STATE_NOTIFY` | `RESP_NOTIFY` | Dev → APP | `[source: uint8]` + `[变更属性 TLV 列表]` | 无需 ACK |
| `0x04` | `CMD_TELEMETRY_NOTIFY` | `TELEMETRY_NOTIFY` | Dev → APP | `[遥测属性 TLV 列表]` | 无需 ACK |
| `0x05` | `CMD_EVENT_NOTIFY` | `RESP_NOTIFY` | Dev → APP | `[event_id: uint8][level: uint8]` + `[事件参数 TLV]` | 无需 ACK（危急事件可按需扩展） |
| `0x06` | `CMD_SERVICE_CALL` | `CMD_TX` / `RESP_NOTIFY` | APP → Dev | `[service_id: uint8]` + `[入参 TLV 列表]` | `[err_code: uint16_le][service_id: uint8]` + `[出参 TLV]` |
| `0x10` | `CMD_OTA_START` | `CMD_TX` / `RESP_NOTIFY` | APP → Dev | `[OTA 握手 TLV 列表]`（见 5.4） | `[err_code: uint16_le][resume_offset: uint32_le][window_size: uint8][chunk_size: uint16_le]` |
| `0x11` | `CMD_OTA_DATA` | `OTA_DATA_TX` | APP → Dev | `[offset: uint32_le][chunk_bytes: NB]` | 不逐包回 ACK，按滑动窗口回 `0x12 CMD_OTA_ACK` |
| `0x12` | `CMD_OTA_ACK` | `RESP_NOTIFY` | Dev → APP | `[err_code: uint16_le][next_expected_offset: uint32_le][progress: uint8]` | 无需 ACK |
| `0x13` | `CMD_OTA_FINISH` | `CMD_TX` / `RESP_NOTIFY` | APP → Dev | 空（0B） | `[err_code: uint16_le]`（`0`=校验通过即将重启，`5002`=SHA-256 失败已回滚） |
| `0x14` | `CMD_OTA_ABORT` | `CMD_TX` / `RESP_NOTIFY` | APP → Dev | 空（0B） | `[err_code: uint16_le]` |
| `0x7F` | `CMD_PROTOCOL_ERR` | `RESP_NOTIFY` | Dev → APP | `[err_code: uint16_le][bad_cmd_id: uint8]`（`Flags=0x01`） | 无需 ACK |

`CMD_STATE_NOTIFY` 的 `source` 状态变更来源枚举：
- `0x00`：`INIT`（开机/快照初始化）
- `0x01`：`BLE`（蓝牙写指令触发）
- `0x02`：`MQTT`（云端指令触发）
- `0x03`：`PHYSICAL`（台灯物理按键/旋钮触发）
- `0x04`：`AUTO_OR_SAFETY`（倒计时归零、自动调光、过温保护自动降亮/急停）

### 5.2 TLV 通用格式

```text
+--------+--------+-------------------+
|  Tag   |  Len   |       Value       |
|  1 B   |  1 B   |       Len B       |
+--------+--------+-------------------+
```
- **向前兼容规则**：解析器在 `CMD_STATE_NOTIFY` / `CMD_EVENT_NOTIFY` 等推送帧中遇到不认识的 `Tag` 时，必须按 `Len` 字节跳过继续解析后续 TLV，不得崩溃；但在 `CMD_SET_PROPS` 写请求中遇到未知属性 `Tag` 应返回 `4004 ERR_UNKNOWN_PROPERTY`，遇到只读属性 `Tag` 应返回 `4003 ERR_READ_ONLY_PROPERTY`。

### 5.3 属性 Tag 映射表（全量对齐 `specs/thing_model.yaml` 19 个属性）

> **定点数约定**：蓝牙中浮点遥测采用**定点数整数（小端）**传输，避免不同 MCU/语言浮点精度漂移与额外空间开销。

| Tag | 物模型属性名 | 读写 | 线上传输类型（小端） | 字节长 | 编码与取值范围 |
| :---: | :--- | :---: | :--- | :---: | :--- |
| `0x01` | `power` | `rw` | `uint8` | 1B | `0x00`=false, `0x01`=true（其它值返 `4002`） |
| `0x02` | `light_mode` | `rw` | `uint8` | 1B | `0`=cct, `1`=rgb, `2`=scene |
| `0x03` | `brightness` | `rw` | `uint8` | 1B | `1~100`（`0x01~0x64`；`0` 或 `>100` 返 `4002`） |
| `0x04` | `color_temp` | `rw` | `uint16_le` | 2B | `2700~6500` K（例：`4000K` = `0x0FA0` → `A0 0F`） |
| `0x05` | `rgb` | `rw` | `3 × uint8` | 3B | `[R][G][B]`，每通道 `0~255` |
| `0x06` | `scene` | `rw` | `uint8` | 1B | `0`=reading, `1`=relax, `2`=night, `3`=gaming |
| `0x07` | `countdown_sec` | `rw` | `uint32_le` | 4B | `0~86400` 秒 |
| `0x08` | `auto_dimming` | `rw` | `uint8` | 1B | `0x00`=false, `0x01`=true |
| `0x10` | `ambient_lux` | `r` | `uint32_le` | 4B | `round(lux * 10)`，精度 `0.1 lux`（`0 ~ 100000`） |
| `0x11` | `lamp_temp_c` | `r` | `int16_le` | 2B | `round(temp_c * 100)`，精度 `0.01°C`（例：`26.50°C` = `2650` → `5A 0A`） |
| `0x12` | `power_w` | `r` | `uint16_le` | 2B | `round(power_w * 100)`，精度 `0.01W`（例：`12.50W` = `1250` → `E2 04`） |
| `0x13` | `energy_kwh` | `r` | `uint32_le` | 4B | `round(energy_kwh * 1000)`，即 Wh，精度 `0.001 kWh` |
| `0x18` | `fw_version` | `r` | `utf8` | 变长 | SemVer 字符串，如 `"1.0.0"`（5B） |
| `0x19` | `device_state` | `r` | `uint8` | 1B | `0`=UNPROVISIONED, `1`=PROVISIONING, `2`=ONLINE, `3`=OFFLINE_RECONNECTING, `4`=OVERHEAT_PROTECTED, `5`=OTA_UPDATING, `6`=OTA_ROLLBACK, `7`=REBOOTING |
| `0x1A` | `overheat_level` | `r` | `uint8` | 1B | `0`=normal, `1`=warning, `2`=protected, `3`=critical |
| `0x1B` | `ble_connected` | `r` | `uint8` | 1B | `0x00`=false, `0x01`=true |
| `0x1C` | `mqtt_connected` | `r` | `uint8` | 1B | `0x00`=false, `0x01`=true |
| `0x1D` | `ota_progress` | `r` | `uint8` | 1B | `0~100` (%) |
| `0x1E` | `wifi_rssi` | `r` | `int8` | 1B | `-100..0` dBm；特殊哨兵值 `0x7F` (`+127`) 表示 `null`（未联网） |

### 5.4 服务 ID 与参数 Tag 映射表（全量对齐 `specs/thing_model.yaml` 5 个服务）

| Service ID | 物模型服务名 | BLE 承载指令 | 入参 / 出参 Tag 定义 |
| :---: | :--- | :--- | :--- |
| `0x01` | `provision_wifi` | `CMD_SERVICE_CALL (0x06)` | 入参：`0x40` `ssid` (utf8, 1..32B)、`0x41` `password` (utf8, 0..64B)、`0x42` `bind_token` (utf8, 8..128B)、`0x43` `broker_host` (utf8, 可选)<br>异步结果通过 `provisioning_succeeded` / `provisioning_failed` 事件下发 |
| `0x02` | `reboot` | `CMD_SERVICE_CALL (0x06)` | 无入参 |
| `0x03` | `factory_reset` | `CMD_SERVICE_CALL (0x06)` | 入参：`0x48` `confirm` (`uint8`, 必须为 `0x01`) |
| `0x04` | `identify` | `CMD_SERVICE_CALL (0x06)` | 入参：`0x49` `duration_sec` (`uint8`, 1..15，可选默认 3) |
| — | `start_ota` | 专属 `CMD_OTA_START (0x10)` | 入参 TLV：`0x50` `target_version` (utf8)、`0x51` `sha256` (32B raw digest)、`0x52` `size_bytes` (`uint32_le`)、`0x53` `chunk_size` (`uint16_le`, 建议 `128` 或适配 `MTU-16`) |

### 5.5 分级事件 ID 映射表（全量对齐 `specs/thing_model.yaml` 15 个事件）

`CMD_EVENT_NOTIFY (0x05)` 的 `level` 枚举：`0x00=info`、`0x01=warn`、`0x02=error`、`0x03=critical`。

| Event ID | 物模型事件名 | Level | 核心参数 TLV（Tag `0x60~0x7E`） |
| :---: | :--- | :---: | :--- |
| `0x01` | `physical_button_event` | `info (0)` | `0x60` action (`0`=single, `1`=double, `2`=long_5s), `0x01` power |
| `0x02` | `countdown_finished` | `info (0)` | `0x61` previous_brightness (`uint8`) |
| `0x03` | `auto_dimming_adjusted` | `info (0)` | `0x10` ambient_lux, `0x61` from_brightness, `0x62` to_brightness |
| `0x04` | `overheat_recovered` | `info (0)` | `0x11` lamp_temp_c, `0x1A` previous_level, `0x19` restored_state |
| `0x05` | `channel_changed` | `info (0)` | `0x63` channel (`0`=ble, `1`=mqtt), `0x64` connected (`uint8`), `0x65` reason (utf8) |
| `0x06` | `provisioning_succeeded` | `info (0)` | `0x40` ssid (utf8), `0x44` ip (utf8), `0x1E` wifi_rssi (`int8`) |
| `0x07` | `ota_succeeded` | `info (0)` | `0x66` from_version (utf8), `0x50` to_version (utf8), `0x67` duration_ms (`uint32_le`) |
| `0x08` | `overheat_warning` | `warn (1)` | `0x11` lamp_temp_c, `0x03` current_brightness |
| `0x09` | `wifi_signal_weak` | `warn (1)` | `0x1E` wifi_rssi (`int8`) |
| `0x0A` | `ota_interrupted` | `warn (1)` | `0x50` target_version, `0x68` received_offset (`uint32_le`), `0x1D` progress, `0x69` resume_timeout_sec (`uint16_le`) |
| `0x0B` | `overheat_protected` | `error (2)` | `0x11` lamp_temp_c, `0x61` previous_brightness, `0x62` capped_brightness, `0x6A` error_code (`uint16_le`) |
| `0x0C` | `provisioning_failed` | `error (2)` | `0x40` ssid, `0x6A` error_code (`uint16_le`), `0x65` reason (utf8) |
| `0x0D` | `ota_failed_rolled_back` | `error (2)` | `0x66` from_version, `0x50` target_version, `0x6A` error_code (`uint16_le`), `0x65` reason (utf8) |
| `0x0E` | `sensor_fault` | `error (2)` | `0x6B` sensor (`0`=ambient_lux, `1`=lamp_temp_c), `0x6A` error_code (`uint16_le`) |
| `0x0F` | `overheat_critical_shutdown` | `critical (3)` | `0x11` lamp_temp_c, `0x65` action_taken (utf8), `0x6A` error_code (`uint16_le`) |

---

## 6. 统一错误码速查（同步自 `specs/thing_model.yaml`）

ACK 与事件中的 `error_code` 均采用 **`uint16_le`（2 字节小端）**，关键段速查：
- **`0` (`00 00`)**：`OK`
- **`1001~1006`**：配网与鉴权（`1001` 未配网禁 MQTT、`1003` Wi-Fi 密码错、`1004` 连接超时、`1005` Token 无效、`1006` 配网中）
- **`2001~2004`**：状态机冲突（`2001` OTA 中锁控、`2002` 重启中、`2003` 非法状态迁移、`2004` 通道不允许）
- **`3001~3003`**：硬件安全（`3001` 过温保护拒高亮、`3002` 危急过温拒开灯、`3003` 传感器异常）
- **`4001~4009`**：参数与 BLE 帧层校验（`4001` 参数非法、`4002` 越界、`4003` 写只读属性、`4004` 未知属性、`4005` 未知服务、**`4006` CRC16 校验失败、`4007` 协议版本不支持、`4008` 未知 CmdID、`4009` 帧超长**）
- **`5001~5005`**：OTA 专属（`5001` 预检失败、`5002` SHA-256 失败回滚、`5003` 60s 续传超时回滚、`5004` Flash 写失败、`5005` 启动自检失败回滚）

---

## 7. 核心业务交互时序

### 7.1 两阶段异步 BLE 配网时序

```mermaid
sequenceDiagram
    autonumber
    participant APP as Flutter APP
    participant DEV as SmartLamp Pro (BLE)
    participant CLOUD as 本地 Wi-Fi / EMQX

    Note over DEV: 状态: UNPROVISIONED (允许 BLE 本地试灯)
    APP->>DEV: [CMD_TX Write] CMD_SERVICE_CALL(provision_wifi, TLV[ssid,pass,token])<br/>(若超 MTU-3，自动切多片连续写入，DEV 流式重组)
    DEV-->>APP: [RESP_NOTIFY] ACK(err_code=0 OK, service_id=0x01)
    Note over DEV: 立即受理，状态 → PROVISIONING

    DEV->>CLOUD: 连接 Wi-Fi + 鉴权 bind_token + 连接 EMQX
    alt 配网与绑定成功
        CLOUD-->>DEV: 分配 IP + MQTT CONNACK(0)
        Note over DEV: 状态 → ONLINE (mqtt_connected=true)
        DEV-->>APP: [RESP_NOTIFY] CMD_EVENT_NOTIFY(provisioning_succeeded, ip, rssi)
    else 密码错误 / 超时 / Token 无效
        CLOUD-->>DEV: 认证失败或超时
        Note over DEV: 退回 UNPROVISIONED
        DEV-->>APP: [RESP_NOTIFY] CMD_EVENT_NOTIFY(provisioning_failed, err=1003/1004/1005)
    end
```

### 7.2 BLE OTA 滑动窗口与 60s 断点续传时序

```mermaid
sequenceDiagram
    autonumber
    participant APP as Flutter APP
    participant DEV as SmartLamp Pro (A/B 分区)

    APP->>DEV: [CMD_TX Write] CMD_OTA_START(ver=1.1.0, sha256, size, chunk_size=128)
    DEV-->>APP: [RESP_NOTIFY] ACK(err=0, resume_offset=0, window_size=8, chunk_size=128)
    Note over DEV: 状态 → OTA_UPDATING (锁死普通控灯，收控灯返 2001)

    loop 每窗口连发 8 块 (Write Without Response)
        APP->>DEV: [OTA_DATA_TX] CMD_OTA_DATA(offset=0, 128B)
        APP->>DEV: [OTA_DATA_TX] CMD_OTA_DATA(offset=128, 128B)
        Note right of APP: ... 连发至第 8 块 (offset=896) ...
        DEV-->>APP: [RESP_NOTIFY] CMD_OTA_ACK(err=0, next_expected_offset=1024, progress=25%)
    end

    Note over APP,DEV: ⚡ 假设传输中途 BLE 意外断开，DEV 保留已写 B 区数据 60 秒并进入续传等待
    APP->>DEV: 重新建立 BLE 连接，重发 CMD_OTA_START(同一 sha256)
    DEV-->>APP: [RESP_NOTIFY] ACK(err=0, resume_offset=1024, window_size=8, chunk_size=128)
    Note over APP: 跳过前 1024B，直接从 offset=1024 继续发！

    APP->>DEV: [CMD_TX Write] CMD_OTA_FINISH()
    alt 整包 SHA-256 校验通过
        DEV-->>APP: [RESP_NOTIFY] ACK(err=0 OK)
        Note over DEV: 切换启动分区 → REBOOTING → 启动自检 → ONLINE(1.1.0)
    else SHA-256 失败 / 断连超 60s
        DEV-->>APP: [RESP_NOTIFY] ACK(err=5002) + CMD_EVENT_NOTIFY(ota_failed_rolled_back)
        Note over DEV: 丢弃 B 区 → OTA_ROLLBACK → 维持原版本 1.0.0
    end
```

---

## 8. 正向验收：3 条真实小端 Hex 帧手工拆解（全部经程序校验）

### 样例 1：开灯 + 亮度 80% + 色温 4000K（`CMD_SET_PROPS`, `Seq=7`）

- **业务语义**：`power=true`, `brightness=80 (0x50)`, `color_temp=4000K (0x0FA0 → 小端 A0 0F)`，要求回 ACK。
- **完整 Hex（共 20 字节，恰好在最差 `MTU=23` 下 1 包送达！）**：
  ```text
  AA 55 01 02 01 07 0A 00 01 01 01 03 01 50 04 02 A0 0F 79 20
  ```
- **逐字节拆解**：
  | 字节 | 十六进制 | 含义说明 |
  | :--- | :--- | :--- |
  | `0..1` | `AA 55` | `Magic` 帧同步头 |
  | `2` | `01` | `Ver = 1` |
  | `3` | `02` | `Flags = 0x02` (`IS_ACK=0, NEED_ACK=1`) |
  | `4` | `01` | `CmdID = 0x01` (`CMD_SET_PROPS`) |
  | `5` | `07` | `Seq = 7` |
  | `6..7` | `0A 00` | `Len = 10`（小端：`0x000A` = 10 字节 Payload） |
  | `8..10` | `01 01 01` | TLV #1：`Tag=0x01(power)`, `L=1`, `V=0x01(true)` |
  | `11..13` | `03 01 50` | TLV #2：`Tag=0x03(brightness)`, `L=1`, `V=0x50(80%)` |
  | `14..17` | `04 02 A0 0F` | TLV #3：`Tag=0x04(color_temp)`, `L=2`, `V=A0 0F`（小端 `0x0FA0 = 4000K`） |
  | `18..19` | `79 20` | `CRC16 = 0x2079`（小端 `79 20`，校验 `01 02 ... A0 0F`） |
- **设备回复 ACK（12 字节，`RESP_NOTIFY`）**：
  ```text
  AA 55 01 01 01 07 02 00 00 00 90 01
  ```
  `Flags=01 (IS_ACK=1)`、`CmdID=01`、`Seq=07`（精准配对）、`Len=02 00 (2B)`、`Payload=00 00 (err_code=0 OK)`、`CRC16=0x0190 (90 01)`。

---

### 样例 2：BLE 下发 Wi-Fi 配网凭证（`CMD_SERVICE_CALL`, `Seq=8`, 触发 MTU=23 拆包）

- **业务语义**：调用 `provision_wifi (service_id=0x01)`，`ssid="HomeWiFi"`、`password="12345678"`、`bind_token="tk_demo_01"`。
- **完整逻辑帧（43 字节，`Payload Len = 33 = 0x0021 → 21 00`）**：
  ```text
  AA 55 01 02 06 08 21 00
  01
  40 08 48 6F 6D 65 57 69 46 69
  41 08 31 32 33 34 35 36 37 38
  42 0A 74 6B 5F 64 65 6D 6F 5F 30 31
  84 B6
  ```
  - `01`：`service_id = 0x01 (provision_wifi)`
  - `40 08 48 6F 6D 65 57 69 46 69`：`Tag=0x40 (ssid)`, `L=8`, `"HomeWiFi"`
  - `41 08 31 32 33 34 35 36 37 38`：`Tag=0x41 (password)`, `L=8`, `"12345678"`
  - `42 0A 74 6B 5F 64 65 6D 6F 5F 30 31`：`Tag=0x42 (bind_token)`, `L=10`, `"tk_demo_01"`
  - `84 B6`：`CRC16 = 0xB684`（小端）
- **在最差 `MTU=23`（单包 20B）下的物理切分（连续 3 次 ATT Write）**：
  1. Chunk 1 (`20B`)：`AA 55 01 02 06 08 21 00 01 40 08 48 6F 6D 65 57 69 46 69 41` → 设备看到 `total_len = 10 + 33 = 43 > 20`，留存半包等待
  2. Chunk 2 (`20B`)：`08 31 32 33 34 35 36 37 38 42 0A 74 6B 5F 64 65 6D 6F 5F 30` → 已收 40B < 43B，继续等待
  3. Chunk 3 (`3B`)：`31 84 B6` → 凑齐 43B，CRC16 校验通过，立即回受理 ACK！
- **设备受理 ACK（13 字节，`RESP_NOTIFY`）**：
  ```text
  AA 55 01 01 06 08 03 00 00 00 01 16 E6
  ```
  `Payload = 00 00 (OK) + 01 (service_id)`，`CRC16 = 0xE616 (16 E6)`。

---

### 样例 3：OTA 固件分片传输 & 滑动窗口 ACK

- **3A. APP 发送固件分片（`CMD_OTA_DATA = 0x11` on `OTA_DATA_TX`, `offset=256`, 8B 示例固件 `DE AD BE EF 01 02 03 04`, 22 字节）**：
  ```text
  AA 55 01 00 11 03 0C 00  00 01 00 00  DE AD BE EF 01 02 03 04  1E BC
  ```
  - `Flags = 0x00`（`Write Without Response`，无需逐包 ACK）
  - `Len = 0C 00`（12B = 4B offset + 8B firmware）
  - `offset = 00 01 00 00`（小端 `uint32`: `0x00000100 = 256`）
  - `CRC16 = 0xBC1E`（小端 `1E BC`）
- **3B. 设备回复滑动窗口确认（`CMD_OTA_ACK = 0x12` on `RESP_NOTIFY`, `next_expected_offset=1024`, `progress=25%`, 17 字节）**：
  ```text
  AA 55 01 00 12 0A 07 00  00 00  00 04 00 00  19  62 F4
  ```
  - `err_code = 00 00` (`0 OK`)
  - `next_expected_offset = 00 04 00 00`（小端 `uint32`: `0x00000400 = 1024`）
  - `progress = 19`（`0x19 = 25%`）
  - `CRC16 = 0xF462`（小端 `62 F4`）

---

## 9. 故意破坏实验：3 大典型链路故障推演与裁决

| 编号 | 破坏场景 | 故障报文 / 输入形态 | 协议层精准识别机制 | 预期结果（全部由 `specs/validate_specs.py` 自动化验证） |
| :---: | :--- | :--- | :--- | :--- |
| **破-1** | **噪音 + 半包 + 粘包三连击** | 先收到 3B 噪音 `FF 00 12`，再收到 **样例 2 的前 20B（半包）**，最后一次性收到 **样例 2 剩余 23B + 样例 1 完整 20B（粘包）** | 流式状态机：丢弃 `FF 00 12` 对齐 `AA 55` → 读 `Len=33` 知总长 43B 暂存半包 → 收齐后弹出样例 2 → 缓冲区余 20B 继续解出样例 1 | 无字节丢失、无粘连串台，**精确吐出 2 条完整且 CRC 通过的帧**（且半包超 2000ms 未补齐则自动清零防死锁） |
| **破-2** | **CRC 篡改 1 bit（无线干扰）** | 将样例 1 亮度 `0x50 (80%)` 翻转最低 1 bit 变成 `0x51 (81%)`：<br>`... 03 01 51 04 02 A0 0F 79 20` | 帧尾原 CRC=`0x2079 (79 20)`，接收端重算 CRC=`0x8A28 (28 8A)`，雪崩式不匹配 | **整帧直接丢弃**，台灯亮度不变，并通过 `RESP_NOTIFY` 回复 `CMD_PROTOCOL_ERR (4006 ERR_FRAME_CRC_MISMATCH)` |
| **破-3** | **高频滑块乱序到达 & 255→0 回绕** | ① APP 连发 `Seq=5(亮度50%)`、`Seq=6(亮度80%)`，链路抖动导致 `Seq=6` 先到、`Seq=5` 后到；<br>② 连续递增到达 `Seq=255`，下一包回绕到 `Seq=0` | 模 256 半圆比较法：<br>① `(5 - 6) & 0xFF = 255`（落在 `128..255` 判定旧包）<br>② `(0 - 255) & 0xFF = 1`（落在 `1..127` 判定新包） | ① `Seq=5` 被安全丢弃，亮度稳稳停在 80% **杜绝回弹**；<br>② `Seq=0` 被识别为合法新包正常执行，回绕无卡死 |
