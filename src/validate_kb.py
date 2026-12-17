# -*- coding: utf-8 -*-
"""校验专业摄影知识库：结构完整性、来源可核验性、禁止绝对化表述。"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB = ROOT / "knowledge" / "kb_v0.1.json"
SOURCES = ROOT / "knowledge" / "sources.json"

REQUIRED = ["id", "category", "title", "statement", "applicable_conditions",
            "counterexamples", "actionable", "failure_if_misapplied",
            "evidence_level", "source_ids", "not_absolute_standard", "status"]

EVIDENCE = {"physics", "literature", "heuristic_unverified", "project_constraint"}

# 绝对化措辞：经验规则不得被写成必须
ABSOLUTE_PATTERNS = [
    r"永远",
    r"唯一正确",
    r"最佳构图",
    r"一定要",
    r"任何情况下都",
]


def main() -> int:
    kb = json.loads(KB.read_text(encoding="utf-8"))
    src = {s["id"]: s for s in json.loads(SOURCES.read_text(encoding="utf-8"))["sources"]}
    cats = {c["id"] for c in kb["categories"]}
    errors = []
    warnings = []
    seen = set()
    per_cat = {c: 0 for c in cats}

    for e in kb["entries"]:
        eid = e.get("id", "<no-id>")
        if eid in seen:
            errors.append("%s: 重复 id" % eid)
        seen.add(eid)
        for field in REQUIRED:
            if field not in e:
                errors.append("%s: 缺字段 %s" % (eid, field))
        cat = e.get("category")
        if cat not in cats:
            errors.append("%s: 未知分类 %r" % (eid, cat))
        else:
            per_cat[cat] += 1
        if e.get("evidence_level") not in EVIDENCE:
            errors.append("%s: 非法 evidence_level %r" % (eid, e.get("evidence_level")))
        if not isinstance(e.get("applicable_conditions"), list) or not e["applicable_conditions"]:
            errors.append("%s: applicable_conditions 必须是非空列表" % eid)
        if not isinstance(e.get("actionable"), list) or not e["actionable"]:
            errors.append("%s: actionable 必须是非空列表" % eid)
        if not isinstance(e.get("counterexamples"), list):
            errors.append("%s: counterexamples 必须是列表" % eid)
        if e.get("evidence_level") != "project_constraint" and not e.get("counterexamples"):
            errors.append("%s: 非约束类条目必须给出反例" % eid)
        for sid in e.get("source_ids", []):
            s = src.get(sid)
            if s is None:
                errors.append("%s: 来源不存在 %s" % (eid, sid))
            elif s.get("status") != "VERIFIED":
                errors.append("%s: 来源 %s 状态为 %s" % (eid, sid, s.get("status")))
            elif s.get("excerpt_quality") == "none":
                errors.append("%s: 来源 %s 不可用于知识陈述" % (eid, sid))
        if e.get("evidence_level") in ("physics", "literature") and not e.get("source_ids"):
            errors.append("%s: %s 条目必须有来源" % (eid, e["evidence_level"]))
        if e.get("evidence_level") == "heuristic_unverified" and not e.get("source_ids"):
            warnings.append("%s: 启发式条目无任何来源，仅可作为待验证假设" % eid)
        text = " ".join(str(e.get(k, "")) for k in ("title", "statement", "failure_if_misapplied"))
        for pat in ABSOLUTE_PATTERNS:
            if re.search(pat, text):
                errors.append("%s: 命中绝对化措辞 %r" % (eid, pat))
        if e.get("not_absolute_standard") is None:
            errors.append("%s: not_absolute_standard 未声明" % eid)

    print("条目总数: %d" % len(kb["entries"]))
    for c in kb["categories"]:
        print("  %-36s %d" % (c["id"], per_cat[c["id"]]))
    print("来源总数: %d" % len(src))
    print("错误: %d  警告: %d" % (len(errors), len(warnings)))
    for msg in errors:
        print("  ERROR", msg)
    for msg in warnings:
        print("  WARN ", msg)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
