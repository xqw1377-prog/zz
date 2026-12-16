# -*- coding: utf-8 -*-
"""
用 Apache-2.0 的 NIMA-MobileNet（volflow/image-quality-assessment，AVA 训练美学分支）
对与主实验完全相同的候选裁切打分。

候选框直接读取 results/crops_pos_records.jsonl，保证与主实验逐个候选对齐。
输入按该模型原生要求缩放为 224x224（不保持宽高比）。
支持断点续跑：已打分的 (photo_index, cand_id) 会跳过。
输出：results/nima_apache_records.jsonl，日志：logs/nima_apache_run.jsonl
"""
import json
import os
import sys
import time
from collections import defaultdict

import numpy as np
import tensorflow as tf
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

tf.config.threading.set_intra_op_parallelism_threads(6)
tf.config.threading.set_inter_op_parallelism_threads(2)

import keras  # noqa: E402

WEIGHTS = os.path.join(ROOT, "models", "nima_volflow", "models", "MobileNet",
                       "weights_mobilenet_aesthetic_0.07.hdf5")
REC = os.path.join(ROOT, "results", "crops_pos_records.jsonl")
OUT = os.path.join(ROOT, "results", "nima_apache_records.jsonl")
LOG = os.path.join(ROOT, "logs", "nima_apache_run.jsonl")


def log(rec):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(json.dumps(rec, ensure_ascii=False), flush=True)


def main():
    rows = [json.loads(l) for l in open(REC, encoding="utf-8")]
    by_photo = defaultdict(list)
    for r in rows:
        by_photo[r["photo_index"]].append(r)

    done = set()
    if os.path.exists(OUT):
        for l in open(OUT, encoding="utf-8"):
            d = json.loads(l)
            done.add((d["photo_index"], d["cand_id"]))

    base = keras.applications.mobilenet.MobileNet(input_shape=(224, 224, 3), weights=None,
                                                  include_top=False, pooling="avg")
    x = keras.layers.Dense(units=10, activation="softmax")(base.output)
    model = keras.Model(base.inputs, x)
    t0 = time.time()
    model.load_weights(WEIGHTS)
    log({"event": "model_loaded", "weights": os.path.basename(WEIGHTS),
         "load_s": round(time.time() - t0, 2), "tf": tf.__version__, "keras": keras.__version__})

    total = sum(len(v) for v in by_photo.values())
    log({"event": "start", "photos": len(by_photo), "candidates": total, "already_done": len(done)})

    t_all = time.time()
    n_done = 0
    for pid in sorted(by_photo):
        rs = sorted(by_photo[pid], key=lambda r: r["cand_id"])
        p = os.path.join(ROOT, "samples", rs[0]["photo_file"])
        im = Image.open(p).convert("RGB")
        t_photo = time.time()
        wrote = 0
        for r in rs:
            key = (pid, r["cand_id"])
            if key in done:
                continue
            x1, y1, x2, y2 = r["box"]
            crop = im.crop((x1, y1, x2, y2)).resize((224, 224), Image.LANCZOS)
            arr = np.asarray(crop, dtype=np.float32) / 127.5 - 1.0
            t1 = time.time()
            pred = model.predict(arr[None, ...], verbose=0)
            dt = time.time() - t1
            score = float(np.sum(pred[0] * np.arange(1, 11)))
            with open(OUT, "a", encoding="utf-8") as f:
                f.write(json.dumps({"photo_index": pid, "cand_id": r["cand_id"],
                                    "box": r["box"], "score": round(score, 6),
                                    "infer_s": round(dt, 4)}, ensure_ascii=False) + "\n")
            wrote += 1
            n_done += 1
        log({"event": "photo_done", "photo_index": pid, "scored": wrote,
             "wall_s": round(time.time() - t_photo, 2),
             "total_scored": n_done,
             "elapsed_s": round(time.time() - t_all, 1)})

    log({"event": "finished", "scored": n_done, "total_wall_s": round(time.time() - t_all, 1)})


if __name__ == "__main__":
    main()
