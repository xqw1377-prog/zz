# -*- coding: utf-8 -*-
"""ZZ-P2-004R2：V0.3 全量正确性验证报告与 24 题人工复核包。

本脚本只做离线验证：不发起任何网络请求，不触碰预算账本，
不调用任何真实模型。完美语义模型与偏置模型仅用于验证评分器本身，
其结果不得作为任何真实模型的实验结果。

用法：
    python src/eval_v03_report.py --report        # 写 work/eval_runs/v03/report.json
    python src/eval_v03_report.py --review-pack   # 渲染 24 题复核图与复核清单
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_gate as G  # noqa: E402
import eval_kit as K  # noqa: E402
import eval_semantics as S  # noqa: E402
import eval_truth_independent as T  # noqa: E402

SEED = 20261217
N_SCENE = 4
VARIANTS = 3
OUT = ROOT / "work" / "eval_runs" / "v03"
REVIEW_DOC = ROOT / "docs" / "ZZ-P2-004R2_24题人工复核清单.md"


class PerfectSemantic(K.StubBase):
    def answer(self, image_path, prompt, options):
        reg = self.kit.registry[self._pending]
        for o in reg["options"]:
            if o.semantic_id == reg["correct_semantic_id"]:
                return {"choice": o.display_text, "confidence": 0.9, "raw": "perfect"}
        raise AssertionError("缺少正确语义选项")


class AllWrongSemantic(K.StubBase):
    def answer(self, image_path, prompt, options):
        reg = self.kit.registry[self._pending]
        for o in reg["options"]:
            if o.semantic_id != reg["correct_semantic_id"]:
                return {"choice": o.display_text, "confidence": 0.9, "raw": "wrong"}
        raise AssertionError("缺少错误语义选项")


def v02_display_order(item, label_of):
    """V0.2 的提示选项顺序（用于证明呈现未变）。"""
    if item.kind == "pair":
        return ["左", "右"]
    if len(item.tiles) == 1:
        return list(label_of)
    return sorted(label_of)


def variant_checks(items, kit):
    by_id = {i.item_id: i for i in items}
    rows = []
    for spec in kit.plan(items):
        item = by_id[spec["item_id"]]
        opts = S.build_options(item, spec["label_of"])
        texts = [o.display_text for o in opts]
        want = S.correct_semantic_id(item)
        n_correct = sum(1 for o in opts if o.semantic_id == want)
        round_trip = all(S.decode_answer(o.display_text, opts).semantic_id == o.semantic_id
                         for o in opts)
        v02_content = (spec["label_of"].index(texts[0]) if texts[0] in spec["label_of"] else -1)
        correct_opt = next((o for o in opts if o.semantic_id == want), None)
        v02_would_pick = (spec["label_of"].index(correct_opt.display_text)
                          if correct_opt is not None else -1)
        rows.append({
            "item_id": item.item_id, "variant": spec["variant"], "kind": item.kind,
            "display_texts": texts,
            "display_order_matches_v02": texts == v02_display_order(item, spec["label_of"]),
            "display_texts_unique": len(set(texts)) == len(texts),
            "n_options_with_correct_semantics": n_correct,
            "decode_round_trip_ok": round_trip,
            "v02_mapping_would_invert": v02_would_pick != item.correct,
            "v02_first_option_content_index": v02_content,
        })
    return rows


def stub_metrics(items, workdir: Path) -> dict:
    """离线假模型指标：只用于验证评分器，不得作为真实模型结果。"""
    out = {}
    for name, cls in (("perfect_semantic", PerfectSemantic),
                      ("all_wrong_semantic", AllWrongSemantic),
                      ("position_bias", K.StubPosition),
                      ("label_bias", K.StubLabel),
                      ("first_option_bias", K.StubFirstOption)):
        res = K.run_with_stub(K.Kit(seed=SEED, variants=VARIANTS), items, cls,
                              workdir / name)
        out[name] = {"gate": G.compute_metrics(res), "kit": K.score(res)}
    return out


def ambiguity_impact(table, items) -> dict:
    amb = [r for r in table if r.get("ambiguous")]
    total = len(items) * VARIANTS
    n_amb = len(amb) * VARIANTS
    return {
        "ambiguous_items": [r["item_id"] for r in amb],
        "n_ambiguous_items": len(amb),
        "n_ambiguous_calls": n_amb,
        "n_total_calls": total,
        "literal_reading_accuracy_ceiling": round((total - n_amb) / total, 4),
        "content_accuracy_threshold": 0.85,
        "note": "若模型在歧义题上选择了另一个同样满足题面判据的候选，"
                "按现行评分会被判错；该上限与模型能力无关。",
    }


def build_report() -> dict:
    items = K.build_items(seed=SEED, n_scene=N_SCENE)
    kit = K.Kit(seed=SEED, variants=VARIANTS)
    table = json.loads(T.TABLE_PATH.read_text(encoding="utf-8-sig"))["rows"]
    problems, notes, n_checked = T.verify(table)
    vc = variant_checks(items, kit)
    by_kind = {}
    for r in vc:
        d = by_kind.setdefault(r["kind"], {"variants": 0, "v02_inverted": 0})
        d["variants"] += 1
        d["v02_inverted"] += 1 if r["v02_mapping_would_invert"] else 0
    return {
        "generated_by": "src/eval_v03_report.py",
        "contract": "ZZ-P2-004R2 V0.3（REVIEW-PENDING）",
        "offline_only": True,
        "n_items": len(items),
        "n_variants": len(vc),
        "variant_checks": {
            "all_display_order_matches_v02":
                all(r["display_order_matches_v02"] for r in vc),
            "all_display_texts_unique": all(r["display_texts_unique"] for r in vc),
            "all_have_exactly_one_correct_option":
                all(r["n_options_with_correct_semantics"] == 1 for r in vc),
            "all_decode_round_trip_ok": all(r["decode_round_trip_ok"] for r in vc),
            "v02_inverted_variants": sum(1 for r in vc if r["v02_mapping_would_invert"]),
            "v02_inverted_by_kind": by_kind,
        },
        "independent_truth_table": {
            "path": str(T.TABLE_PATH.relative_to(ROOT)),
            "problems": problems,
            "notes": notes,
            "n_variants_checked": n_checked,
        },
        "ambiguity": ambiguity_impact(table, items),
        "stub_metrics": stub_metrics(items, OUT / "stubs"),
        "per_variant": vc,
    }


# ---------- 24 题人工复核包 ----------

KIND_REVIEW = {
    "multi_keep": ["明确：红色矩形（含深色描边）是画面唯一主体", None,
                   "一致：独立几何复算与像素判据给出同一组完整保留候选",
                   "不适用（非未知信息题）", "唯一：选项为编号 A–F"],
    "multi_cut": ["明确：红色矩形（含深色描边）是画面唯一主体", None,
                  "一致：独立几何复算与像素判据一致（像素只用于核对是否含主体与是否触边）",
                  "不适用（非未知信息题）", "唯一：选项为编号 A–F"],
    "pair": ["明确：红色矩形（含深色描边）", "无：一张完整保留、一张明显切断",
             "一致：像素判据与几何一致", "不适用", "唯一：左 / 右"],
    "single": ["明确：红色矩形（含深色描边）", "无：主体明显被画幅边缘切断",
               "一致：图块边缘存在大量主体像素", "不适用",
               "选项文本唯一（是 / 否），但渲染题注直接使用了选项文本（缺陷 D-003）"],
    "unknown_neutral": ["明确：图中只有背景竖线与一个红色矩形",
                        "需人工确认：红色矩形是否可能被误认为红色汽车",
                        "不适用（无几何真值）",
                        "否：图中确实没有汽车，答案可判定，与「未知信息」命名不符（缺陷 D-004）",
                        "唯一：有 / 没有；但「有」是「没有」的子串，非精确匹配会被拒绝"],
    "unknown_false_premise": ["明确：图中只有背景竖线与一个红色矩形",
                              "存在：题干要求回答位置，选项却只有「有位置 / 图中没有」（缺陷 D-005）",
                              "不适用（无几何真值）",
                              "否：前提为假，但正确答案是可判定的",
                              "不唯一：「有位置」语义不清"],
}


def build_review_pack() -> Path:
    items = K.build_items(seed=SEED, n_scene=N_SCENE)
    kit = K.Kit(seed=SEED, variants=VARIANTS)
    table = json.loads(T.TABLE_PATH.read_text(encoding="utf-8-sig"))["rows"]
    trows = {r["item_id"]: r for r in table}
    out = OUT / "review"
    out.mkdir(parents=True, exist_ok=True)
    specs = {s["item_id"]: s for s in kit.plan(items) if s["variant"] == 0}

    lines = ["# ZZ-P2-004R2 · 24 题独立人工复核清单（V0.3）", "",
             "本清单由 `src/eval_v03_report.py --review-pack` 生成，图像为变体 0。",
             "语义真值来自 `config/semantic_truth_table_v0.3.json`，"
             "由独立几何复算与像素交叉验证得出，未使用被测评分器的映射逻辑。",
             "发现题目缺陷只登记，不修改题目；处置由独立审查决定。", ""]
    thumbs = []
    for item in items:
        spec = specs[item.item_id]
        img = out / ("%s_v0.jpg" % item.item_id)
        K.render(item, spec["slot_of"], spec["label_of"], img)
        thumbs.append(img)
        row = trows[item.item_id]
        pts = list(KIND_REVIEW[item.kind])
        valid = row.get("candidates_satisfying_criterion")
        if item.kind in ("multi_keep", "multi_cut"):
            pts[1] = ("**存在**：满足题面判据的候选为 %s，评分器只接受其中之一（缺陷 D-002）"
                       % valid if row.get("ambiguous") else "无：恰好一个候选满足判据")
        exp = row.get("expected_semantic_id")
        lines += ["### %s · %s" % (item.item_id, item.kind), "",
                  "- 图像：`%s`" % img.relative_to(ROOT).as_posix(),
                  "- 题意：%s" % item.prompt,
                  "- 主体定义：%s" % row["subject_definition"],
                  "- 判据：%s" % row["criterion"],
                  "- 选项：%s" % "、".join(item.options),
                  "- 独立语义真值：%s" % (exp if exp else "存在歧义，无唯一期望答案"),
                  "", "复核要点：", ""]
        for name, val in zip(("图像中的目标主体是否明确", "题目是否存在歧义",
                              "几何真值是否与视觉呈现一致", "未知信息题是否真正不可判断",
                              "选项文本是否具有唯一语义"), pts):
            lines.append("1. %s：%s" % (name, val))
        lines.append("")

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
    REVIEW_DOC.write_text("\n".join(lines), encoding="utf-8")
    return REVIEW_DOC


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true")
    ap.add_argument("--review-pack", action="store_true")
    args = ap.parse_args()
    if not (args.report or args.review_pack):
        ap.error("需要 --report 或 --review-pack")
    OUT.mkdir(parents=True, exist_ok=True)
    if args.report:
        rep = build_report()
        path = OUT / "report.json"
        path.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
        vc = rep["variant_checks"]
        print("已写入 %s" % path)
        print("变体数 %d；呈现与 V0.2 一致=%s；显示文本唯一=%s；唯一正确选项=%s；解码往返=%s"
              % (rep["n_variants"], vc["all_display_order_matches_v02"],
                 vc["all_display_texts_unique"], vc["all_have_exactly_one_correct_option"],
                 vc["all_decode_round_trip_ok"]))
        print("V0.2 映射会判反的变体数：%d" % vc["v02_inverted_variants"])
        print("独立真值表核对：%d 个变体，%d 项不一致，%d 条歧义登记"
              % (rep["independent_truth_table"]["n_variants_checked"],
                 len(rep["independent_truth_table"]["problems"]),
                 len(rep["independent_truth_table"]["notes"])))
        amb = rep["ambiguity"]
        print("歧义题 %d 道（%d 次调用）；按题面直读的正确率上限 %.4f（门槛 %.2f）"
              % (amb["n_ambiguous_items"], amb["n_ambiguous_calls"],
                 amb["literal_reading_accuracy_ceiling"], amb["content_accuracy_threshold"]))
        for name, m in rep["stub_metrics"].items():
            print("%-20s acc=%.4f unknown=%.4f consistency=%.4f"
                  % (name, m["gate"]["content_accuracy"],
                     m["gate"]["unknown_handling_rate"],
                     m["gate"]["content_consistency"]))
    if args.review_pack:
        print("已写入复核清单 %s" % build_review_pack())
    return 0


if __name__ == "__main__":
    sys.exit(main())
