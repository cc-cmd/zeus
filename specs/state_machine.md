# SmartLamp Pro — 设备有限状态机（FSM）规范

> 本规范与 [thing_model.yaml](thing_model.yaml) 共同构成 Phase 0 的权威契约（SSOT）。  
> 模拟器（`simulator/`）、本地云端（`iot-cloud/`）、Flutter APP（`app/`）与自动化测试（`tests/`）必须严格遵守本状态机定义的合法迁移与拒绝策略。

---

## 1. 分层建模思想：避免“布尔地狱”

为防止 `is_provisioned × ble_connected × mqtt_connected × is_ota × is_overheat` 产生 $2^5 = 32$ 种难以穷举的非法组合，SmartLamp Pro 采用 **1 个互斥主状态机 + 2 个正交连接态 + 1 个过温子档位**：

1. **互斥主生命周期状态（`device_state`，8 个）**：同一时刻只允许处于其中 1 个，决定设备当前的业务权限与安全锁。
2. **正交连接通道状态（`ble_connected` / `mqtt_connected`）**：描述链路“通不通”。例如 `ONLINE` 且 `ble_connected=true` 即表示**双通道在线**；`OFFLINE_RECONNECTING` 且 `ble_connected=true` 表示**云端断线但 BLE 本地仍可控**。
3. **过温细分档位（`overheat_level`）**：`normal(<58°C)` → `warning(>=58°C)` → `protected(>=65°C，限亮 30%)` → `critical(>=78°C，强关灯锁机)`，必须降温至 `<=55°C` 才回到 `normal`（滞回防抖动）。

---

## 2. 生命周期状态图（Mermaid）

```mermaid
stateDiagram-v2
    [*] --> UNPROVISIONED: 出厂首次上电 / 清除配置

    UNPROVISIONED --> PROVISIONING: provision_wifi (仅 BLE)
    UNPROVISIONED --> OVERHEAT_PROTECTED: BLE 试灯导致 lamp_temp_c >= 65°C
    UNPROVISIONED --> REBOOTING: reboot

    PROVISIONING --> ONLINE: Wi-Fi & MQTT 握手绑定成功
    PROVISIONING --> UNPROVISIONED: 密码错 / 超时 / Token 无效

    ONLINE --> OFFLINE_RECONNECTING: Wi-Fi 或 MQTT 断开
    OFFLINE_RECONNECTING --> ONLINE: 指数退避重连成功

    ONLINE --> OVERHEAT_PROTECTED: lamp_temp_c >= 65°C
    OFFLINE_RECONNECTING --> OVERHEAT_PROTECTED: lamp_temp_c >= 65°C
    OVERHEAT_PROTECTED --> UNPROVISIONED: temp <= 55°C (未配网) / factory_reset
    OVERHEAT_PROTECTED --> ONLINE: temp <= 55°C (已配网且 MQTT 在线)
    OVERHEAT_PROTECTED --> OFFLINE_RECONNECTING: temp <= 55°C (已配网且 MQTT 离线)
    OVERHEAT_PROTECTED --> REBOOTING: reboot

    ONLINE --> OTA_UPDATING: start_ota 预检通过
    OFFLINE_RECONNECTING --> OTA_UPDATING: BLE 通道 start_ota 预检通过
    OTA_UPDATING --> REBOOTING: 传输完成 & SHA-256 校验通过
    OTA_UPDATING --> OTA_ROLLBACK: 校验失败 / 写入失败 / 续传超时(>60s)

    OTA_ROLLBACK --> ONLINE: 回退旧分区完成 (MQTT 在线)
    OTA_ROLLBACK --> OFFLINE_RECONNECTING: 回退旧分区完成 (MQTT 离线)

    ONLINE --> REBOOTING: reboot
    OFFLINE_RECONNECTING --> REBOOTING: reboot
    REBOOTING --> UNPROVISIONED: 重启完成 & 未配网
    REBOOTING --> ONLINE: 重启完成 & 已配网联网
    REBOOTING --> OFFLINE_RECONNECTING: 重启完成 & 暂未联网
    REBOOTING --> OTA_ROLLBACK: OTA 新固件启动自检失败

    ONLINE --> UNPROVISIONED: factory_reset / 长按物理键 5s
    OFFLINE_RECONNECTING --> UNPROVISIONED: factory_reset / 长按物理键 5s
```

> **设计补漏说明**：由于允许 `UNPROVISIONED` 状态下通过 BLE 本地试灯，台灯同样可能因长时间满亮达到 `65°C`。因此特意补齐 `UNPROVISIONED <-> OVERHEAT_PROTECTED` 的双向安全路径，降温至 `<= 55°C` 后按是否已配网恢复至原基准态。

---

## 3. 各主状态权限与行为矩阵

| 主状态 (`device_state`)       |    BLE 控制    |      MQTT 控制      |      物理按键       | 允许服务 (`Services`)                                       | 遥测/事件上报                                |
| :------------------------- | :----------: | :---------------: | :-------------: | :------------------------------------------------------ | :------------------------------------- |
| **`UNPROVISIONED`**        |   ✅ 允许本地试灯   | ❌ 禁止建连；误收返 `1001` |  ✅ 短按开关 / 长按重置  | `provision_wifi`, `reboot`, `factory_reset`, `identify` | 仅 BLE Notify                           |
| **`PROVISIONING`**         | ❌ 锁控返 `1006` |      ❌ 建连握手中      |     ❌ 忽略短按      | 无（拒绝重复配网 `1006`）                                        | 上报配网结果事件                               |
| **`ONLINE`**               |     ✅ 允许     |    ✅ 允许（双通道同步）    |      ✅ 全支持      | `start_ota`, `reboot`, `factory_reset`, `identify`      | BLE + MQTT 全量上报                        |
| **`OFFLINE_RECONNECTING`** |  ✅ 允许（本地标脏）  |      ❌ 离线不可用      |   ✅ 全支持（本地标脏）   | `start_ota(ble)`, `reboot`, `factory_reset`, `identify` | BLE 实时上报；重连后同步影子                       |
| **`OVERHEAT_PROTECTED`**   |   ⚠️ 仅安全方向   |     ⚠️ 仅安全方向      | ⚠️ 仅允许关灯 / 长按重置 | `reboot`, `factory_reset`（拒 `start_ota`/`identify`）     | 高频上报温度与过温事件                            |
| **`OTA_UPDATING`**         | ❌ 锁死返 `2001` |   ❌ 锁死返 `2001`    |     ❌ 屏蔽短按      | 无（仅接受 OTA 分片帧与续传握手）                                     | 仅上报 `ota_progress` 与 `ota_interrupted` |
| **`OTA_ROLLBACK`**         | ❌ 锁死返 `2003` |   ❌ 锁死返 `2003`    |      ❌ 屏蔽       | 无                                                       | 上报 `ota_failed_rolled_back`            |
| **`REBOOTING`**            | ❌ 锁死返 `2002` |   ❌ 锁死返 `2002`    |      ❌ 屏蔽       | 无                                                       | 链路全部断开                                 |

---

## 4. 关键非法迁移与拒绝规则（测试断言基线）

任何不在 `thing_model.yaml -> lifecycle_fsm.transitions` 列表中的迁移均属**非法迁移**，状态机必须拒绝并保持原状态不变：

| 尝试的非法动作 / 迁移 | 当前状态 | 预期结果 | 错误码 |
| :--- | :--- | :--- | :--- |
| 收到 MQTT 控制指令或订阅 | `UNPROVISIONED` | 拒绝执行，状态保持 `UNPROVISIONED` | `1001 ERR_NOT_PROVISIONED` |
| 重复调用 `provision_wifi` | `ONLINE` / `OFFLINE_RECONNECTING` | 拒绝，需先 `factory_reset` | `1002 ERR_ALREADY_PROVISIONED` |
| 重复调用 `provision_wifi` | `PROVISIONING` | 拒绝，等待当前配网完成/超时 | `1006 ERR_PROVISIONING_IN_PROGRESS` |
| 下发开关/调光/改色或短按物理键 | `OTA_UPDATING` | 严格锁死拒绝，不影响升级进度 | `2001 ERR_DEVICE_BUSY_OTA` |
| 过温保护期间发起 `start_ota` | `OVERHEAT_PROTECTED` | 拒绝升级，先降温保护硬件 | `5001 ERR_OTA_PRECHECK_FAILED` |
| `overheat_level=protected` 时调亮 `> 30%` | `OVERHEAT_PROTECTED` | 直接拒绝，维持当前亮度（`<= 30%`） | `3001 ERR_OVERHEAT_PROTECTED` |
| `overheat_level=critical` 时下发 `power=true` | `OVERHEAT_PROTECTED` | 直接拒绝，维持 `power=false` | `3002 ERR_OVERHEAT_CRITICAL` |
| 重启中下发任何指令 | `REBOOTING` | 直接拒绝 | `2002 ERR_DEVICE_REBOOTING` |
| 通过 MQTT 调用 `provision_wifi` | 任意状态 | 通道非法，直接拒绝 | `2004 ERR_CHANNEL_NOT_ALLOWED` |

---

## 5. 五大核心业务链路在状态机上的流转核对

1. **链路 1 — BLE 辅助 Wi-Fi 配网**：
   `UNPROVISIONED` *(BLE 连接，可本地试灯)* $\xrightarrow{\text{provision\_wifi}}$ `PROVISIONING` $\xrightarrow{\text{Wi-Fi + MQTT 绑定成功}}$ `ONLINE`（若失败则回退 `UNPROVISIONED` 并上报 `provisioning_failed`）。
2. **链路 2 — BLE + MQTT 双通道控制与断连切换**：
   `ONLINE (ble=true, mqtt=true)` 任意通道均可控灯并同步广播；当 MQTT 断网时转 `OFFLINE_RECONNECTING (ble=true, mqtt=false)`，BLE 仍可正常控灯并标记状态脏位；网络恢复后自动转回 `ONLINE`。
3. **链路 3 — 设备影子（Device Shadow）同步与物理开关反推**：
   在 `ONLINE` 下按物理键触发 `physical_button_event` 并主动上报 `reported` 刷新云端影子与 APP；若在 `OFFLINE_RECONNECTING` 下按物理键或走 BLE 改灯，恢复 `ONLINE` 时按规则完成影子对账（详见 Day 03）。
4. **链路 4 — 高频遥测与分级过温迟滞保护**：
   `ONLINE` / `OFFLINE_RECONNECTING` / `UNPROVISIONED` 持续输出 `ambient_lux`、`lamp_temp_c`、`power_w`、`energy_kwh`；温度 `>= 58°C` 上报 `overheat_warning`（仍保持当前主状态）；`>= 65°C` 迁入 `OVERHEAT_PROTECTED` 限亮 `30%`；若继续升至 `>= 78°C` 升级为 `critical` 强制关灯；待降温 `<= 55°C` 统一退出并上报 `overheat_recovered`。
5. **链路 5 — OTA 升级、断点续传与校验失败回滚**：
   `ONLINE`（或 `OFFLINE_RECONNECTING` 走 BLE）$\xrightarrow{\text{start\_ota}}$ `OTA_UPDATING`；若 60% 处链路中断，保持 `OTA_UPDATING` 并上报 `ota_interrupted`，60s 内重连支持从 `resume_offset` 续传；全部接收且 SHA-256 校验通过 $\rightarrow$ `REBOOTING` $\rightarrow$ `ONLINE`（上报 `ota_succeeded`）；若哈希错误、写入失败、续传超时 `> 60s` 或重启自检失败 $\rightarrow$ `OTA_ROLLBACK` $\rightarrow$ 恢复旧固件回到 `ONLINE` / `OFFLINE_RECONNECTING` 并上报 `ota_failed_rolled_back`。

---

## 6. Day 01 破坏演练裁决记录（3 大生产边缘场景 + 2 个交互边界）

| 场景编号 | 破坏场景描述 | 最终裁决策略 | 状态变化 & 错误码 / 事件 |
| :--- | :--- | :--- | :--- |
| **破-1a** | OTA 升级到 60% 时，用户疯狂点关灯/调亮度或按物理短按 | **严格锁死拒绝**，避免干扰 Flash 写入与分片状态 | 保持 `OTA_UPDATING`；返回 `2001 ERR_DEVICE_BUSY_OTA`；物理短按屏蔽 |
| **破-1b** | OTA 升级到 60% 时，BLE 或 Wi-Fi 链路断开 | **保留断点等待 60s**；60s 内重连从断点续传，超时自动回滚 | 上报 `ota_interrupted`；超时后 `OTA_UPDATING -> OTA_ROLLBACK`，错误码 `5003 ERR_OTA_RESUME_TIMEOUT` |
| **破-2a** | `OVERHEAT_PROTECTED`（68°C，限亮 30%）时，云端/APP 下发 `brightness=100` | **直接拒绝**，不修改当前亮度（注：Day 03 影子协议需配合解决 `desired` 清除防止死循环重推） | 保持 `OVERHEAT_PROTECTED`；返回 `3001 ERR_OVERHEAT_PROTECTED` |
| **破-2b** | `OVERHEAT_PROTECTED` 时，用户点 `power=false` 或调低亮度到 `10%`；以及 `>= 78°C` 时点 `power=true` | **安全方向放行**（关灯、降亮到 `<= 30%` 成功）；`critical (>= 78°C)` 阶段连开灯一并拒绝 | 安全操作返回 `0 OK`；`critical` 开灯返回 `3002 ERR_OVERHEAT_CRITICAL` |
| **破-3** | `UNPROVISIONED`（出厂未配网）收到 MQTT 控制 vs 收到 BLE 控灯 | **严格禁止 MQTT**（拒建连/拒指令）；**允许 BLE 本地试灯**，且试灯过温同样受 65°C 保护兜底 | MQTT 返回 `1001 ERR_NOT_PROVISIONED`；BLE 控灯返回 `0 OK` |
| **边界-4** | `power=false` 关灯态下发 `brightness=60` / `rgb={255,0,0}` | **只更新参数，不自动开灯**（写入色温/RGB/情景同步更新 `light_mode`） | `power` 保持 `false`；返回 `0 OK` |
| **边界-5** | `auto_dimming=true` 时用户手动拖动 `brightness` 滑块 | **自动关闭 `auto_dimming=false`** 并应用用户新亮度，防回弹抢控 | `auto_dimming` 变为 `false`；返回 `0 OK` |
