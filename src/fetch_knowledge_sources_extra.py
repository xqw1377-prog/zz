# -*- coding: utf-8 -*-
"""补充与修正知识库来源：替换被重定向到无关条目的来源，补齐摄影用光/构图条目。

只记录可核验信息；摘录定位失败时标记 excerpt_quality=none，不允许据此写知识条目。
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "knowledge" / "sources.json"
UA = "zhenzhen-rd/0.2 (research; contact: rd@zhenzhen.local)"

# id -> (维基标题, 关键词)
WIKI = [
    ("wiki_three_point_lighting", "Three-point lighting", ["key light", "fill light", "back light"]),
    ("wiki_color_temperature", "Color temperature", ["color temperature", "kelvin"]),
    ("wiki_white_balance", "White balance", ["white balance", "color cast"]),
    ("wiki_negative_space", "Negative space", ["negative space", "empty"]),
    ("wiki_leading_lines", "Leading lines", ["leading lines", "eye"]),
    ("wiki_figure_ground", "Figure-ground perception", ["figure", "ground", "separation"]),
    ("wiki_symmetry", "Symmetry", ["symmetry", "mirror"]),
    ("wiki_golden_ratio", "Golden ratio", ["golden ratio", "phi"]),
    ("wiki_headroom", "Headroom (cinematography)", ["headroom", "above the head"]),
    ("wiki_rim_light", "Rim light", ["rim light", "edge"]),
    ("wiki_flash_photography", "Flash photography", ["flash", "fill flash"]),
    ("wiki_rule_of_odds", "Rule of odds", ["odd number", "rule of odds"]),
]

# 需要替换的坏来源 id -> 原因
DROP = {"wiki_backlighting": "重定向到液晶背光条目，与摄影用光无关"}


def fetch_wiki(session: requests.Session, title: str) -> dict | None:
    params = {
        "action": "query", "format": "json", "prop": "extracts|revisions",
        "explaintext": 1, "exsectionformat": "plain", "rvprop": "ids|timestamp",
        "titles": title, "redirects": 1,
    }
    resp = session.get("https://en.wikipedia.org/w/api.php", params=params, timeout=30)
    resp.raise_for_status()
    for _, page in resp.json().get("query", {}).get("pages", {}).items():
        if "missing" in page:
            return None
        revs = page.get("revisions") or [{}]
        return {"title": page.get("title", title), "pageid": page.get("pageid"),
                "revid": revs[0].get("revid"), "rev_timestamp": revs[0].get("timestamp"),
                "text": page.get("extract", "")}
    return None


def pick_excerpt(text: str, keywords: list[str], limit: int = 300) -> tuple[str, str]:
    low = text.lower()
    for kw in keywords:
        idx = low.find(kw.lower())
        if idx >= 0:
            start = max(0, idx - 120)
            return text[start:start + limit].strip(), "keyword"
    return "", "none"


def arxiv_abstract(session: requests.Session, aid: str) -> tuple[str, str]:
    resp = session.get("http://export.arxiv.org/api/query?id_list=%s" % aid, timeout=30)
    resp.raise_for_status()
    m = re.search(r"(?s)<summary>(.*?)</summary>", resp.text)
    if not m:
        return "", "none"
    return re.sub(r"\s+", " ", m.group(1)).strip(), "abstract"


def main() -> int:
    session = requests.Session()
    session.headers.update({"User-Agent": UA})
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    by_id = {s["id"]: s for s in manifest["sources"]}

    for sid, reason in DROP.items():
        if sid in by_id:
            by_id[sid]["status"] = "REJECTED"
            by_id[sid]["reject_reason"] = reason
            by_id[sid]["excerpt_quality"] = "none"
            print("[DROP] %s: %s" % (sid, reason))

    for sid, title, keywords in WIKI:
        try:
            data = fetch_wiki(session, title)
        except Exception as exc:  # noqa: BLE001
            print("[FAIL] %s: %s" % (sid, exc))
            continue
        if data is None:
            print("[MISS] %s (%s)" % (sid, title))
            continue
        text = data["text"]
        excerpt, quality = pick_excerpt(text, keywords)
        by_id[sid] = {
            "id": sid, "kind": "wikipedia", "title": data["title"],
            "url": "https://en.wikipedia.org/wiki/" + data["title"].replace(" ", "_"),
            "revid": data["revid"], "rev_timestamp": data["rev_timestamp"],
            "license": "CC BY-SA 4.0 (Wikipedia text)",
            "accessed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "text_chars": len(text),
            "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "excerpt": excerpt, "excerpt_quality": quality, "status": "VERIFIED",
        }
        print("[OK]   %s -> %s (%d chars, excerpt=%s)" % (sid, data["title"], len(text), quality))
        time.sleep(1.0)

    # arXiv 摘要用官方 API 重新提取
    try:
        abstract, q = arxiv_abstract(session, "2401.08276")
        if abstract:
            rec = by_id.get("arxiv_aesbench", {})
            rec.update({
                "excerpt": abstract[:600], "excerpt_quality": "abstract",
                "text_sha256": hashlib.sha256(abstract.encode("utf-8")).hexdigest(),
                "accessed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "url": "https://arxiv.org/abs/2401.08276",
                "license": "arXiv 摘要，按其许可条款引用",
                "status": "VERIFIED",
            })
            by_id["arxiv_aesbench"] = rec
            print("[OK]   arxiv_aesbench abstract %d chars" % len(abstract))
    except Exception as exc:  # noqa: BLE001
        print("[FAIL] arxiv: %s" % exc)

    rec = by_id.get("noaa_solar_calculator")
    if rec:
        rec["excerpt_quality"] = "none"
        rec["note"] = "页面主体为交互式脚本，未提取到可引用正文；仅作为工具出处引用，不作为知识陈述依据"

    out = sorted(by_id.values(), key=lambda s: s["id"])
    MANIFEST.write_text(json.dumps({"sources": out}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("total sources: %d" % len(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
