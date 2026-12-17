# -*- coding: utf-8 -*-
"""位置偏置探针：打乱候选在对比图中的排列顺序，检验模型的选择跟着内容走还是跟着位置走。

正式实验中六个候选固定按 A 到 F 排列，模型选择 A（最大取景）的比例显著高于随机。
这可能来自内容偏好（更大的取景），也可能来自位置偏好（第一个格子）。
本探针把同一批候选按固定种子重排并重新编号，模型看到的字母与原始候选不再一一对应。
  - 若模型仍然选择字母 A，说明是位置偏置；
  - 若模型仍然选择与原实验相同的原始候选，说明选择跟随内容。
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_candidates import CAND_SIZE, GRID, LABEL_H, LETTERS, TILE_SIZE, load_font  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCENES = ROOT / "samples" / "p2" / "scenes.json"
OUT_DIR = ROOT / "samples" / "p2" / "sheets_shuffled"
MAP_PATH = ROOT / "samples" / "p2" / "shuffled_map.json"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenes", default="", help="逗号分隔的场景编号；留空则按规则自动挑选")
    ap.add_argument("--per-arm", type=int, default=8, help="C 组选 A 与非 A 各取多少个场景")
    ap.add_argument("--seed", type=int, default=20261217)
    args = ap.parse_args()

    scenes = json.loads(SCENES.read_text(encoding="utf-8"))["scenes"]
    by_id = {s["scene_id"]: s for s in scenes}
    plans_path = ROOT / "results" / "p2" / "plans.jsonl"
    c_choice = {}
    if plans_path.exists():
        for line in plans_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                if rec["created_by"]["arm"] == "C":
                    c_choice[rec["scene_id"]] = rec["framing"]["selected_candidate_id"]

    if args.scenes:
        picked = [s.strip() for s in args.scenes.split(",") if s.strip()]
    else:
        chosen_a = [s["scene_id"] for s in scenes if c_choice.get(s["scene_id"]) == "A"]
        chosen_other = [s["scene_id"] for s in scenes if c_choice.get(s["scene_id"]) not in (None, "A")]
        picked = chosen_a[:args.per_arm] + chosen_other[:args.per_arm]

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    font = load_font(20)
    mapping = {}
    for sid in picked:
        scene = by_id[sid]
        cids = [c["id"] for c in scene["candidates"]]
        rng = random.Random(args.seed + int(sid[1:]))
        order = cids[:]
        rng.shuffle(order)
        if order == cids:
            order = order[1:] + order[:1]
        cols, rows = GRID
        tw, th = TILE_SIZE
        sheet = Image.new("RGB", (cols * tw, rows * (th + LABEL_H)), (24, 24, 24))
        d = ImageDraw.Draw(sheet)
        letter_map = {}
        for i, cid in enumerate(order):
            r, c = divmod(i, cols)
            x = c * tw
            y = r * (th + LABEL_H)
            letter = LETTERS[i]
            letter_map[letter] = cid
            d.rectangle([x, y, x + tw - 1, y + LABEL_H - 1], fill=(24, 24, 24))
            d.text((x + 8, y + 1), letter, fill=(255, 220, 60), font=font)
            img = Image.open(ROOT / "samples" / "p2" / "candidates" / sid / (cid + ".jpg"))
            sheet.paste(img.convert("RGB").resize(TILE_SIZE, Image.LANCZOS), (x, y + LABEL_H))
        out_path = OUT_DIR / (sid + ".jpg")
        sheet.save(out_path, quality=92)
        mapping[sid] = {"letter_to_candidate": letter_map, "order": order,
                         "original_c_choice": c_choice.get(sid),
                         "sheet": str(out_path.relative_to(ROOT)).replace("\\", "/")}
        print("%s order=%s 原C选择=%s" % (sid, "".join(order), c_choice.get(sid)), flush=True)

    MAP_PATH.write_text(json.dumps({"seed": args.seed, "scenes": mapping}, ensure_ascii=False, indent=2),
                       encoding="utf-8")
    print("shuffled sheets: %d -> %s" % (len(mapping), OUT_DIR))
    return 0


if __name__ == "__main__":
    sys.exit(main())
