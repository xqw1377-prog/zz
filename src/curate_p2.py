# -*- coding: utf-8 -*-
"""对已采集样本做自动去重与系列限流，生成 curation.json 待人工目视核验。

自动规则：
  1. 近似重复：dHash 汉明距离 <= 12 视为同一画面，保留先出现者；
  2. 系列限流：同作者 + 同拍摄日期最多保留 2 张；
  3. 无法读取或尺寸异常的样本剔除。
人工规则在 --manual 指定的 JSON 中补充（decision=drop 的条目与原因）。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "samples" / "p2"


def dhash(path: Path, size: int = 8) -> int:
    im = Image.open(path).convert("L").resize((size + 1, size), Image.BILINEAR)
    arr = np.asarray(im, dtype=np.int16)
    bits = (arr[:, 1:] > arr[:, :-1]).flatten()
    val = 0
    for b in bits:
        val = (val << 1) | int(b)
    return val


def hamming(a: int, b: int) -> int:
    return bin(a ^ b).count("1")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--hamming", type=int, default=12)
    ap.add_argument("--series-cap", type=int, default=2)
    ap.add_argument("--manual", default="")
    args = ap.parse_args()

    manifest = json.loads((OUT / "manifest_p2.json").read_text(encoding="utf-8"))
    manual = {}
    if args.manual and Path(args.manual).exists():
        manual = json.loads(Path(args.manual).read_text(encoding="utf-8"))

    items = []
    kept_hashes = []
    series = {}
    for m in manifest:
        path = ROOT / m["file"]
        entry = {
            "title": m["title"],
            "file": m["file"],
            "license": m["license"],
            "license_url": m.get("license_url"),
            "artist": m.get("artist"),
            "descriptionurl": m.get("descriptionurl"),
            "scene_hint": m.get("scene_hint"),
            "scene_type": "unknown",
            "decision": "keep",
            "reason": "",
        }
        if not path.exists():
            entry["decision"] = "drop"; entry["reason"] = "file-missing"
            items.append(entry); continue
        try:
            im = Image.open(path)
            w, h = im.size
            if w < 800 or h < 500:
                entry["decision"] = "drop"; entry["reason"] = "size-too-small"
                items.append(entry); continue
            hv = dhash(path)
        except Exception as exc:
            entry["decision"] = "drop"; entry["reason"] = "unreadable: %s" % exc
            items.append(entry); continue

        skey = (m.get("artist", "")[:60], (m.get("datetime_original") or "")[:10])
        if any(hamming(hv, x) <= args.hamming for x in kept_hashes):
            entry["decision"] = "drop"; entry["reason"] = "near-duplicate"
            items.append(entry); continue
        if skey[0] and series.get(skey, 0) >= args.series_cap:
            entry["decision"] = "drop"; entry["reason"] = "series-cap"
            items.append(entry); continue

        man = manual.get(m["title"])
        if man:
            entry["decision"] = man.get("decision", "keep")
            entry["reason"] = man.get("reason", "manual")
            entry["scene_type"] = man.get("scene_type", entry["scene_type"])
            if entry["decision"] == "drop":
                items.append(entry); continue
        else:
            entry["scene_type"] = "environmental_portrait" if m.get("scene_hint") == "person" else "landscape"

        kept_hashes.append(hv)
        series[skey] = series.get(skey, 0) + 1
        items.append(entry)

    (OUT / "curation.json").write_text(json.dumps({"items": items}, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    keep = [i for i in items if i["decision"] == "keep"]
    from collections import Counter
    print("total=%d keep=%d drop=%d" % (len(items), len(keep), len(items) - len(keep)))
    print("drop reasons:", Counter(i["reason"] for i in items if i["decision"] == "drop"))
    print("keep scene_type:", Counter(i["scene_type"] for i in keep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
