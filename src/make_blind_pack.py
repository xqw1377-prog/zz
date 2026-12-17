# -*- coding: utf-8 -*-
"""生成独立人工盲测包（任务 E）。

设计：
  - 每个场景把 A/B/C/D 四组选中的候选去重后，随机排序并标注为 P1..Pn；
  - 盲测图只显示 P 编号，不显示组别；
  - 组别与编号的对应关系单独写入 blind_key.json，评价者不得查看；
  - 评价表允许并列最优与“无法判断”。
本脚本只生成材料，不产生任何评价标签；评价状态一律为 HUMAN-EVAL-PENDING。
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SCENES = ROOT / "samples" / "p2" / "scenes.json"
PLANS = ROOT / "results" / "p2" / "plans.jsonl"
PACK = ROOT / "protocol" / "blind_pack"

TILE = (480, 320)
LABEL_H = 34


def load_font(size):
    for name in ("arialbd.ttf", "arial.ttf", "msyhbd.ttc", "msyh.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=20261216)
    args = ap.parse_args()

    scenes = {s["scene_id"]: s for s in json.loads(SCENES.read_text(encoding="utf-8"))["scenes"]}
    plans = [json.loads(l) for l in PLANS.read_text(encoding="utf-8").splitlines() if l.strip()]
    by_scene = {}
    for p in plans:
        by_scene.setdefault(p["scene_id"], {})[p["created_by"]["arm"]] = p["framing"]["selected_candidate_id"]

    PACK.mkdir(parents=True, exist_ok=True)
    font = load_font(26)
    key = []
    form_rows = []
    for sid in sorted(by_scene):
        arms = by_scene[sid]
        if len(arms) < 4:
            continue
        scene = scenes.get(sid)
        if scene is None:
            continue
        options = {}
        for arm, cid in arms.items():
            options.setdefault(cid, []).append(arm)
        cids = sorted(options)
        rng = random.Random(args.seed + int(sid[1:]))
        rng.shuffle(cids)

        n = len(cids)
        cols = 2 if n > 1 else 1
        rows = (n + cols - 1) // cols
        sheet = Image.new("RGB", (cols * TILE[0], rows * (TILE[1] + LABEL_H)), (20, 20, 20))
        d = ImageDraw.Draw(sheet)
        labels = {}
        for i, cid in enumerate(cids):
            r, c = divmod(i, cols)
            x = c * TILE[0]
            y = r * (TILE[1] + LABEL_H)
            label = "P%d" % (i + 1)
            labels[label] = {"candidate_id": cid, "arms": sorted(options[cid])}
            d.text((x + 10, y + 2), label, fill=(255, 220, 60), font=font)
            img = Image.open(ROOT / "samples" / "p2" / "candidates" / sid / (cid + ".jpg"))
            sheet.paste(img.convert("RGB").resize(TILE, Image.LANCZOS), (x, y + LABEL_H))
        out_img = PACK / (sid + ".jpg")
        sheet.save(out_img, quality=92)

        key.append({"scene_id": sid, "image": str(out_img.relative_to(ROOT)).replace("\\", "/"),
                    "options": labels})
        form_rows.append({
            "scene_id": sid,
            "image": str(out_img.relative_to(ROOT)).replace("\\", "/"),
            "options": " ".join(sorted(labels)),
            "best_options": "",
            "reason": "",
            "unexecutable_or_untrue": "",
            "cannot_judge": "",
            "evaluator_id": "",
            "status": "HUMAN-EVAL-PENDING",
        })

    (PACK / "blind_key.json").write_text(json.dumps(key, ensure_ascii=False, indent=2),
                                         encoding="utf-8")
    header = list(form_rows[0].keys()) if form_rows else []
    lines_out = [",".join(header)]
    for row in form_rows:
        lines_out.append(",".join('"%s"' % str(row[h]).replace('"', '""') for h in header))
    (PACK / "evaluation_form.csv").write_text("\n".join(lines_out), encoding="utf-8")
    print("scenes=%d -> %s" % (len(key), PACK))
    print("key file: blind_key.json（评价者不得查看）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
