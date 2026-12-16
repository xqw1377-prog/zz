# -*- coding: utf-8 -*-
"""用 Keras 3 重建 NIMA-MobileNet 并加载仓库自带的 hdf5 权重，对比 SavedModel 路径耗时。"""
import os
import time

import numpy as np
import tensorflow as tf
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
W = os.path.join(ROOT, "models", "nima_volflow", "models", "MobileNet",
                 "weights_mobilenet_aesthetic_0.07.hdf5")
SRC = os.path.join(ROOT, "samples", "pos", "Marmolada_Italy.jpg")

tf.config.threading.set_intra_op_parallelism_threads(6)
tf.config.threading.set_inter_op_parallelism_threads(2)

import keras  # noqa: E402

print("keras", keras.__version__)
base = keras.applications.mobilenet.MobileNet(input_shape=(224, 224, 3), weights=None,
                                              include_top=False, pooling="avg")
x = keras.layers.Dense(units=10, activation="softmax")(base.output)
model = keras.Model(base.inputs, x)

t0 = time.time()
model.load_weights(W)
print("load_weights_s %.2f" % (time.time() - t0))


def prep(path, size=224):
    im = Image.open(path).convert("RGB").resize((size, size), Image.LANCZOS)
    a = np.asarray(im, dtype=np.float32) / 127.5 - 1.0
    return a[None, ...]


x = prep(SRC)
for i in range(4):
    t1 = time.time()
    p = model.predict(x, verbose=0)
    s = float(np.sum(p[0] * np.arange(1, 11)))
    print("run%d %.3fs aesthetic=%.4f" % (i, time.time() - t1, s))
