# -*- coding: utf-8 -*-
"""来源清单清理：重命名误导性 id、剔除重复条目、标记内容过短的来源。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "knowledge" / "sources.json"


def main() -> int:
    data = json.loads(MANIFEST.read_text(encoding="utf-8"))
    by_id = {s["id"]: s for s in data["sources"]}

    # 1) wiki_rim_light 实际解析到 Backlighting (lighting design)
    rec = by_id.pop("wiki_rim_light", None)
    if rec:
        rec["id"] = "wiki_backlighting_lighting_design"
        rec["note"] = "原计划检索 Rim light，重定向到 Backlighting (lighting design)，按实际条目记录"
        by_id[rec["id"]] = rec

    # 2) wiki_rule_of_odds 与 wiki_composition_visual_arts 指向同一条目
    dup = by_id.pop("wiki_rule_of_odds", None)
    if dup:
        print("drop duplicate: wiki_rule_of_odds ->", dup.get("title"))

    # 3) 内容过短的来源不可用于知识陈述
    for sid, rec in by_id.items():
        if rec.get("status") == "VERIFIED" and rec.get("text_chars", 0) < 500:
            rec["excerpt_quality"] = "none"
            rec["note"] = "条目正文过短（%d 字符），仅作概念索引，不作为知识陈述依据" % rec.get("text_chars", 0)
            print("flag short source:", sid, rec.get("text_chars"))

    out = sorted(by_id.values(), key=lambda s: s["id"])
    MANIFEST.write_text(json.dumps({"sources": out}, ensure_ascii=False, indent=2), encoding="utf-8")
    usable = [s for s in out if s.get("status") == "VERIFIED" and s.get("excerpt_quality") != "none"]
    print("total=%d usable_for_claims=%d" % (len(out), len(usable)))
    for s in out:
        if s.get("status") != "VERIFIED" or s.get("excerpt_quality") == "none":
            print("  not-usable:", s["id"], s.get("status"), s.get("excerpt_quality"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
