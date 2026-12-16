# -*- coding: utf-8 -*-
"""
ZZ-P2-001 真实摄影样本获取脚本

来源：Wikimedia Commons（唯一来源）。仅接受满足以下全部条件的文件：
  - extmetadata.LicenseShortName 属于 {"CC0", "Public domain"}
  - CC0：UsageTerms 含 "Creative Commons Zero" 且 AttributionRequired == false
  - Public domain：Copyrighted == False
  - Restrictions 为空
  - MIME 为 image/jpeg，宽度 >= 2000，高度 >= 1500
  - 分类中不含绘画/版画/地图/标志等非摄影类目，且含摄影或景观相关类目

不下载任何生成图/合成图，不对图片做任何修改。
每张图片记录 SHA-256、来源页面、作者、许可证、许可 URL，便于逐张复核。

用法：
  python src/fetch_samples.py --group pos --limit 20
  python src/fetch_samples.py --group neg --limit 20
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

API = "https://commons.wikimedia.org/w/api.php"
UA = "zhenzhen-rd-ZZ-P2-001/1.0 (R&D sample fetch; contact rd@zhenzhen.local)"

ALLOWED_LICENSE = {"CC0", "Public domain"}

NON_PHOTO_CAT = re.compile(
    r"(painting|drawing|engraving|etching|lithograph|illustration|artwork|"
    r"mosaic|fresco|sculpture|statue|map|diagram|chart|logo|coat of arms|"
    r"stamp|banknote|coin|manuscript|print|sketch|woodcut|icon|"
    r"svg|animation|3d render|render)",
    re.IGNORECASE,
)
PHOTO_CAT = re.compile(
    r"(photograph|photo|photography|images from|featured pictures|quality images|"
    r"valued images|pictures of|landscape|mountain|lake|coast|valley|forest|"
    r"desert|waterfall|river|sunset|sunrise|glacier|volcano|beach|island|"
    r"national park|panorama)",
    re.IGNORECASE,
)

LANDSCAPE_TERMS = [
    "landscape", "mountain", "lake", "coast", "valley", "forest",
    "desert", "waterfall", "river", "sunset", "glacier", "beach",
]


def api_call(params, retries=4):
    params = dict(params)
    params["format"] = "json"
    params["action"] = "query"
    url = API + "?" + urllib.parse.urlencode(params)
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 + 2 * i)
    raise RuntimeError("Commons API failed: %s" % last)


def strip_html(s):
    if not s:
        return ""
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\s+", " ", s).strip()


def search(term, featured, limit, offset=0):
    if featured:
        q = 'incategory:"CC-Zero" incategory:"Featured pictures on Wikimedia Commons" %s' % term
    else:
        q = ('incategory:"CC-Zero" %s '
             '-incategory:"Featured pictures on Wikimedia Commons" '
             '-incategory:"Quality images" '
             '-incategory:"Valued images"') % term
    data = api_call({
        "generator": "search",
        "gsrsearch": q,
        "gsrnamespace": 6,
        "gsrlimit": min(limit, 50),
        "gsroffset": offset,
        "prop": "imageinfo|categories",
        "cllimit": 500,
        "iiprop": "url|size|mime|extmetadata",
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
    copyrighted = g("Copyrighted")
    attribution_required = g("AttributionRequired")
    license_url = g("LicenseUrl")
    restrictions = g("Restrictions")
    usage_terms = g("UsageTerms")

    # 注意：Commons 的 Copyrighted 字段对 CC0 文件也会返回 "True"，不能作为唯一判据。
    if lic not in ALLOWED_LICENSE:
        return None, "license=%r" % lic
    if lic == "CC0":
        if "creative commons zero" not in usage_terms.lower():
            return None, "usage_terms=%r" % usage_terms
        if attribution_required.lower() != "false":
            return None, "attribution_required=%r" % attribution_required
    else:
        if copyrighted.lower() != "false":
            return None, "copyrighted=%r" % copyrighted
    if restrictions:
        return None, "restrictions=%r" % restrictions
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

    return {
        "title": page.get("title"),
        "pageid": page.get("pageid"),
        "url": ii.get("url"),
        "descriptionurl": ii.get("descriptionurl"),
        "width": ii.get("width"),
        "height": ii.get("height"),
        "bytes": ii.get("size"),
        "license": lic,
        "license_url": license_url,
        "usage_terms": usage_terms,
        "copyrighted_field_raw": copyrighted,
        "attribution_required": attribution_required,
        "restrictions": restrictions,
        "artist": g("Artist"),
        "credit": g("Credit"),
        "datetime_original": g("DateTimeOriginal"),
        "description": desc[:600],
        "categories": cats,
    }, None


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=180) as r:
        data = r.read()
    with open(dest, "wb") as f:
        f.write(data)
    return hashlib.sha256(data).hexdigest(), len(data)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--group", choices=["pos", "neg"], required=True)
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--out", default="samples")
    ap.add_argument("--max-tries", type=int, default=12)
    ap.add_argument("--max-examine", type=int, default=400)
    args = ap.parse_args()

    featured = args.group == "pos"
    imgdir = os.path.join(args.out, args.group)
    os.makedirs(imgdir, exist_ok=True)
    manifest_path = os.path.join(args.out, "manifest_%s.json" % args.group)

    manifest = []
    if os.path.exists(manifest_path):
        manifest = json.load(open(manifest_path, encoding="utf-8"))
    seen = {m["title"] for m in manifest}

    rejected = []
    tries = 0
    term_i = 0
    examined = 0
    while (len(manifest) < args.limit and tries < args.max_tries * 50
           and examined < args.max_examine):
        term = LANDSCAPE_TERMS[term_i % len(LANDSCAPE_TERMS)]
        term_i += 1
        try:
            pages = search(term, featured, 50)
        except Exception as e:  # noqa: BLE001
            print("[warn] search failed term=%s: %s" % (term, e), file=sys.stderr)
            time.sleep(5)
            tries += 1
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
                rejected.append({"title": title, "reason": why})
                continue
            safe = re.sub(r"[^A-Za-z0-9._-]+", "_", title.replace("File:", ""))[:80]
            dest = os.path.join(imgdir, safe)
            if not dest.lower().endswith(".jpg"):
                dest += ".jpg"
            try:
                sha, nbytes = download(rec["url"], dest)
            except Exception as e:  # noqa: BLE001
                rejected.append({"title": title, "reason": "download failed: %s" % e})
                continue
            rec["file"] = os.path.relpath(dest, args.out).replace("\\", "/")
            rec["sha256"] = sha
            rec["downloaded_bytes"] = nbytes
            rec["fetched_at_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            rec["group"] = args.group
            rec["peer_review"] = (
                "Wikimedia Commons Featured Picture（社区同行评审通过）" if featured
                else "未经 Featured/Quality/Valued 评审的 Commons 图片"
            )
            manifest.append(rec)
            seen.add(title)
            print("[ok] %d/%d %s (%sx%s, %s)" % (
                len(manifest), args.limit, title, rec["width"], rec["height"], rec["license"]))
            time.sleep(0.5)
        tries += 1

    json.dump(manifest, open(manifest_path, "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    rej_path = os.path.join(args.out, "rejected_%s.json" % args.group)
    json.dump(rejected, open(rej_path, "w", encoding="utf-8"),
              ensure_ascii=False, indent=2)
    print("saved %d records -> %s ; rejected %d -> %s ; examined %d"
          % (len(manifest), manifest_path, len(rejected), rej_path, examined))


if __name__ == "__main__":
    main()
