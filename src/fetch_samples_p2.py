# -*- coding: utf-8 -*-
"""ZZ-P2-002 独立实验样本获取（Wikimedia Commons）。

与上一轮的关系：
  - 上一轮 samples/pos、samples/neg 的全部文件标题被排除，确保本轮样本独立。
  - 许可证要求与上一轮一致：仅 CC0 / Public domain，且 Restrictions 为空。
  - 每张记录标题、作者、许可证、许可 URL、来源页、SHA-256、抓取时间。

新增：使用 1600px 缩略图（iiurlwidth），并按检索词标注 scene_type 提示
（landscape / person），便于后续均衡覆盖；最终场景类型以人工目视核验为准。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_samples import UA, api_call, strip_html  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "samples" / "p2"
RAW = OUT / "raw"

ALLOWED_LICENSE = {"CC0", "Public domain"}

NON_PHOTO_CAT = re.compile(
    r"(painting|drawing|engraving|etching|lithograph|illustration|artwork|"
    r"mosaic|fresco|sculpture|statue|map|diagram|chart|logo|coat of arms|"
    r"stamp|banknote|coin|manuscript|print|sketch|woodcut|icon|"
    r"svg|animation|3d render|render|screenshot|scan of|reproduction)",
    re.IGNORECASE,
)
PHOTO_CAT = re.compile(
    r"(photograph|photo|photography|images from|featured pictures|quality images|"
    r"valued images|pictures of|landscape|mountain|lake|coast|valley|forest|"
    r"desert|waterfall|river|sunset|sunrise|glacier|volcano|beach|island|"
    r"national park|panorama|people|person|portrait|man|woman|child|hiker|"
    r"tourist|silhouette|human)",
    re.IGNORECASE,
)

LANDSCAPE_TERMS = [
    "mountain landscape", "lake reflection", "coast cliffs", "valley fog",
    "forest path", "desert dunes", "waterfall", "river canyon",
    "sunset horizon", "glacier", "beach sunrise", "alpine meadow",
]
PERSON_TERMS = [
    "hiker mountain", "people hiking", "woman outdoors", "man beach",
    "person walking trail", "silhouette person sunset", "tourist viewpoint",
    "children playing outdoors", "person looking at landscape", "backpacker",
    "person in forest", "people on beach",
]


def search(term: str, limit: int, offset: int = 0) -> list[dict]:
    q = 'incategory:"CC-Zero" %s' % term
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


def evaluate(page: dict) -> tuple[dict | None, str]:
    ii = (page.get("imageinfo") or [{}])[0]
    em = ii.get("extmetadata") or {}

    def g(k: str) -> str:
        return strip_html((em.get(k) or {}).get("value"))

    lic = g("LicenseShortName")
    if lic not in ALLOWED_LICENSE:
        return None, "license=%r" % lic
    if lic == "CC0":
        if "creative commons zero" not in g("UsageTerms").lower():
            return None, "usage_terms=%r" % g("UsageTerms")
        if g("AttributionRequired").lower() != "false":
            return None, "attribution_required=%r" % g("AttributionRequired")
    else:
        if g("Copyrighted").lower() != "false":
            return None, "copyrighted=%r" % g("Copyrighted")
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


def download(url: str, dest: Path) -> tuple[str, int]:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = r.read()
    dest.write_bytes(data)
    return hashlib.sha256(data).hexdigest(), len(data)


def load_previous_titles() -> set[str]:
    titles: set[str] = set()
    for name in ("manifest_pos.json", "manifest_neg.json"):
        p = ROOT / "samples" / name
        if p.exists():
            for m in json.loads(p.read_text(encoding="utf-8")):
                titles.add(m.get("title", ""))
    return titles


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=90)
    ap.add_argument("--max-examine", type=int, default=1200)
    args = ap.parse_args()

    RAW.mkdir(parents=True, exist_ok=True)
    manifest_path = OUT / "manifest_p2.json"
    manifest: list[dict] = []
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    seen = {m["title"] for m in manifest} | load_previous_titles()

    terms = [("landscape", t) for t in LANDSCAPE_TERMS] + [("person", t) for t in PERSON_TERMS]
    rejected: list[dict] = []
    examined = 0
    ti = 0
    while len(manifest) < args.limit and examined < args.max_examine and ti < len(terms) * 6:
        scene_hint, term = terms[ti % len(terms)]
        ti += 1
        offset = 0 if ti <= len(terms) else 50
        try:
            pages = search(term, 50, offset=offset)
        except Exception as exc:  # noqa: BLE001
            print("[warn] search failed %s: %s" % (term, exc), file=sys.stderr)
            time.sleep(4)
            continue
        for p in pages:
            if len(manifest) >= args.limit or examined >= args.max_examine:
                break
            title = p.get("title")
            examined += 1
            if title in seen:
                continue
            rec, why = evaluate(p)
            if rec is None:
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
                except Exception as exc:  # noqa: BLE001
                    rejected.append({"title": title, "reason": "download failed: %s" % exc, "term": term})
                    continue
            rec.update({
                "file": str(dest.relative_to(ROOT)).replace("\\", "/"),
                "sha256": sha,
                "downloaded_bytes": nbytes,
                "fetched_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "search_term": term,
                "scene_hint": scene_hint,
                "curation_status": "PENDING",
            })
            manifest.append(rec)
            seen.add(title)
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
            print("[ok] %d/%d %s (%s, %s)" % (len(manifest), args.limit, title, rec["license"], scene_hint),
                  flush=True)
            time.sleep(0.4)

    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "rejected_p2.json").write_text(json.dumps(rejected, ensure_ascii=False, indent=2),
                                           encoding="utf-8")
    print("saved %d -> %s ; rejected %d ; examined %d"
          % (len(manifest), manifest_path, len(rejected), examined))
    return 0


if __name__ == "__main__":
    sys.exit(main())
