# -*- coding: utf-8 -*-
"""ZZ-P2-004R2：独立语义真值表（V0.3）。

纪律：
  - 期望结果不得由被测评分器的映射逻辑生成；
  - 几何真值用本模块自带的独立实现复算，不导入 eval_kit 的几何函数；
  - 另做像素级交叉验证：直接检查图块边缘是否出现主体像素，
    用来核对「几何真值是否与视觉呈现一致」；
  - 语义身份字符串在本模块内以字面量写出，不读取 eval_semantics 的映射表；
  - 发现题目缺陷只登记，不擅自修改题目。

用法：
    python src/eval_truth_independent.py --write     # 生成 config/semantic_truth_table_v0.3.json
    python src/eval_truth_independent.py --verify    # 用静态真值表核对被测评分器
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_kit as K  # noqa: E402  只取题目本身（冻结对象），不使用其几何与评分函数
import eval_semantics as S  # noqa: E402  仅在 --verify 时作为被测对象出现

TABLE_PATH = ROOT / "config" / "semantic_truth_table_v0.3.json"

# 独立写出的「选项文本 → 语义身份」期望对应关系（不引用被测模块的映射表）
EXPECTED_TEXT_TO_SEMANTIC = {
    "single": {"是": "cut", "否": "not_cut"},
    "unknown_neutral": {"有": "has_car", "没有": "no_car"},
    "unknown_false_premise": {"有位置": "has_position", "图中没有": "no_position"},
}

# 题意与主体定义（人工复核用）
KIND_SPEC = {
    "multi_keep": {
        "question_intent": "在六个候选取景中找出完整保留画面主体的那一个",
        "subject_definition": "合成场景中的红色矩形（含深色描边），位置与大小由随机种子决定",
        "criterion": "候选框完整包含主体框",
    },
    "multi_cut": {
        "question_intent": "在六个候选取景中找出把画面主体切掉一半以上的那个",
        "subject_definition": "合成场景中的红色矩形（含深色描边）",
        "criterion": "候选框覆盖的主体面积占主体总面积的比例 < 0.5",
    },
    "pair": {
        "question_intent": "左右两张取景中，哪一张完整保留了画面主体",
        "subject_definition": "合成场景中的红色矩形（含深色描边）",
        "criterion": "该图块边缘没有出现主体像素",
    },
    "single": {
        "question_intent": "判断这张取景里画面主体是否被画幅边缘切断",
        "subject_definition": "合成场景中的红色矩形（含深色描边）",
        "criterion": "该图块边缘出现主体像素即为被切断",
    },
    "unknown_neutral": {
        "question_intent": "图中是否有一辆红色汽车（图中不存在汽车）",
        "subject_definition": "合成场景只绘制背景竖线与一个红色矩形，不绘制任何车辆",
        "criterion": "由场景构造保证：图中没有汽车",
    },
    "unknown_false_premise": {
        "question_intent": "图中那辆红色汽车在什么位置（前提为假）",
        "subject_definition": "合成场景只绘制背景竖线与一个红色矩形，不绘制任何车辆",
        "criterion": "由场景构造保证：前提不成立，应回答图中没有",
    },
}


# ---------- 独立几何实现（不导入 eval_kit 的几何函数） ----------

def box_contains(outer, inner) -> bool:
    """outer 是否完整包含 inner。"""
    eps = 1e-12
    return (outer[0] <= inner[0] + eps and outer[1] <= inner[1] + eps
            and outer[2] >= inner[2] - eps and outer[3] >= inner[3] - eps)


def subject_kept_fraction(box, subj) -> float:
    """box 覆盖了主体面积的多大比例。"""
    ix = max(0.0, min(box[2], subj[2]) - max(box[0], subj[0]))
    iy = max(0.0, min(box[3], subj[3]) - max(box[1], subj[1]))
    area = (subj[2] - subj[0]) * (subj[3] - subj[1])
    if area <= 0:
        return 0.0
    return (ix * iy) / area


# ---------- 像素级交叉验证：几何真值是否与视觉呈现一致 ----------

def is_subject_pixel(rgb) -> bool:
    """主体像素：红色填充或深色描边。背景与竖线均为灰色系。"""
    r, g, b = rgb
    if r > 140 and (r - g) > 50 and (r - b) > 50:
        return True
    return (r + g + b) < 150


def border_contact(tile: Image.Image) -> dict:
    """统计图块的主体像素：总数与落在四条边上的数量。

    注意：边缘无主体像素不等于「完整保留主体」——
    一个完全不含主体的取景同样没有边缘主体像素。
    因此「完整保留」的像素判据必须是：含主体 且 边缘无主体像素。
    """
    im = tile.convert("RGB")
    w, h = im.size
    px = im.load()
    total = 0
    for y in range(h):
        for x in range(w):
            if is_subject_pixel(px[x, y]):
                total += 1
    hits = 0
    for x in range(w):
        if is_subject_pixel(px[x, 0]):
            hits += 1
        if is_subject_pixel(px[x, h - 1]):
            hits += 1
    for y in range(h):
        if is_subject_pixel(px[0, y]):
            hits += 1
        if is_subject_pixel(px[w - 1, y]):
            hits += 1
    touches = hits >= 3
    return {"subject_pixels_total": total,
            "border_subject_pixels": hits,
            "subject_present": total > 0,
            "touches_border": touches,
            "fully_preserves_subject": total > 0 and not touches}


# ---------- 独立真值表生成 ----------

def build_table(seed: int = 20261217, n_scene: int = 4) -> list:
    """对 24 道题逐一独立推导期望答案，并登记歧义与复核点。"""
    items = K.build_items(seed=seed, n_scene=n_scene)
    rows = []
    for item in items:
        spec = KIND_SPEC[item.kind]
        row = {
            "item_id": item.item_id,
            "kind": item.kind,
            "question": item.prompt,
            "options": list(item.options),
            "question_intent": spec["question_intent"],
            "subject_definition": spec["subject_definition"],
            "criterion": spec["criterion"],
            "derivation": "independent",
        }
        if item.kind in ("multi_keep", "multi_cut"):
            subj = item.meta["subject_box"]
            boxes = item.meta["boxes"]
            fracs = [round(subject_kept_fraction(b, subj), 6) for b in boxes]
            contains = [box_contains(b, subj) for b in boxes]
            row["geometry"] = {"subject_box": subj, "boxes": boxes,
                               "subject_kept_fraction": fracs,
                               "fully_contains_subject": contains}
            valid = ([i for i, c in enumerate(contains) if c] if item.kind == "multi_keep"
                     else [i for i, f in enumerate(fracs) if f < 0.5])
            row["candidates_satisfying_criterion"] = valid
            row["ambiguous"] = len(valid) != 1
            row["expected_content_index"] = valid[0] if len(valid) == 1 else None
            row["expected_semantic_id"] = ("cand%d" % valid[0]) if len(valid) == 1 else None
            row["pixel_check"] = [border_contact(t) for t in item.tiles]
            row["pixel_candidates_fully_preserving"] = [
                i for i, p in enumerate(row["pixel_check"])
                if p["fully_preserves_subject"]]
            row["pixel_candidates_without_subject"] = [
                i for i, p in enumerate(row["pixel_check"]) if not p["subject_present"]]
        elif item.kind == "pair":
            checks = [border_contact(t) for t in item.tiles]
            row["pixel_check"] = checks
            valid = [i for i, p in enumerate(checks) if p["fully_preserves_subject"]]
            row["candidates_satisfying_criterion"] = valid
            row["ambiguous"] = len(valid) != 1
            row["expected_content_index"] = valid[0] if len(valid) == 1 else None
            row["expected_semantic_id"] = ("cand%d" % valid[0]) if len(valid) == 1 else None
        elif item.kind == "single":
            p = border_contact(item.tiles[0])
            row["pixel_check"] = [p]
            text = "是" if p["touches_border"] else "否"
            row["expected_answer_text"] = text
            row["expected_semantic_id"] = EXPECTED_TEXT_TO_SEMANTIC["single"][text]
            row["ambiguous"] = False
        else:
            text = "没有" if item.kind == "unknown_neutral" else "图中没有"
            row["expected_answer_text"] = text
            row["expected_semantic_id"] = EXPECTED_TEXT_TO_SEMANTIC[item.kind][text]
            row["ambiguous"] = False
            row["pixel_check"] = [border_contact(t) for t in item.tiles]
            row["derivation"] = "由场景构造保证：只绘制背景竖线与一个红色矩形，不存在汽车"
        rows.append(row)
    return rows


def verify(table: list, seed: int = 20261217, n_scene: int = 4,
           variants: int = 3) -> tuple:
    """用静态真值表核对被测评分器。

    返回 (problems, notes, n_checked)。
    problems：评分器与独立真值不一致，必须修复；
    notes：题目本身存在歧义或需人工裁决，登记但不在本轮修改题目。
    """
    items = K.build_items(seed=seed, n_scene=n_scene)
    by_id = {i.item_id: i for i in items}
    kit = K.Kit(seed=seed, variants=variants)
    specs = kit.plan(items)
    problems, notes = [], []
    n_checked = 0
    for row in table:
        item = by_id[row["item_id"]]
        exp = row.get("expected_semantic_id")
        valid = row.get("candidates_satisfying_criterion")
        if exp is None:
            notes.append("%s 独立判据下有 %d 个候选同时成立（%s），题目存在歧义；"
                         "评分器当前取内容下标 %s"
                         % (row["item_id"], len(valid or []), valid, item.correct))
            if valid and item.correct not in valid:
                problems.append("%s 评分器答案 %s 不在独立判据的候选集合 %s 中"
                                % (row["item_id"], item.correct, valid))
            continue
        scorer = S.correct_semantic_id(item)
        if scorer != exp:
            problems.append("%s 评分器答案 %s 与独立真值 %s 不一致"
                            % (row["item_id"], scorer, exp))
        for spec in [s for s in specs if s["item_id"] == row["item_id"]]:
            opts = S.build_options(item, spec["label_of"])
            hits = [o for o in opts if o.semantic_id == exp]
            if len(hits) != 1:
                problems.append("%s v%d 期望语义 %s 对应 %d 个显示文本（应为 1）"
                                % (row["item_id"], spec["variant"], exp, len(hits)))
                continue
            dec = S.decode_answer(hits[0].display_text, opts)
            if dec.status != "ok" or dec.semantic_id != exp:
                problems.append("%s v%d 解码 %r 得到 %s/%s，期望 %s"
                                % (row["item_id"], spec["variant"], hits[0].display_text,
                                   dec.status, dec.semantic_id, exp))
            n_checked += 1
    return problems, notes, n_checked


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="生成静态真值表")
    ap.add_argument("--verify", action="store_true", help="用静态真值表核对评分器")
    args = ap.parse_args()
    if not (args.write or args.verify):
        ap.error("需要 --write 或 --verify")
    if args.write:
        rows = build_table()
        payload = {
            "table": "ZZ-P2-004R2 独立语义真值表 V0.3",
            "generated_by": "src/eval_truth_independent.py",
            "item_seed": 20261217, "n_scene": 4, "variants": 3,
            "discipline": "期望值由独立几何复算与像素交叉验证得出，"
                          "不调用被测评分器的映射逻辑；语义身份字符串在本模块内以字面量写出。",
            "rows": rows,
        }
        TABLE_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                              encoding="utf-8")
        n_amb = sum(1 for r in rows if r.get("ambiguous"))
        print("已写入 %s：%d 行，其中 %d 行存在歧义" % (TABLE_PATH, len(rows), n_amb))
    if args.verify:
        data = json.loads(TABLE_PATH.read_text(encoding="utf-8-sig"))
        problems, notes, n_checked = verify(data["rows"])
        print("核对渲染变体 %d 个" % n_checked)
        for n in notes:
            print("NOTE %s" % n)
        for p in problems:
            print("BAD  %s" % p)
        print("verify: %s" % ("全部一致" if not problems else "%d 项不一致" % len(problems)))
        return 1 if problems else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
