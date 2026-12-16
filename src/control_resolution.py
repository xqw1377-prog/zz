# -*- coding: utf-8 -*-
"""
分辨率混淆对照实验。

问题：模型对裁切打分时，所有候选都被缩放到固定长边 384，因此小裁切被放大、
大裁切被缩小。模型可能仅仅因为"分辨率"而偏好全画幅，而不是因为构图。

对照设计：对每张照片，按确定性公式构造一个 55% 尺寸、居中的小裁切 A（w×h），
再把全画幅整体缩放到完全相同的 w×h 得到 B。B 与 A 像素尺寸完全相同，
但 B 保留了摄影师的完整构图。比较模型对 A、B 的打分：
  - 若 B > A：模型偏好来自构图，而非分辨率；
  - 若 A >= B：该模型的偏好可由分辨率解释，相关结论必须保留。
结果写入 results/control_resolution.json
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.environ.setdefault("TORCH_HOME", os.path.join(ROOT, "models", "torch"))
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models", "hf"))

from PIL import Image  # noqa: E402

from common import crop_box, load_image  # noqa: E402
from models import ModelScorer  # noqa: E402

SCALE = 0.55


def main():
    cur = json.load(open(os.path.join(ROOT, "samples", "curation.json"), encoding="utf-8"))
    exclude = {e["index"] for e in cur["pos_exclude"]}
    recs = json.load(open(os.path.join(ROOT, "samples", "manifest_pos.json"), encoding="utf-8"))

    scorer = ModelScorer(["topiq_nr", "musiq-ava", "laion_aes"], threads=6)
    out = []
    for i, rec in enumerate(recs):
        if i in exclude:
            continue
        im, info = load_image(os.path.join(ROOT, "samples", rec["file"]))
        W, H = im.size
        w = int(round(W * SCALE))
        h = int(round(H * SCALE))
        x1 = (W - w) // 2
        y1 = (H - h) // 2
        box = [x1, y1, x1 + w, y1 + h]

        A = crop_box(im, box)
        B = im.resize((w, h), Image.LANCZOS)
        sA, tA, eA, szA = scorer.score(A)
        sB, tB, eB, szB = scorer.score(B)
        row = {"photo_index": i, "title": rec["title"],
               "crop_box": box, "crop_wh": [w, h], "model_input_hw": szA,
               "A_crop_scores": sA, "B_fullframe_same_res_scores": sB,
               "errors": {**eA, **eB}}
        row["B_minus_A"] = {k: round(sB[k] - sA[k], 6) for k in sA if k in sB}
        out.append(row)
        print(json.dumps(row["B_minus_A"], ensure_ascii=False), flush=True)

    agg = {}
    for k in ("topiq_nr", "musiq-ava", "laion_aes"):
        v = [r["B_minus_A"][k] for r in out if k in r.get("B_minus_A", {})]
        if not v:
            continue
        agg[k] = {
            "n": len(v),
            "mean_B_minus_A": round(sum(v) / len(v), 6),
            "min": round(min(v), 6),
            "max": round(max(v), 6),
            "frac_B_higher": round(sum(1 for x in v if x > 0) / float(len(v)), 4),
        }
    payload = {"design": "A = 55% 尺寸居中裁切；B = 全画幅缩放到与 A 完全相同的像素尺寸",
               "rows": out, "aggregate": agg}
    with open(os.path.join(ROOT, "results", "control_resolution.json"), "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    print(json.dumps(agg, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
