# -*- coding: utf-8 -*-
"""
输入尺寸对 CPU 耗时与得分的影响测试。
pyiqa 默认按原图分辨率推理，本机 CPU 上极慢；本脚本显式把输入缩放到固定长边后计时，
并比较不同长边下得分是否稳定（得分稳定性决定裁切排序实验能否使用该模型）。
结果写入 logs/smoke_resized.jsonl
"""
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
from PIL import Image

torch.set_num_threads(12)
proc = psutil.Process()
LOG = os.path.join(ROOT, "logs", "smoke_resized.jsonl")
os.makedirs(os.path.dirname(LOG), exist_ok=True)


def log(rec):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps(rec, ensure_ascii=False))


def load_tensor(path, long_side):
    im = Image.open(path).convert("RGB")
    w, h = im.size
    s = long_side / max(w, h)
    im = im.resize((max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)
    t = torch.from_numpy(__import__("numpy").asarray(im)).permute(2, 0, 1).float() / 255.0
    return t.unsqueeze(0), im.size


img = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "samples", "pos", "Marmolada_Italy.jpg")
log({"event": "image", "path": img})

METRICS = ["topiq_nr", "musiq", "musiq-ava", "musiq-spaq", "nima", "nima-koniq",
           "clipiqa", "laion_aes", "hyperiqa", "maniqa"]
SIZES = [224, 384, 512]

for name in METRICS:
    try:
        m = pyiqa.create_metric(name, device=torch.device("cpu"))
    except Exception as e:  # noqa: BLE001
        log({"event": "metric", "metric": name, "status": "load_fail",
             "error": "%s: %s" % (type(e).__name__, str(e)[:200])})
        continue
    for L in SIZES:
        rec = {"event": "metric", "metric": name, "long_side": L, "lower_better": bool(m.lower_better)}
        try:
            t, sz = load_tensor(img, L)
            rec["input_hw"] = list(sz)
            with torch.no_grad():
                m(t)  # warm
            t0 = time.time()
            with torch.no_grad():
                s = m(t)
            rec["warm_infer_s"] = round(time.time() - t0, 3)
            rec["score"] = round(float(s.flatten()[0]), 5)
            rec["rss_mb"] = round(proc.memory_info().rss / 1e6, 1)
            rec["status"] = "ok"
        except Exception as e:  # noqa: BLE001
            rec["status"] = "fail"
            rec["error"] = "%s: %s" % (type(e).__name__, str(e)[:200])
        log(rec)
