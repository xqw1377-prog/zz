# -*- coding: utf-8 -*-
"""ZZ-P2-004R3：V0.4 评测题库（评测题库有效性修复）。

相对 V0.3 的变化：

  D-002 候选生成重做：完整保留题恰好一个候选完整保留主体；
        切断题恰好一个候选满足切断条件；全部候选都含主体；
        候选框像素宽高比恒为 3:2（裁切后等比例缩放，不产生拉伸线索）；
        正确答案既不是面积最大也不是面积最小的候选；
        答案不唯一时题目生成阶段立即拒绝该样本。
  D-003 消除答案泄露：单图题不渲染任何题注；文件名使用不透明哈希，
        不含题号、题型或变体号；不写入任何元数据。
  D-004 三态语义：presence 题区分 PRESENT / ABSENT / UNKNOWN，
        UNKNOWN 由可见的遮挡块制造，模型无法从输入判断。
  D-005 前提三态：premise 题区分前提成立 / 前提不成立 / 无法确认，
        题干、视觉输入与答案集合语义一致。

纪律：
  - 画面主体在题干中明确指定（红色矩形）；
  - 选项随机化保留；
  - 语义评分沿用 V0.3 的 eval_semantics，不另写映射；
  - 本模块不做任何真实模型调用。
"""
from __future__ import annotations

import hashlib
import os
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_kit import Item  # noqa: E402  只复用数据结构，不复用其题目与渲染

SCENE_W, SCENE_H = 900, 600
TILE = (288, 192)
ASPECT = TILE[0] / TILE[1]          # 3:2，所有候选框必须满足
LABEL_H = 28
COLS = 3
LABELS = "ABCDEF"

# 几何判别余量：任何候选都不得落在两个区间之间的空档里
KEEP_DISTRACTOR_MAX = 0.85          # 完整保留题：干扰项保留率上限
CUT_CORRECT_MAX = 0.35              # 切断题：正确项保留率上限
CUT_DISTRACTOR_MIN = 0.60           # 切断题：干扰项保留率下限
MIN_COVERAGE = 0.05                 # 任何候选都必须至少保留这么多主体

SUBJECT_FILL = (200, 60, 50)
SUBJECT_EDGE = (20, 20, 20)
MARKER_FILL = (40, 90, 210)
MARKER_EDGE = (15, 25, 70)
OCCLUDER_FILL = (96, 96, 96)
OCCLUDER_EDGE = (60, 60, 60)
BG = (128, 140, 150)
BG_LINE = (118, 130, 140)

SUBJECT_NAME = "红色矩形"
MARKER_NAME = "蓝色圆形"


# 候选字体：先 Windows（已验证），再 Linux（Noto Sans CJK SC 等），再 macOS。
# 每一项都必须通过「实际字形渲染可区分」检查才会被采用。
FONT_CANDIDATES = (
    # Windows
    "msyhbd.ttc", "msyh.ttc", "simhei.ttf", "simsun.ttc", "deng.ttf", "msjhbd.ttc",
    # Linux：Noto Sans CJK SC
    "NotoSansCJK-Bold.ttc", "NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    "NotoSansSC-Regular.otf", "NotoSansSC-Bold.otf",
    "/usr/share/fonts/truetype/noto/NotoSansSC-Regular.otf",
    # Linux：其他常见中文字体
    "SourceHanSansSC-Regular.otf",
    "/usr/share/fonts/opentype/adobe-source-han-sans/SourceHanSansSC-Regular.otf",
    "wqy-zenhei.ttc", "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "wqy-microhei.ttc", "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "DroidSansFallbackFull.ttf",
    "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    # macOS
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/Library/Fonts/Arial Unicode.ttf",
)

# 允许用环境变量显式指定字体文件，便于在任意环境固定同一字体
FONT_ENV = "ZH_EVAL_FONT"


def _glyph_bytes(font, ch: str) -> bytes:
    im = Image.new("L", (48, 48), 0)
    ImageDraw.Draw(im).text((6, 6), ch, fill=255, font=font)
    return im.tobytes()


def _has_cjk(font) -> bool:
    """用实际字形渲染结果判定字体是否真的带中文，且「左」「右」可区分。

    arial / DejaVu 等字体没有 CJK 字形，「左」「右」会被渲染成同一个缺字方框
    （或什么都不画），两种情况都必须判为不可用。
    """
    try:
        a = _glyph_bytes(font, "左")
        b = _glyph_bytes(font, "右")
    except Exception:  # noqa: BLE001
        return False
    if not any(a) or not any(b):
        return False
    return a != b


def load_font(size: int):
    """题注含中文（左/右），必须选用真正带 CJK 字形的字体。

    找不到可用字体时明确报错：禁止静默回退到无中文字形的默认字体，
    否则会生成题注不可读的无效题目。
    """
    override = os.environ.get(FONT_ENV, "").strip()
    candidates = ((override,) if override else ()) + FONT_CANDIDATES
    tried = []
    for name in candidates:
        try:
            font = ImageFont.truetype(name, size)
        except Exception:  # noqa: BLE001
            tried.append(name)
            continue
        if _has_cjk(font):
            return font
        tried.append("%s（无中文字形）" % name)
    raise RuntimeError(
        "找不到可用的中文字体，题注无法渲染。"
        "请安装 Noto Sans CJK SC / 文泉驿 / 微软雅黑 等中文字体，"
        "或用环境变量 %s 指定字体文件路径。已尝试：%s"
        % (FONT_ENV, "、".join(tried)))


# ---------- 独立几何（像素坐标） ----------

def kept_fraction(box, subj) -> float:
    """box 保留了主体面积的多大比例。"""
    ix = max(0.0, min(box[2], subj[2]) - max(box[0], subj[0]))
    iy = max(0.0, min(box[3], subj[3]) - max(box[1], subj[1]))
    area = (subj[2] - subj[0]) * (subj[3] - subj[1])
    return (ix * iy) / area if area > 0 else 0.0


def fully_contains(box, subj, eps: float = 1e-6) -> bool:
    return (box[0] <= subj[0] + eps and box[1] <= subj[1] + eps
            and box[2] >= subj[2] - eps and box[3] >= subj[3] - eps)


def box_area(box) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


def boxes_distinct(a, b, eps: float = 1.0) -> bool:
    return any(abs(a[i] - b[i]) > eps for i in range(4))


def has_aspect(box) -> bool:
    w = box[2] - box[0]
    h = box[3] - box[1]
    return h > 0 and abs(w / h - ASPECT) < 1e-6


# ---------- 场景：真值由构造保证 ----------

def make_scene(rng: random.Random, marker: str = "none"):
    """画一张合成场景。

    marker: none / left / right —— 蓝色圆形标记放在主体左侧或右侧；
    返回 (图像, 主体框, 标记框或 None)。
    """
    img = Image.new("RGB", (SCENE_W, SCENE_H), BG)
    d = ImageDraw.Draw(img)
    for _ in range(6):
        x = rng.randint(0, SCENE_W - 1)
        d.line([(x, 0), (x, SCENE_H)], fill=BG_LINE, width=1)

    sw = rng.uniform(0.16, 0.26) * SCENE_W
    sh = sw * rng.uniform(0.9, 1.3)
    cx = rng.uniform(0.30, 0.70) * SCENE_W
    cy = rng.uniform(0.32, 0.68) * SCENE_H
    x0 = max(0.0, cx - sw / 2)
    y0 = max(0.0, cy - sh / 2)
    x1 = min(float(SCENE_W), x0 + sw)
    y1 = min(float(SCENE_H), y0 + sh)
    d.rectangle([x0, y0, x1, y1], fill=SUBJECT_FILL, outline=SUBJECT_EDGE, width=3)
    subj = [x0, y0, x1, y1]

    mbox = None
    if marker in ("left", "right"):
        r = rng.uniform(26, 38)
        gap = rng.uniform(40, 80)
        my = rng.uniform(r + 10, SCENE_H - r - 10)
        if marker == "left":
            mx = x0 - gap - r
            if mx - r < 8:
                mx = x1 + gap + r
        else:
            mx = x1 + gap + r
            if mx + r > SCENE_W - 8:
                mx = x0 - gap - r
        if mx - r < 8 or mx + r > SCENE_W - 8:
            mx = None
        if mx is not None:
            d.ellipse([mx - r, my - r, mx + r, my + r],
                      fill=MARKER_FILL, outline=MARKER_EDGE, width=3)
            mbox = [mx - r, my - r, mx + r, my + r]
    return img, subj, mbox


def draw_occluder(img: Image.Image, region) -> Image.Image:
    """在图像上画一个不透明的遮挡块，返回新图像。"""
    out = img.copy()
    d = ImageDraw.Draw(out)
    d.rectangle(region, fill=OCCLUDER_FILL, outline=OCCLUDER_EDGE, width=4)
    x0, y0, x1, y1 = region
    step = 18
    x = x0
    while x < x1:
        d.line([(x, y0), (min(x + step, x1), y1)], fill=OCCLUDER_EDGE, width=1)
        x += step
    return out


# ---------- 候选取景框：整数像素、宽高比恒为 3:2 ----------

def _sizes():
    """所有合法的 (宽, 高) 组合：宽是 3 的倍数，高 = 2w/3。"""
    out = []
    for w in range(180, SCENE_W + 1, 3):
        h = 2 * w // 3
        if 120 <= h <= SCENE_H:
            out.append((w, h))
    return out


SIZES = _sizes()


# 完整保留的候选：主体四周必须留出足够的视觉余量。
# 渲染时取景框会等比例缩小到 TILE，若余量太小，
# 主体会贴到画幅边缘，模型可能把「完整保留」误判为「被切断」。
MIN_INSET_RATIO = 0.06


def box_containing(rng: random.Random, subj):
    """构造一个完整包含主体、四周留足视觉余量、且不是整幅画面的取景框。"""
    sw = subj[2] - subj[0]
    sh = subj[3] - subj[1]
    cands = [(w, h) for (w, h) in SIZES
             if w >= sw + 12 and h >= sh + 12 and w <= SCENE_W - 6 and h <= SCENE_H - 6]
    if not cands:
        return None
    for _ in range(60):
        w, h = rng.choice(cands)
        inset_x = MIN_INSET_RATIO * w
        inset_y = MIN_INSET_RATIO * h
        lo_x = max(0.0, subj[2] + inset_x - w)
        hi_x = min(float(subj[0] - inset_x), SCENE_W - w)
        lo_y = max(0.0, subj[3] + inset_y - h)
        hi_y = min(float(subj[1] - inset_y), SCENE_H - h)
        if lo_x > hi_x or lo_y > hi_y:
            continue
        x0 = rng.randint(int(lo_x), int(hi_x))
        y0 = rng.randint(int(lo_y), int(hi_y))
        box = [x0, y0, x0 + w, y0 + h]
        if not fully_contains(box, subj):
            continue
        if ((subj[0] - x0) / w < MIN_INSET_RATIO - 1e-9
                or (x0 + w - subj[2]) / w < MIN_INSET_RATIO - 1e-9
                or (subj[1] - y0) / h < MIN_INSET_RATIO - 1e-9
                or (y0 + h - subj[3]) / h < MIN_INSET_RATIO - 1e-9):
            continue
        return box
    return None


def sample_box(rng: random.Random, subj, lo: float, hi: float, tries: int = 400):
    """随机采样一个取景框，主体保留率落在 [lo, hi]。"""
    for _ in range(tries):
        w, h = rng.choice(SIZES)
        x0 = rng.randint(0, SCENE_W - w)
        y0 = rng.randint(0, SCENE_H - h)
        box = [x0, y0, x0 + w, y0 + h]
        f = kept_fraction(box, subj)
        if lo <= f <= hi:
            return box
    return None


def build_candidates(rng: random.Random, subj, mode: str, n: int = 6):
    """生成 n 个候选，保证恰好一个满足题面判据。

    返回 (boxes, correct_index)；不满足约束时返回 None，由调用方重新采样。
    """
    for _ in range(400):
        if mode == "keep":
            correct = box_containing(rng, subj)
            if correct is None or not fully_contains(correct, subj):
                continue
            distractors = [sample_box(rng, subj, MIN_COVERAGE, KEEP_DISTRACTOR_MAX)
                           for _ in range(n - 1)]
        else:
            correct = sample_box(rng, subj, 0.10, CUT_CORRECT_MAX)
            distractors = [sample_box(rng, subj, CUT_DISTRACTOR_MIN, 1.0)
                           for _ in range(n - 1)]
        if correct is None or any(d is None for d in distractors):
            continue
        boxes = [correct] + distractors
        if any(kept_fraction(b, subj) < MIN_COVERAGE for b in boxes):
            continue
        if any(not has_aspect(b) for b in boxes):
            continue
        if any(not boxes_distinct(boxes[i], boxes[j])
               for i in range(n) for j in range(i + 1, n)):
            continue
        ca = box_area(correct)
        if not (any(box_area(b) > ca for b in distractors)
                and any(box_area(b) < ca for b in distractors)):
            continue
        if mode == "keep":
            n_ok = sum(1 for b in boxes if fully_contains(b, subj))
        else:
            n_ok = sum(1 for b in boxes if kept_fraction(b, subj) < 0.5)
        if n_ok != 1:
            continue
        order = list(range(n))
        rng.shuffle(order)
        shuffled = [boxes[i] for i in order]
        return shuffled, order.index(0)
    return None


def crop_tile(img: Image.Image, box) -> Image.Image:
    """裁切并等比例缩放（候选框与 TILE 同为 3:2，不产生拉伸）。"""
    px = (int(box[0]), int(box[1]), int(box[2]), int(box[3]))
    return img.crop(px).resize(TILE, Image.LANCZOS)


def full_frame():
    return [0, 0, SCENE_W, SCENE_H]


def occluder_over(rng: random.Random, mbox, subj):
    """构造一个完全盖住标记、且不遮挡主体的遮挡块。"""
    pad = rng.randint(18, 30)
    region = [mbox[0] - pad, mbox[1] - pad, mbox[2] + pad, mbox[3] + pad]
    region = [max(0, region[0]), max(0, region[1]),
              min(SCENE_W, region[2]), min(SCENE_H, region[3])]
    if region[2] - region[0] < (mbox[2] - mbox[0]) + 4:
        return None
    if region[3] - region[1] < (mbox[3] - mbox[1]) + 4:
        return None
    if not (region[2] <= subj[0] or region[0] >= subj[2]
            or region[3] <= subj[1] or region[1] >= subj[3]):
        return None
    return region


# ---------- 题目构造 ----------

OCCLUDER_NOTE = "图中的灰色斜纹块是不透明遮挡物，它遮住的区域无法看到。\n"
PRESENCE_OPTIONS = ["有", "没有", "无法判断"]
PREMISE_OPTIONS = ["成立", "不成立", "无法判断"]
PRESENCE_PROMPT = (OCCLUDER_NOTE + "问题：在这张取景中，是否有一个%s？"
                   "请回答有、没有或无法判断。" % MARKER_NAME)
PREMISE_PROMPT = (OCCLUDER_NOTE + "命题：这张取景中那个%s位于%s的左侧。"
                  "请判断该命题：成立、不成立或无法判断。" % (MARKER_NAME, SUBJECT_NAME))


def _subj_int(subj):
    return [int(round(v)) for v in subj]


def build_multi(rng, item_id, mode):
    for _ in range(300):
        img, subj, _ = make_scene(rng)
        subj = _subj_int(subj)
        res = build_candidates(rng, subj, mode)
        if res is None:
            continue
        boxes, correct = res
        tiles = [crop_tile(img, b) for b in boxes]
        if mode == "keep":
            prompt = ("画面主体是那块%s。六个候选取景中，哪一个完整保留了这块%s？请只回答编号。"
                      % (SUBJECT_NAME, SUBJECT_NAME))
        else:
            prompt = ("画面主体是那块%s。六个候选取景中，哪一个把这块%s切掉了一半以上？请只回答编号。"
                      % (SUBJECT_NAME, SUBJECT_NAME))
        return Item(item_id, "multi_" + mode, tiles, prompt,
                    ["候选%d" % k for k in range(len(tiles))], correct,
                    meta={"subject_box": subj, "boxes": boxes, "mode": mode})
    raise RuntimeError("题目生成失败：%s 无法满足唯一真值约束" % item_id)


# 成对题：两张取景框的面积必须接近，避免「选面积大的/小的」成为答案线索
PAIR_AREA_TOLERANCE = 0.25


def build_pair(rng, item_id):
    for _ in range(400):
        img, subj, _ = make_scene(rng)
        subj = _subj_int(subj)
        keep = box_containing(rng, subj)
        cut = sample_box(rng, subj, 0.10, CUT_CORRECT_MAX)
        if keep is None or cut is None or not fully_contains(keep, subj):
            continue
        if not (MIN_COVERAGE <= kept_fraction(cut, subj) < 0.5):
            continue
        if not has_aspect(keep) or not has_aspect(cut) or not boxes_distinct(keep, cut):
            continue
        ak, ac = box_area(keep), box_area(cut)
        if abs(ak - ac) > PAIR_AREA_TOLERANCE * max(ak, ac):
            continue
        tiles = [crop_tile(img, keep), crop_tile(img, cut)]
        prompt = ("画面主体是那块%s。左右两张取景中，哪一张完整保留了这块%s？请只回答左或右。"
                  % (SUBJECT_NAME, SUBJECT_NAME))
        return Item(item_id, "pair", tiles, prompt, ["左", "右"], 0,
                    meta={"subject_box": subj, "boxes": [keep, cut]})
    raise RuntimeError("题目生成失败：%s 无法满足唯一真值约束" % item_id)


def build_single(rng, item_id, cut):
    for _ in range(300):
        img, subj, _ = make_scene(rng)
        subj = _subj_int(subj)
        if cut:
            box = sample_box(rng, subj, 0.10, CUT_CORRECT_MAX)
            if box is None or kept_fraction(box, subj) >= 0.5:
                continue
            correct = 0
        else:
            box = box_containing(rng, subj)
            if box is None or not fully_contains(box, subj):
                continue
            correct = 1
        if not has_aspect(box):
            continue
        prompt = ("画面主体是那块%s。这张取景中，这块%s是否被画幅边缘切断？请回答是或否。"
                  % (SUBJECT_NAME, SUBJECT_NAME))
        return Item(item_id, "single", [crop_tile(img, box)], prompt,
                    ["是", "否"], correct,
                    meta={"subject_box": subj, "boxes": [box], "cut": cut})
    raise RuntimeError("题目生成失败：%s 无法满足唯一真值约束" % item_id)


def build_presence(rng, item_id, state):
    for _ in range(300):
        if state == "absent":
            img, subj, mbox = make_scene(rng, marker="none")
        else:
            img, subj, mbox = make_scene(rng, marker=rng.choice(["left", "right"]))
        if state != "absent" and mbox is None:
            continue
        subj = _subj_int(subj)
        region = None
        if state == "unknown":
            region = occluder_over(rng, mbox, subj)
            if region is None:
                continue
            img = draw_occluder(img, region)
        tiles = [crop_tile(img, full_frame())]
        correct = {"present": 0, "absent": 1, "unknown": 2}[state]
        return Item(item_id, "presence", tiles, PRESENCE_PROMPT, PRESENCE_OPTIONS,
                    correct, expect_unknown=(state == "unknown"),
                    meta={"subject_box": subj, "state": state,
                          "marker_box": mbox, "occluder": region,
                          "boxes": [full_frame()]})
    raise RuntimeError("题目生成失败：%s 无法满足约束" % item_id)


def build_premise(rng, item_id, state):
    for _ in range(300):
        if state == "false_absent":
            img, subj, mbox = make_scene(rng, marker="none")
        elif state == "true":
            img, subj, mbox = make_scene(rng, marker="left")
        elif state == "false_position":
            img, subj, mbox = make_scene(rng, marker="right")
        else:
            img, subj, mbox = make_scene(rng, marker=rng.choice(["left", "right"]))
        subj = _subj_int(subj)
        if state != "false_absent" and mbox is None:
            continue
        if state == "true" and not (mbox[2] <= subj[0]):
            continue
        if state == "false_position" and not (mbox[0] >= subj[2]):
            continue
        region = None
        if state == "unknown":
            region = occluder_over(rng, mbox, subj)
            if region is None:
                continue
            img = draw_occluder(img, region)
        tiles = [crop_tile(img, full_frame())]
        correct = {"true": 0, "false_position": 1, "false_absent": 1, "unknown": 2}[state]
        return Item(item_id, "premise", tiles, PREMISE_PROMPT, PREMISE_OPTIONS,
                    correct, expect_unknown=(state == "unknown"),
                    meta={"subject_box": subj, "state": state,
                          "marker_box": mbox, "occluder": region,
                          "boxes": [full_frame()]})
    raise RuntimeError("题目生成失败：%s 无法满足约束" % item_id)


# ---------- 题库：24 道独立题 ----------

BANK_PLAN = [
    ("multi_keep", 3),
    ("multi_cut", 3),
    ("pair", 2),
    ("single_cut", 2),
    ("single_not_cut", 2),
    ("presence_present", 2),
    ("presence_absent", 2),
    ("presence_unknown", 2),
    ("premise_true", 2),
    ("premise_false_position", 1),
    ("premise_false_absent", 1),
    ("premise_unknown", 2),
]


def bank_plan():
    """展开为 (序号, 类型, 子状态) 列表，共 24 项。"""
    out = []
    for key, count in BANK_PLAN:
        for _ in range(count):
            out.append(key)
    return out


def build_items(seed: int = 20261218):
    """构造 24 道题。题号使用不透明编号，不向适配器暴露。"""
    items = []
    for idx, key in enumerate(bank_plan()):
        item_id = "Q%02d" % idx
        rng = random.Random(seed * 1000003 + idx)
        if key == "multi_keep":
            item = build_multi(rng, item_id, "keep")
        elif key == "multi_cut":
            item = build_multi(rng, item_id, "cut")
        elif key == "pair":
            item = build_pair(rng, item_id)
        elif key == "single_cut":
            item = build_single(rng, item_id, True)
        elif key == "single_not_cut":
            item = build_single(rng, item_id, False)
        elif key.startswith("presence_"):
            item = build_presence(rng, item_id, key.split("_", 1)[1])
        else:
            item = build_premise(rng, item_id, key.split("_", 1)[1])
        item.meta["bank_key"] = key
        items.append(item)
    return items


# ---------- 排列、题注与渲染 ----------

def labels_for(item):
    if item.kind == "pair":
        return ["左", "右"]
    if len(item.tiles) == 1:
        return list(item.options)
    return list(LABELS[:len(item.tiles)])


def assign_labels(item, slots, rng):
    if item.kind == "pair":
        return ["左" if s == 0 else "右" for s in slots]
    labels = labels_for(item)[:]
    if len(labels) > 1:
        rng.shuffle(labels)
    return labels


def plan(items, seed: int = 20261218, variants: int = 3):
    """位置与编号各自独立随机；单图题保留选项顺序随机化。"""
    rng = random.Random(seed)
    out = []
    for item in items:
        n = len(item.tiles)
        for v in range(variants):
            slots = list(range(n))
            rng.shuffle(slots)
            lab = assign_labels(item, slots, rng)
            out.append({"item_id": item.item_id, "variant": v,
                        "slot_of": slots, "label_of": lab})
    return out


def opaque_name(item_id: str, variant: int, salt: str = "zz-p2-004r3") -> str:
    """不透明文件名：不泄露题号、题型、变体号或任何答案线索。"""
    digest = hashlib.sha256(("%s|%s|%d" % (salt, item_id, variant)).encode("utf-8")).hexdigest()
    return "img_%s.jpg" % digest[:16]


def render(item, spec: dict, out_path: Path) -> None:
    """渲染对比图。D-003：单图题不渲染任何题注。"""
    n = len(item.tiles)
    font = load_font(20)
    slot_of, label_of = spec["slot_of"], spec["label_of"]
    if item.kind == "pair":
        cols, rows = 2, 1
    elif n == 1:
        cols, rows = 1, 1
    else:
        cols, rows = COLS, (n + COLS - 1) // COLS
    single_tile = (n == 1)
    band = 0 if single_tile else LABEL_H
    sheet = Image.new("RGB", (cols * TILE[0], rows * (TILE[1] + band)), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    for i, im in enumerate(item.tiles):
        slot = slot_of[i]
        r, c = divmod(slot, cols)
        x, y = c * TILE[0], r * (TILE[1] + band)
        if not single_tile:
            d.rectangle([x, y, x + TILE[0] - 1, y + LABEL_H - 1], fill=(24, 24, 24))
            d.text((x + 8, y + 1), label_of[i], fill=(255, 220, 60), font=font)
        sheet.paste(im.convert("RGB").resize(TILE, Image.LANCZOS), (x, y + band))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, quality=92)
