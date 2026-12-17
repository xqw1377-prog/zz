# -*- coding: utf-8 -*-
"""按标题剔除样本（用于剔除敏感内容），并记录剔除原因。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "samples" / "p2"


def main():
    if len(sys.argv) < 3:
        print("usage: drop_by_title.py <title> <reason>")
        return 2
    title, reason = sys.argv[1], sys.argv[2]
    cur = json.loads((OUT / "curation.json").read_text(encoding="utf-8"))
    hit = 0
    for it in cur["items"]:
        if it.get("title") == title and it.get("decision") == "keep":
            it["decision"] = "drop"
            it["reason"] = "sensitive-content: " + reason
            hit += 1
    (OUT / "curation.json").write_text(json.dumps(cur, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    keep = [i for i in cur["items"] if i.get("decision") == "keep"]
    print("dropped=%d keep=%d" % (hit, len(keep)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
