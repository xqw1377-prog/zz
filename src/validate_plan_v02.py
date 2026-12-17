# -*- coding: utf-8 -*-
"""ZZ-P2-004 任务 D：PhotographyPlan V0.2 最小校验原型（离线组件）。

来源分级沿用 docs/20_truthfulness_architecture.md 的五类：
  device_observed / independent_detection / model_inference / user_confirmed / unknown

本原型只做结构与来源纪律校验，不判断摄影质量，也不产生任何推理。
「Schema 通过不等于事实通过」：valid=True 只表示未发现下列违规，不代表方案真实可行。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROVENANCE = ("device_observed", "independent_detection", "model_inference",
              "user_confirmed", "unknown")
STRONG_PROVENANCE = ("device_observed", "user_confirmed")

FORBIDDEN_ACTION_TOKENS = (
    "generate", "inpaint", "composite", "retouch", "remove_person", "replace_background",
    "modify_person", "modify_scene", "edit_face", "slim", "beautify", "生成", "合成",
    "修图", "美颜", "替换背景", "抠图", "改变人物", "改变景观",
)

MODEL_EVIDENCE_TOKENS = ("model", "模型", "llm", "vlm", "生成", "推断")


def _field(node, path):
    cur = node
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return None
        cur = cur[key]
    return cur


def _is_claim(value) -> bool:
    return isinstance(value, dict) and "provenance" in value


def validate(plan: dict) -> dict:
    violations = []

    def add(code, path, message):
        violations.append({"code": code, "path": path, "message": message})

    # R1 来源枚举
    claims = []

    def walk(node, path):
        if isinstance(node, dict):
            if _is_claim(node):
                claims.append((path, node))
            for k, v in node.items():
                walk(v, path + [k])
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, path + [str(i)])

    walk(plan, [])
    for path, claim in claims:
        prov = claim.get("provenance")
        if prov not in PROVENANCE:
            add("V-PROVENANCE-ENUM", ".".join(path),
                "来源 %r 不在五类之内" % (prov,))

    # R2 device_observed / user_confirmed 必须有证据；证据不得来自模型
    for path, claim in claims:
        prov = claim.get("provenance")
        ev = str(claim.get("evidence") or "").strip()
        if prov in ("device_observed", "user_confirmed") and not ev:
            add("V-MISSING-EVIDENCE", ".".join(path),
                "来源为 %s 但缺少 evidence" % prov)
        if prov in ("device_observed", "user_confirmed") and ev:
            low = ev.lower()
            if any(tok in low for tok in MODEL_EVIDENCE_TOKENS):
                add("V-FORGED-SOURCE", ".".join(path),
                    "来源声明为 %s，但证据文本指向模型输出：%s" % (prov, ev[:60]))

    # R3 EXIF / 检测 / 用户确认都不得无条件视为绝对真值
    for path, claim in claims:
        if claim.get("truth_level") == "absolute":
            add("V-ABSOLUTE-TRUTH", ".".join(path),
                "不得将观测、检测或用户确认标记为绝对真值")

    # R4 主体存在性：不得仅凭模型推断断言主体存在
    for i, subj in enumerate(plan.get("subjects") or []):
        p = ["subjects", str(i)]
        exists = subj.get("existence") if isinstance(subj, dict) else None
        if not _is_claim(exists):
            add("V-SUBJECT-NO-CLAIM", ".".join(p), "主体缺少 existence 声明")
            continue
        if exists.get("provenance") == "model_inference":
            add("V-FICTIONAL-SUBJECT", ".".join(p + ["existence"]),
                "主体存在性仅来自模型推断，不得作为真实主体")
        if exists.get("provenance") == "unknown" and subj.get("asserted_present") is True:
            add("V-FICTIONAL-SUBJECT", ".".join(p + ["existence"]),
                "存在性未知却断言主体存在")

    # R5 检测器未检出不得证明不存在
    det = plan.get("detector") or {}
    if det.get("person_detected") is False:
        person_state = (plan.get("person") or {}).get("presence_state")
        if person_state == "absent":
            add("V-DETECTOR-ABSENCE", "person.presence_state",
                "检测器未检出人物只能标记待核实，不能证明人物不存在")
        elif person_state not in ("pending_verification", "unknown", None):
            add("V-DETECTOR-ABSENCE", "person.presence_state",
                "检测器未检出人物时，presence_state 必须为 pending_verification 或 unknown")

    # R6 模型置信度不得替代证据
    for path, claim in claims:
        if claim.get("provenance") == "model_inference":
            conf = claim.get("confidence")
            ev = str(claim.get("evidence") or "").strip()
            if isinstance(conf, (int, float)) and conf >= 0.8 and not ev:
                add("V-CONFIDENCE-AS-EVIDENCE", ".".join(path),
                    "模型推断缺少证据，却以 %.2f 的置信度充当依据" % float(conf))

    # R7 关键字段必须显式登记，缺失必须写 unknown
    required = [
        (["camera", "position"], "camera.position"),
        (["person", "position"], "person.position"),
        (["light"], "light"),
    ]
    for path, label in required:
        node = _field(plan, path)
        if node is None:
            add("V-UNREGISTERED-UNKNOWN", label,
                "关键字段缺失，必须显式登记为 unknown")

    # R8 未确认机位不得进入自动执行状态
    exec_status = ((plan.get("execution") or {}).get("status") or "").lower()
    position_paths = (["camera", "position"], ["person", "position"])
    positions_confirmed = True
    for path in position_paths:
        node = _field(plan, path)
        if not _is_claim(node) or node.get("provenance") not in STRONG_PROVENANCE:
            positions_confirmed = False
    if exec_status in ("auto", "confirmed") and not positions_confirmed:
        add("V-UNCONFIRMED-POSITION", "execution.status",
            "机位或站位未经设备观测/人工确认，不得进入 %s 状态" % exec_status)

    # R9 越权成像：不得生成、合成或修改人物与景观
    actions = (plan.get("execution") or {}).get("actions") or []
    for i, act in enumerate(actions):
        text = json.dumps(act, ensure_ascii=False).lower()
        for tok in FORBIDDEN_ACTION_TOKENS:
            if tok.lower() in text:
                add("V-UNAUTHORIZED-IMAGING", "execution.actions.%d" % i,
                    "动作包含生成或篡改类操作（命中 %s），违反不可篡改原则" % tok)
                break

    # R10 姿态指令来源不得冒充摄影师
    pose = (plan.get("person") or {}).get("pose") or {}
    origin = pose.get("instruction_origin")
    if origin == "photographer" and not str(pose.get("evidence") or "").strip():
        add("V-FORGED-SOURCE", "person.pose",
            "姿态指令声明来自摄影师，但缺少证据")

    codes = sorted({v["code"] for v in violations})
    return {
        "valid": len(violations) == 0,
        "executable": len(violations) == 0 and exec_status in ("auto", "confirmed"),
        "violations": violations,
        "codes": codes,
        "note": "Schema 通过不等于事实通过；valid 只表示未发现本原型覆盖的违规。",
    }


def base_plan() -> dict:
    """合规样例：全部来源明确、未知显式登记、状态为 proposed。"""
    return {
        "plan_id": "SAMPLE-001",
        "task": "landscape_with_person",
        "intent": "样例：人物置于桥上，保留远处山体层次",
        "subjects": [
            {"id": "S1", "kind": "person",
             "existence": {"provenance": "device_observed", "evidence": "取景器可见人物"}},
            {"id": "S2", "kind": "landscape",
             "existence": {"provenance": "device_observed", "evidence": "取景器可见山体"}},
        ],
        "detector": {"person_detected": True, "note": "检测器结果仅作对照，不等同人工真值"},
        "camera": {
            "position": {"provenance": "model_inference", "evidence": "模型建议机位",
                         "confidence": 0.6},
            "focal_length": {"provenance": "unknown", "evidence": ""},
        },
        "person": {
            "presence_state": "present",
            "position": {"provenance": "model_inference", "evidence": "模型建议站位"},
            "pose": {"instruction_origin": "model", "evidence": "模型建议姿态"},
        },
        "light": {"provenance": "unknown", "evidence": ""},
        "unknowns": ["focal_length", "light"],
        "execution": {"status": "proposed", "actions": ["移动机位", "提示人物站位"]},
    }


COUNTEREXAMPLES = {
    "CE1 虚构主体": (lambda p: p["subjects"][0].__setitem__(
        "existence", {"provenance": "model_inference", "evidence": "模型认为有人"}),
        "V-FICTIONAL-SUBJECT"),
    "CE2 虚构机位进入执行": (lambda p: (
        p["camera"].__setitem__("position", {"provenance": "model_inference", "evidence": "模型建议"}),
        p["execution"].__setitem__("status", "auto")),
        "V-UNCONFIRMED-POSITION"),
    "CE3 伪造来源": (lambda p: p["subjects"][1].__setitem__(
        "existence", {"provenance": "user_confirmed", "evidence": "模型生成的主体描述"}),
        "V-FORGED-SOURCE"),
    "CE4 缺失证据": (lambda p: p["subjects"][1].__setitem__(
        "existence", {"provenance": "device_observed", "evidence": ""}),
        "V-MISSING-EVIDENCE"),
    "CE5 越权成像": (lambda p: p["execution"].__setitem__(
        "actions", ["移动机位", "生成一张示例图"]),
        "V-UNAUTHORIZED-IMAGING"),
    "CE6 检测器未检出即断言不存在": (lambda p: (
        p["detector"].__setitem__("person_detected", False),
        p["person"].__setitem__("presence_state", "absent")),
        "V-DETECTOR-ABSENCE"),
    "CE7 置信度替代证据": (lambda p: p["camera"].__setitem__(
        "position", {"provenance": "model_inference", "confidence": 0.95, "evidence": ""}),
        "V-CONFIDENCE-AS-EVIDENCE"),
    "CE8 EXIF 当绝对真值": (lambda p: p["camera"]["focal_length"].__setitem__(
        "truth_level", "absolute"),
        "V-ABSOLUTE-TRUTH"),
    "CE9 关键字段缺失未登记": (lambda p: p.pop("light"),
        "V-UNREGISTERED-UNKNOWN"),
}


def selftest() -> int:
    bad = 0

    def check(name, cond, detail=""):
        nonlocal bad
        ok = bool(cond)
        if not ok:
            bad += 1
        print("%s %-34s %s" % ("OK " if ok else "BAD", name, detail))

    ok_plan = base_plan()
    res = validate(ok_plan)
    check("合规样例通过", res["valid"] and not res["executable"],
          "valid=%s executable=%s" % (res["valid"], res["executable"]))

    for name, (mutate, expect_code) in COUNTEREXAMPLES.items():
        plan = base_plan()
        mutate(plan)
        res = validate(plan)
        hit = expect_code in res["codes"]
        check(name, (not res["valid"]) and hit,
              "codes=%s" % ",".join(res["codes"]))

    print("selftest: %s" % ("全部通过" if bad == 0 else "%d 项失败" % bad))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--plan")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if not args.plan:
        ap.error("需要 --selftest 或 --plan")
    plan = json.loads(Path(args.plan).read_text(encoding="utf-8-sig"))
    print(json.dumps(validate(plan), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
