# -*- coding: utf-8 -*-
"""ZZ-P2-002 人物/环境人像场景定向采集。

背景：CC0/公有领域限制下，人物类检索几乎没有可用结果（见 logs/p2/fetch_person_diag.txt）。
本脚本对人物场景放宽到 CC BY / CC BY-SA，逐张记录作者与许可 URL 以便署名；
景观场景仍沿用 CC0/公有领域。数据集清单中以 license_policy 字段区分两种策略。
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

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_samples import UA, api_call, strip_html  # noqa: E402
from fetch_samples_p2 import NON_PHOTO_CAT, PHOTO_CAT, load_previous_titles  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "samples" / "p2"
RAW = OUT / "raw"

ALLOWED = {
    "CC0", "Public domain",
    "CC BY 2.0", "CC BY 3.0", "CC BY 4.0",
    "CC BY-SA 2.0", "CC BY-SA 3.0", "CC BY-SA 4.0",
}

TERMS = [
    "hiker mountain", "people hiking", "woman outdoors", "man beach",
    "person walking trail", "silhouette person sunset", "tourist viewpoint",
    "backpacker", "person in forest", "people on beach", "cyclist road",
    "fisherman boat", "farmer field", "person desert", "skier slope",
    "person standing cliff", "people walking street", "person sitting bench",
    "children playing outdoors", "woman portrait outdoors",
]


def search(term, limit, offset=0):
    q = "%s" % term
    data = api_call({
        "generator": "search",
        "gsrsearch": q,
        "gsrnamespace": 6,
        "gsrlimit": min(limit, 50),
        "gsroffset": offset,
        "prop": "imageinfo|categories",
        "cllimit": 500,
        "iiprop": "url|size|mime|extmetadata",
        "iiurlwidth": 1600,
        "iiextmetadatafilter": (
            "LicenseShortName|LicenseUrl|Artist|Credit|UsageTerms|Copyrighted|"
            "ImageDescription|AttributionRequired|DateTimeOriginal|Restrictions"
        ),
    })
    pages = (data.get("query") or {}).get("pages") or {}
    return sorted(pages.values(), key=lambda p: p.get("index", 0))


def evaluate(page):
    ii = (page.get("imageinfo") or [{}])[0]
    em = ii.get("extmetadata") or {}

    def g(k):
        return strip_html((em.get(k) or {}).get("value"))

    lic = g("LicenseShortName")
    if lic not in ALLOWED:
        return None, "license=%r" % lic
    if g("Restrictions"):
        return None, "restrictions=%r" % g("Restrictions")
    if ii.get("mime") != "image/jpeg":
        return None, "mime=%r" % ii.get("mime")
    if ii.get("width", 0) < 2000 or ii.get("height", 0) < 1500:
        return None, "size=%sx%s" % (ii.get("width"), ii.get("height"))
    cats = [c.get("title", "") for c in (page.get("categories") or [])]
    cat_text = " | ".join(cats)
    if NON_PHOTO_CAT.search(cat_text):
        return None, "non-photo category"
    if not PHOTO_CAT.search(cat_text):
        return None, "no photography category"
    desc = g("ImageDescription")
    if not desc:
        return None, "empty description"
    thumb = ii.get("thumburl")
    if not thumb:
        return None, "no thumburl"
    return {
        "title": page.get("title"),
        "pageid": page.get("pageid"),
        "orig_url": ii.get("url"),
        "thumb_url": thumb,
        "descriptionurl": ii.get("descriptionurl"),
        "orig_width": ii.get("width"),
        "orig_height": ii.get("height"),
        "license": lic,
        "license_url": g("LicenseUrl"),
        "usage_terms": g("UsageTerms"),
        "attribution_required": g("AttributionRequired"),
        "restrictions": g("Restrictions"),
        "artist": g("Artist"),
        "credit": g("Credit"),
        "datetime_original": g("DateTimeOriginal"),
        "description": desc[:600],
        "categories": cats,
    }, ""


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        data = r.read()
    dest.write_bytes(data)
    return hashlib.sha256(data).hexdigest(), len(data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=45)
    ap.add_argument("--max-examine", type=int, default=900)
    args = ap.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    manifest_path = OUT / "manifest_p2.json"
    manifest = []
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    seen = {m["title"] for m in manifest} | load_previous_titles()

    rejected = []
    reason_counts = {}
    examined = 0
    ti = 0
    while len([m for m in manifest if m.get("scene_hint") == "person"]) < args.limit \
            and examined < args.max_examine and ti < len(TERMS) * 4:
        term = TERMS[ti % len(TERMS)]
        offset = 0 if ti < len(TERMS) else 50
        ti += 1
        try:
            pages = search(term, 50, offset=offset)
        except Exception as exc:
            print("[warn] search failed %s: %s" % (term, exc), file=sys.stderr)
            time.sleep(4)
            continue
        for p in pages:
            if examined >= args.max_examine:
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
            safe = re.sub(r"[^A-Za-z0-9._-]+", "_", title.replace("File:", ""))[:70]
            dest = RAW / (safe + ".jpg")
            if dest.exists() and dest.stat().st_size > 10000:
                data = dest.read_bytes()
                sha, nbytes = hashlib.sha256(data).hexdigest(), len(data)
                rec["resumed_from_disk"] = True
            else:
                try:
                    sha, nbytes = download(rec["thumb_url"], dest)
                except Exception as exc:
                    rejected.append({"title": title, "reason": "download failed: %s" % exc, "term": term})
                    continue
            rec.update({
                "file": str(dest.relative_to(ROOT)).replace("\\", "/"),
                "sha256": sha,
                "downloaded_bytes": nbytes,
                "fetched_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "search_term": term,
                "scene_hint": "person",
                "license_policy": "cc_by_allowed" if rec["license"] not in ("CC0", "Public domain") else "cc0_pd_only",
                "curation_status": "PENDING",
            })
            manifest.append(rec)
            seen.add(title)
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
            n_person = len([m for m in manifest if m.get("scene_hint") == "person"])
            print("[ok] person %d/%d %s (%s)" % (n_person, args.limit, title, rec["license"]), flush=True)
            time.sleep(0.4)

    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "rejected_person.json").write_text(json.dumps(rejected, ensure_ascii=False, indent=2), encoding="utf-8")
    print("total manifest=%d ; examined=%d" % (len(manifest), examined))
    for k, v in sorted(reason_counts.items(), key=lambda kv: -kv[1]):
        print("  reject %-40s %d" % (k, v))
    return 0


if __name__ == "__main__":
    sys.exit(main())
