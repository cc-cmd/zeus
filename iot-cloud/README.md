# `/iot-cloud` — 本地 IoT 云端底座

Docker Compose + FastAPI 搭建的本地可控 IoT 后端，将在 Day 03（MQTT 体感）与 Day 06（完整底座）逐步构建：

- **EMQX**：本地 MQTT Broker（含 Web Dashboard、主题路由、LWT 与权限配置）
- **FastAPI 后端**：设备注册、设备影子（乐观锁 `version` 校验）、配网令牌、OTA 固件包托管与 SHA-256 校验
- **Toxiproxy**（Day 14 引入）：可编程弱网代理，支持在测试中动态注入丢包、延迟与黑洞断网
