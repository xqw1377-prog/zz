# -*- coding: utf-8 -*-
"""ZZ-P2-004R3：V0.4 独立语义真值表。

纪律（与 V0.3 一致并加强）：

  - 期望答案**不从生成器的声明状态读取**，而是独立推导：
      * 几何：模块自带实现，不导入 eval_bank_v04 的几何函数；
      * 像素：直接分析渲染出来的图块颜色分布；
  - 语义身份字符串在本模块内以字面量写出，不读取 eval_semantics 的映射表；
  - 发现答案不唯一、渲染与几何不一致、隐藏信息其实可观察时，
    立即登记为问题，不做静默修正。

用法：
    python src/eval_truth_v04.py --write
    python src/eval_truth_v04.py --verify
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageStat

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_bank_v04 as B  # noqa: E402  只取题目与渲染结果，不取其声明状态

TABLE_PATH = ROOT / "config" / "semantic_truth_table_v0.4.json"
SEED = 20261218
VARIANTS = 3

# 独立写出的「选项文本 → 语义身份」对应关系
EXPECTED_TEXT_TO_SEMANTIC = {
    "single": {"是": "cut", "否": "not_cut"},
    "presence": {"有": "present", "没有": "absent", "无法判断": "unknown"},
    "premise": {"成立": "premise_true", "不成立": "premise_false",
                "无法判断": "premise_unknown"},
}

# 独立写出的题意与主体定义（人工复核用）
KIND_SPEC = {
    "multi_keep": ("在六个候选取景中找出完整保留红色矩形的那一个",
                   "合成场景中的红色矩形（含深色描边），题干已明确点名"),
    "multi_cut": ("在六个候选取景中找出把红色矩形切掉一半以上的那个",
                  "合成场景中的红色矩形（含深色描边），题干已明确点名"),
    "pair": ("左右两张取景中，哪一张完整保留了红色矩形",
             "合成场景中的红色矩形（含深色描边），题干已明确点名"),
    "single": ("判断这张取景里红色矩形是否被画幅边缘切断",
               "合成场景中的红色矩形（含深色描边），题干已明确点名"),
    "presence": ("判断这张取景中是否存在蓝色圆形：存在 / 不存在 / 无法判断",
                 "蓝色圆形标记；被灰色斜纹遮挡块遮住的区域不可观察"),
    "premise": ("判断「蓝色圆形位于红色矩形左侧」这一命题：成立 / 不成立 / 无法判断",
                "蓝色圆形标记与红色矩形；被遮挡块遮住的区域不可观察"),
}


# ---------- 独立几何（不导入题库的几何函数） ----------

def ind_kept_fraction(box, subj) -> float:
    ix = max(0.0, min(box[2], subj[2]) - max(box[0], subj[0]))
    iy = max(0.0, min(box[3], subj[3]) - max(box[1], subj[1]))
    area = (subj[2] - subj[0]) * (subj[3] - subj[1])
    return (ix * iy) / area if area > 0 else 0.0


def ind_contains(box, subj) -> bool:
    return (box[0] <= subj[0] and box[1] <= subj[1]
            and box[2] >= subj[2] and box[3] >= subj[3])


# ---------- 像素分类 ----------

def classify(rgb) -> str:
    r, g, b = rgb
    if r > 140 and (r - g) > 50 and (r - b) > 50:
        return "red"
    if b > 140 and (b - r) > 50 and (b - g) > 25:
        return "blue"
    if max(r, g, b) - min(r, g, b) <= 10 and 80 <= r <= 115:
        return "occluder"
    if r + g + b < 150:
        return "dark"
    return "bg"


def scan(img: Image.Image) -> dict:
    """统计各类像素数量与包围盒。"""
    im = img.convert("RGB")
    w, h = im.size
    px = im.load()
    counts = {"red": 0, "blue": 0, "occluder": 0, "dark": 0, "bg": 0,
              "subject": 0}
    boxes = {"red": [w, h, -1, -1], "blue": [w, h, -1, -1],
             "occluder": [w, h, -1, -1], "subject": [w, h, -1, -1]}
    border_red = 0
    for y in range(h):
        for x in range(w):
            k = classify(px[x, y])
            counts[k] += 1
            if k in boxes:
                bb = boxes[k]
                if x < bb[0]:
                    bb[0] = x
                if y < bb[1]:
                    bb[1] = y
                if x > bb[2]:
                    bb[2] = x
                if y > bb[3]:
                    bb[3] = y
            if k in ("red", "dark"):
                counts["subject"] += 1
                bb = boxes["subject"]
                if x < bb[0]:
                    bb[0] = x
                if y < bb[1]:
                    bb[1] = y
                if x > bb[2]:
                    bb[2] = x
                if y > bb[3]:
                    bb[3] = y
            if k == "red" and (x in (0, w - 1) or y in (0, h - 1)):
                border_red += 1
    out = {"size": [w, h], "counts": counts, "border_red_pixels": border_red}
    for k, bb in boxes.items():
        out[k + "_bbox"] = bb if counts[k] > 0 else None
    return out


THRESH = 12  # 判定「可见」的最小像素数


def border_subject(img: Image.Image) -> int:
    """图块四条边上出现的主体像素（红色填充或深色描边）数量。

    多候选、成对与单图题的场景里没有其他深色物体，
    因此深色像素只可能来自主体描边。
    """
    im = img.convert("RGB")
    w, h = im.size
    px = im.load()
    n = 0
    for x in range(w):
        for y in (0, h - 1):
            if classify(px[x, y]) in ("red", "dark"):
                n += 1
    for y in range(h):
        for x in (0, w - 1):
            if classify(px[x, y]) in ("red", "dark"):
                n += 1
    return n


def touches_edge(s) -> bool:
    """渲染图块里，主体（含描边）是否贴到画幅边缘。"""
    bb = s.get("subject_bbox")
    if bb is None:
        return False
    w, h = s["size"]
    return bb[0] <= 1 or bb[1] <= 1 or bb[2] >= w - 2 or bb[3] >= h - 2


def px_summary(s) -> dict:
    return {"subject_bbox": s.get("subject_bbox"),
            "touches_tile_edge": touches_edge(s),
            "red_pixels": s["counts"]["red"]}


def derive_item(item, scans) -> tuple:
    """从几何与像素独立推导期望语义身份，返回 (row, problems)。"""
    kind = item.kind
    problems = []
    row = {
        "item_id": item.item_id,
        "kind": kind,
        "bank_key": item.meta.get("bank_key"),
        "question": item.prompt,
        "options": list(item.options),
        "question_intent": KIND_SPEC[kind][0],
        "subject_definition": KIND_SPEC[kind][1],
        "derivation": "independent-geometry-and-pixels",
    }

    if kind in ("multi_keep", "multi_cut"):
        subj = item.meta["subject_box"]
        boxes = item.meta["boxes"]
        fracs = [round(ind_kept_fraction(b, subj), 6) for b in boxes]
        contains = [ind_contains(b, subj) for b in boxes]
        valid = ([i for i, c in enumerate(contains) if c] if kind == "multi_keep"
                 else [i for i, f in enumerate(fracs) if f < 0.5])
        row["geometry"] = {"subject_box": subj, "boxes": boxes,
                           "kept_fraction": fracs, "contains_subject": contains}
        row["candidates_satisfying_criterion"] = valid
        row["pixel_check"] = [px_summary(s) for s in scans]
        if len(valid) != 1:
            problems.append("%s 独立判据下有 %d 个候选满足条件：%s"
                            % (item.item_id, len(valid), valid))
            row["expected_semantic_id"] = None
        else:
            row["expected_content_index"] = valid[0]
            row["expected_semantic_id"] = "cand%d" % valid[0]
            px = row["pixel_check"][valid[0]]
            if px["red_pixels"] < THRESH:
                problems.append("%s 正确候选里看不到主体" % item.item_id)
            if kind == "multi_keep" and px["touches_tile_edge"]:
                problems.append("%s 正确候选几何上完整保留，但渲染后主体贴到画幅边缘，"
                                "视觉上存在歧义" % item.item_id)
            if kind == "multi_cut" and not px["touches_tile_edge"]:
                problems.append("%s 正确候选几何上被切断，但渲染后主体没有贴到画幅边缘，"
                                "视觉上存在歧义" % item.item_id)

    elif kind == "pair":
        subj = item.meta["subject_box"]
        boxes = item.meta["boxes"]
        valid = [i for i, b in enumerate(boxes) if ind_contains(b, subj)]
        row["geometry"] = {"subject_box": subj, "boxes": boxes}
        row["candidates_satisfying_criterion"] = valid
        row["pixel_check"] = [px_summary(s) for s in scans]
        if len(valid) != 1:
            problems.append("%s 成对题独立判据下有 %d 个候选满足条件：%s"
                            % (item.item_id, len(valid), valid))
            row["expected_semantic_id"] = None
        else:
            row["expected_content_index"] = valid[0]
            row["expected_semantic_id"] = "cand%d" % valid[0]
            for i, px in enumerate(row["pixel_check"]):
                expect_touch = (i != valid[0])
                if px["touches_tile_edge"] != expect_touch:
                    problems.append("%s 第 %d 张图的像素表现与几何真值不符：%r"
                                    % (item.item_id, i, px))

    elif kind == "single":
        subj = item.meta["subject_box"]
        box = item.meta["boxes"][0]
        contains = ind_contains(box, subj)
        px = px_summary(scans[0])
        row["geometry"] = {"subject_box": subj, "boxes": [box],
                           "kept_fraction": round(ind_kept_fraction(box, subj), 6),
                           "contains_subject": contains}
        row["pixel_check"] = [px]
        if px["red_pixels"] < THRESH:
            problems.append("%s 单图题里看不到主体" % item.item_id)
        if contains and px["touches_tile_edge"]:
            problems.append("%s 几何上完整保留，但渲染后主体贴到画幅边缘，视觉上存在歧义"
                            % item.item_id)
        if (not contains) and (not px["touches_tile_edge"]):
            problems.append("%s 几何上被切断，但渲染后主体没有贴到画幅边缘，视觉上存在歧义"
                            % item.item_id)
        text = "否" if contains else "是"
        row["expected_answer_text"] = text
        row["expected_semantic_id"] = EXPECTED_TEXT_TO_SEMANTIC["single"][text]

    else:
        s = scans[0]
        blue = s["counts"]["blue"] > THRESH
        occ = s["counts"]["occluder"] > THRESH
        red = s["counts"]["red"] > THRESH
        row["pixel_check"] = [{"blue_pixels": s["counts"]["blue"],
                               "occluder_pixels": s["counts"]["occluder"],
                               "red_pixels": s["counts"]["red"],
                               "blue_bbox": s["blue_bbox"], "red_bbox": s["red_bbox"]}]
        row["hidden_information_unobservable"] = bool(occ and not blue)
        if kind == "presence":
            if blue:
                sid = "present"
            elif occ:
                sid = "unknown"
            else:
                sid = "absent"
        else:
            if not red:
                problems.append("%s 前提题里看不到红色矩形，命题无法评估" % item.item_id)
                sid = None
            elif blue:
                mb, sb = s["blue_bbox"], s["red_bbox"]
                sid = ("premise_true" if (mb and sb and mb[2] <= sb[0])
                       else "premise_false")
            elif occ:
                sid = "premise_unknown"
            else:
                sid = "premise_false"
        row["expected_semantic_id"] = sid
        if sid in ("unknown", "premise_unknown") and not row["hidden_information_unobservable"]:
            problems.append("%s 判为不可观察，但隐藏信息其实可从图像判断" % item.item_id)

    declared = item.meta.get("state")
    if declared is not None:
        expected_of = {
            "presence": {"present": "present", "absent": "absent", "unknown": "unknown"},
            "premise": {"true": "premise_true", "false_position": "premise_false",
                        "false_absent": "premise_false", "unknown": "premise_unknown"},
        }[kind].get(declared)
        row["declared_state"] = declared
        row["state_matches_declaration"] = (row.get("expected_semantic_id") == expected_of)
        if not row["state_matches_declaration"]:
            problems.append("%s 独立推导 %r 与生成器声明状态 %r（期望 %r）不一致"
                            % (item.item_id, row.get("expected_semantic_id"),
                               declared, expected_of))
    return row, problems


# ---------- 渲染检查：答案泄露与呈现一致性 ----------

# JPEG 容器自带的字段，不构成任何答案线索
BENIGN_IMAGE_INFO = {"jfif", "jfif_density", "jfif_unit", "jfif_version", "dpi"}


def caption_pixels(img: Image.Image) -> int:
    """题注色（亮黄）像素数量：渲染题注时使用的颜色。"""
    im = img.convert("RGB")
    w, h = im.size
    px = im.load()
    n = 0
    for y in range(h):
        for x in range(w):
            r, g, b = px[x, y]
            if r > 200 and g > 180 and b < 120:
                n += 1
    return n


def render_checks(items, specs, out_dir: Path) -> list:
    problems = []
    by_id = {i.item_id: i for i in items}
    out_dir.mkdir(parents=True, exist_ok=True)
    for spec in specs:
        if spec["variant"] != 0:
            continue
        item = by_id[spec["item_id"]]
        path = out_dir / B.opaque_name(item.item_id, 0)
        B.render(item, spec, path)
        if item.item_id in path.name:
            problems.append("%s 文件名泄露题号：%s" % (item.item_id, path.name))
        with Image.open(path) as im:
            extra = sorted(set(im.info) - BENIGN_IMAGE_INFO)
            if extra:
                problems.append("%s 图像带有额外元数据：%r" % (item.item_id, extra))
            if len(item.tiles) == 1:
                if im.size != B.TILE:
                    problems.append("%s 单图题渲染尺寸 %r，应为 %r（不得含题注带）"
                                    % (item.item_id, im.size, B.TILE))
                    continue
                if caption_pixels(im) > 0:
                    problems.append("%s 单图题渲染出题注色像素，疑似泄露选项文本"
                                    % item.item_id)
                ref = item.tiles[0].convert("RGB").resize(B.TILE)
                diff = ImageChops.difference(im.convert("RGB"), ref)
                mad = sum(ImageStat.Stat(diff).mean) / 3.0
                if mad > 10.0:
                    problems.append("%s 单图题渲染与图块差异过大（平均差 %.2f）"
                                    % (item.item_id, mad))
            else:
                if caption_pixels(im) == 0:
                    problems.append("%s 多候选/成对题渲染缺少编号题注，选项随机化无法呈现"
                                    % item.item_id)
                if item.kind == "pair":
                    bands = [im.crop((c * B.TILE[0], 0, (c + 1) * B.TILE[0], B.LABEL_H))
                             .convert("RGB").tobytes() for c in range(2)]
                    if bands[0] == bands[1]:
                        problems.append("%s 成对题左右题注渲染完全相同，疑似字体缺字方框"
                                        % item.item_id)
    return problems


def build_table(seed: int = SEED, variants: int = VARIANTS, out_dir: Path | None = None):
    items = B.build_items(seed)
    specs = B.plan(items, seed, variants)
    scans = {i.item_id: [scan(t) for t in i.tiles] for i in items}
    rows, problems = [], []
    for item in items:
        row, p = derive_item(item, scans[item.item_id])
        rows.append(row)
        problems.extend(p)
    problems.extend(render_checks(items, specs,
                                  out_dir or (ROOT / "work" / "eval_runs" / "v04" / "render_check")))
    return items, specs, rows, problems


def verify(rows, seed: int = SEED, variants: int = VARIANTS) -> list:
    """用静态真值表核对被测评分器。"""
    import eval_semantics as S
    items = B.build_items(seed)
    by_id = {i.item_id: i for i in items}
    specs = B.plan(items, seed, variants)
    problems = []
    for row in rows:
        item = by_id[row["item_id"]]
        exp = row.get("expected_semantic_id")
        if exp is None:
            problems.append("%s 独立真值无法确定，无法核对评分器" % row["item_id"])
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
    return problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    if not (args.write or args.verify):
        ap.error("需要 --write 或 --verify")
    if args.write:
        items, specs, rows, problems = build_table()
        payload = {
            "table": "ZZ-P2-004R3 独立语义真值表 V0.4",
            "generated_by": "src/eval_truth_v04.py",
            "item_seed": SEED, "variants": VARIANTS,
            "discipline": "期望值由独立几何复算与渲染像素分析得出，"
                          "不读取生成器的声明状态，不调用被测评分器的映射逻辑；"
                          "语义身份字符串在本模块内以字面量写出。",
            "rows": rows,
        }
        # 统一写 LF：冻结依据是 Git 可复现字节，换行格式不得依赖平台
        TABLE_PATH.write_bytes(json.dumps(payload, ensure_ascii=False, indent=2)
                               .encode("utf-8"))
        print("已写入 %s：%d 行" % (TABLE_PATH, len(rows)))
        for p in problems:
            print("BAD  %s" % p)
        print("生成阶段问题：%d" % len(problems))
    if args.verify:
        data = json.loads(TABLE_PATH.read_text(encoding="utf-8-sig"))
        probs = verify(data["rows"])
        for p in probs:
            print("BAD  %s" % p)
        print("verify: %s" % ("全部一致" if not probs else "%d 项不一致" % len(probs)))
        return 1 if probs else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
