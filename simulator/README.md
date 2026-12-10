# `/simulator` — `SmartLamp Pro` 数字孪生设备模拟器

Python 异步设备模拟器，将在 Phase 1（Day 04 ~ Day 08）逐步构建：

- **内核层（Day 04）**：按 `/specs` 实现的协议编解码器、有限状态机、物理仿真（环境光/灯体温度/累计耗电/高温保护）
- **传输层（Day 05）**：统一抽象 `BleTransport`（Mac 真实 BLE `bless` + Virtual BLE WebSocket 隧道）
- **云端接入（Day 07）**：`paho-mqtt` 接入本地 EMQX，打通配网、双通道同步、影子收敛、高频遥测与 OTA 回滚
- **测试编排面（Day 08）**：FastAPI 故障注入 API、轻量实时 Web 控制台、多设备集群模式
