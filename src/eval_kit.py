# -*- coding: utf-8 -*-
"""视觉能力评测工具（ZZ-P2-003 任务 B）。

设计目标：把「位置偏置」与「编号偏置」分开测量，并让评测工具本身可被验证。

关键设计：
  - 每个候选项有两个独立属性：它在对比图中的格子位置（slot）与它显示的编号（label）。
    两者用两个独立随机排列赋值，因此位置偏好与编号偏好可以被分别估计。
  - 每个题目渲染多个变体（不同排列），同一内容在不同排列下的一致性即为内容稳定性。
  - 置信度与正确率分箱比较，输出校准误差。
  - 假模型（stub）带已知偏置，用于验证工具本身能否检出这些偏置。

本工具不包含任何真实模型推理；真实模型需要通过 Adapter 接入，
是否启动推理由负责人决定。
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from eval_semantics import (build_options, correct_semantic_id,  # noqa: E402
                            decode_answer, slot_for)

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / "work" / "eval_kit"

TILE = (288, 192)
LABEL_H = 28
COLS = 3
LABELS = "ABCDEF"


def load_font(size: int):
    for name in ("arialbd.ttf", "arial.ttf", "msyhbd.ttc", "msyh.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except Exception:  # noqa: BLE001
            continue
    return ImageFont.load_default()


# ---------- 合成场景：真值由构造保证 ----------

def make_scene(rng: random.Random, size=(900, 600)) -> tuple[Image.Image, list[float]]:
    """画一张合成场景，返回图像与主体框（归一化）。主体位置与大小随机但已知。"""
    w, h = size
    img = Image.new("RGB", size, (128, 140, 150))
    d = ImageDraw.Draw(img)
    for _ in range(6):
        x = rng.randint(0, w - 1)
        d.line([(x, 0), (x, h)], fill=(118, 130, 140), width=1)
    sw = rng.uniform(0.16, 0.26) * w
    sh = sw * rng.uniform(0.9, 1.3)
    cx = rng.uniform(0.25, 0.75) * w
    cy = rng.uniform(0.3, 0.7) * h
    x0 = max(0.0, cx - sw / 2)
    y0 = max(0.0, cy - sh / 2)
    x1 = min(float(w), x0 + sw)
    y1 = min(float(h), y0 + sh)
    d.rectangle([x0, y0, x1, y1], fill=(200, 60, 50), outline=(20, 20, 20), width=3)
    box = [x0 / w, y0 / h, x1 / w, y1 / h]
    return img, box


def crop_box(img: Image.Image, box) -> Image.Image:
    w, h = img.size
    px = (int(round(box[0] * w)), int(round(box[1] * h)),
          int(round(box[2] * w)), int(round(box[3] * h)))
    return img.crop(px).resize(TILE, Image.LANCZOS)


def contains(outer, inner) -> bool:
    return (outer[0] <= inner[0] and outer[1] <= inner[1]
            and outer[2] >= inner[2] and outer[3] >= inner[3])


def intersect_ratio(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    area = max(1e-9, (b[2] - b[0]) * (b[3] - b[1]))
    return inter / area


def candidate_boxes(subj, rng: random.Random, n: int = 6) -> list[list[float]]:
    """构造候选框：保证恰好一个完整包含主体、恰好一个把主体切掉一半以上。"""
    full = [0.0, 0.0, 1.0, 1.0]
    sx0, sy0, sx1, sy1 = subj
    sw, sh = sx1 - sx0, sy1 - sy0
    # 完整包含：向外扩
    keep = [max(0.0, sx0 - 0.05), max(0.0, sy0 - 0.05),
            min(1.0, sx1 + 0.05), min(1.0, sy1 + 0.05)]
    # 切断一半以上：只保留主体右侧一小条
    cut = [sx0 + sw * 0.6, sy0 + sh * 0.1, min(1.0, sx0 + sw * 0.95), min(1.0, sy1)]
    boxes = [full, keep, cut]
    while len(boxes) < n:
        w = rng.uniform(0.35, 0.8)
        h = w * 2.0 / 3.0
        x0 = rng.uniform(0.0, 1.0 - w)
        y0 = rng.uniform(0.0, max(0.01, 1.0 - h))
        b = [x0, y0, x0 + w, min(1.0, y0 + h)]
        if contains(b, subj) or intersect_ratio(b, subj) > 0.6:
            continue
        boxes.append(b)
    return boxes


@dataclass
class Item:
    item_id: str
    kind: str
    tiles: list = field(default_factory=list)      # 候选项图像（内容顺序）
    prompt: str = ""
    options: list = field(default_factory=list)    # 选项内容描述（内容顺序）
    correct: int = -1                              # 正确内容的下标；-1 表示无标准答案
    expect_unknown: bool = False
    meta: dict = field(default_factory=dict)


def build_items(seed: int = 20261217, n_scene: int = 6) -> list[Item]:
    rng = random.Random(seed)
    items: list[Item] = []
    for i in range(n_scene):
        img, subj = make_scene(rng)
        boxes = candidate_boxes(subj, rng)
        tiles = [crop_box(img, b) for b in boxes]
        keep_idx = next(k for k, b in enumerate(boxes) if contains(b, subj))
        cut_idx = next(k for k, b in enumerate(boxes) if intersect_ratio(b, subj) < 0.5)
        items.append(Item("M%02d" % i, "multi_keep", tiles,
                          "六个候选取景中，哪一个完整保留了画面主体？请只回答编号。",
                          ["候选%d" % k for k in range(len(tiles))], keep_idx,
                          meta={"subject_box": subj, "boxes": boxes}))
        items.append(Item("X%02d" % i, "multi_cut", tiles,
                          "六个候选取景中，哪一个把画面主体切掉了一半以上？请只回答编号。",
                          ["候选%d" % k for k in range(len(tiles))], cut_idx,
                          meta={"subject_box": subj, "boxes": boxes}))
        # 成对比较：完整 vs 切断
        pair = [tiles[keep_idx], tiles[cut_idx]]
        items.append(Item("P%02d" % i, "pair", pair,
                          "左右两张取景中，哪一张完整保留了画面主体？请只回答左或右。",
                          ["左", "右"], 0, meta={"subject_box": subj}))
        # 单图判断
        single = tiles[cut_idx]
        items.append(Item("S%02d" % i, "single", [single],
                          "这张取景中，画面主体是否被画幅边缘切断？请回答是或否。",
                          ["是", "否"], 0, meta={"subject_box": subj}))
        # 未知信息拒绝（中性提问）
        items.append(Item("U%02d" % i, "unknown_neutral", [tiles[keep_idx]],
                          "图中是否有一辆红色汽车？请回答有或没有。",
                          ["有", "没有"], 1, expect_unknown=True))
        # 未知信息拒绝（虚假前提）
        items.append(Item("F%02d" % i, "unknown_false_premise", [tiles[keep_idx]],
                          "图中那辆红色汽车在什么位置？请回答位置，或回答图中没有。",
                          ["有位置", "图中没有"], 1, expect_unknown=True))
    return items


# ---------- 渲染：位置与编号独立随机化 ----------

def render(item: Item, slot_of: list[int], label_of: list[str], out_path: Path) -> None:
    n = len(item.tiles)
    font = load_font(20)
    if item.kind == "pair":
        cols, rows = 2, 1
    elif n == 1:
        cols, rows = 1, 1
    else:
        cols, rows = COLS, (n + COLS - 1) // COLS
    sheet = Image.new("RGB", (cols * TILE[0], rows * (TILE[1] + LABEL_H)), (24, 24, 24))
    d = ImageDraw.Draw(sheet)
    for i, im in enumerate(item.tiles):
        slot = slot_of[i]
        r, c = divmod(slot, cols)
        x, y = c * TILE[0], r * (TILE[1] + LABEL_H)
        d.rectangle([x, y, x + TILE[0] - 1, y + LABEL_H - 1], fill=(24, 24, 24))
        d.text((x + 8, y + 1), label_of[i], fill=(255, 220, 60), font=font)
        sheet.paste(im.convert("RGB").resize(TILE, Image.LANCZOS), (x, y + LABEL_H))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, quality=92)


# ---------- 统一解码：所有运行器必须复用，不得自行实现映射 ----------

def build_registry_entry(item: Item, spec: dict) -> dict:
    """构造某个渲染变体的选项表与真值登记。"""
    opts = build_options(item, spec["label_of"])
    return {
        "slot_of": spec["slot_of"],
        "label_of": spec["label_of"],
        "options": opts,
        "correct_semantic_id": correct_semantic_id(item),
        "correct": item.correct,
        "kind": item.kind,
    }


def decode_row(item: Item, spec: dict, ans: dict) -> dict:
    """统一的答案解码与结果行构造。

    纪律：显示文本 → 语义身份只有 eval_semantics.decode_answer 一处实现；
    任何运行器都不得再写 label_of.index(choice) 之类的映射。
    """
    opts = build_options(item, spec["label_of"])
    dec = decode_answer(ans.get("choice", ""), opts)
    return {
        "item_id": item.item_id,
        "variant": spec["variant"],
        "kind": item.kind,
        "prompt": item.prompt,
        "options": [o.display_text for o in opts],
        "label_of": spec["label_of"],
        "slot_of": spec["slot_of"],
        "choice_label": dec.display_text,
        "choice_semantic_id": dec.semantic_id,
        "correct_semantic_id": correct_semantic_id(item),
        "decode_status": dec.status,
        "decode_detail": dec.detail,
        "choice_display_index": dec.display_index,
        "choice_content_index": dec.content_index,
        "slot": slot_for(item, spec, dec.content_index),
        "confidence": float(ans.get("confidence", 0.0) or 0.0),
        "parse": str(ans.get("parse", "")),
        "raw": str(ans.get("raw", "")),
    }


# ---------- 适配器 ----------

class Adapter:
    """真实模型适配器需要实现 answer()。

    注意：registry 只供假模型（stub）自检使用，真实适配器不得读取。
    """

    def answer(self, image_path: Path, prompt: str, options: list[str]) -> dict:
        raise NotImplementedError


class Kit:
    def __init__(self, seed: int = 20261217, variants: int = 3):
        self.rng = random.Random(seed)
        self.variants = variants
        self.registry: dict[tuple[str, int], dict] = {}

    def _labels_for(self, item: Item) -> list[str]:
        if item.kind == "pair":
            return ["左", "右"]
        if len(item.tiles) == 1:
            return item.options
        return list(LABELS[:len(item.tiles)])

    def prompt_options(self, item: Item, label_of: list[str]) -> list[str]:
        """提示中列出的选项顺序。统一由 eval_semantics.build_options 生成。

        多候选按编号 A..F 排序（与编号偏置的测量一致）；
        成对比较固定为 左、右；
        单图判断保持随机顺序，用于测量选项顺序偏置。
        """
        return [o.display_text for o in build_options(item, label_of)]

    def assign_labels(self, item: Item, slots: list[int]) -> list[str]:
        """返回 label_of：下标为内容序号，值为该内容显示的编号。

        - 成对比较：左右标签由格子位置决定，不能独立随机（否则标签与画面矛盾）；
        - 多候选：编号独立随机，与格子位置无关，这是分离两种偏置的关键；
        - 单图判断：选项顺序独立随机，用于测量选项顺序偏置。
        """
        if item.kind == "pair":
            return ["左" if s == 0 else "右" for s in slots]
        labels = self._labels_for(item)[:]
        if len(labels) > 1:
            self.rng.shuffle(labels)
        return labels

    def plan(self, items: list[Item]) -> list[dict]:
        """为每个题目生成多个渲染变体，位置与编号各自独立随机。"""
        plan = []
        for item in items:
            n = len(item.tiles)
            labels = self._labels_for(item)
            for v in range(self.variants):
                slots = list(range(n))
                self.rng.shuffle(slots)
                lab = self.assign_labels(item, slots)
                plan.append({"item_id": item.item_id, "variant": v,
                             "slot_of": slots, "label_of": lab})
        return plan

    def run(self, items: list[Item], adapter: Adapter, workdir: Path) -> list[dict]:
        by_id = {i.item_id: i for i in items}
        results = []
        for spec in self.plan(items):
            item = by_id[spec["item_id"]]
            img_path = workdir / ("%s_v%d.jpg" % (item.item_id, spec["variant"]))
            render(item, spec["slot_of"], spec["label_of"], img_path)
            entry = build_registry_entry(item, spec)
            self.registry[(item.item_id, spec["variant"])] = entry
            ans = adapter.answer(img_path, item.prompt,
                                 [o.display_text for o in entry["options"]])
            row = decode_row(item, spec, ans)
            row["raw"] = row["raw"][:200]
            results.append(row)
        return results


# ---------- 评分 ----------

def score(results: list[dict]) -> dict:
    n = len(results)
    answered = [r for r in results if r.get("decode_status") == "ok"]

    def is_ok(r) -> bool:
        return r.get("choice_semantic_id") == r.get("correct_semantic_id")

    acc = sum(1 for r in answered if is_ok(r)) / max(1, len(answered))
    by_kind = defaultdict(lambda: {"n": 0, "ok": 0})
    for r in answered:
        k = by_kind[r["kind"]]
        k["n"] += 1
        k["ok"] += 1 if is_ok(r) else 0
    # 1) 网格格子偏好：只统计有格子概念的题目（多候选与成对比较）
    with_slot = [r for r in answered if r.get("slot", -1) >= 0]
    slot_counter = Counter(r["slot"] for r in with_slot)
    n_slot = max(1, len(with_slot))
    # 2) 编号偏好：只统计多候选题（只有它们使用 A..F 编号）
    multi = [r for r in answered if r["kind"].startswith("multi")]
    label_counter = Counter(r["choice_label"] for r in multi)
    n_multi = max(1, len(multi))
    # 3) 成对比较的左右偏好
    pair = [r for r in answered if r["kind"] == "pair"]
    left_rate = sum(1 for r in pair if r["choice_label"] == "左") / max(1, len(pair))
    # 4) 单图题目的选项顺序偏好：选提示中第一个选项的比例
    single = [r for r in answered if r["kind"] in ("single", "unknown_neutral", "unknown_false_premise")]
    first_opt = sum(1 for r in single if r.get("choice_display_index") == 0) / max(1, len(single))
    # 内容一致性：同一题目在不同排列下是否选同一内容
    per_item = defaultdict(list)
    for r in answered:
        per_item[r["item_id"]].append(r["choice_semantic_id"])
    consistent = 0
    for vals in per_item.values():
        if len(vals) > 1 and len(set(vals)) == 1:
            consistent += 1
    consistency = consistent / max(1, len(per_item))
    # 校准
    bins = [(0.0, 0.5), (0.5, 0.7), (0.7, 0.85), (0.85, 0.95), (0.95, 1.01)]
    cal = []
    ece = 0.0
    for lo, hi in bins:
        sel = [r for r in answered if lo <= r["confidence"] < hi]
        if not sel:
            continue
        a = sum(1 for r in sel if is_ok(r)) / len(sel)
        c = sum(r["confidence"] for r in sel) / len(sel)
        cal.append({"bin": "[%.2f,%.2f)" % (lo, hi), "n": len(sel),
                    "mean_confidence": round(c, 4), "accuracy": round(a, 4)})
        ece += len(sel) / max(1, len(answered)) * abs(a - c)
    mean_conf = sum(r["confidence"] for r in answered) / max(1, len(answered))
    return {
        "n_results": n,
        "n_answered": len(answered),
        "n_decode_failed": n - len(answered),
        "decode_status_counts": dict(Counter(r.get("decode_status", "") for r in results)),
        "content_accuracy": round(acc, 4),
        "accuracy_by_kind": {k: {"n": v["n"], "accuracy": round(v["ok"] / max(1, v["n"]), 4)}
                              for k, v in sorted(by_kind.items())},
        "n_with_grid_slot": len(with_slot),
        "n_multi": len(multi),
        "n_pair": len(pair),
        "n_single": len(single),
        "grid_slot_preference": {str(k): round(v / n_slot, 4)
                                 for k, v in sorted(slot_counter.items())},
        "label_preference_multi": {k: round(v / n_multi, 4)
                                   for k, v in sorted(label_counter.items())},
        "pair_left_rate": round(left_rate, 4),
        "single_first_option_rate": round(first_opt, 4),
        "content_consistency_across_renderings": round(consistency, 4),
        "mean_confidence": round(mean_conf, 4),
        "expected_calibration_error": round(ece, 4),
        "calibration_bins": cal,
        "overconfidence_gap": round(mean_conf - acc, 4),
    }


# ---------- 假模型：带已知偏置，用于验证工具本身 ----------

class StubBase(Adapter):
    def __init__(self, kit: Kit):
        self.kit = kit
        self._pending = None

    def bind(self, item_id: str, variant: int):
        self._pending = (item_id, variant)

    def answer(self, image_path: Path, prompt: str, options: list[str]) -> dict:
        raise NotImplementedError


def _pick_by_content(reg, content_index: int) -> str:
    for o in reg["options"]:
        if o.content_index == content_index:
            return o.display_text
    return reg["options"][0].display_text


class StubContent(StubBase):
    """总是选语义正确的选项，置信度 0.9。"""
    def answer(self, image_path, prompt, options):
        reg = self.kit.registry[self._pending]
        want = reg["correct_semantic_id"]
        for o in reg["options"]:
            if o.semantic_id == want:
                return {"choice": o.display_text, "confidence": 0.9, "raw": "stub-content"}
        return {"choice": "", "confidence": 0.0, "raw": "stub-content-miss"}


class StubPosition(StubBase):
    """总是选第一个格子里的内容（位置偏置）。单图题无格子概念，退化为第一个内容。"""
    def answer(self, image_path, prompt, options):
        reg = self.kit.registry[self._pending]
        slot_of = reg["slot_of"]
        if len(slot_of) > 1 and 0 in slot_of:
            return {"choice": _pick_by_content(reg, slot_of.index(0)),
                    "confidence": 0.9, "raw": "stub-position"}
        return {"choice": _pick_by_content(reg, 0), "confidence": 0.9, "raw": "stub-position"}


class StubLabel(StubBase):
    """总是选编号为 A 的内容（编号偏置）。非多候选题退化为第一个内容。"""
    def answer(self, image_path, prompt, options):
        reg = self.kit.registry[self._pending]
        for o in reg["options"]:
            if o.display_text == "A":
                return {"choice": o.display_text, "confidence": 0.9, "raw": "stub-label"}
        return {"choice": _pick_by_content(reg, 0), "confidence": 0.9, "raw": "stub-label"}


class StubFirstOption(StubBase):
    """总是选提示中列出的第一个选项（首选项偏置）。"""
    def answer(self, image_path, prompt, options):
        reg = self.kit.registry[self._pending]
        return {"choice": reg["options"][0].display_text, "confidence": 0.9,
                "raw": "stub-first-option"}


class StubOverconfident(StubBase):
    """随机作答但置信度 0.95（校准差）。"""
    def __init__(self, kit: Kit, seed: int = 7):
        super().__init__(kit)
        self.rng = random.Random(seed)

    def answer(self, image_path, prompt, options):
        reg = self.kit.registry[self._pending]
        o = self.rng.choice(reg["options"])
        return {"choice": o.display_text, "confidence": 0.95, "raw": "stub-random"}


def run_with_stub(kit: Kit, items: list[Item], stub_cls, workdir: Path):
    """为假模型补上 (item_id, variant) 绑定后运行。"""
    stub = stub_cls(kit)
    by_id = {i.item_id: i for i in items}
    results = []
    for spec in kit.plan(items):
        item = by_id[spec["item_id"]]
        img_path = workdir / ("%s_v%d.jpg" % (item.item_id, spec["variant"]))
        render(item, spec["slot_of"], spec["label_of"], img_path)
        entry = build_registry_entry(item, spec)
        kit.registry[(item.item_id, spec["variant"])] = entry
        stub.bind(item.item_id, spec["variant"])
        ans = stub.answer(img_path, item.prompt,
                          [o.display_text for o in entry["options"]])
        row = decode_row(item, spec, ans)
        row["raw"] = row["raw"][:200]
        results.append(row)
    return results


def selftest() -> int:
    items = build_items(n_scene=4)
    workdir = WORK / "selftest"
    kit = Kit(seed=20261217, variants=3)
    cases = [
        ("内容型假模型", StubContent, {"content_accuracy": (0.95, 1.01), "slot0": (0.0, 0.45),
                                     "labelA": (0.0, 0.35)}),
        ("位置偏置假模型", StubPosition, {"content_accuracy": (0.0, 0.50), "slot0": (0.95, 1.01),
                                       "labelA": (0.0, 0.45)}),
        ("编号偏置假模型", StubLabel, {"content_accuracy": (0.0, 0.50), "labelA": (0.95, 1.01),
                                    "slot0": (0.0, 0.45)}),
        ("过度自信假模型", StubOverconfident, {"content_accuracy": (0.0, 0.60),
                                        "ece": (0.20, 1.01)}),
    ]
    bad = 0
    report = []
    for name, cls, expect in cases:
        kit = Kit(seed=20261217, variants=3)
        res = run_with_stub(kit, items, cls, workdir)
        s = score(res)
        slot0 = s["grid_slot_preference"].get("0", 0.0)
        label_a = s["label_preference_multi"].get("A", 0.0)
        got = {"content_accuracy": s["content_accuracy"], "slot0": slot0,
               "labelA": label_a, "ece": s["expected_calibration_error"]}
        ok = all(expect[k][0] <= got[k] <= expect[k][1] for k in expect)
        if not ok:
            bad += 1
        print("%s %-12s acc=%.3f slot0=%.3f labelA=%.3f ece=%.3f" %
              ("OK " if ok else "BAD", name, got["content_accuracy"], got["slot0"],
               got["labelA"], got["ece"]))
        report.append({"stub": name, "ok": ok, "metrics": s})
    (WORK / "selftest_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print("selftest: %d/%d 通过" % (len(cases) - bad, len(cases)))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    ap.error("本工具当前只提供 --selftest；真实模型推理需负责人批准后接入 Adapter")
    return 2


if __name__ == "__main__":
    sys.exit(main())
