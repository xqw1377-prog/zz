"""ZZ-P2-003 任务A：README/LICENSE/依赖与 HuggingFace 卡片核验（不依赖 GitHub API 配额）。

用法:
    python scripts/fetch_readme_audit.py --out work/audit/readme_audit.json

只做只读 HTTP GET；不产生模型推理，不调用收费接口。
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

REPOS = [
    ("lijayuTnT/ShutterMuse", "main"),
    ("songrise/Before-the-Shutter", "main"),
    ("vivoCameraResearch/PPC-Official", "main"),
    ("zhiyuanyou/PhotoFramer-Code", "main"),
    ("zhiyuanyou/PhotoFramer-Assessment", "main"),
    ("zhiyuanyou/photoframer", "main"),
    ("yzc-ippl/PortraitBench", "main"),
    ("anonymous1-submission/ViewRec3D", "main"),
    ("czhang2026/ViewRec3D", "main"),
    ("alanspike/personalizedImageAesthetics", "master"),
    ("RandomAnass/personalizedImageAesthetics", "master"),
    ("yytang25/PortraitCraft", "main"),
    ("Visionary-Laboratory/PhotoFlow", "main"),
    ("image0202/PCARD-dataset", "main"),
    ("MoYvSu/SmartCrop", "main"),
]

LICENSE_NAMES = ["LICENSE", "LICENSE.md", "LICENSE.txt", "LICENCE", "COPYING", "LICENSE-MIT", "LICENSE-APACHE"]
DEP_NAMES = ["requirements.txt", "environment.yml", "environment.yaml", "setup.py", "pyproject.toml"]

KEYWORDS = [
    "license", "licence", "apache", "mit license", "gpl", "cc-by", "cc by", "non-commercial",
    "research purpose only", "research use only", "commercial", "permission",
    "weight", "checkpoint", "pretrain", "huggingface", "dataset", "download",
    "gpu", "cuda", "vram", "memory", "requirement", "install", "inference", "demo",
    "gradio", "python", "torch",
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


def raw(repo, branch, name):
    url = "https://raw.githubusercontent.com/%s/%s/%s" % (repo, branch, name)
    status, body = get(url)
    return {"url": url, "status": status, "text": body.decode("utf-8", "replace")}


def keyword_hits(text, limit_per_kw=1, width=110):
    low = text.lower()
    hits = []
    for kw in KEYWORDS:
        m = re.search(re.escape(kw), low)
        if m:
            s = max(0, m.start() - 90)
            hits.append({"kw": kw, "ctx": text[s:m.end() + width].replace("\n", " ").strip()[:240]})
    return hits


def audit_repo(repo, branch):
    rec = {"repo": repo, "branch": branch}
    readme = None
    for name in ("README.md", "readme.md", "README.MD", "README"):
        r = raw(repo, branch, name)
        if r["status"] == 200 and r["text"].strip():
            readme = r
            break
    if readme is None and branch == "main":
        return audit_repo(repo, "master")
    if readme is None:
        rec["readme"] = None
        return rec
    text = readme["text"]
    rec["readme"] = {
        "url": readme["url"],
        "bytes": len(text),
        "head": text[:900],
        "keyword_hits": keyword_hits(text),
        "links": sorted(set(re.findall(r"https?://[^\s)\]\"<>]+", text)))[:40],
    }
    lic = []
    for name in LICENSE_NAMES:
        r = raw(repo, branch, name)
        if r["status"] == 200 and r["text"].strip():
            head = r["text"][:300].replace("\n", " ")
            lic.append({"name": name, "url": r["url"], "head": head})
    rec["license_files"] = lic
    deps = []
    for name in DEP_NAMES:
        r = raw(repo, branch, name)
        if r["status"] == 200 and r["text"].strip():
            deps.append({"name": name, "url": r["url"], "head": r["text"][:500]})
    rec["dependency_files"] = deps
    return rec


HF_SEARCHES = [
    ("models", "ShutterMuse"),
    ("datasets", "ShutterMuse"),
    ("datasets", "CaptureGuide"),
    ("models", "Venus aesthetic"),
    ("datasets", "PARA aesthetics"),
    ("datasets", "FLICKR-AES"),
    ("datasets", "REAL-CUR"),
    ("datasets", "aesthetic guidance"),
    ("datasets", "composition guidance"),
    ("models", "aesthetic cropping"),
]


def hf_search(kind, q):
    url = "https://huggingface.co/api/%s?search=%s&limit=8" % (kind, urllib.parse.quote(q))
    status, body = get(url)
    out = {"kind": kind, "query": q, "status": status, "items": []}
    if status == 200:
        try:
            data = json.loads(body.decode("utf-8", "replace"))
            for it in data[:8]:
                out["items"].append({
                    "id": it.get("id"),
                    "downloads": it.get("downloads"),
                    "likes": it.get("likes"),
                    "lastModified": it.get("lastModified"),
                    "tags": [t for t in (it.get("tags") or []) if t.startswith("license:") or t.startswith("arxiv:")],
                    "gated": it.get("gated"),
                    "private": it.get("private"),
                })
        except Exception as exc:  # noqa: BLE001
            out["error"] = repr(exc)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    result = {"generated_by": "scripts/fetch_readme_audit.py",
              "note": "只读 HTTP GET；raw.githubusercontent 与 HuggingFace 公共 API；无模型推理",
              "repos": [], "hf_searches": []}
    for repo, branch in REPOS:
        try:
            rec = audit_repo(repo, branch)
        except RecursionError:
            rec = {"repo": repo, "branch": branch, "readme": None, "error": "branch fallback loop"}
        result["repos"].append(rec)
        lic = [x["name"] for x in rec.get("license_files", [])]
        print("[repo] %-42s readme=%s lic=%s deps=%s" % (
            repo, bool(rec.get("readme")), lic,
            [d["name"] for d in rec.get("dependency_files", [])]), file=sys.stderr)
        time.sleep(0.3)
    for kind, q in HF_SEARCHES:
        rec = hf_search(kind, q)
        result["hf_searches"].append(rec)
        print("[hf] %-8s %-24s n=%d" % (kind, q, len(rec["items"])), file=sys.stderr)
        time.sleep(0.3)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=2)
    print("written:", args.out, file=sys.stderr)


if __name__ == "__main__":
    main()
