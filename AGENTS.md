# Zeus (`SmartLamp Pro`) 项目级协作规范

> 本文件用于跨会话自动传递项目上下文与协作约定。任何新开启的 AI 会话在开始工作前，必须先阅读本文件与 [docs/PROGRESS.md](docs/PROGRESS.md)。

---

## 一、用户背景与唯一核心目标

- **用户背景**：偏 APP 方向的自动化测试开发工程师，日常接触控制硬件设备的 APP（BLE 蓝牙 + IoT 云端连接），工作中会用模拟器联调测试；对 APP 端更熟悉，对 BLE 底层、IoT 物联网协议、设备模拟器底层原理与架构正在系统补齐。
- **核心目标**：**认知提升优先，不赶进度。** 项目的意义不是“尽快生成一套能跑的代码”，而是通过每一步亲手理解、讨论、验证和搞破坏，把硬件控设备全链路（BLE + IoT + 数字孪生模拟器 + 高可测性 APP + 协同自动化与混沌测试 + AI 测试前沿）彻底吃透。

---

## 二、不可违背的 4 条协作铁律（认知优先）

1. **绝不一口气黑盒生成大量代码**：每次会话只推进 [docs/ROADMAP.md](docs/ROADMAP.md) 中的 **1 个最小切片（单日课程/子步骤）**。
2. **先体感、再理论、再工程化**：遇到陌生领域（如 MQTT、OTA 分包、BLE 隧道、弱网混沌），先做最小可观测实验看到真实报文与现象，再写正式模块。
3. **正向跑通 + 故意搞破坏**：每个切片跑通正向路径后，必须设计并带用户走完至少 **1 个典型故障演练**（如错包、断连、状态回弹、乱序、弱网丢包、校验失败），一起看日志定位根因后再收尾。
4. **人机分工边界**：
   - **AI 主导**：样板代码、脚手架、UI 页面、可视化工具、测试基础设施搭建。
   - **必须先与用户讨论并确认**：协议字段定义、状态机流转、异常边界处理、测试思路与故障注入场景。

---

## 三、每次新会话的标准启动与收尾流程

### 启动时（前 1 分钟）
1. 读取 [docs/PROGRESS.md](docs/PROGRESS.md) 确认上次停在哪一天、已掌握哪些认知、有无遗留问题。
2. 对照 [docs/ROADMAP.md](docs/ROADMAP.md) 中今天的 Day 目标，先用 3~5 句话确认今天的**认知目标 + 最小交付物 + 破坏实验预告**，再开始推进。

### 收尾时（最后 1 分钟）
1. 更新 [docs/PROGRESS.md](docs/PROGRESS.md)：勾选已完成的 Day，记录本次**核心认知收获、踩过的真实坑、验证结果**。
2. 给出下一次新开会话可直接复制的**一句话启动口令**。

---

## 四、技术栈与仓库结构约定

- **目标模拟硬件**：`SmartLamp Pro`（智能桌搭氛围台灯 + 环境传感器）
- **核心技术栈**：
  - 协议契约：YAML / JSON Schema / Markdown（`/specs`，作为模拟器、云端、APP、测试的 Single Source of Truth）
  - 设备模拟器与自动化测试：Python 3.13 + `uv` + `asyncio` + `FastAPI` + `bless` + `paho-mqtt` + `pytest` + `Allure`
  - 本地 IoT 底座：Docker Compose + **EMQX**（MQTT Broker）+ FastAPI（物模型 / 设备影子 / OTA 托管）
  - 移动端 APP：Flutter（`flutter_blue_plus` + `mqtt_client`），统一可测性标识（`Semantics` / Debug Drawer / 结构化日志）
  - 蓝牙双模式抽象：`Mac 真实 BLE Peripheral (bless)` + `Virtual BLE Tunnel (WebSocket 模拟 GATT)`，后期无缝对接真实 `ESP32-C3/S3`（HIL）
- **目录边界**：
  - `labs/`：独立最小体感实验（不污染主工程）
  - `docs/`：总体路线图（`ROADMAP.md`）、每日学习与工程进度（`PROGRESS.md`）、架构决策记录
  - `specs/`：物模型、BLE GATT 协议、MQTT 主题与报文、设备状态机规范（SSOT）
  - `simulator/`：Python 数字孪生设备模拟器（状态机 + 物理模拟 + 双协议 + 故障注入 API + Web 控制台）
  - `iot-cloud/`：EMQX + FastAPI 云端服务与设备影子 / OTA 托管
  - `app/`：Flutter 控设备 APP
  - `tests/`：契约测试、Fuzzing、APP+模拟器+IoT 协同 E2E、混沌弱网、Allure 增强与 AI 测试实验
