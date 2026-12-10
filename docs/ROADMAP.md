# Zeus (`SmartLamp Pro`) 总体学习与工程路线图

> **设计原则**：每天只吃透 **1 个最小切片（30~60 分钟）**，每个切片都包含：
> **认知目标 → 讨论与构建 → 正向验收 → 故意破坏演练 → 记录沉淀**。
>
> 进度与每次学习心得同步维护在 [docs/PROGRESS.md](PROGRESS.md)。

---

## 阶段总览（Phase 0 ~ Phase 5）

| 阶段                | 主题                     | 天数规划            | 里程碑产出                                                             |
| :---------------- | :--------------------- | :-------------- | :---------------------------------------------------------------- |
| **热身（A 计划）**      | Mac 真实 BLE 最小体感实验      | Day 00（✅ 已完成）   | 手机 nRF Connect 直连 Mac 模拟台灯完成 Read/Write/Notify                    |
| **Phase 0（B 计划）** | 协议契约设计与工程骨架            | Day 01 ~ Day 03 | `specs/` 物模型、BLE 二进制协议、MQTT 主题与设备状态机契约                            |
| **Phase 1**       | 数字孪生设备模拟器 + 本地 IoT 底座  | Day 04 ~ Day 08 | 完整模拟器（状态机+物理模型+双 BLE 传输+MQTT+故障注入+Web 控制台）+ EMQX/FastAPI          |
| **Phase 2**       | 高可测性 Flutter 控设备 APP   | Day 09 ~ Day 11 | iOS/Android 真机可运行 APP（BLE/虚拟隧道/MQTT 双通道、配网、影子同步、OTA、Debug Drawer） |
| **Phase 3**       | 全链路协同自动化与弱网混沌测试        | Day 12 ~ Day 14 | 协议契约/Fuzzing + Appium/Maestro 联动 + Toxiproxy 弱网混沌 + 四维 Allure 报告  |
| **Phase 4**       | AI 赋能测试前沿实验            | Day 15 ~ Day 16 | 四维失败现场自动归因 + 状态机/LLM 用例生成 + 传统定位器 vs AI 视觉测试量化对比                  |
| **Phase 5**       | CI/CD、多设备压测与真硬件 HIL 进阶 | Day 17 ~ Day 18 | 无头 CI 流水线、多设备并发集群压测、ESP32-C3/S3 刷入同一套协议实现软硬切换                     |

---

## 每日详细行动清单（每天挑 1 个 Day 开工）

---

### 热身阶段（A 计划）

#### Day 00：Mac 真实 BLE 外设最小体感实验（✅ 已完成）
- **目录**：`labs/01-ble-lamp-hello/`
- **核心认知**：BLE Advertising 广播限制、GATT Service/Characteristic/UUID 层级、Read/Write/Notify、macOS 系统级 GATT 表与 ATT Handle 路由、`Unknown Service` 与蓝牙 SIG 字典、GATT Cache。

---

### Phase 0：协议契约设计（Single Source of Truth）

> 这一阶段**先不急着写业务代码**，核心是把“APP、模拟器、云端、测试”四方共同遵守的宪法写清楚。每条字段都要一起讨论确认！

#### Day 01：定义 `SmartLamp Pro` 物模型（Thing Model）与设备状态机
- **今天学什么**：什么是 IoT 物模型（属性 Property / 服务 Service / 事件 Event）；为什么硬件开发和测试必须先画**有限状态机（FSM）**，而不是写一堆 `if/else`。
- **今天做什么**：一起逐字段敲定并产出：
  - `specs/thing_model.yaml`（开关、亮度 1~100、色温/RGB/情景模式、环境光 Lux、灯体温度、累计耗电、高温告警 Event、OTA 状态）
  - `specs/state_machine.md`（设备生命周期状态机：未配网 → BLE 广播/直连 → 配网中 → 在线双通道 → 离线重连 → OTA 升级/回滚 → 过温保护，附 Mermaid 状态图）
- **正向验收**：写一个极简校验脚本验证 `thing_model.yaml` 结构合法，且所有 5 大业务链路（配网/双通道控制/影子同步/高频遥测/OTA）都能在状态机上找到明确流转路径。
- **故意破坏实验**：拿 3 个真实生产边缘场景（如“OTA 升级到 60% 时用户疯狂点关灯”、“高温保护触发时云端下发 100% 亮度”、“未配网状态收到 MQTT 控制”）去拷问我们的状态机，修补所有非法迁移漏洞。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 01：逐字段讨论并设计 SmartLamp Pro 的物模型与设备状态机。`

#### Day 02：设计 BLE GATT 通信协议规范（含 TLV/帧头/校验/分包思路）
- **今天学什么**：从 Lab 01 的“2 字节裸数据”进化到真正的工业级 BLE 私有协议——为什么需要帧头（Magic/Version）、CmdID、Seq、Length、CRC 校验？为什么 MTU 决定了配网与 OTA 必须做分包重组？`Write` vs `Write Without Response` 怎么选？
- **今天做什么**：一起设计并产出 `specs/ble_protocol.md`（Service & Characteristic 规划、帧格式、错误码表、Wi-Fi 配网交互时序、OTA 分片与断点续传协议）。
- **正向验收**：手工推演 3 条真实帧的 Hex 编码（开灯调光、BLE 下发 Wi-Fi 账号密码、OTA 分包与 ACK），确认无歧义。
- **故意破坏实验**：纸面推演“半包/粘包”、“CRC 校验位被篡改 1 bit”、“高频拖动亮度滑块导致乱序到达（seq=5 晚于 seq=6）”在协议层如何识别并处理。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 02：一起设计 SmartLamp Pro 的 BLE GATT 通信协议规范。`

#### Day 03：本地 MQTT 体感小实验 + 设计 MQTT 通信与设备影子（Device Shadow）规范
- **今天学什么**：先用 Docker 跑起本地 **EMQX**，亲手用客户端发布/订阅看到真实 MQTT 报文（Topic 通配符、QoS 0/1/2、Retained 保留消息、LWT 遗嘱消息）；彻底搞懂 **Device Shadow（reported / desired / delta / version）** 如何解决设备离线控制和物理开关同步。
- **今天做什么**：
  - 在 `labs/02-mqtt-hello/` 或 `iot-cloud/` 启动本地 EMQX 并做最小 Pub/Sub + 遗嘱消息体感实验；
  - 产出 `specs/mqtt_protocol.md`（Topic 规范、上下行 JSON Schema、影子同步机制、BLE+MQTT 双通道指令冲突仲裁规则）。
- **正向验收**：在 EMQX Dashboard 上亲眼看到设备上线、发消息、异常断网后 Broker 自动替它发出 LWT 离线消息。
- **故意破坏实验**：模拟“设备断网期间 APP 连发 3 次修改亮度，随后设备恢复联网”以及“QoS 0 vs QoS 1 断网丢消息对比”，直观理解影子 `desired/reported` 差值收敛。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 03：先做本地 EMQX MQTT 体感实验，再一起设计 MQTT 与设备影子协议规范。`

---

### Phase 1：数字孪生设备模拟器 + 本地 IoT 底座

#### Day 04：搭建模拟器内核（协议编解码器 + 状态机 + 物理环境仿真）
- **今天学什么**：如何把“设备核心逻辑”与“蓝牙/网络传输层”彻底解耦（六边形/端口适配器架构），以及为什么好的模拟器要有“物理惯性”（如灯亮后灯体温度会缓慢上升、耗电随亮度积分增长）。
- **今天做什么**：在 `simulator/` 搭建 Python 工程（`uv` + `pyproject.toml`），实现 `protocol/`（严格按 Day 02 契约编解码 + CRC）、`core/state_machine.py`、`core/physics.py`（环境光 Lux、温度曲线、耗电累计、高温告警触发），并配齐第一批 `pytest` 单元测试。
- **正向验收**：纯内存中模拟台灯运行：开灯 100% 后温度随时间爬升触发高温告警 Event，状态机自动降亮度保护。
- **故意破坏实验**：往编解码器喂入截断帧、错 CRC、非法状态迁移指令，验证单元测试全部精准捕获并拒绝。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 04：搭建 SmartLamp Pro 模拟器核心（协议编解码、状态机与物理仿真）。`

#### Day 05：抽象模拟器双 BLE 传输层（Mac 真实 BLE + Virtual BLE WebSocket 隧道）
- **今天学什么**：为什么自动化测试与 CI 不能完全依赖真实蓝牙硬件，如何定义统一的 `BleTransport` 抽象接口，让同一台模拟器既能走 `Mac 真实 BLE (bless)` 给真机体感，又能走 `Virtual BLE Tunnel (WebSocket 模拟 GATT)` 供 CI 100% 稳定回归。
- **今天做什么**：在 `simulator/transports/` 实现 `base.py`、`real_ble.py`（升级版 `bless` 适配，带防重入与 `0x2901` 描述）、`virtual_ble.py`（WebSocket GATT 服务端 + 极简客户端脚本验证）。
- **正向验收**：同一份模拟器核心，分别用手机 `nRF Connect`（真实 BLE）和 Python WebSocket 客户端（虚拟隧道）发送同一帧 Hex 指令，得到完全一致的响应与 Notify。
- **故意破坏实验**：虚拟隧道下模拟“写入中途断开连接”、“手动把虚拟 MTU 设为 23 字节”观察分包与断连恢复日志。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 05：实现模拟器的双 BLE 传输抽象（Mac 真实 BLE + Virtual BLE 隧道）。`

#### Day 06：搭建本地 IoT 云端（EMQX + FastAPI 业务后端 / 设备影子 / OTA 托管）
- **今天学什么**：物联网云端如何桥接 MQTT Broker 与 APP 的 HTTP API——EMQX 负责长连接消息路由，FastAPI 负责设备注册、设备影子持久化、配网令牌校验与 OTA 固件包分发（含 SHA-256 校验）。
- **今天做什么**：在 `iot-cloud/` 编写 `docker-compose.yml`（EMQX + SQLite/Postgres）与 FastAPI 服务（设备管理、影子读写、配网回调、OTA 固件元数据与下载接口）。
- **正向验收**：`docker compose up` 一键拉起，用 `curl`/Swagger 查询设备影子、模拟上传测试固件并获取 OTA 升级任务。
- **故意破坏实验**：模拟影子并发写冲突（旧 `version` 覆盖新状态，验证乐观锁拦截）与 OTA 固件包下载校验和篡改。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 06：搭建本地 IoT 云端（EMQX + FastAPI 设备影子与 OTA 服务）。`

#### Day 07：打通模拟器完整 5 大业务链路（BLE 配网 → MQTT 上线 → 影子同步 → 遥测 → OTA）
- **今天学什么**：真实的“蓝牙辅助 Wi-Fi 配网（BLE Provisioning）”端到端状态流转，以及设备同时在线于 BLE 和 MQTT 时的双通道同步与去重。
- **今天做什么**：在 `simulator/` 接入 `paho-mqtt` 客户端，完整跑通：① BLE 接收配网凭证连上本地 EMQX → ② MQTT 影子同步与双通道控制 → ③ 高频遥测上报 → ④ BLE/MQTT 分包 OTA 升级与校验失败自动回滚。
- **正向验收**：不写 APP 先用测试脚本走完“新台灯出厂未配网 → BLE 配网成功 → 云端控灯 → 模拟器按物理开关反推影子 → OTA 从 v1.0.0 升到 v1.1.0”全流程。
- **故意破坏实验**：① 配网输入错误 Wi-Fi 密码/不可达 Broker 看错误码回传；② OTA 传输到 70% 时主动断连再重连验证断点续传；③ 故意发坏固件哈希触发自动回滚至 v1.0.0。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 07：打通模拟器 MQTT 接入与配网/双通道/遥测/OTA 五大业务链路。`

#### Day 08：为模拟器加上故障注入 HTTP API、Web 控制台与多设备集群模式
- **今天学什么**：面向测试工程师的“可编排模拟器”设计——为什么测试框架需要一个**带外控制面（Out-of-Band Control API）**，用来在自动化测试中随时“按物理开关、注入高温、制造丢包/延迟、触发固件校验失败”，以及如何单机拉起 N 台虚拟台灯。
- **今天做什么**：
  - `simulator/admin_api.py`：FastAPI 故障注入与状态观测 API（模拟物理按键、强制注入温度/丢包率/响应延迟/断连/OTA 失败、导出结构化设备日志）；
  - 轻量单页 Web 控制台（实时看台灯灯光颜色、亮度、温度曲线、报文流，能鼠标点“物理开关”和一键注入故障）；
  - 支持多实例集群启动（如 10 台不同 `device_id` 的台灯同时连 EMQX）。
- **正向验收**：浏览器打开控制台，点击网页上的“物理开关”和“注入 2 秒延迟”，实测设备行为与 API 返回一致。
- **故意破坏实验**：在控制台开启“50% 丢包 + 800ms 延迟 + 乱序”，观察控制指令的表现并导出时间线日志。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 08：为模拟器加上故障注入 HTTP API、Web 控制台与多设备集群支持。`

---

### Phase 2：高可测性 Flutter 控设备 APP

#### Day 09：初始化 Flutter 工程与“测试友好”架构基座
- **今天学什么**：测开视角反向设计 APP 可测性——统一 `Semantics / accessibilityId` 规范、双传输层接口（`flutter_blue_plus` 真实蓝牙 vs WebSocket 虚拟蓝牙）、内置 **Debug Drawer**（一键切换传输模式、修改云端地址、导出 APP 结构化日志）。
- **今天做什么**：检查本机 Flutter/Xcode/Android 工具链，在 `app/` 初始化项目，搭好状态管理、蓝牙传输抽象、Debug Drawer 与结构化日志模块。
- **正向验收**：在 iOS 或 Android 真机上跑起 APP，打开 Debug Drawer 能切换“真实 BLE / 虚拟 BLE 隧道”并看到连接状态。
- **故意破坏实验**：关闭手机蓝牙或填入不可达虚拟隧道地址，验证 APP 权限/断连提示与结构化错误日志清晰可抓。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 09：初始化 Flutter 控设备 APP 与可测性基座（Semantics + Debug Drawer + 双蓝牙传输）。`

#### Day 10：实现 BLE 扫描配网、双通道自动切换与设备控制页（含滑块节流防回弹）
- **今天学什么**：硬件控设备 APP 最高频的 3 大经典 Bug 根因与解法：① 拖动亮度滑块时的 **节流（Throttle/Debounce）与状态回弹（State Snap-back）**；② BLE 断开时自动无缝切到 MQTT 云端控制；③ 物理开关反推 APP 实时刷新。
- **今天做什么**：实现扫描/连接页、蓝牙辅助配网流程、台灯控制主页（开关、亮度滑块、色温/RGB/情景模式、环境光/温度实时展示、通道指示灯 `BLE / Cloud / Offline`）。
- **正向验收**：手机真机配网成功；快速拖动滑块无卡顿无回弹；在模拟器 Web 控制台按物理开关，手机界面 1 秒内同步刷新；关掉蓝牙模拟链路，APP 自动切到 MQTT 继续控灯。
- **故意破坏实验**：用模拟器注入“800ms 响应延迟”，快速来回拖亮度滑块，直观复现并验证我们的防回弹策略是否扛得住。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 10：实现 Flutter APP 的扫描配网、双通道自动切换与防回弹控制页。`

#### Day 11：实现高频遥测图表与 APP 端 OTA 升级流程（含中断续传与回滚提示）
- **今天学什么**：高频 BLE/MQTT 遥测数据对移动端 UI 渲染和内存的影响；OTA 升级时进度条同步、APP 切后台/断连重连后的状态恢复。
- **今天做什么**：补齐 APP 实时遥测面板（环境光/温度/耗电 + 高温告警弹窗）与 OTA 升级页（版本检测、升级进度条、失败重试/回滚反馈）。
- **正向验收**：真机上从头跑通一次完整的 OTA 升级（v1.0.0 → v1.1.0），且高温告警触发时 APP 弹出明确告警。
- **故意破坏实验**：OTA 升级到 50% 时，通过模拟器故障 API 主动断开蓝牙或注入校验失败，观察 APP 能否正确显示中断续传或安全回滚提示，不卡死在 50%。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 11：实现 APP 的高频遥测告警与 OTA 升级/异常恢复交互。`

---

### Phase 3：全链路协同自动化与混沌测试体系

#### Day 12：构建 `pytest` 协议契约测试与 Fuzzing（模糊测试）套件
- **今天学什么**：什么是契约测试（直接基于 `specs/` 验证模拟器与云端实现不漂移）；什么是针对二进制 BLE 协议的 Fuzzing（用 `hypothesis` 或变异生成器狂轰滥炸边界字节、截断包、非法状态组合）。
- **今天做什么**：在 `tests/contract/` 和 `tests/fuzz/` 编写自动化用例，覆盖 BLE 协议、MQTT 影子、状态机全路径与高频压测。
- **正向验收**：`pytest` 一键跑通协议契约 + 500+ 组随机变异 Fuzzing 报文，零崩溃、全部按协议返回预期错误码。
- **故意破坏实验**：故意在模拟器里埋 1 个边界 Bug（如 `brightness=101` 漏校验或空包未判空），确认契约/Fuzzing 用例能秒级抓出它。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 12：基于 specs/ 编写 pytest 协议契约测试与二进制 Fuzzing 套件。`

#### Day 13：APP + 模拟器 + IoT 云端三方协同 E2E 自动化（Appium 2 / Maestro）
- **今天学什么**：区别于传统纯 UI 自动化，**软硬协同 E2E 编排**的核心是“一个用例同时驱动三端”——APP 端发指令 → 断言模拟器内存与云端影子一致 → 调模拟器 API 按物理开关 → 断言 APP UI 自动同步。
- **今天做什么**：在 `tests/e2e/` 选定并落地 Appium 2（或 Maestro + pytest 封装）协同测试框架，完成 5 大核心业务链路的代表性 E2E 用例。
- **正向验收**：无人值守运行 E2E 套件，完整验证“控灯 → 物理开关反推 → 双通道切换 → 高温告警 → OTA”。
- **故意破坏实验**：在用例执行中通过模拟器 API 注入“通道故障 + 物理按键抢占”，验证协同断言能否精准定位是 APP 没刷新、云端没同步还是设备没执行。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 13：搭建 APP + 模拟器 + IoT 三方协同 E2E 自动化测试。`

#### Day 14：Toxiproxy 弱网混沌工程 + 四维失败现场增强 Allure 报告
- **今天学什么**：如何在本地用 **Toxiproxy** 可编程地给 MQTT / HTTP / 虚拟蓝牙隧道注入丢包、抖动、限速、黑洞断网；如何打造测试大厂级的**四维失败现场（APP 截图与日志 + 模拟器状态与报文流 + MQTT/云端日志 + 网络代理状态）**自动挂载到 Allure 报告。
- **今天做什么**：在 `iot-cloud/` 引入 Toxiproxy，在 `tests/chaos/` 编写弱网混沌用例，并在 `tests/conftest.py` 实现失败自动采集四维现场写入 Allure 附件。
- **正向验收**：故意跑挂 1 条弱网用例，打开 Allure 报告能一眼同时看到四端时间线对齐的完整证据链。
- **故意破坏实验**：在 OTA + 滑块控制并发期间，用 Toxiproxy 制造 5 秒网络黑洞再恢复，验证系统自愈能力与 Allure 现场采集完整性。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 14：接入 Toxiproxy 弱网混沌测试与四维现场增强 Allure 报告。`

---

### Phase 4：AI 赋能测试前沿实验

#### Day 15：四维失败现场 AI 自动归因 + 基于状态机的 LLM 测试用例生成
- **今天学什么**：怎么让 AI 真正解决测开痛点而不是做花架子——① 把 Allure 收集的四维结构化日志喂给 LLM，自动判断根因归属（APP UI / BLE 链路 / 模拟器固件 / 云端影子 / 弱网环境）并给出复现摘要；② 基于 `specs/state_machine.md` 自动生成边界/组合异常用例。
- **今天做什么**：在 `tests/ai_lab/` 实现四维日志归因脚本（自动附加 AI 诊断卡片到 Allure）与状态机驱动的用例生成器。
- **正向验收**：分别向 4 个不同层级注入真实 Bug（APP、BLE、模拟器、云端），统计 AI 归因准确率与耗时。
- **故意破坏实验**：制造一个“看似是 APP 界面没更新、实则是云端影子版本号冲突”的跨端隐蔽 Bug，检验四维上下文 vs 仅给截图日志的归因差距。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 15：构建四维失败现场 AI 自动归因与状态机驱动的 LLM 用例生成实验。`

#### Day 16：传统定位器 vs AI 视觉 / Agent 测试量化对比实验
- **今天学什么**：用客观实验数据回答面试与工作中的高频问题——在硬件控设备场景下，传统 `Semantics/accessibilityId` 自动化与 AI 视觉/Agent 驱动测试在**执行耗时、Token 成本、UI 改版抗脆弱性、动态状态（如滑块/实时温度）断言稳定性**上到底差多少？
- **今天做什么**：挑同一组核心用例，跑两套执行引擎并产出量化对比报告（`docs/ai_vs_traditional_benchmark.md`），同时制造一次“UI 改版（改文案/换按钮位置）”复测两者存活率。
- **正向验收**：输出带实测数据表格与适用边界结论的对比报告，沉淀为可直接写进简历/分享的硬核结论。
- **故意破坏实验**：故意微调 APP 按钮布局与样式，对比两套方案的误报/漏报与维护成本。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 16：开展传统定位器 vs AI 视觉/Agent 测试量化对比实验并产出结论报告。`

---

### Phase 5：CI/CD、规模压测与真硬件 HIL 进阶

#### Day 17：无头 CI/CD 流水线与多设备并发压测
- **今天学什么**：如何让整套协议契约 + 模拟器集群 + IoT 云端自动化在无头 CI（GitHub Actions / 本地一键流水线）中稳定跑起来；50~100 台模拟台灯并发上报高频遥测时，EMQX 与 FastAPI 的瓶颈在哪里。
- **今天做什么**：编写一键 CI 脚本 / GitHub Actions workflow + 集群并发压测脚本（统计吞吐、P95 延迟、丢包率与内存占用）。
- **正向验收**：单命令跑完 `启动底座 → 协议与契约测试 → 混沌测试 → 50 台设备并发压测 → 输出 Allure 报告 → 清理环境`。
- **故意破坏实验**：压测中途重启 EMQX 容器，验证 50 台模拟器的重连风暴（Reconnect Storm）与退避抖动（Exponential Backoff + Jitter）策略。
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 17：搭建无头 CI 流水线与多设备并发压测（含重连风暴实验）。`

#### Day 18（进阶彩蛋）：ESP32-C3 / S3 真硬件刷机，实现软硬一体 HIL 无缝切换
- **今天学什么**：把软件模拟器跑通的那同一份 `specs/ble_protocol.md` + `specs/mqtt_protocol.md` 烧录到 ¥20~35 的真硬件（带 WS2812 RGB 灯珠的 ESP32-C3/S3）上，切身体验“同一个 Flutter APP 和同一套 pytest 测试，无缝从软件模拟器切到真硬件（Hardware-in-the-Loop）”。
- **今天做什么**：在 `labs/esp32-firmware/` 编写轻量固件（MicroPython 或 ESP-IDF/Arduino），复刻同一套 UUID、二进制帧与 MQTT 主题。
- **正向验收**：用同一个 Flutter APP 扫到真实 ESP32，拖动亮度/RGB 滑块，桌上的真实 LED 灯珠同步变色；按 ESP32 板载物理按钮，手机 APP 实时同步状态！
- **新会话启动口令**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 18：将自研协议烧录到 ESP32-C3/S3 真硬件，实现软硬一体 HIL 切换。`
