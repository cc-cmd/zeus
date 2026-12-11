# Zeus (`SmartLamp Pro`) 每日学习与工程进度记录

> 每次会话开始时先读本文件，结束时更新勾选状态与收获笔记。

---

## 当前坐标

- **当前所处阶段**：已完成 Day 00（BLE 体感）、Day 01（物模型与状态机）与 **Phase 0 — Day 02（BLE GATT 通信协议规范）**，准备进入 **Day 03**
- **下一次建议开始**：**Day 03：本地 EMQX MQTT 体感实验 + 设计 MQTT 与设备影子（Device Shadow）协议规范**
- **下次新开会话直接复制**：
  > `请先读 AGENTS.md 和 docs/PROGRESS.md，按 docs/ROADMAP.md 带我开始 Day 03：先做本地 EMQX MQTT 体感实验，再一起设计 MQTT 与设备影子协议规范。`

---

## 总进度清单

### 热身（A 计划）
- [x] **Day 00**：Mac 真实 BLE 外设最小体感实验（`labs/01-ble-lamp-hello/`）

### Phase 0：协议契约设计（B 计划）
- [x] **Day 01**：物模型（`specs/thing_model.yaml`）与设备状态机（`specs/state_machine.md`）
- [x] **Day 02**：BLE GATT 通信协议规范（`specs/ble_protocol.md`）
- [ ] **Day 03**：本地 EMQX MQTT 体感实验 + MQTT 与设备影子协议规范（`specs/mqtt_protocol.md`）

### Phase 1：数字孪生设备模拟器 + 本地 IoT 底座
- [ ] **Day 04**：模拟器内核（协议编解码 + 状态机 + 物理仿真 + 单元测试）
- [ ] **Day 05**：双 BLE 传输层抽象（Mac 真实 BLE + Virtual BLE WebSocket 隧道）
- [ ] **Day 06**：本地 IoT 云端（Docker Compose EMQX + FastAPI 设备影子/OTA 服务）
- [ ] **Day 07**：打通模拟器 5 大完整业务链路（配网/双通道/影子/遥测/OTA）
- [ ] **Day 08**：故障注入 HTTP API + 实时 Web 控制台 + 多设备集群模式

### Phase 2：高可测性 Flutter 控设备 APP
- [ ] **Day 09**：Flutter 工程初始化与可测性基座（Semantics + Debug Drawer + 双蓝牙传输）
- [ ] **Day 10**：扫描配网、双通道自动切换与防回弹控制页
- [ ] **Day 11**：高频遥测告警与 OTA 升级/中断续传/回滚交互

### Phase 3：全链路协同自动化与混沌测试体系
- [ ] **Day 12**：`pytest` 协议契约测试与二进制 Fuzzing 套件
- [ ] **Day 13**：APP + 模拟器 + IoT 三方协同 E2E 自动化（Appium 2 / Maestro）
- [ ] **Day 14**：Toxiproxy 弱网混沌测试 + 四维失败现场增强 Allure 报告

### Phase 4：AI 赋能测试前沿实验
- [ ] **Day 15**：四维失败现场 AI 自动归因 + 状态机驱动 LLM 用例生成
- [ ] **Day 16**：传统定位器 vs AI 视觉 / Agent 测试量化对比实验

### Phase 5：CI/CD、并发压测与真硬件 HIL
- [ ] **Day 17**：无头 CI/CD 流水线与多设备并发压测（含重连风暴演练）
- [ ] **Day 18**：ESP32-C3 / S3 真硬件刷入同一套协议，软硬一体 HIL 切换

---

## 每日学习与踩坑日志

### 2026-12-10 · Day 00（A 计划：Mac 真实 BLE 体感实验）
- **产出**：`labs/01-ble-lamp-hello/ble_lamp_server.py` + 独立 `.venv`（`bless==0.3.0`）。
- **验证通过**：手机 nRF Connect 成功扫描并连接 Mac 模拟台灯 `SmartLamp-Lab01`，完成 Read / Write / Notify 双向实测。
- **真实踩坑与核心认知收获**：
  1. **macOS 系统级 GATT 表与 ATT Handle 路由**：同时在两个终端运行了两份脚本，macOS `bluetoothd` 合并暴露了两套 `12340000` 服务；BLE 底层按 **ATT Handle** 而非 UUID 字符串路由，因此第一组 `0001` 路由到了后台第一个进程，第二组才路由到当前终端。
  2. **为什么是 `Unknown Service`**：BLE 空中只传 UUID 不传服务名，nRF Connect 仅内置 Bluetooth SIG 官方标准 16-bit UUID 名称字典，所有私有 128-bit UUID 均显示为 `Unknown Service`（真实商业设备亦如此）；Characteristic 可额外通过标准描述符 `0x2901` 携带可读描述。
  3. **Mac 系统服务干扰与 GATT Cache**：Mac 作为电脑会暴露系统自带 GATT 服务；手机端变更/重启外设后若看到旧服务列表，需断开重连或使用 `Refresh device cache`。
- **框架建立**：关闭全部实验进程，完成 Monorepo 骨架、`AGENTS.md` 跨会话协作规范、`docs/ROADMAP.md` 与 `docs/PROGRESS.md` 搭建。

### 2026-12-10 · Day 01（Phase 0：物模型与设备状态机契约）
- **产出**：
  - `specs/thing_model.yaml`：19 个属性（含 `countdown_sec`、`auto_dimming`、遥测与连接态）、5 个服务、15 个四级事件（`info/warn/error/critical`）、24 个分号段统一错误码、行为边界与机器可读 `lifecycle_fsm`。
  - `specs/state_machine.md`：8 个互斥主状态 + 2 个正交连接态（`ble_connected`/`mqtt_connected`）+ 4 档过温状态，附 Mermaid 状态图、权限矩阵、非法迁移表、5 大业务链路核对与破坏演练裁决表。
  - `specs/validate_specs.py`：基于 `uv` 单文件脚本（PEP 723）的契约结构、SSOT 交叉一致性、5 大链路可达性与破坏场景自动化校验。
- **验证通过**：运行 `uv run specs/validate_specs.py`，物模型结构、8 主状态 / 27 条合法迁移边、5 大链路（9 条正/异常路径）及全部破坏场景与非法跳变拦截全部 `[PASS]`。
- **核心认知收获与边界修补**：
  1. **物模型三要素划分**：会进设备影子对齐的持久化状态放 `Property`，带入参/出参与副作用的动作放 `Service`，瞬时告警与审计事实放 `Event`（并按 `info/warn/error/critical` 分级）。
  2. **分层 FSM 防“布尔地狱”**：用“1 个互斥主状态 + 2 个正交连接态”替代一堆布尔组合，既避免状态爆炸，又能清晰表达“双通道在线”或“云端断线但 BLE 仍可控”。
  3. **硬件物理安全与交互边界**：
     - `brightness` 定 `1~100` 杜绝 `power=true & brightness=0` 状态割裂；关灯态调参仅更新参数不自动开灯；手动调亮度自动关闭 `auto_dimming`。
     - 过温采用滞回区间（`58°C` 预警 / `65°C` 限亮 30% / `78°C` 强关灯锁机 / `55°C` 恢复）防临界抖动；且发现并补齐了“未配网 BLE 试灯烤机过温”的 `UNPROVISIONED <-> OVERHEAT_PROTECTED` 安全兜底迁移。
     - 明确三大破坏场景裁决：OTA 期间严格锁控返 `2001` 且断连保留 60s 续传窗口；过温保护拒高亮返 `3001`、危急拒开灯返 `3002`、安全方向放行；未配网态严禁 MQTT（`1001`）但允许 BLE 本地试灯。

### 2026-12-11 · Day 02（Phase 0：BLE GATT 二进制通信协议规范）
- **产出**：
  - `specs/ble_protocol.md`：1 Service (`ZEUSLMP`) + 4 Characteristic（`CMD_TX` / `RESP_NOTIFY` / `TELEMETRY_NOTIFY` / `OTA_DATA_TX`，全配 `0x2901` 可读描述）、10 字节帧骨架（`Magic 0xAA55 + Ver + Flags + CmdID + Seq 1B + Len 2B + CRC16-CCITT-FALSE`）、**小端（Little-Endian）**字节序、TLV 编码映射全部 19 属性 / 5 服务 / 15 事件、流式缓冲重组、两阶段异步 BLE 配网与滑动窗口 Offset 断点续传 OTA 时序。
  - `specs/thing_model.yaml`：补充 4 个 BLE 帧层错误码（`4006 CRC失败` / `4007 版本不支持` / `4008 未知CmdID` / `4009 帧超长`），全链路统一错误码扩至 28 个。
  - `specs/validate_specs.py`：新增 Day 02 SSOT 覆盖校验、CRC-16 标准向量自检、3 条真实小端 Hex 报文逐字节校验，以及 3 大链路破坏实验自动化验证。
- **验证通过**：运行 `uv run specs/validate_specs.py`，Day 01 + Day 02 全部校验与破坏实验（噪音+半包+粘包三连击、亮度 1 bit 篡改 CRC 雪崩拦截、滑块 `seq=5` 晚于 `seq=6` 乱序丢弃 + `255->0` 回绕）全部 `[PASS]`。
- **核心认知收获**：
  1. **工业级帧头 7 要素**：理解 `Magic` 帧同步、`Ver` 演进、`Flags` 位掩码、`CmdID` 业务路由、`Seq(1B)` 请求配对/防乱序/幂等、`Len` 切帧与 `CRC16` 防比特翻转的核心职责。
  2. **字节序行业格局**：Bluetooth SIG 标准、小米米家与 ESP32/ARM 原生均为**小端（Little-Endian）**；涂鸦等部分私有应用层偏大端；全链路统一契约即可杜绝联调“高低位读反”经典坑。
  3. **`Write` vs `Write Without Response` 与分包策略**：低频关键指令走 `Write` + `NEED_ACK=1`，高频滑块与 OTA 分片走 `Write Without Response`；普通通道靠流式缓冲区解决默认 `MTU=23`（20B 有效）下的半包/粘包，大文件 OTA 靠显式 `offset` + 滑动窗口 ACK + A/B 分区 + SHA-256 实现高速传输、60s 断点续传与零变砖回滚。
  4. **BLE 两阶段异步配网**：通过 `bind_token` 完成云端认主绑定；先秒回受理 ACK，再通过 Notify 异步推送结果与精准错误码（`1003/1004/1005`），避免蓝牙干等超时。
