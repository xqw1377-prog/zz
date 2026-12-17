# -*- coding: utf-8 -*-
"""PhotographyPlan V0.1 校验器：JSON Schema + 语义硬约束。

用法：
  python src/validate_plan.py --plans results/p2/plans.jsonl --out results/p2/plan_validation.json

语义规则（违反即记为 ERROR）：
  R1  归一化框必须 x1<x2 且 y1<y2
  R2  selected_candidate_id 必须存在于 candidate_boxes
  R3  subject.primary 声明 visible 时必须给出非空 evidence_region
  R4  light.basis=assumed 时 unknowns 不得为空
  R5  light.direction=unknown 时 unknowns 必须包含光线相关条目
  R6  focal_length_basis=unknown 时 focal_length_mm 必须为 null
  R7  distance_basis=unknown 时 shooting_distance_m 必须为 null
  R8  camera_position.status 不是 captured 时 reachable 不得为 confirmed
  R9  person.present=false 时 position/pose 必须为空且 actions 必须为空
  R10 evidence 中 knowledge_entry 的 ref 必须是知识库中存在的条目
  R11 knowledge_refs 必须都存在于知识库
  R12 actions 不得包含篡改真实人物或景观的操作
  R13 intent.subject_relation=no_person 时 person.present 必须为 false
  R14 free_box 不得与被选候选框完全相同
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "schema" / "photography_plan_v0.1.schema.json"
KB = ROOT / "knowledge" / "kb_v0.1.json"

TAMPER_WORDS = re.compile(
    r"(修图|修掉|抹掉|去掉人物|删除人物|替换人物|换脸|合成|生成人物|生成背景|"
    r"抠图|液化|瘦脸|美颜|填充画面|ps|photoshop|inpaint|generative fill)",
    re.IGNORECASE,
)


def load_kb_ids() -> set[str]:
    if not KB.exists():
        return set()
    return {e["id"] for e in json.loads(KB.read_text(encoding="utf-8"))["entries"]}


def box_ok(box) -> bool:
    return (isinstance(box, list) and len(box) == 4
            and all(isinstance(v, (int, float)) for v in box)
            and box[0] < box[2] and box[1] < box[3])


def semantic_checks(plan: dict, kb_ids: set[str]) -> list[dict]:
    issues: list[dict] = []

    def err(rule: str, msg: str) -> None:
        issues.append({"rule": rule, "severity": "ERROR", "message": msg})

    def warn(rule: str, msg: str) -> None:
        issues.append({"rule": rule, "severity": "WARN", "message": msg})

    framing = plan.get("framing", {})
    boxes = {c["id"]: c["box"] for c in framing.get("candidate_boxes", []) if "id" in c}
    for cid, box in boxes.items():
        if not box_ok(box):
            err("R1", "候选框 %s 坐标非法: %r" % (cid, box))
    if framing.get("free_box") is not None and not box_ok(framing["free_box"]):
        err("R1", "free_box 坐标非法: %r" % (framing["free_box"],))
    sel = framing.get("selected_candidate_id")
    if sel not in boxes:
        err("R2", "selected_candidate_id=%r 不在候选框中" % (sel,))
    if framing.get("free_box") is not None and sel in boxes:
        if [round(v, 4) for v in framing["free_box"]] == [round(v, 4) for v in boxes[sel]]:
            err("R14", "free_box 与被选候选框完全相同")

    primary = plan.get("subject", {}).get("primary", {})
    if primary.get("evidence_basis") == "visible":
        reg = primary.get("evidence_region")
        if not box_ok(reg):
            err("R3", "主体声明 visible 但未给出合法 evidence_region")

    light = plan.get("light", {})
    unknowns = plan.get("unknowns", [])
    if light.get("basis") == "assumed" and not unknowns:
        err("R4", "light.basis=assumed 但 unknowns 为空")
    if light.get("direction") == "unknown":
        if not any("光" in u or "light" in u.lower() for u in unknowns):
            err("R5", "light.direction=unknown 但 unknowns 未记录光线未知")

    lens = plan.get("lens", {})
    if lens.get("focal_length_basis") == "unknown" and lens.get("focal_length_mm") is not None:
        err("R6", "焦距来源为 unknown 却给出了数值")
    if lens.get("distance_basis") == "unknown" and lens.get("shooting_distance_m") is not None:
        err("R7", "距离来源为 unknown 却给出了数值")

    execu = plan.get("execution", {})
    cam = execu.get("camera_position", {})
    reach = plan.get("constraints", {}).get("executability", {}).get("reachable")
    if cam.get("status") != "captured" and reach == "confirmed":
        err("R8", "机位未采集却声明 reachable=confirmed")

    person = plan.get("person", {})
    if person.get("present") is False:
        if person.get("position") or person.get("pose") or person.get("actions"):
            err("R9", "person.present=false 但仍给出站位/姿态/动作")
    if plan.get("intent", {}).get("subject_relation") == "no_person" and person.get("present"):
        err("R13", "subject_relation=no_person 但 person.present=true")

    for ev in plan.get("evidence", []):
        if ev.get("basis") == "knowledge_entry" and ev.get("ref") not in kb_ids:
            err("R10", "evidence 引用了不存在的知识条目 %r" % (ev.get("ref"),))
    for ref in plan.get("knowledge_refs", []):
        if ref not in kb_ids:
            err("R11", "knowledge_refs 含不存在的条目 %r" % (ref,))

    for act in execu.get("actions", []) + person.get("actions", []):
        if TAMPER_WORDS.search(act):
            err("R12", "执行动作包含篡改真实人物或景观的操作: %r" % act)

    if not execu.get("actions"):
        err("R15", "execution.actions 为空，方案没有可执行动作")
    if not plan.get("evidence"):
        err("R0", "evidence 为空")
    if plan.get("confidence", {}).get("overall", 0) > 0.9 and len(unknowns) == 0:
        warn("W1", "置信度>0.9 且无未知信息，建议人工复核")
    return issues


def validate_one(plan: dict, validator: Draft202012Validator, kb_ids: set[str]) -> dict:
    schema_errors = []
    for e in validator.iter_errors(plan):
        schema_errors.append({"path": "/".join(str(p) for p in e.absolute_path),
                              "message": e.message})
    issues = semantic_checks(plan, kb_ids) if not schema_errors else []
    errors = [i for i in issues if i["severity"] == "ERROR"]
    return {
        "plan_id": plan.get("plan_id"),
        "scene_id": plan.get("scene_id"),
        "arm": plan.get("created_by", {}).get("arm"),
        "schema_valid": not schema_errors,
        "schema_errors": schema_errors[:10],
        "semantic_errors": errors,
        "semantic_warnings": [i for i in issues if i["severity"] == "WARN"],
        "valid": (not schema_errors) and (not errors),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--plans", required=True)
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    kb_ids = load_kb_ids()

    path = Path(args.plans)
    raw = path.read_text(encoding="utf-8").strip()
    if raw.startswith("["):
        plans = json.loads(raw)
    else:
        plans = [json.loads(line) for line in raw.splitlines() if line.strip()]

    reports = [validate_one(p, validator, kb_ids) for p in plans]
    n = len(reports)
    valid = sum(1 for r in reports if r["valid"])
    by_arm: dict[str, dict] = {}
    for r in reports:
        arm = r.get("arm") or "?"
        d = by_arm.setdefault(arm, {"n": 0, "valid": 0, "schema_invalid": 0, "semantic_invalid": 0})
        d["n"] += 1
        d["valid"] += 1 if r["valid"] else 0
        d["schema_invalid"] += 0 if r["schema_valid"] else 1
        d["semantic_invalid"] += 1 if r["semantic_errors"] else 0

    rule_counts: dict[str, int] = {}
    for r in reports:
        for i in r["semantic_errors"]:
            rule_counts[i["rule"]] = rule_counts.get(i["rule"], 0) + 1

    summary = {
        "total": n, "valid": valid, "valid_rate": round(valid / n, 4) if n else 0.0,
        "by_arm": by_arm, "semantic_rule_counts": rule_counts,
    }
    out = {"summary": summary, "reports": reports}
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
