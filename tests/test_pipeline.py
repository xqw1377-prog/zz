# -*- coding: utf-8 -*-
"""可重复执行的流程自检（不依赖模型权重，纯 CPU 秒级完成）。
运行：.\\.venv\\Scripts\\python.exe -m pytest tests -q
"""
import os
import sys

import numpy as np
from PIL import Image

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from candidates import generate  # noqa: E402
from common import crop_box, iou, load_image, to_tensor  # noqa: E402
from rules import RuleContext, spectral_residual_saliency  # noqa: E402

SAMPLE = os.path.join(ROOT, "samples", "pos", "Marmolada_Italy.jpg")


def test_candidates_deterministic_and_fullframe_first():
    a = generate(5552, 3875, 32)
    b = generate(5552, 3875, 32)
    assert [x["box"] for x in a] == [x["box"] for x in b]
    assert a[0]["box"] == [0, 0, 5552, 3875]
    assert a[0]["area_ratio"] == 1.0
    assert len(a) == 32


def test_candidates_all_inside_image_and_no_duplicates():
    W, H = 4000, 3000
    c = generate(W, H, 32)
    for x in c:
        x1, y1, x2, y2 = x["box"]
        assert 0 <= x1 < x2 <= W
        assert 0 <= y1 < y2 <= H
    for i in range(len(c)):
        for j in range(i + 1, len(c)):
            assert iou(c[i]["box"], c[j]["box"]) <= 0.92 + 1e-9


def test_crop_does_not_modify_pixels():
    """裁切必须逐像素等于原图对应区域：验证不篡改真实景观内容。"""
    im = Image.open(SAMPLE).convert("RGB")
    box = (100, 200, 900, 1000)
    c = crop_box(im, box)
    a = np.asarray(c)
    b = np.asarray(im)[200:1000, 100:900]
    assert a.shape == b.shape
    assert np.array_equal(a, b)


def test_fullframe_features_are_trivially_correct():
    im, _ = load_image(SAMPLE)
    ctx = RuleContext(im)
    f = ctx.features(im, [0, 0, im.size[0], im.size[1]], "orig")
    assert abs(f["subj_keep"] - 1.0) < 1e-6
    assert f["subj_cut"] == 0.0          # 全画幅没有切掉任何内容
    assert abs(f["sharp_ratio"] - 1.0) < 1e-6


def test_small_crop_loses_subject():
    im, _ = load_image(SAMPLE)
    ctx = RuleContext(im)
    W, H = im.size
    small = [0, 0, W // 4, H // 4]
    f = ctx.features(crop_box(im, small), small, "orig")
    assert f["subj_keep"] < 1.0
    assert f["small_area"] == 1.0


def test_saliency_normalized():
    g = np.random.RandomState(0).rand(64, 64).astype(np.float32)
    s = spectral_residual_saliency(g)
    assert s.shape == g.shape
    assert abs(s.sum() - 1.0) < 1e-6
    assert (s >= 0).all()


def test_to_tensor_fixed_long_side():
    im = Image.new("RGB", (800, 400), (10, 20, 30))
    t, size = to_tensor(im, 384)
    assert size[0] == 384
    assert t.shape[0] == 1 and t.shape[1] == 3
    assert float(t.min()) >= 0.0 and float(t.max()) <= 1.0


def test_manifests_only_cc0_or_public_domain():
    import json
    for g in ("pos", "neg"):
        p = os.path.join(ROOT, "samples", "manifest_%s.json" % g)
        for r in json.load(open(p, encoding="utf-8")):
            assert r["license"] in ("CC0", "Public domain")
            assert r["sha256"]
