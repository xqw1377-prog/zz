# -*- coding: utf-8 -*-
"""生成人物区域放大复核图，用于敏感内容二次核查。

第一轮核验使用 300x200 缩略图，人物在画面中很小时可能漏判敏感内容。
本脚本按检测到的人物框放大裁切，供逐张复核。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SCENES = ROOT / "samples" / "p2" / "scenes.json"
OUT = ROOT / "samples" / "p2"

TILE = 300
LABEL_H = 24
COLS = 5
ROWS = 4


def load_font(size):
    for name in ("arialbd.ttf", "arial.ttf", "msyhbd.ttc", "msyh.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def main():
    scenes = json.loads(SCENES.read_text(encoding="utf-8"))["scenes"]
    font = load_font(18)
    tiles = []
    for s in scenes:
        det = s.get("subject_detection")
        src = ROOT / s["source_file"]
        if not src.exists():
            continue
        im = Image.open(src).convert("RGB")
        w, h = im.size
        if isinstance(det, dict) and det.get("box") and det.get("kind") == "person":
            b = det["box"]
            mx = (b[2] - b[0]) * 0.6
            my = (b[3] - b[1]) * 0.6
            x0 = max(0, int((b[0] - mx) * w)); y0 = max(0, int((b[1] - my) * h))
            x1 = min(w, int((b[2] + mx) * w)); y1 = min(h, int((b[3] + my) * h))
            if x1 - x0 < 40 or y1 - y0 < 40:
                continue
            crop = im.crop((x0, y0, x1, y1))
            tag = "P"
        elif s.get("scene_type") == "environmental_portrait":
            crop = im
            tag = "F"
        else:
            continue
        crop.thumbnail((TILE, TILE))
        tiles.append((s["scene_id"], tag, crop))

    per = COLS * ROWS
    for start in range(0, len(tiles), per):
        chunk = tiles[start:start + per]
        sheet = Image.new("RGB", (COLS * TILE, ROWS * (TILE + LABEL_H)), (20, 20, 20))
        d = ImageDraw.Draw(sheet)
        for i, (sid, tag, crop) in enumerate(chunk):
            r, c = divmod(i, COLS)
            x = c * TILE
            y = r * (TILE + LABEL_H)
            d.text((x + 4, y + 2), "%s %s" % (sid, tag), fill=(255, 220, 60), font=font)
            sheet.paste(crop, (x + (TILE - crop.width) // 2, y + LABEL_H))
        p = OUT / ("person_review_%02d.jpg" % (start // per + 1))
        sheet.save(p, quality=90)
        print(p, len(chunk))
    print("tiles=%d" % len(tiles))
    return 0


if __name__ == "__main__":
    sys.exit(main())
