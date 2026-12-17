# -*- coding: utf-8 -*-
"""把知识库 JSON 渲染为可读 Markdown（knowledge/kb_v0.1.md）。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KB = ROOT / "knowledge" / "kb_v0.1.json"
SRC = ROOT / "knowledge" / "sources.json"
OUT = ROOT / "knowledge" / "kb_v0.1.md"

EVIDENCE_CN = {
    "physics": "物理/几何可推导",
    "literature": "有可核验外部来源",
    "heuristic_unverified": "启发式，尚无权威来源",
    "project_constraint": "项目硬约束",
}


def main():
    kb = json.loads(KB.read_text(encoding="utf-8"))
    src = {s["id"]: s for s in json.loads(SRC.read_text(encoding="utf-8"))["sources"]}
    cats = {c["id"]: c["name"] for c in kb["categories"]}

    out = []
    out.append("# %s" % kb["title"])
    out.append("")
    out.append("状态：**%s**（未经专业摄影师验证，不得作为产品级审美依据）" % kb["status"])
    out.append("")
    out.append("## 使用原则")
    out.append("")
    for p in kb["principles"]:
        out.append("- %s" % p)
    out.append("")
    out.append("## 分类统计")
    out.append("")
    out.append("| 分类 | 条目数 |")
    out.append("|---|---|")
    for c in kb["categories"]:
        n = sum(1 for e in kb["entries"] if e["category"] == c["id"])
        out.append("| %s | %d |" % (c["name"], n))
    out.append("")

    for c in kb["categories"]:
        out.append("## %s" % c["name"])
        out.append("")
        for e in kb["entries"]:
            if e["category"] != c["id"]:
                continue
            out.append("### %s %s" % (e["id"], e["title"]))
            out.append("")
            out.append("- **陈述**：%s" % e["statement"])
            out.append("- **适用条件**：%s" % "；".join(e["applicable_conditions"]))
            ce = e.get("counterexamples") or []
            out.append("- **反例**：%s" % ("；".join(ce) if ce else "无（硬约束条目）"))
            out.append("- **可执行动作**：%s" % "；".join(e["actionable"]))
            out.append("- **误用后果**：%s" % e["failure_if_misapplied"])
            mp = e.get("measurable_proxy")
            if mp:
                out.append("- **可测代理指标**：%s（%s）" % (mp["name"], mp["how"]))
            out.append("- **证据等级**：%s" % EVIDENCE_CN.get(e["evidence_level"], e["evidence_level"]))
            out.append("- **是否绝对标准**：%s" % ("否" if e["not_absolute_standard"] else "是（硬约束）"))
            out.append("- **状态**：%s" % e["status"])
            refs = []
            for sid in e.get("source_ids", []):
                s = src.get(sid)
                if s:
                    refs.append("[%s](%s)" % (s.get("title", sid), s.get("url", "")))
                else:
                    refs.append(sid)
            out.append("- **来源**：%s" % ("；".join(refs) if refs else "无（待验证假设）"))
            out.append("")

    OUT.write_text("\n".join(out), encoding="utf-8")
    print("written %s (%d entries)" % (OUT, len(kb["entries"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
