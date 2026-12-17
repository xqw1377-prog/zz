# -*- coding: utf-8 -*-
"""生成样本总览图（每页 20 张），供人工目视核验。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "samples" / "p2"

COLS, ROWS = 5, 4
TILE = (300, 200)
LABEL_H = 22


def load_font(size):
    for name in ("arialbd.ttf", "arial.ttf", "msyhbd.ttc", "msyh.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-page", type=int, default=20)
    ap.add_argument("--curation", default="")
    ap.add_argument("--prefix", default="curation_sheet")
    args = ap.parse_args()

    if args.curation:
        items = json.loads(Path(args.curation).read_text(encoding="utf-8"))["items"]
        manifest = [i for i in items if i.get("decision") == "keep"]
    else:
        manifest = json.loads((OUT / "manifest_p2.json").read_text(encoding="utf-8"))
    font = load_font(16)
    pages = []
    for start in range(0, len(manifest), args.per_page):
        chunk = manifest[start:start + args.per_page]
        sheet_w = COLS * TILE[0]
        sheet_h = ROWS * (TILE[1] + LABEL_H)
        sheet = Image.new("RGB", (sheet_w, sheet_h), (20, 20, 20))
        d = ImageDraw.Draw(sheet)
        for i, item in enumerate(chunk):
            idx = start + i
            r, c = divmod(i, COLS)
            x = c * TILE[0]
            y = r * (TILE[1] + LABEL_H)
            label = "%03d %s" % (idx, (item.get("scene_type") or item.get("scene_hint") or "?")[:1])
            d.text((x + 4, y + 2), label, fill=(255, 220, 60), font=font)
            try:
                im = Image.open(ROOT / item["file"]).convert("RGB")
                im.thumbnail(TILE)
                sheet.paste(im, (x + (TILE[0] - im.width) // 2, y + LABEL_H))
            except Exception as exc:
                d.text((x + 4, y + LABEL_H + 4), "ERR %s" % str(exc)[:20], fill=(255, 80, 80), font=font)
        page_path = OUT / ("%s_%02d.jpg" % (args.prefix, start // args.per_page + 1))
        sheet.save(page_path, quality=88)
        pages.append(str(page_path.relative_to(ROOT)).replace("\\", "/"))
        print(page_path, len(chunk))
    (OUT / "curation_sheets.json").write_text(json.dumps(pages, ensure_ascii=False, indent=2),
                                            encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
