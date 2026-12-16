# -*- coding: utf-8 -*-
"""
Apache-2.0 NIMA（volflow/image-quality-assessment）冒烟测试。
加载仓库自带的 TF SavedModel，不依赖 pyiqa，也不依赖旧版 Keras。
"""
import os
import sys
import time

import numpy as np
import tensorflow as tf
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL_DIR = os.path.join(ROOT, "models", "nima_volflow", "contrib", "tf_serving",
                         "tfs_models", "mobilenet_aesthetic")
SRC = os.path.join(ROOT, "samples", "pos", "Marmolada_Italy.jpg")

print("tf", tf.__version__)
t0 = time.time()
loaded = tf.saved_model.load(MODEL_DIR)
print("load_s %.2f" % (time.time() - t0))
print("signatures:", list(loaded.signatures.keys()))
fn = loaded.signatures["image_quality"]
print("inputs:", fn.structured_input_signature)
print("outputs:", fn.structured_outputs)


def prep(path, size=224):
    im = Image.open(path).convert("RGB").resize((size, size), Image.LANCZOS)
    x = np.asarray(im, dtype=np.float32)
    x = x / 127.5 - 1.0
    return tf.convert_to_tensor(x[None, ...])


def score(path):
    x = prep(path)
    out = fn(x)
    key = list(out.keys())[0]
    p = out[key].numpy()[0]
    return float(np.sum(p * np.arange(1, 11)))


for i in range(3):
    t1 = time.time()
    s = score(SRC)
    print("run%d %.2fs aesthetic=%.4f" % (i, time.time() - t1, s))
