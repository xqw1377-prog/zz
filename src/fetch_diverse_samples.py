# -*- coding: utf-8 -*-
"""ZZ-P2-002 第二轮采集：补充地域多样性，并在采集阶段抑制重复。

第一轮问题：同一地点、同一作者、同一日期的系列照片大量进入样本
（例如同一处悬崖瀑布的十余张近似图），会破坏样本独立性。
本轮在采集阶段加两道过滤：
  1. 同作者 + 同拍摄日期最多保留 2 张；
  2. 与已有样本的 dHash 汉明距离 <= 12 视为近似重复，直接跳过。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_samples import UA  # noqa: E402
from fetch_person_samples import evaluate, search  # noqa: E402
from fetch_samples_p2 import load_previous_titles  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "samples" / "p2"
RAW = OUT / "raw"

LANDSCAPE_TERMS = [
    "desert dunes sunset", "snowy mountain pass", "rice terraces",
    "canyon river", "volcano crater", "fjord", "savanna landscape",
    "tropical beach palm", "autumn forest", "glacier lake",
    "aurora borealis", "city skyline night", "old town street",
    "bridge river", "waterfall jungle", "meadow wildflowers",
    "mountain village", "temple landscape", "lake boat",
    "windmill field", "lighthouse coast", "terraced fields",
    "bamboo forest", "salt flat", "iceberg", "coral reef",
    "volcanic beach", "sandstone canyon", "alpine lake reflection",
    "misty valley", "rocky desert", "coastal village",
]

PERSON_TERMS = [
    "woman walking forest", "man fishing lake", "people market",
    "cyclist mountain road", "person kayaking", "family beach",
    "hiker snow", "photographer tripod", "runner beach",
    "child playing field", "elderly person garden", "person silhouette mountain",
    "tourist taking photo", "people campfire", "person boat lake",
]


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


def download(url: str, dest: Path) -> tuple[str, int]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    dest.write_bytes(data)
    return hashlib.sha256(data).hexdigest(), len(data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--max-examine", type=int, default=1500)
    ap.add_argument("--hamming", type=int, default=12)
    ap.add_argument("--series-cap", type=int, default=2)
    args = ap.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    manifest_path = OUT / "manifest_p2.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    seen = {m["title"] for m in manifest} | load_previous_titles()

    hashes = []
    series = {}
    for m in manifest:
        p = ROOT / m["file"]
        if p.exists():
            try:
                hashes.append(dhash(p))
            except Exception:
                pass
        key = (m.get("artist", "")[:60], (m.get("datetime_original") or "")[:10])
        series[key] = series.get(key, 0) + 1

    terms = [("landscape", t) for t in LANDSCAPE_TERMS] + [("person", t) for t in PERSON_TERMS]
    added = 0
    rejected = []
    reason_counts = {}
    examined = 0
    ti = 0
    while added < args.limit and examined < args.max_examine and ti < len(terms) * 3:
        hint, term = terms[ti % len(terms)]
        offset = 0 if ti < len(terms) else 50
        ti += 1
        try:
            pages = search(term, 50, offset=offset)
        except Exception as exc:
            print("[warn] search failed %s: %s" % (term, exc), file=sys.stderr)
            time.sleep(4)
            continue
        for p in pages:
            if added >= args.limit or examined >= args.max_examine:
                break
            title = p.get("title")
            examined += 1
            if title in seen:
                continue
            rec, why = evaluate(p)
            if rec is None:
                key = why.split("=")[0][:40]
                reason_counts[key] = reason_counts.get(key, 0) + 1
                rejected.append({"title": title, "reason": why, "term": term})
                continue
            skey = (rec.get("artist", "")[:60], (rec.get("datetime_original") or "")[:10])
            if skey[0] and series.get(skey, 0) >= args.series_cap:
                reason_counts["series-cap"] = reason_counts.get("series-cap", 0) + 1
                rejected.append({"title": title, "reason": "series-cap", "term": term})
                continue
            safe = re.sub(r"[^A-Za-z0-9._-]+", "_", title.replace("File:", ""))[:70]
            dest = RAW / (safe + ".jpg")
            if dest.exists() and dest.stat().st_size > 10000:
                data = dest.read_bytes()
                sha, nbytes = hashlib.sha256(data).hexdigest(), len(data)
            else:
                try:
                    sha, nbytes = download(rec["thumb_url"], dest)
                except Exception as exc:
                    rejected.append({"title": title, "reason": "download failed: %s" % exc, "term": term})
                    continue
            try:
                h = dhash(dest)
            except Exception:
                h = None
            if h is not None and any(hamming(h, x) <= args.hamming for x in hashes):
                reason_counts["near-duplicate"] = reason_counts.get("near-duplicate", 0) + 1
                rejected.append({"title": title, "reason": "near-duplicate", "term": term})
                dest.unlink(missing_ok=True)
                continue
            if h is not None:
                hashes.append(h)
            series[skey] = series.get(skey, 0) + 1
            rec.update({
                "file": str(dest.relative_to(ROOT)).replace("\\", "/"),
                "sha256": sha,
                "downloaded_bytes": nbytes,
                "fetched_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "search_term": term,
                "scene_hint": hint,
                "license_policy": "cc_by_allowed" if rec["license"] not in ("CC0", "Public domain") else "cc0_pd_only",
                "curation_status": "PENDING",
                "fetch_round": 2,
            })
            manifest.append(rec)
            seen.add(title)
            added += 1
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            print("[ok] +%d %s (%s, %s)" % (added, title[:60], rec["license"], hint), flush=True)
            time.sleep(0.4)

    (OUT / "rejected_round2.json").write_text(json.dumps(rejected, ensure_ascii=False, indent=2),
                                              encoding="utf-8")
    print("added=%d manifest=%d examined=%d" % (added, len(manifest), examined))
    for k, v in sorted(reason_counts.items(), key=lambda kv: -kv[1]):
        print("  reject %-40s %d" % (k, v))
    return 0


if __name__ == "__main__":
    sys.exit(main())
