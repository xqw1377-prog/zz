# -*- coding: utf-8 -*-
"""线程数对 CPU 推理耗时的影响基准（6 物理核 / 12 逻辑核）。"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.environ.setdefault("TORCH_HOME", os.path.join(ROOT, "models", "torch"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models", "hf"))

import torch  # noqa: E402
import pyiqa  # noqa: E402
from PIL import Image  # noqa: E402

from common import to_tensor  # noqa: E402

img = Image.open(os.path.join(ROOT, "samples", "pos", "Marmolada_Italy.jpg")).convert("RGB")
t, _ = to_tensor(img, 384)

for threads in (12, 6, 4):
    torch.set_num_threads(threads)
    line = {"threads": threads}
    for name in ("topiq_nr", "musiq-ava", "laion_aes"):
        m = pyiqa.create_metric(name, device=torch.device("cpu"))
        with torch.no_grad():
            m(t)
        ts = []
        for _ in range(3):
            t0 = time.time()
            with torch.no_grad():
                m(t)
            ts.append(time.time() - t0)
        line[name] = [round(x, 3) for x in ts]
        del m
    print(line, flush=True)
