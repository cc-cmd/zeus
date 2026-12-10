<img src="assets/icon.svg" width="64" height="64" alt="">

# Zeus — SmartLamp Pro 全链路硬件控设备学习与自动化测试工程

> 以**“认知优先、边学边做、正向验证 + 故意破坏”**方式，从零构建一台模拟智能桌搭氛围台灯（`SmartLamp Pro`）的数字孪生模拟器、本地 IoT 云端、高可测性 Flutter APP，以及全链路协同自动化与 AI 赋能测试体系。

## 全局架构一览

```text
+-----------------------+          BLE (真实蓝牙 / WebSocket虚拟隧道)          +---------------------------+
|   Flutter 控制 APP     | <=================================================> |  SmartLamp Pro 设备模拟器  |
|  (iOS / Android真机)   |                                                     | (Python 状态机+物理模型+   |
|  - flutter_blue_plus  |          HTTPS / REST (状态查询/配网/OTA元数据)        |  故障注入API+Web控制台)     |
|  - mqtt_client        | <--------+                                 +-------> |  (后期可无缝换ESP32真硬件) |
+-----------------------+          |                                 |         +---------------------------+
                                   v                                 v                       ^
                        +-----------------------------------------------------+              |
                        |         本地 IoT 云端 (iot-cloud, Docker)            |              |
                        |  EMQX (MQTT Broker)  +  FastAPI (物模型/影子/OTA)    | <------------+
                        +-----------------------------------------------------+   MQTT (控制/影子/遥测)
                                                    ^
                                                    | 编排控制 + 故障注入 + 四维取证
                        +-----------------------------------------------------+
                        |   协同自动化与混沌测试体系 (tests, pytest + Allure)   |
                        |  协议契约/Fuzzing | Appium/Maestro | Toxiproxy | AI  |
                        +-----------------------------------------------------+
```

## 目录框架

| 目录 | 定位与职责 |
| :--- | :--- |
| [docs/](docs/) | [总体每日路线图 (ROADMAP.md)](docs/ROADMAP.md) 与 [每日进度与学习日志 (PROGRESS.md)](docs/PROGRESS.md) |
| [labs/](labs/) | 独立 30 分钟体感小实验（如 [labs/01-ble-lamp-hello](labs/01-ble-lamp-hello/)） |
| [specs/](specs/) | **Single Source of Truth**：物模型、BLE GATT 协议、MQTT 规范、设备状态机契约 |
| [simulator/](simulator/) | Python 数字孪生设备模拟器（状态机、物理仿真、BLE/虚拟隧道/MQTT、故障注入、控制台） |
| [iot-cloud/](iot-cloud/) | Docker Compose（EMQX）+ FastAPI IoT 后端（设备影子、配网、OTA 固件托管） |
| [app/](app/) | Flutter 高可测性控设备 APP（统一 `Semantics`、Debug Drawer、结构化日志） |
| [tests/](tests/) | pytest 全栈自动化测试（协议契约、Fuzzing、协同 E2E、弱网混沌、四维 Allure、AI 测试实验） |

## 每日继续推进指南（新开会话也能秒接上）

1. 先看 [docs/PROGRESS.md](docs/PROGRESS.md) 确认今天轮到哪一个 `Day`。
2. 在 [docs/ROADMAP.md](docs/ROADMAP.md) 找到对应 `Day` 的**「新会话启动口令」**，直接复制发送即可。
3. 本仓库根目录已配置 [AGENTS.md](AGENTS.md)，任何新会话都会自动继承“认知优先、先讨论再写码、正向+破坏双演练”的导师协作模式。
