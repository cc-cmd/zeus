# `/specs` — 协议与物模型契约（Single Source of Truth）

本目录存放 `SmartLamp Pro` 的权威契约定义，所有模块（模拟器、云端、APP、自动化测试）均以本目录为准：

- `thing_model.yaml`（Day 01）：物模型（属性 / 服务 / 事件）
- `state_machine.md`（Day 01）：设备有限状态机（FSM）与非法迁移边界
- `ble_protocol.md`（Day 02）：BLE GATT 服务/特征、二进制帧格式、CRC、错误码、配网与 OTA 分包协议
- `mqtt_protocol.md`（Day 03）：MQTT Topic、QoS/LWT、设备影子（reported/desired/delta/version）与双通道冲突仲裁
