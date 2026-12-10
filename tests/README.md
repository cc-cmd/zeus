# `/tests` — 全链路协同自动化、混沌工程与 AI 测试实验室

基于 `pytest` + `Allure` 构建的完整测试体系，将在 Phase 3 ~ Phase 5（Day 12 ~ Day 17）逐步构建：

- **协议契约与 Fuzzing（Day 12）**：直接对照 `/specs` 校验编解码、状态机、设备影子与随机变异 Fuzzing 报文
- **三方协同 E2E（Day 13）**：Appium 2 / Maestro 驱动 APP + 模拟器 API + IoT 云端三端联合断言
- **弱网混沌与四维取证（Day 14）**：Toxiproxy 弱网故障注入 + 四维失败现场自动附加到 Allure 报告
- **AI 测试前沿（Day 15 ~ Day 16）**：四维失败现场 AI 归因、状态机驱动 LLM 用例生成、传统定位器 vs AI 视觉测试量化对比
- **CI 与规模压测（Day 17）**：无头流水线与多设备并发重连风暴压测
