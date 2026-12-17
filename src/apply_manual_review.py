# -*- coding: utf-8 -*-
"""把人工目视核验结论应用到自动去重结果上，并按场景类型交替排序。"""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "samples" / "p2"


def main():
    cur = json.loads((OUT / "curation.json").read_text(encoding="utf-8"))
    manual = json.loads((OUT / "manual_review.json").read_text(encoding="utf-8"))
    items = cur["items"]
    keep_idx = [i for i, it in enumerate(items) if it.get("decision") == "keep"]

    dropped = 0
    for k, reason in manual.get("drop", {}).items():
        idx = int(k)
        if idx < len(keep_idx):
            it = items[keep_idx[idx]]
            it["decision"] = "drop"
            it["reason"] = "manual: " + reason
            dropped += 1

    retyped = 0
    for k, st in manual.get("scene_type", {}).items():
        idx = int(k)
        if idx < len(keep_idx):
            items[keep_idx[idx]]["scene_type"] = st
            retyped += 1

    keep = [it for it in items if it.get("decision") == "keep"]
    portraits = [it for it in keep if it.get("scene_type") == "environmental_portrait"]
    landscapes = [it for it in keep if it.get("scene_type") != "environmental_portrait"]
    ordered = []
    i = 0
    j = 0
    while i < len(portraits) or j < len(landscapes):
        if i < len(portraits):
            ordered.append(portraits[i])
            i += 1
        if j < len(landscapes):
            ordered.append(landscapes[j])
            j += 1
    rest = [it for it in items if it.get("decision") != "keep"]

    cur["items"] = ordered + rest
    cur["manual_review"] = {
        "reviewer": manual.get("reviewer"),
        "reviewed_at": manual.get("reviewed_at"),
        "basis": manual.get("basis"),
        "dropped": dropped,
        "retyped": retyped,
    }
    (OUT / "curation.json").write_text(
        json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    print("keep=%d portrait=%d landscape=%d manual_drop=%d retyped=%d"
          % (len(ordered), len(portraits), len(landscapes), dropped, retyped))
    print("scene_type:", Counter(it["scene_type"] for it in ordered))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
