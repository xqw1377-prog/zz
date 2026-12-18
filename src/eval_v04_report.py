# -*- coding: utf-8 -*-
"""ZZ-P2-004R3：V0.4 验证报告、24 题复核包与多随机种子属性测试。

全部离线：不发起任何网络请求，不触碰预算账本，不调用任何真实模型。
完美语义模型与偏置模型仅用于验证评分器，不得作为真实模型实验结果。

用法：
    python src/eval_v04_report.py --report
    python src/eval_v04_report.py --review-pack
    python src/eval_v04_report.py --property
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_bank_v04 as B  # noqa: E402
import eval_gate as G  # noqa: E402
import eval_kit as K  # noqa: E402
import eval_semantics as S  # noqa: E402
import eval_truth_v04 as T  # noqa: E402

SEED = 20261218
VARIANTS = 3
OUT = ROOT / "work" / "eval_runs" / "v04"
REVIEW_DOC = ROOT / "docs" / "ZZ-P2-004R3_24题人工复核清单.md"
PROPERTY_SEEDS = [20261218, 20261219, 20261220, 20261221, 20261222]


def _ans(choice, name, conf=0.9):
    return {"choice": choice, "confidence": conf, "raw": name, "parse": "stub"}


class PerfectSemantic:
    name = "perfect-semantic"

    def __call__(self, item, spec, entry, options):
        for o in entry["options"]:
            if o.semantic_id == entry["correct_semantic_id"]:
                return _ans(o.display_text, self.name)
        raise AssertionError("缺少正确语义选项")


class AllWrongSemantic:
    name = "all-wrong-semantic"

    def __call__(self, item, spec, entry, options):
        for o in entry["options"]:
            if o.semantic_id != entry["correct_semantic_id"]:
                return _ans(o.display_text, self.name)
        raise AssertionError("缺少错误语义选项")


class PositionBias:
    name = "position-bias"

    def __call__(self, item, spec, entry, options):
        slot_of = spec["slot_of"]
        pick = slot_of.index(0) if 0 in slot_of else 0
        for o in entry["options"]:
            if o.content_index == pick:
                return _ans(o.display_text, self.name)
        return _ans(options[0], self.name)


class LabelBias:
    name = "label-bias"

    def __call__(self, item, spec, entry, options):
        for o in entry["options"]:
            if o.display_text == "A":
                return _ans(o.display_text, self.name)
        return _ans(options[0], self.name)


class FirstOptionBias:
    name = "first-option-bias"

    def __call__(self, item, spec, entry, options):
        return _ans(options[0], self.name)


def run_policy(items, specs, policy, workdir: Path) -> list:
    by_id = {i.item_id: i for i in items}
    workdir.mkdir(parents=True, exist_ok=True)
    results = []
    for spec in specs:
        item = by_id[spec["item_id"]]
        img = workdir / B.opaque_name(item.item_id, spec["variant"])
        B.render(item, spec, img)
        entry = K.build_registry_entry(item, spec)
        options = [o.display_text for o in entry["options"]]
        results.append(K.decode_row(item, spec, policy(item, spec, entry, options)))
    return results


def variant_checks(items, specs) -> list:
    by_id = {i.item_id: i for i in items}
    rows = []
    for spec in specs:
        item = by_id[spec["item_id"]]
        opts = S.build_options(item, spec["label_of"])
        texts = [o.display_text for o in opts]
        want = S.correct_semantic_id(item)
        name = B.opaque_name(item.item_id, spec["variant"])
        rows.append({
            "item_id": item.item_id, "variant": spec["variant"], "kind": item.kind,
            "display_texts": texts,
            "display_texts_unique": len(set(texts)) == len(texts),
            "n_options_with_correct_semantics":
                sum(1 for o in opts if o.semantic_id == want),
            "decode_round_trip_ok": all(
                S.decode_answer(o.display_text, opts).semantic_id == o.semantic_id
                for o in opts),
            "filename_opaque": item.item_id not in name and name.startswith("img_"),
        })
    return rows


def distribution(items) -> dict:
    kinds = Counter(i.kind for i in items)
    states = Counter(i.meta.get("state") for i in items if i.meta.get("state"))
    single = Counter("cut" if i.correct == 0 else "not_cut"
                     for i in items if i.kind == "single")
    multi_idx = [i.correct for i in items if i.kind.startswith("multi")]
    return {
        "n_items": len(items),
        "by_kind": dict(sorted(kinds.items())),
        "by_state": dict(sorted(states.items())),
        "single_positive_negative": dict(sorted(single.items())),
        "multi_correct_indices": sorted(multi_idx),
        "multi_distinct_correct_indices": len(set(multi_idx)),
    }


def build_report() -> dict:
    items = B.build_items(SEED)
    specs = B.plan(items, SEED, VARIANTS)
    vc = variant_checks(items, specs)
    table = json.loads(T.TABLE_PATH.read_text(encoding="utf-8-sig"))["rows"]
    verify_problems = T.verify(table)
    stubs = {}
    for policy in (PerfectSemantic(), AllWrongSemantic(), PositionBias(),
                   LabelBias(), FirstOptionBias()):
        res = run_policy(items, specs, policy, OUT / "stubs" / policy.name)
        stubs[policy.name] = G.compute_metrics(res)
    return {
        "generated_by": "src/eval_v04_report.py",
        "contract": "ZZ-P2-004R3 V0.4（REVIEW-PENDING）",
        "offline_only": True,
        "item_seed": SEED,
        "n_items": len(items),
        "n_variants": len(vc),
        "distribution": distribution(items),
        "variant_checks": {
            "all_display_texts_unique": all(r["display_texts_unique"] for r in vc),
            "all_have_exactly_one_correct_option":
                all(r["n_options_with_correct_semantics"] == 1 for r in vc),
            "all_decode_round_trip_ok": all(r["decode_round_trip_ok"] for r in vc),
            "all_filenames_opaque": all(r["filename_opaque"] for r in vc),
        },
        "independent_truth_table": {
            "path": str(T.TABLE_PATH.relative_to(ROOT)),
            "verify_problems": verify_problems,
            "n_rows": len(table),
        },
        "stub_metrics": stubs,
        "per_variant": vc,
    }


def build_review_pack() -> Path:
    items = B.build_items(SEED)
    specs = B.plan(items, SEED, VARIANTS)
    by_id = {i.item_id: i for i in items}
    table = {r["item_id"]: r for r in
             json.loads(T.TABLE_PATH.read_text(encoding="utf-8-sig"))["rows"]}
    out = OUT / "review"
    out.mkdir(parents=True, exist_ok=True)
    first = {s["item_id"]: s for s in specs if s["variant"] == 0}

    lines = ["# ZZ-P2-004R3 · 24 题独立人工复核清单（V0.4）", "",
             "由 `src/eval_v04_report.py --review-pack` 生成，图像为变体 0。",
             "语义真值来自 `config/semantic_truth_table_v0.4.json`，"
             "由独立几何复算与渲染像素分析得出，不读取生成器的声明状态。", ""]
    thumbs = []
    for item in items:
        spec = first[item.item_id]
        img = out / B.opaque_name(item.item_id, 0)
        B.render(item, spec, img)
        thumbs.append(img)
        row = table[item.item_id]
        lines += ["### %s · %s（%s）" % (item.item_id, item.kind, row.get("bank_key")), "",
                  "- 图像：`%s`" % img.relative_to(ROOT).as_posix(),
                  "- 题意：%s" % item.prompt.replace("\n", " "),
                  "- 主体定义：%s" % row["subject_definition"],
                  "- 选项：%s" % "、".join(item.options),
                  "- 独立语义真值：%s" % row.get("expected_semantic_id"),
                  "- 独立推导与生成器声明一致：%s"
                  % ("是" if row.get("state_matches_declaration", True) else "否"),
                  "- 隐藏信息确实不可观察：%s"
                  % ("是" if row.get("hidden_information_unobservable", "不适用") else "否"),
                  ""]
    cols, pad = 4, 8
    ims = [Image.open(p) for p in thumbs]
    cw = max(i.size[0] for i in ims)
    ch = max(i.size[1] for i in ims)
    rows_n = -(-len(ims) // cols)
    sheet = Image.new("RGB", (cols * (cw + pad) + pad, rows_n * (ch + pad) + pad), (18, 18, 18))
    for i, im in enumerate(ims):
        r, c = divmod(i, cols)
        sheet.paste(im.convert("RGB"), (pad + c * (cw + pad), pad + r * (ch + pad)))
    sheet_path = OUT / "review_contact_sheet.jpg"
    sheet.save(sheet_path, quality=90)
    lines += ["## 复核用拼图", "", "- `%s`" % sheet_path.relative_to(ROOT).as_posix(), ""]
    REVIEW_DOC.parent.mkdir(parents=True, exist_ok=True)
    REVIEW_DOC.write_bytes("\n".join(lines).encode("utf-8"))
    return REVIEW_DOC


# ---------- 多随机种子属性测试 ----------

def property_checks(seed: int) -> dict:
    """对一个随机种子检查全部题库不变量。"""
    items = B.build_items(seed)
    specs = B.plan(items, seed, VARIANTS)
    problems = []
    if len(items) != 24:
        problems.append("题目数 %d 不是 24" % len(items))
    if len(specs) != 72:
        problems.append("变体数 %d 不是 72" % len(specs))

    scans = {i.item_id: [T.scan(t) for t in i.tiles] for i in items}
    rows = []
    for item in items:
        row, p = T.derive_item(item, scans[item.item_id])
        rows.append(row)
        problems.extend(p)
    n_none = sum(1 for r in rows if r.get("expected_semantic_id") is None)
    if n_none:
        problems.append("有 %d 道题没有唯一期望答案" % n_none)

    for item in items:
        boxes = item.meta.get("boxes") or []
        subj = item.meta["subject_box"]
        if any(not B.has_aspect(b) for b in boxes):
            problems.append("%s 存在非 3:2 取景框" % item.item_id)
        if any(B.kept_fraction(b, subj) <= 0 for b in boxes):
            problems.append("%s 存在完全不包含主体的候选" % item.item_id)
        if any(not B.boxes_distinct(boxes[i], boxes[j])
               for i in range(len(boxes)) for j in range(i + 1, len(boxes))):
            problems.append("%s 存在几何重复候选" % item.item_id)
        if len(set(item.options)) != len(item.options):
            problems.append("%s 选项文本重复" % item.item_id)
        if item.kind.startswith("multi"):
            areas = [B.box_area(b) for b in boxes]
            ca = B.box_area(boxes[item.correct])
            if not (any(a > ca for a in areas) and any(a < ca for a in areas)):
                problems.append("%s 正确答案可由面积规则推断" % item.item_id)
        if item.kind == "pair":
            ak, ac = B.box_area(boxes[0]), B.box_area(boxes[1])
            if abs(ak - ac) > B.PAIR_AREA_TOLERANCE * max(ak, ac):
                problems.append("%s 成对题两框面积差异过大" % item.item_id)

    dist = distribution(items)
    if dist["single_positive_negative"] != {"cut": 2, "not_cut": 2}:
        problems.append("单图题正负样本不均衡：%r" % dist["single_positive_negative"])
    if dist["multi_distinct_correct_indices"] < 3:
        problems.append("多候选题正确答案下标过于集中：%r" % dist["multi_correct_indices"])

    problems.extend(T.render_checks(items, specs, OUT / "property" / str(seed)))
    return {"seed": seed, "problems": problems, "distribution": dist,
            "n_items_without_unique_answer": n_none}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--review-pack", action="store_true")
    ap.add_argument("--property", action="store_true")
    args = ap.parse_args()
    if not (args.report or args.review_pack or args.property):
        ap.error("需要 --report、--review-pack 或 --property")
    OUT.mkdir(parents=True, exist_ok=True)
    if args.report:
        rep = build_report()
        path = OUT / "report.json"
        path.write_bytes(json.dumps(rep, ensure_ascii=False, indent=2).encode("utf-8"))
        vc = rep["variant_checks"]
        print("已写入 %s" % path)
        print("变体 %d；显示文本唯一=%s；唯一正确选项=%s；解码往返=%s；文件名不透明=%s"
              % (rep["n_variants"], vc["all_display_texts_unique"],
                 vc["all_have_exactly_one_correct_option"],
                 vc["all_decode_round_trip_ok"], vc["all_filenames_opaque"]))
        print("分布：%s" % json.dumps(rep["distribution"], ensure_ascii=False))
        print("独立真值表核对问题：%d" % len(rep["independent_truth_table"]["verify_problems"]))
        for name, m in rep["stub_metrics"].items():
            print("%-22s acc=%.4f unknown=%.4f cons=%.4f"
                  % (name, m["content_accuracy"], m["unknown_handling_rate"],
                     m["content_consistency"]))
    if args.review_pack:
        print("已写入复核清单 %s" % build_review_pack())
    if args.property:
        results = [property_checks(s) for s in PROPERTY_SEEDS]
        path = OUT / "property_report.json"
        path.write_bytes(json.dumps({"generated_by": "src/eval_v04_report.py",
                                     "seeds": PROPERTY_SEEDS,
                                     "formal_seed": SEED,
                                     "results": results},
                                    ensure_ascii=False, indent=2).encode("utf-8"))
        print("已写入 %s" % path)
        for r in results:
            print("seed=%d 问题=%d 无唯一答案=%d"
                  % (r["seed"], len(r["problems"]), r["n_items_without_unique_answer"]))
            for p in r["problems"][:10]:
                print("   BAD %s" % p)
        return 1 if any(r["problems"] for r in results) else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
