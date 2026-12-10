#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml>=6.0"]
# ///
"""
SmartLamp Pro Day 01 契约与状态机极简自检脚本。

运行方式：
    uv run specs/validate_specs.py
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import yaml

SPECS_DIR = Path(__file__).resolve().parent
THING_MODEL_PATH = SPECS_DIR / "thing_model.yaml"
STATE_MACHINE_MD_PATH = SPECS_DIR / "state_machine.md"

VALID_PROP_TYPES = {"bool", "int", "float", "string", "enum", "object"}
VALID_EVENT_LEVELS = {"info", "warn", "error", "critical"}


def load_specs() -> tuple[dict[str, Any], str]:
    with THING_MODEL_PATH.open("r", encoding="utf-8") as f:
        model = yaml.safe_load(f)
    md_text = STATE_MACHINE_MD_PATH.read_text(encoding="utf-8")
    return model, md_text


def check_structure(model: dict[str, Any]) -> None:
    required_sections = [
        "meta",
        "properties",
        "services",
        "events",
        "error_codes",
        "behavior_rules",
        "lifecycle_fsm",
    ]
    for sec in required_sections:
        assert sec in model and model[sec], f"缺少顶层契约段: {sec}"

    # 1. 校验属性定义与默认值边界
    props = model["properties"]
    for name, spec in props.items():
        ptype = spec.get("type")
        assert ptype in VALID_PROP_TYPES, f"属性 {name} 类型非法: {ptype}"
        assert spec.get("access") in {"r", "rw"}, f"属性 {name} access 非法"

        default = spec.get("default")
        if default is None:
            assert spec.get("nullable") is True, f"属性 {name} 默认为 null 但未标记 nullable: true"
        elif ptype in {"int", "float"}:
            assert spec["min"] <= default <= spec["max"], f"属性 {name} 默认值 {default} 越界"
        elif ptype == "enum":
            assert default in spec["values"], f"属性 {name} 默认值 {default} 不在枚举中"

    # 明确验证 brightness 最小值不为 0
    assert props["brightness"]["min"] == 1 and props["brightness"]["max"] == 100

    # 2. 校验事件四级覆盖度
    events = model["events"]
    seen_levels: set[str] = set()
    for ename, espec in events.items():
        lvl = espec.get("level")
        assert lvl in VALID_EVENT_LEVELS, f"事件 {ename} 等级非法: {lvl}"
        seen_levels.add(lvl)
    assert seen_levels == VALID_EVENT_LEVELS, f"事件等级覆盖不全，当前仅有: {seen_levels}"

    # 3. 校验错误码唯一性
    err_codes = model["error_codes"]
    names = [v["name"] for v in err_codes.values()]
    assert len(names) == len(set(names)), "存在重复的错误码名称"
    assert 0 in err_codes and err_codes[0]["name"] == "OK"

    # 4. 校验 behavior_rules 引用的错误码均存在
    rules = model["behavior_rules"]
    referenced_codes = [
        rules["unprovisioned_ble_local_control"]["mqtt_reject_error_code"],
        rules["ota_control_lock"]["reject_error_code"],
        rules["overheat_hysteresis"]["high_brightness_reject_error_code"],
        rules["overheat_hysteresis"]["critical_power_on_reject_error_code"],
    ]
    for code in referenced_codes:
        assert code in err_codes, f"behavior_rules 引用了未定义的错误码: {code}"

    # 校验迟滞阈值逻辑关系: recover < warning < protect < critical
    oh = rules["overheat_hysteresis"]
    assert oh["recover_temp_c"] < oh["warning_temp_c"] < oh["protect_temp_c"] < oh["critical_temp_c"]

    print(
        f"[PASS] 物模型结构校验通过：{len(props)} 属性 / {len(model['services'])} 服务 / "
        f"{len(events)} 事件(4级全覆盖) / {len(err_codes)} 错误码"
    )


def check_cross_consistency(model: dict[str, Any], md_text: str) -> set[tuple[str, str]]:
    fsm = model["lifecycle_fsm"]
    states = set(fsm["states"])
    prop_states = set(model["properties"]["device_state"]["values"])
    assert states == prop_states, "device_state 属性枚举与 lifecycle_fsm.states 不一致"
    assert fsm["initial_state"] in states

    # 校验所有服务允许状态都在状态集中
    for sname, sspec in model["services"].items():
        for st in sspec["allowed_states"]:
            assert st in states, f"服务 {sname} 引用未知状态: {st}"

    # 构建迁移边并校验
    edges: set[tuple[str, str]] = set()
    for tr in fsm["transitions"]:
        src, dst = tr["from"], tr["to"]
        assert src in states and dst in states, f"迁移引用未知状态: {src} -> {dst}"
        edges.add((src, dst))

    # 校验 state_machine.md 包含所有主状态名与核心错误码，防止文档漂移
    for st in states:
        assert st in md_text, f"state_machine.md 缺失状态说明: {st}"
    for code in (1001, 2001, 3001, 3002, 5003):
        assert str(code) in md_text, f"state_machine.md 缺失核心错误码说明: {code}"

    print(f"[PASS] SSOT 交叉一致性校验通过：{len(states)} 主状态 / {len(edges)} 条合法迁移边")
    return edges


def check_five_business_flows(edges: set[tuple[str, str]]) -> None:
    flows: dict[str, list[str]] = {
        "1-BLE配网成功": ["UNPROVISIONED", "PROVISIONING", "ONLINE"],
        "1b-BLE配网失败回退": ["UNPROVISIONED", "PROVISIONING", "UNPROVISIONED"],
        "2-双通道断网切换与恢复": ["ONLINE", "OFFLINE_RECONNECTING", "ONLINE"],
        "3-离线本地控灯与重连对账": ["ONLINE", "OFFLINE_RECONNECTING", "ONLINE"],
        "4-高频遥测过温保护与恢复": ["ONLINE", "OVERHEAT_PROTECTED", "ONLINE"],
        "4b-未配网BLE试灯过温兜底": ["UNPROVISIONED", "OVERHEAT_PROTECTED", "UNPROVISIONED"],
        "5a-OTA升级成功路径": ["ONLINE", "OTA_UPDATING", "REBOOTING", "ONLINE"],
        "5b-OTA校验失败/超时回滚": ["ONLINE", "OTA_UPDATING", "OTA_ROLLBACK", "ONLINE"],
        "5c-OTA重启自检失败回滚": ["ONLINE", "OTA_UPDATING", "REBOOTING", "OTA_ROLLBACK", "ONLINE"],
    }
    for name, path in flows.items():
        for src, dst in zip(path, path[1:]):
            assert (src, dst) in edges, f"业务链路 [{name}] 断裂：缺少迁移 {src} -> {dst}"
    print(f"[PASS] 五大核心业务链路（含 {len(flows)} 条正/异常路径）全部在状态机上验证可达")


def evaluate_control_command(
    model: dict[str, Any],
    *,
    state: str,
    channel: str,
    overheat_level: str = "normal",
    payload: dict[str, Any],
) -> tuple[bool, int, str]:
    """按 thing_model.yaml 行为契约裁决一次控灯请求，返回 (是否放行, 错误码, 错误名)。"""
    err_codes = model["error_codes"]
    rules = model["behavior_rules"]

    def resp(code: int) -> tuple[bool, int, str]:
        return (code == 0, code, err_codes[code]["name"])

    if state == "OTA_UPDATING":
        return resp(rules["ota_control_lock"]["reject_error_code"])

    if state == "REBOOTING":
        return resp(2002)

    if state == "PROVISIONING":
        return resp(1006)

    if state == "UNPROVISIONED":
        if channel == "mqtt":
            return resp(rules["unprovisioned_ble_local_control"]["mqtt_reject_error_code"])
        if channel == "ble":
            return resp(0)

    if state == "OVERHEAT_PROTECTED":
        oh = rules["overheat_hysteresis"]
        if overheat_level == "critical" and payload.get("power") is True:
            return resp(oh["critical_power_on_reject_error_code"])
        brightness = payload.get("brightness")
        if brightness is not None and brightness > oh["protected_max_brightness"]:
            return resp(oh["high_brightness_reject_error_code"])
        return resp(0)

    return resp(0)


def check_chaos_scenarios(model: dict[str, Any], edges: set[tuple[str, str]]) -> None:
    print("\n--- 故意破坏演练验证 ---")

    # 破-1a: OTA 升级到 60% 时用户疯狂点关灯
    ok, code, name = evaluate_control_command(
        model, state="OTA_UPDATING", channel="ble", payload={"power": False}
    )
    assert not ok and code == 2001
    print(f"[PASS] 破-1a OTA 60% 关灯抢占 → 已拦截 ({code} {name})")

    # 破-1b: OTA 断连超过 60s 续传超时，合法转入 OTA_ROLLBACK
    assert ("OTA_UPDATING", "OTA_ROLLBACK") in edges
    assert model["behavior_rules"]["ota_control_lock"]["resume_timeout_sec"] == 60
    print("[PASS] 破-1b OTA 断连超时(>60s) → 合法转入 OTA_ROLLBACK (5003 ERR_OTA_RESUME_TIMEOUT)")

    # 破-2a: 过温保护 (68°C) 时云端强推 brightness=100
    ok, code, name = evaluate_control_command(
        model,
        state="OVERHEAT_PROTECTED",
        channel="mqtt",
        overheat_level="protected",
        payload={"brightness": 100},
    )
    assert not ok and code == 3001
    print(f"[PASS] 破-2a 过温保护(68°C)云端强推亮度100% → 已拒绝 ({code} {name})")

    # 破-2b: 过温保护下安全方向放行 (关灯 / 降亮至10%)；危急段 (>=78°C) 拒绝开灯
    ok_off, code_off, _ = evaluate_control_command(
        model,
        state="OVERHEAT_PROTECTED",
        channel="mqtt",
        overheat_level="protected",
        payload={"power": False},
    )
    ok_low, code_low, _ = evaluate_control_command(
        model,
        state="OVERHEAT_PROTECTED",
        channel="ble",
        overheat_level="protected",
        payload={"brightness": 10},
    )
    ok_crit, code_crit, name_crit = evaluate_control_command(
        model,
        state="OVERHEAT_PROTECTED",
        channel="ble",
        overheat_level="critical",
        payload={"power": True},
    )
    assert ok_off and code_off == 0 and ok_low and code_low == 0
    assert not ok_crit and code_crit == 3002
    print(
        f"[PASS] 破-2b 过温安全方向(关灯/10%)放行 (0 OK)；危急过温(>=78°C)开灯已拦截 ({code_crit} {name_crit})"
    )

    # 破-3: 未配网态收到 MQTT 控制拒绝；BLE 本地试灯放行
    ok_mqtt, code_mqtt, name_mqtt = evaluate_control_command(
        model, state="UNPROVISIONED", channel="mqtt", payload={"power": True}
    )
    ok_ble, code_ble, name_ble = evaluate_control_command(
        model, state="UNPROVISIONED", channel="ble", payload={"power": True, "brightness": 50}
    )
    assert not ok_mqtt and code_mqtt == 1001
    assert ok_ble and code_ble == 0
    print(
        f"[PASS] 破-3 未配网态 MQTT 控制已拦截 ({code_mqtt} {name_mqtt})；BLE 本地试灯放行 ({code_ble} {name_ble})"
    )

    # 非法跳变拦截测试：UNPROVISIONED 不允许直接跳到 OTA_UPDATING 或 ONLINE
    illegal_jumps = [
        ("UNPROVISIONED", "OTA_UPDATING"),
        ("UNPROVISIONED", "ONLINE"),
        ("OVERHEAT_PROTECTED", "OTA_UPDATING"),
        ("OTA_UPDATING", "PROVISIONING"),
    ]
    for src, dst in illegal_jumps:
        assert (src, dst) not in edges, f"状态机漏洞：允许了非法迁移 {src} -> {dst}"
    print(f"[PASS] 非法迁移图谱拦截通过：已阻止 {len(illegal_jumps)} 类越权跨态跳变")


def main() -> int:
    model, md_text = load_specs()
    check_structure(model)
    edges = check_cross_consistency(model, md_text)
    check_five_business_flows(edges)
    check_chaos_scenarios(model, edges)
    print("\n✅ Day 01 全部契约校验与破坏场景演练通过！")
    return 0


if __name__ == "__main__":
    sys.exit(main())
