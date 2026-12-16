# -*- coding: utf-8 -*-
"""
从已保存的实验记录重新渲染候选框可视化（不重新做模型推理）。

每张图绘制：白色=摄影师原始全画幅；黄色=规则基线 top-1；
青色=TOPIQ-NR top-1；品红=MUSIQ-AVA top-1；绿色=LAION-AES top-1。
输出：results/visuals/<tag>_<photo_index>.jpg
"""
import argparse
import json
import os
import sys
from collections import defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from PIL import Image, ImageDraw  # noqa: E402

from common import load_image  # noqa: E402

COLORS = {"full": (255, 255, 255), "rule": (255, 200, 0),
          "topiq_nr": (0, 200, 255), "musiq-ava": (255, 80, 200), "laion_aes": (80, 255, 120)}
MODELS = ["topiq_nr", "musiq-ava", "laion_aes"]


def draw(im, boxes, out_path, long_side=1024):
    W, H = im.size
    s = long_side / float(max(W, H))
    vis = im.resize((max(1, round(W * s)), max(1, round(H * s))), Image.LANCZOS)
    d = ImageDraw.Draw(vis)
    for label, box, color in boxes:
        x1, y1, x2, y2 = box
        d.rectangle([x1 * s, y1 * s, x2 * s - 1, y2 * s - 1], outline=color, width=4)
        d.text((x1 * s + 6, y1 * s + 6), label, fill=color)
    vis.save(out_path, quality=90)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", default="results/crops_pos_records.jsonl")
    ap.add_argument("--tag", default="crops_pos")
    args = ap.parse_args()

    rows = [json.loads(l) for l in open(os.path.join(ROOT, args.records), encoding="utf-8")]
    by_photo = defaultdict(list)
    for r in rows:
        by_photo[r["photo_index"]].append(r)

    out_dir = os.path.join(ROOT, "results", "visuals")
    os.makedirs(out_dir, exist_ok=True)
    n = 0
    for pid, rs in sorted(by_photo.items()):
        rs = sorted(rs, key=lambda r: r["cand_id"])
        im, _ = load_image(os.path.join(ROOT, "samples", rs[0]["photo_file"]))
        boxes = [("full", rs[0]["box"], COLORS["full"])]
        best_rule = max(rs, key=lambda r: r["features"]["rule_score"])
        boxes.append(("rule#%d" % best_rule["cand_id"], best_rule["box"], COLORS["rule"]))
        for m in MODELS:
            avail = [r for r in rs if m in r["scores"]]
            if not avail:
                continue
            best = max(avail, key=lambda r: r["scores"][m])
            boxes.append(("%s#%d" % (m, best["cand_id"]), best["box"], COLORS[m]))
        draw(im, boxes, os.path.join(out_dir, "%s_%02d.jpg" % (args.tag, pid)))
        n += 1
    print("rendered %d visuals -> %s" % (n, out_dir))


if __name__ == "__main__":
    main()
