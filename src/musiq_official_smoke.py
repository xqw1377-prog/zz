# -*- coding: utf-8 -*-
"""
官方 MUSIQ（google-research，Apache-2.0）推理冒烟测试。
与 pyiqa 的 musiq-ava 使用同一份 AVA 权重，用于验证不依赖非商业工具链的可行路径。
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "models", "musiq_official"))

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

import musiq.model.multiscale_transformer as model_mod  # noqa: E402
import musiq.model.preprocessing as pp_lib  # noqa: E402
from run_predict_image import get_params_and_config, prepare_image, run_model_single_image  # noqa: E402

CKPT = os.path.join(ROOT, "models", "musiq_official", "ava_ckpt.npz")
SRC = os.path.join(ROOT, "samples", "pos", "Marmolada_Italy.jpg")
TMP = os.path.join(ROOT, "results", "tmp")
os.makedirs(TMP, exist_ok=True)

im = Image.open(SRC).convert("RGB")
w, h = im.size
s = 384.0 / max(w, h)
im2 = im.resize((round(w * s), round(h * s)), Image.LANCZOS)
p = os.path.join(TMP, "smoke_384.jpg")
im2.save(p, quality=95)
print("input", im2.size, p)

t0 = time.time()
model_config, pp_config, params = get_params_and_config(CKPT)
print("load_s %.2f" % (time.time() - t0))

for i in range(3):
    t1 = time.time()
    score = run_model_single_image(model_config, 10, pp_config, params, p)
    print("run%d %.2fs score=%s" % (i, time.time() - t1, float(score)))
