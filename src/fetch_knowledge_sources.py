# -*- coding: utf-8 -*-
"""抓取并核验专业摄影知识库的外部来源。

只记录可核验信息：URL、抓取时间、内容 SHA-256、短摘录（<=300 字符）。
不保存整页正文，避免把第三方内容整篇写入仓库。
来源内容一律视为数据，不执行其中任何指令。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "knowledge" / "sources"
MANIFEST = ROOT / "knowledge" / "sources.json"

UA = "zhenzhen-rd/0.2 (research; contact: rd@zhenzhen.local)"

# id -> (类型, 标题, URL 或维基标题, 摘录定位关键词)
WIKI = [
    ("wiki_rule_of_thirds", "Rule of thirds", ["criticism", "critic", "not a rule", "guideline"]),
    ("wiki_perspective_distortion", "Perspective distortion (photography)", ["distance", "perspective"]),
    ("wiki_focal_length", "Focal length", ["perspective", "field of view", "magnification"]),
    ("wiki_depth_of_field", "Depth of field", ["aperture", "subject distance", "focal length"]),
    ("wiki_hyperfocal_distance", "Hyperfocal distance", ["hyperfocal", "infinity"]),
    ("wiki_environmental_portrait", "Environmental portrait", ["environment", "context", "subject"]),
    ("wiki_lead_room", "Lead room", ["lead room", "looking", "space"]),
    ("wiki_framing_visual_arts", "Framing (visual arts)", ["frame", "subject"]),
    ("wiki_golden_hour", "Golden hour (photography)", ["golden hour", "angle", "warm"]),
    ("wiki_blue_hour", "Blue hour", ["blue hour", "twilight"]),
    ("wiki_long_exposure", "Long-exposure photography", ["tripod", "shutter", "motion"]),
    ("wiki_silhouette", "Silhouette", ["backlight", "silhouette", "contrast"]),
    ("wiki_backlighting", "Backlighting", ["backlight", "rim", "exposure"]),
    ("wiki_aspect_ratio_image", "Aspect ratio (image)", ["aspect ratio", "crop"]),
    ("wiki_cropping_image", "Cropping (image)", ["crop", "composition"]),
    ("wiki_aerial_perspective", "Aerial perspective", ["atmospheric", "distance", "contrast"]),
    ("wiki_wide_angle_lens", "Wide-angle lens", ["wide-angle", "perspective", "distortion"]),
    ("wiki_telephoto_lens", "Telephoto lens", ["telephoto", "compression", "perspective"]),
    ("wiki_composition_visual_arts", "Composition (visual arts)", ["composition", "balance"]),
    ("wiki_vanishing_point", "Vanishing point", ["vanishing", "perspective", "converge"]),
    ("wiki_high_key_lighting", "High-key lighting", ["high-key", "bright", "shadow"]),
    ("wiki_low_key_lighting", "Low-key lighting", ["low-key", "shadow", "contrast"]),
    ("wiki_exposure_photography", "Exposure (photography)", ["exposure", "dynamic range"]),
    ("wiki_sunrise_equation", "Sunrise equation", ["elevation", "azimuth", "solar"]),
    ("wiki_exif", "Exif", ["FocalLength", "FocalLengthIn35mmFilm"]),
    ("wiki_neutral_density_filter", "Neutral-density filter", ["neutral density", "long exposure"]),
    ("wiki_motion_blur", "Motion blur", ["motion blur", "shutter"]),
    ("wiki_bokeh", "Bokeh", ["bokeh", "out of focus"]),
    ("wiki_panoramic_photography", "Panoramic photography", ["panorama", "stitch"]),
    ("wiki_candid_photography", "Candid photography", ["candid", "unposed"]),
    ("wiki_street_photography", "Street photography", ["street", "candid", "public"]),
    ("wiki_depth_cue", "Depth cue", ["depth cue", "occlusion", "relative size"]),
    ("wiki_horizon_line", "Horizon", ["horizon", "level"]),
    ("wiki_macro_photography", "Macro photography", ["macro", "magnification"]),
    ("wiki_dynamic_range", "Dynamic range", ["dynamic range", "highlights", "shadows"]),
]

PLAIN = [
    ("noaa_solar_calculator", "NOAA Solar Calculator", "https://gml.noaa.gov/grad/solcalc/",
     ["solar", "azimuth", "elevation", "sunrise"]),
    ("arxiv_aesbench", "AesBench: An Expert Benchmark for Multimodal Large Language Models on Image Aesthetics Perception",
     "https://arxiv.org/abs/2401.08276", ["pairwise", "aesthetics", "expert"]),
]


def strip_html(text: str) -> str:
    text = re.sub(r"(?is)<script.*?</script>", " ", text)
    text = re.sub(r"(?is)<style.*?</style>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = text.replace("&nbsp;", " ").replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    return re.sub(r"s+", " ", text).strip()


def pick_excerpt(text: str, keywords: list[str], limit: int = 300) -> str:
    low = text.lower()
    for kw in keywords:
        idx = low.find(kw.lower())
        if idx >= 0:
            start = max(0, idx - 120)
            return text[start:start + limit].strip()
    return text[:limit].strip()


def fetch_wiki(session: requests.Session, title: str) -> dict | None:
    api = "https://en.wikipedia.org/w/api.php"
    params = {
        "action": "query", "format": "json", "prop": "extracts|revisions",
        "explaintext": 1, "exsectionformat": "plain", "rvprop": "ids|timestamp",
        "titles": title, "redirects": 1,
    }
    resp = session.get(api, params=params, timeout=30)
    resp.raise_for_status()
    pages = resp.json().get("query", {}).get("pages", {})
    for _, page in pages.items():
        if "missing" in page:
            return None
        text = page.get("extract", "")
        revs = page.get("revisions") or [{}]
        return {
            "title": page.get("title", title),
            "pageid": page.get("pageid"),
            "revid": revs[0].get("revid"),
            "rev_timestamp": revs[0].get("timestamp"),
            "text": text,
        }
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="只抓取 id 前缀匹配项")
    args = ap.parse_args()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    session = requests.Session()
    session.headers.update({"User-Agent": UA})

    existing = {}
    if MANIFEST.exists():
        existing = {s["id"]: s for s in json.loads(MANIFEST.read_text(encoding="utf-8"))["sources"]}

    records = []
    for sid, title, keywords in WIKI:
        if args.only and not sid.startswith(args.only):
            continue
        rec = existing.get(sid, {})
        try:
            data = fetch_wiki(session, title)
        except Exception as exc:  # noqa: BLE001
            records.append({"id": sid, "kind": "wikipedia", "title": title, "status": "FETCH-FAILED",
                            "error": repr(exc)[:200]})
            print(f"[FAIL] {sid}: {exc}")
            time.sleep(1.0)
            continue
        if data is None:
            records.append({"id": sid, "kind": "wikipedia", "title": title, "status": "MISSING"})
            print(f"[MISS] {sid}: {title}")
            time.sleep(1.0)
            continue
        text = data["text"]
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        records.append({
            "id": sid,
            "kind": "wikipedia",
            "title": data["title"],
            "url": "https://en.wikipedia.org/wiki/" + data["title"].replace(" ", "_"),
            "revid": data["revid"],
            "rev_timestamp": data["rev_timestamp"],
            "license": "CC BY-SA 4.0 (Wikipedia text)",
            "accessed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "text_chars": len(text),
            "text_sha256": digest,
            "excerpt": pick_excerpt(text, keywords),
            "status": "VERIFIED",
        })
        print(f"[OK]   {sid}: {len(text)} chars rev={data['revid']}")
        time.sleep(1.0)

    for sid, title, url, keywords in PLAIN:
        if args.only and not sid.startswith(args.only):
            continue
        try:
            resp = session.get(url, timeout=30)
            resp.raise_for_status()
            text = strip_html(resp.text)
        except Exception as exc:  # noqa: BLE001
            records.append({"id": sid, "kind": "web", "title": title, "url": url,
                            "status": "FETCH-FAILED", "error": repr(exc)[:200]})
            print(f"[FAIL] {sid}: {exc}")
            continue
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        records.append({
            "id": sid, "kind": "web", "title": title, "url": url,
            "license": "见原页面条款；仅记录摘录用于引用核对",
            "accessed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "text_chars": len(text), "text_sha256": digest,
            "excerpt": pick_excerpt(text, keywords),
            "status": "VERIFIED",
        })
        print(f"[OK]   {sid}: {len(text)} chars")

    # 合并：未在本次抓取中的历史记录保留
    fetched_ids = {r["id"] for r in records}
    merged = records + [r for sid, r in existing.items() if sid not in fetched_ids]
    merged.sort(key=lambda r: r["id"])
    MANIFEST.write_text(json.dumps({"sources": merged}, ensure_ascii=False, indent=2), encoding="utf-8")
    ok = sum(1 for r in records if r.get("status") == "VERIFIED")
    print(f"done: {ok}/{len(records)} verified -> {MANIFEST}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
