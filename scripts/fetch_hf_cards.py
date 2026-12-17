"""ZZ-P2-003 任务A：HuggingFace 模型/数据集卡片许可条款核验。

用法:
    python scripts/fetch_hf_cards.py --out work/audit/hf_cards.json

只做只读 HTTP GET；不下载任何权重或数据文件；不产生模型推理。
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request

UA = {"User-Agent": "zz-p2-003-audit/0.1 (research; no-auth)"}

ITEMS = [
    ("models", "ShutterMuse/ShutterMuse"),
    ("datasets", "ShutterMuse/CaptureGuide-Bench"),
    ("models", "prithivMLmods/ShutterMuse-GGUF"),
    ("models", "zhiyuanyou/PhotoFramer-preview"),
    ("datasets", "zhiyuanyou/Datasets-PhotoFramer"),
    ("models", "zhiyuanyou/Qwen2.5-VL-7B-GRPO-Composition-Score-Class"),
    ("datasets", "zhiyuanyou/Datasets-PhotoFramer-Assessment"),
    ("datasets", "anonymous-12314/ViewRecDB-100K"),
    ("datasets", "sjijs/VPhotoBench"),
    ("datasets", "zijielou/PortraitCraft"),
    ("models", "yytang225/PortraitCraft"),
]

LICENSE_PATTERNS = [
    "license", "licence", "cc-by", "cc by", "non-commercial", "noncommercial",
    "research", "commercial", "agreement", "terms", "permission", "redistribut",
    "academic", "attribution",
]


def get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, b""
    except Exception:  # noqa: BLE001
        return None, b""


def audit(kind, name):
    api = "https://huggingface.co/api/%s/%s" % (kind, name)
    status, body = get(api)
    rec = {"hf": "%s/%s" % (kind, name), "api": api, "status": status}
    if status == 200:
        try:
            d = json.loads(body.decode("utf-8", "replace"))
            card = d.get("cardData") or {}
            rec.update({
                "id": d.get("id"),
                "card_license": card.get("license"),
                "license_name": card.get("license_name"),
                "license_link": card.get("license_link"),
                "extra_gated_prompt": (card.get("extra_gated_prompt") or "")[:600],
                "tags": d.get("tags"),
                "downloads": d.get("downloads"),
                "likes": d.get("likes"),
                "lastModified": d.get("lastModified"),
                "gated": d.get("gated"),
                "private": d.get("private"),
                "siblings": [s.get("rfilename") for s in (d.get("siblings") or [])][:25],
                "file_count": len(d.get("siblings") or []),
            })
        except Exception as exc:  # noqa: BLE001
            rec["error"] = repr(exc)
    readme_url = "https://huggingface.co/%s/%s/raw/main/README.md" % (kind, name)
    rstatus, rbody = get(readme_url)
    rec["readme_status"] = rstatus
    if rstatus == 200:
        text = rbody.decode("utf-8", "replace")
        rec["readme_bytes"] = len(text)
        low = text.lower()
        hits = []
        for kw in LICENSE_PATTERNS:
            m = re.search(re.escape(kw), low)
            if m:
                s = max(0, m.start() - 100)
                hits.append({"kw": kw, "ctx": text[s:m.end() + 140].replace("\n", " ").strip()[:260]})
        rec["license_hits"] = hits
        rec["readme_head"] = text[:400].replace("\n", " ")
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    out = {"generated_by": "scripts/fetch_hf_cards.py",
           "note": "只读 HTTP GET；未下载权重或数据；无模型推理", "items": []}
    for kind, name in ITEMS:
        rec = audit(kind, name)
        out["items"].append(rec)
        print("[hf] %-58s status=%s lic=%s gated=%s files=%s" % (
            rec["hf"], rec.get("status"), rec.get("card_license"),
            rec.get("gated"), rec.get("file_count")), file=sys.stderr)
        time.sleep(0.4)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print("written:", args.out, file=sys.stderr)


if __name__ == "__main__":
    main()
