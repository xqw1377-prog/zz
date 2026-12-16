# -*- coding: utf-8 -*-
"""模型冒烟测试：pyiqa 可用指标、权重下载、CPU 冷/热耗时、得分。结果写入 logs/smoke_models.jsonl"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("TORCH_HOME", os.path.join(ROOT, "models", "torch"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models", "hf"))

import psutil
import torch
import pyiqa

torch.set_num_threads(12)
proc = psutil.Process()
LOG = os.path.join(ROOT, "logs", "smoke_models.jsonl")
os.makedirs(os.path.dirname(LOG), exist_ok=True)


def log(rec):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps(rec, ensure_ascii=False))


log({"event": "env", "torch": torch.__version__, "cuda": torch.cuda.is_available(),
     "threads": torch.get_num_threads(), "pyiqa": getattr(pyiqa, "__version__", "unknown"),
     "rss_mb": round(proc.memory_info().rss / 1e6, 1)})

names = pyiqa.list_models()
log({"event": "metric_count", "total": len(names),
     "relevant": [n for n in names if any(k in n.lower() for k in
                  ("topiq", "musiq", "nima", "clipiqa", "hyperiqa", "maniqa", "aes", "qalign"))]})

img = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "samples", "pos", "Marmolada_Italy.jpg")
log({"event": "image", "path": img})

for name in ["topiq_nr", "musiq", "musiq-koniq", "musiq-ava", "nima", "clipiqa"]:
    if name not in names:
        log({"event": "skip", "metric": name, "reason": "not in pyiqa.list_models()"})
        continue
    rec = {"event": "metric", "metric": name}
    try:
        t0 = time.time()
        m = pyiqa.create_metric(name, device=torch.device("cpu"))
        rec["load_s"] = round(time.time() - t0, 2)
        rec["lower_better"] = bool(m.lower_better)
        t1 = time.time()
        with torch.no_grad():
            s = m(img)
        rec["cold_infer_s"] = round(time.time() - t1, 2)
        t2 = time.time()
        with torch.no_grad():
            s2 = m(img)
        rec["warm_infer_s"] = round(time.time() - t2, 2)
        rec["score"] = round(float(s.flatten()[0]), 5)
        rec["score_repeat"] = round(float(s2.flatten()[0]), 5)
        rec["rss_mb"] = round(proc.memory_info().rss / 1e6, 1)
        rec["status"] = "ok"
    except Exception as e:  # noqa: BLE001
        rec["status"] = "fail"
        rec["error"] = "%s: %s" % (type(e).__name__, str(e)[:300])
    log(rec)
