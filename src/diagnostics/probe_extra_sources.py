import json, re, urllib.request, urllib.error
UA = {"User-Agent": "zz-p2-003-audit/0.1"}
def get(u):
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=UA), timeout=30) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, ""
    except Exception as e:
        return None, repr(e)
out = {}
for mid in ("Qwen/Qwen-VL-Chat",):
    st, txt = get("https://huggingface.co/%s/raw/main/README.md" % mid)
    hits = []
    low = txt.lower()
    for kw in ("license", "tongyi", "commercial", "agreement", "contact"):
        for m in re.finditer(kw, low):
            s = max(0, m.start() - 120)
            hits.append({"kw": kw, "ctx": txt[s:m.end() + 200].replace("\n", " ")[:320]})
            break
    out[mid] = {"status": st, "bytes": len(txt), "head": txt[:500].replace("\n", " "), "hits": hits}
print(json.dumps(out, ensure_ascii=False, indent=1))
