"""ZZ-P2-003 任务A：一手来源核验抓取器（GitHub API / HuggingFace API / raw README）。

用法:
    python scripts/fetch_source_audit.py --out work/audit/source_audit.json

只做只读 HTTP GET，不产生任何模型推理，不调用任何收费接口。
未认证 GitHub API 限额 60 次/小时；脚本会在接近限额时停止并记录 unfinished。
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

UA = {"User-Agent": "zz-p2-003-audit/0.1 (research; no-auth)"}


def get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            return {"ok": True, "status": resp.status, "body": body,
                    "remaining": resp.headers.get("X-RateLimit-Remaining"),
                    "content_type": resp.headers.get("Content-Type", "")}
    except urllib.error.HTTPError as exc:
        return {"ok": False, "status": exc.code, "body": exc.read()[:4000],
                "remaining": exc.headers.get("X-RateLimit-Remaining"), "error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "status": None, "body": b"", "remaining": None, "error": repr(exc)}


def jget(url):
    r = get(url)
    out = {"url": url, "status": r["status"], "remaining": r["remaining"]}
    if r["ok"]:
        try:
            out["json"] = json.loads(r["body"].decode("utf-8", "replace"))
        except Exception as exc:  # noqa: BLE001
            out["parse_error"] = repr(exc)
            out["text"] = r["body"].decode("utf-8", "replace")[:600]
    else:
        out["error"] = r.get("error")
        out["text"] = r["body"].decode("utf-8", "replace")[:300]
    return out


def slim_repo(d):
    return {
        "full_name": d.get("full_name"),
        "html_url": d.get("html_url"),
        "description": (d.get("description") or "")[:300],
        "license_spdx": (d.get("license") or {}).get("spdx_id"),
        "license_name": (d.get("license") or {}).get("name"),
        "stars": d.get("stargazers_count"),
        "forks": d.get("forks_count"),
        "created_at": d.get("created_at"),
        "pushed_at": d.get("pushed_at"),
        "size_kb": d.get("size"),
        "default_branch": d.get("default_branch"),
        "archived": d.get("archived"),
        "topics": d.get("topics"),
    }


README_HINTS = [
    "license", "licence", "apache", "mit", "gpl", "cc-by", "cc by", "non-commercial",
    "research purpose only", "commercial", "weights", "checkpoint", "pretrain",
    "dataset", "download", "gpu", "cuda", "vram", "requirements", "python",
    "inference", "demo", "huggingface", "model zoo",
]


def readme_excerpt(owner_repo, branch):
    for name in ("README.md", "readme.md", "README.MD"):
        url = "https://raw.githubusercontent.com/%s/%s/%s" % (owner_repo, branch, name)
        r = get(url)
        if r["ok"]:
            text = r["body"].decode("utf-8", "replace")
            hits = []
            low = text.lower()
            for kw in README_HINTS:
                for m in re.finditer(re.escape(kw), low):
                    s = max(0, m.start() - 90)
                    hits.append({"kw": kw, "ctx": text[s:m.end() + 110].replace("\n", " ")[:220]})
                    break
            return {"url": url, "bytes": len(text), "excerpts": hits}
    return {"url": None, "bytes": 0, "excerpts": []}


def audit_repo(owner_repo):
    meta = jget("https://api.github.com/repos/" + owner_repo)
    rec = {"repo": owner_repo, "api_status": meta["status"],
           "rate_remaining": meta.get("remaining")}
    d = meta.get("json")
    if isinstance(d, dict) and d.get("full_name"):
        rec["meta"] = slim_repo(d)
        rec["readme"] = readme_excerpt(owner_repo, d.get("default_branch") or "main")
        tree = jget("https://api.github.com/repos/%s/contents/" % owner_repo)
        if isinstance(tree.get("json"), list):
            rec["top_level"] = [
                {"name": e.get("name"), "type": e.get("type"), "size": e.get("size")}
                for e in tree["json"][:60]
            ]
        rec["tree_status"] = tree["status"]
        rec["rate_remaining"] = tree.get("remaining") or rec["rate_remaining"]
    else:
        rec["error"] = meta.get("error") or meta.get("text")
    return rec


def audit_hf(kind, name):
    url = "https://huggingface.co/api/%s/%s" % (kind, name)
    r = jget(url)
    out = {"hf": "%s/%s" % (kind, name), "status": r["status"]}
    d = r.get("json")
    if isinstance(d, dict):
        out["id"] = d.get("id")
        out["license"] = d.get("cardData", {}).get("license") if isinstance(d.get("cardData"), dict) else None
        out["tags"] = d.get("tags")
        out["downloads"] = d.get("downloads")
        out["lastModified"] = d.get("lastModified")
        out["private"] = d.get("private")
        out["gated"] = d.get("gated")
        out["siblings"] = [s.get("rfilename") for s in (d.get("siblings") or [])][:40]
    else:
        out["error"] = r.get("error") or r.get("text")
    return out


REPOS = [
    "lijayuTnT/ShutterMuse",
    "songrise/Before-the-Shutter",
    "vivoCameraResearch/PPC-Official",
    "zhiyuanyou/PhotoFramer-Code",
    "zhiyuanyou/PhotoFramer-Assessment",
    "zhiyuanyou/photoframer",
    "yzc-ippl/PortraitBench",
    "anonymous1-submission/ViewRec3D",
    "czhang2026/ViewRec3D",
    "alanspike/personalizedImageAesthetics",
    "RandomAnass/personalizedImageAesthetics",
    "yytang25/PortraitCraft",
]

HF_ITEMS = [
    ("datasets", "zijielou/PortraitCraft"),
    ("models", "yytang225/PortraitCraft"),
]

SEARCHES = [
    "Venus aesthetic guidance cropping",
    "smart point and shoot photography",
    "PhotoFlow virtual photography agent",
    "PARA personalized image aesthetics",
    "GeoComposer photographic composition",
    "aesthetic cropping benchmark",
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--skip-search", action="store_true")
    args = ap.parse_args()

    result = {"generated_by": "scripts/fetch_source_audit.py",
              "note": "只读 HTTP GET；未认证 GitHub API 限额 60/h；未调用任何模型或收费接口",
              "repos": [], "hf": [], "searches": []}

    for full in REPOS:
        rec = audit_repo(full)
        result["repos"].append(rec)
        print("[repo] %-45s status=%s license=%s stars=%s pushed=%s" % (
            full, rec.get("api_status"),
            (rec.get("meta") or {}).get("license_spdx"),
            (rec.get("meta") or {}).get("stars"),
            (rec.get("meta") or {}).get("pushed_at")), file=sys.stderr)
        if rec.get("rate_remaining") == "0":
            result["unfinished"] = "GitHub API 限额耗尽，剩余仓库未核查"
            break
        time.sleep(0.4)

    for kind, name in HF_ITEMS:
        rec = audit_hf(kind, name)
        result["hf"].append(rec)
        print("[hf] %-40s status=%s license=%s" % (
            rec["hf"], rec.get("status"), rec.get("license")), file=sys.stderr)
        time.sleep(0.3)

    if not args.skip_search:
        for q in SEARCHES:
            r = jget("https://api.github.com/search/repositories?q=" +
                     urllib.parse.quote(q) + "&per_page=5&sort=stars")
            d = r.get("json") or {}
            result["searches"].append({
                "query": q, "status": r["status"], "total": d.get("total_count"),
                "items": [slim_repo(x) for x in (d.get("items") or [])],
                "rate_remaining": r.get("remaining"),
            })
            print("[search] %-38s status=%s total=%s" % (q, r["status"], d.get("total_count")),
                  file=sys.stderr)
            time.sleep(2.0)

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("written:", args.out, file=sys.stderr)


if __name__ == "__main__":
    main()
