# -*- coding: utf-8 -*-
"""
把样本集拼成带编号的缩略图总览表，供人工目视核验（确认是真实照片、是景观场景、不是翻拍/绘画/产品图）。
用法：python src/make_contact_sheet.py
输出：samples/contact_pos.jpg, samples/contact_neg.jpg
"""
import json
import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(ROOT, "samples")
THUMB = 300
COLS = 5
PAD = 6
LABEL_H = 22


def build(group):
    mpath = os.path.join(SAMPLES, "manifest_%s.json" % group)
    recs = json.load(open(mpath, encoding="utf-8"))
    rows = (len(recs) + COLS - 1) // COLS
    W = COLS * (THUMB + PAD) + PAD
    H = rows * (THUMB + LABEL_H + PAD) + PAD
    sheet = Image.new("RGB", (W, H), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    for i, rec in enumerate(recs):
        r, c = divmod(i, COLS)
        x = PAD + c * (THUMB + PAD)
        y = PAD + r * (THUMB + LABEL_H + PAD)
        p = os.path.join(SAMPLES, rec["file"])
        try:
            im = Image.open(p).convert("RGB")
            im.thumbnail((THUMB, THUMB))
            sheet.paste(im, (x + (THUMB - im.width) // 2, y + (THUMB - im.height) // 2))
        except Exception as e:  # noqa: BLE001
            d.text((x + 4, y + 4), "ERR %s" % e, fill=(255, 80, 80))
        d.text((x + 2, y + THUMB + 4), "#%02d %dx%d" % (i, rec["width"], rec["height"]),
               fill=(240, 240, 240))
    out = os.path.join(SAMPLES, "contact_%s.jpg" % group)
    sheet.save(out, quality=88)
    print(out, sheet.size, len(recs))
    return out


if __name__ == "__main__":
    for g in ("pos", "neg"):
        if os.path.exists(os.path.join(SAMPLES, "manifest_%s.json" % g)):
            build(g)
