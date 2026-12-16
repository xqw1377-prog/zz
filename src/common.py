# -*- coding: utf-8 -*-
"""ZZ-P2-001 公共工具：图像读取、裁切、缩放、张量转换、IoU、哈希。"""
import hashlib
import os
import time

import numpy as np
from PIL import Image, ImageOps

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_image(path):
    """读取并按 EXIF 摆正。返回 (RGB PIL 图, 元信息)。不做任何内容修改。"""
    im = Image.open(path)
    exif_orient = None
    try:
        exif_orient = im.getexif().get(0x0112)
    except Exception:  # noqa: BLE001
        exif_orient = None
    im2 = ImageOps.exif_transpose(im)
    info = {
        "path": os.path.relpath(path, ROOT).replace("\\", "/"),
        "orig_size": list(im.size),
        "size": list(im2.size),
        "exif_orientation": exif_orient,
        "exif_transposed": im2.size != im.size,
        "mode": im.mode,
    }
    return im2.convert("RGB"), info


def crop_box(im, box):
    """按 (x1,y1,x2,y2) 整数像素裁切。只裁切，不做任何像素修改。"""
    x1, y1, x2, y2 = box
    return im.crop((x1, y1, x2, y2))


def to_tensor(im, long_side=384):
    """缩放到固定长边并转为 (1,3,H,W) float 张量，范围 0~1。"""
    w, h = im.size
    s = long_side / float(max(w, h))
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    im_r = im.resize((nw, nh), Image.LANCZOS)
    arr = np.asarray(im_r, dtype=np.float32) / 255.0
    t = torch_from_numpy(arr).permute(2, 0, 1).unsqueeze(0)
    return t, (nw, nh)


def torch_from_numpy(arr):
    import torch
    return torch.from_numpy(arr)


def iou(a, b):
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    ua = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter
    return inter / float(ua) if ua > 0 else 0.0


def now_utc():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
