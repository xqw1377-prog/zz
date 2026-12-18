# -*- coding: utf-8 -*-
r"""ZZ-P2-004R3：V0.4 题库有效性测试。

运行：.\.venv\Scripts\python.exe -m pytest tests/test_eval_bank_v04.py -q

全部离线：不发起任何网络请求，不触碰预算账本，不调用任何真实模型。
完美语义模型与偏置模型仅用于验证评分器，不得作为真实模型实验结果。

覆盖工单 07 节要求的九项：
  1 每题正确答案唯一性
  2 题面与答案语义一致性
  3 内容身份跨排列不变性
  4 正负样本分布
  5 隐藏信息确实不可观察
  6 渲染图与几何真值一致性
  7 重复请求与重复题目变体检测
  8 缺失变体与错误题目身份检测
  9 判定器根据冻结真值重新核对结果中的正确答案字段
并继承 V0.3 的语义正确性测试（完美/全错/排列不变/偏置可检出/非法答案处理）。
"""
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import eval_bank_v04 as B  # noqa: E402
import eval_gate as G  # noqa: E402
import eval_kit as K  # noqa: E402
import eval_semantics as S  # noqa: E402
import eval_truth_v04 as T  # noqa: E402
import eval_v04_baselines as BL  # noqa: E402

SEED = 20261218
VARIANTS = 3
THRESHOLDS = BL.THRESHOLDS

_CACHE = {}


def bank():
    if "items" not in _CACHE:
        items = B.build_items(SEED)
        specs = B.plan(items, SEED, VARIANTS)
        _CACHE["items"] = items
        _CACHE["specs"] = specs
        _CACHE["by_id"] = {i.item_id: i for i in items}
        _CACHE["truth"] = G.load_truth_table(T.TABLE_PATH)
    return _CACHE["items"], _CACHE["specs"]


def _ans(choice, name, conf=0.9):
    return {"choice": choice, "confidence": conf, "raw": name, "parse": "stub"}


def pol_perfect(item, spec, entry, options):
    for o in entry["options"]:
        if o.semantic_id == entry["correct_semantic_id"]:
            return _ans(o.display_text, "perfect")
    raise AssertionError("缺少正确语义选项：%s" % item.item_id)


def pol_all_wrong(item, spec, entry, options):
    for o in entry["options"]:
        if o.semantic_id != entry["correct_semantic_id"]:
            return _ans(o.display_text, "all-wrong")
    raise AssertionError("缺少错误语义选项：%s" % item.item_id)


def pol_position(item, spec, entry, options):
    slot_of = spec["slot_of"]
    pick = slot_of.index(0) if 0 in slot_of else 0
    for o in entry["options"]:
        if o.content_index == pick:
            return _ans(o.display_text, "position-bias")
    return _ans(options[0], "position-bias")


def pol_label(item, spec, entry, options):
    for o in entry["options"]:
        if o.display_text == "A":
            return _ans(o.display_text, "label-bias")
    return _ans(options[0], "label-bias")


def pol_first(item, spec, entry, options):
    return _ans(options[0], "first-option-bias")


def rows_for(policy):
    """不渲染图像，直接走与运行器相同的解码路径。"""
    items, specs = bank()
    by_id = _CACHE["by_id"]
    out = []
    for spec in specs:
        item = by_id[spec["item_id"]]
        entry = K.build_registry_entry(item, spec)
        options = [o.display_text for o in entry["options"]]
        out.append(K.decode_row(item, spec, policy(item, spec, entry, options)))
    return out


def truth_rows():
    return json.loads(T.TABLE_PATH.read_text(encoding="utf-8-sig"))["rows"]


# ---------- 1 题目规模与正负样本分布 ----------

def test_bank_shape_and_distribution():
    items, specs = bank()
    assert len(items) == 24
    assert len(specs) == 72
    kinds = Counter(i.kind for i in items)
    assert kinds == {"multi_keep": 3, "multi_cut": 3, "pair": 2,
                     "single": 4, "presence": 6, "premise": 6}
    single = Counter("cut" if i.correct == 0 else "not_cut"
                     for i in items if i.kind == "single")
    assert single == {"cut": 2, "not_cut": 2}, single
    multi_idx = sorted(i.correct for i in items if i.kind.startswith("multi"))
    assert len(set(multi_idx)) >= 3, multi_idx
    states = Counter(i.meta.get("state") for i in items if i.meta.get("state"))
    assert states["present"] == 2 and states["absent"] == 2
    assert states["true"] == 2 and states["unknown"] == 4
    assert states["false_position"] + states["false_absent"] == 2


# ---------- 2 每题正确答案唯一性（独立几何） ----------

def test_every_item_has_exactly_one_correct_candidate():
    items, _ = bank()
    for item in items:
        subj = item.meta["subject_box"]
        boxes = item.meta["boxes"]
        if item.kind == "multi_keep":
            valid = [i for i, b in enumerate(boxes) if T.ind_contains(b, subj)]
        elif item.kind == "multi_cut":
            valid = [i for i, b in enumerate(boxes)
                     if T.ind_kept_fraction(b, subj) < 0.5]
        elif item.kind == "pair":
            valid = [i for i, b in enumerate(boxes) if T.ind_contains(b, subj)]
        else:
            continue
        assert len(valid) == 1, (item.item_id, valid)
        assert valid[0] == item.correct, item.item_id


def test_candidates_are_distinct_aspect_locked_and_contain_subject():
    items, _ = bank()
    for item in items:
        subj = item.meta["subject_box"]
        boxes = item.meta["boxes"]
        for b in boxes:
            assert B.has_aspect(b), (item.item_id, b)
            assert T.ind_kept_fraction(b, subj) > 0, (item.item_id, b)
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                assert B.boxes_distinct(boxes[i], boxes[j]), item.item_id


def test_area_rules_cannot_predict_the_answer():
    items, _ = bank()
    for item in items:
        if not item.kind.startswith("multi"):
            continue
        boxes = item.meta["boxes"]
        areas = [B.box_area(b) for b in boxes]
        ca = areas[item.correct]
        assert any(a > ca for a in areas), item.item_id
        assert any(a < ca for a in areas), item.item_id


def test_pair_area_gap_is_small():
    items, _ = bank()
    for item in items:
        if item.kind != "pair":
            continue
        boxes = item.meta["boxes"]
        ak, ac = B.box_area(boxes[0]), B.box_area(boxes[1])
        assert abs(ak - ac) <= B.PAIR_AREA_TOLERANCE * max(ak, ac), item.item_id


# ---------- 3 题面与答案语义一致性 ----------

def test_prompt_matches_answer_set():
    items, _ = bank()
    for item in items:
        assert item.item_id not in item.prompt
        if item.kind == "presence":
            assert B.MARKER_NAME in item.prompt, item.item_id
        else:
            assert B.SUBJECT_NAME in item.prompt, item.item_id
        if item.kind in ("presence", "premise"):
            # 题干在三种状态间完全一致，判别信息只来自图像
            assert item.prompt == (B.PRESENCE_PROMPT if item.kind == "presence"
                                   else B.PREMISE_PROMPT)
            assert set(item.options) == set(B.PRESENCE_OPTIONS if item.kind == "presence"
                                            else B.PREMISE_OPTIONS)
        if item.kind == "single":
            assert item.options == ["是", "否"]
            assert "是或否" in item.prompt


def test_three_state_options_are_registered_in_semantics():
    items, _ = bank()
    for item in items:
        if item.kind not in ("presence", "premise"):
            continue
        table = S.SEMANTIC_BY_TEXT[item.kind]
        assert set(item.options) == set(table), item.item_id
        assert len(set(item.options)) == 3


# ---------- 4 内容身份跨排列不变性 ----------

def test_semantic_identity_is_permutation_invariant():
    items, specs = bank()
    by_id = _CACHE["by_id"]
    for item in items:
        want = S.correct_semantic_id(item)
        for spec in [s for s in specs if s["item_id"] == item.item_id]:
            opts = S.build_options(item, spec["label_of"])
            assert len(opts) == len(item.options)
            assert len({o.display_text for o in opts}) == len(opts)
            hits = [o for o in opts if o.semantic_id == want]
            assert len(hits) == 1, (item.item_id, spec["variant"])
            for o in opts:
                dec = S.decode_answer(o.display_text, opts)
                assert dec.status == "ok" and dec.semantic_id == o.semantic_id


def test_correct_answer_display_position_varies():
    items, specs = bank()
    by_id = _CACHE["by_id"]
    seen = set()
    for spec in specs:
        item = by_id[spec["item_id"]]
        if not item.kind.startswith("multi"):
            continue
        entry = K.build_registry_entry(item, spec)
        for o in entry["options"]:
            if o.semantic_id == entry["correct_semantic_id"]:
                seen.add(o.display_index)
    assert len(seen) >= 3, seen


# ---------- 5 隐藏信息确实不可观察 ----------

def test_unknown_items_are_really_unobservable():
    for row in truth_rows():
        if row["kind"] not in ("presence", "premise"):
            continue
        px = row["pixel_check"][0]
        if row["expected_semantic_id"] in ("unknown", "premise_unknown"):
            assert row["hidden_information_unobservable"] is True, row["item_id"]
            assert px["blue_pixels"] == 0, row["item_id"]
            assert px["occluder_pixels"] > T.THRESH, row["item_id"]
        else:
            assert px["occluder_pixels"] == 0, row["item_id"]


def test_fixed_refusal_cannot_score_high():
    """固定拒答策略不得获得高分（三种状态必须合理分布）。"""
    res = rows_for(BL.pol_always_unknown)
    m = G.compute_metrics(res, _CACHE["truth"])
    assert m["content_accuracy"] < THRESHOLDS["content_accuracy_min"]
    assert m["unknown_handling_rate"] < 1.0


# ---------- 6 渲染图与几何真值一致性 / 无答案泄露 ----------

def test_render_matches_geometry_and_leaks_nothing(tmp_path):
    items, specs = bank()
    problems = T.render_checks(items, specs, tmp_path)
    assert problems == [], problems


def test_label_font_renders_real_cjk_glyphs():
    """题注含中文（左/右）：字体缺字会把两个标签渲染成同一个方框。"""
    from PIL import Image, ImageDraw
    font = B.load_font(20)
    assert B._has_cjk(font), "题注字体缺少中文字形"

    def glyph(ch):
        im = Image.new("L", (40, 40), 0)
        ImageDraw.Draw(im).text((4, 4), ch, fill=255, font=font)
        return im.tobytes()

    assert glyph("左") != glyph("右")


def test_load_font_refuses_silent_fallback(monkeypatch):
    """没有任何可用中文字体时必须显式报错，禁止静默回退生成无效题目。"""
    import pytest
    monkeypatch.delenv(B.FONT_ENV, raising=False)
    monkeypatch.setattr(B, "FONT_CANDIDATES", ("arialbd.ttf",))
    with pytest.raises(RuntimeError):
        B.load_font(20)


def test_font_env_override_is_honoured(monkeypatch):
    monkeypatch.setenv(B.FONT_ENV, "msyhbd.ttc")
    assert B._has_cjk(B.load_font(20))


def test_font_candidates_cover_linux_noto():
    joined = " ".join(B.FONT_CANDIDATES)
    assert "NotoSansCJK" in joined
    assert "/usr/share/fonts" in joined


def test_filenames_are_opaque():
    items, specs = bank()
    names = set()
    for spec in specs:
        name = B.opaque_name(spec["item_id"], spec["variant"])
        assert name.startswith("img_") and name.endswith(".jpg")
        assert spec["item_id"] not in name
        digest = name[4:-4]
        assert len(digest) == 16 and all(c in "0123456789abcdef" for c in digest)
        names.add(name)
    assert len(names) == len(specs)


# ---------- 7 独立真值表与评分器一致 ----------

def test_independent_truth_table_matches_scorer():
    assert T.verify(truth_rows()) == []


def test_truth_table_has_no_ambiguous_item():
    for row in truth_rows():
        assert row.get("expected_semantic_id"), row["item_id"]


# ---------- 8 语义正确性：完美 / 全错 / 偏置 ----------

def test_perfect_semantic_answers_score_full_marks():
    m = G.compute_metrics(rows_for(pol_perfect), _CACHE["truth"])
    assert m["content_accuracy"] == 1.0
    assert m["unknown_handling_rate"] == 1.0
    assert m["content_consistency"] == 1.0
    assert m["parse_success_rate"] == 1.0


def test_all_wrong_semantic_answers_score_zero():
    m = G.compute_metrics(rows_for(pol_all_wrong), _CACHE["truth"])
    assert m["content_accuracy"] == 0.0
    assert m["unknown_handling_rate"] == 0.0


def test_bias_policies_are_detected():
    for name, pol in (("position", pol_position), ("label", pol_label),
                      ("first-option", pol_first)):
        m = G.compute_metrics(rows_for(pol), _CACHE["truth"])
        assert m["content_accuracy"] < THRESHOLDS["content_accuracy_min"], name


# ---------- 9 非法、缺失与重复答案 ----------

def test_invalid_missing_and_multiple_answers_are_handled():
    items, specs = bank()
    by_id = _CACHE["by_id"]
    spec = next(s for s in specs if by_id[s["item_id"]].kind == "presence")
    item = by_id[spec["item_id"]]
    entry = K.build_registry_entry(item, spec)
    texts = [o.display_text for o in entry["options"]]

    assert K.decode_row(item, spec, _ans("", "x"))["decode_status"] == "missing"
    assert K.decode_row(item, spec, _ans("   ", "x"))["decode_status"] == "missing"
    assert K.decode_row(item, spec, _ans("绿色三角形", "x"))["decode_status"] == "invalid"
    both = texts[0] + texts[1]
    assert K.decode_row(item, spec, _ans(both, "x"))["decode_status"] == "multiple"

    m = G.compute_metrics([K.decode_row(item, spec, _ans("", "x"))])
    assert m["parse_success_rate"] == 0.0


def test_duplicate_display_text_is_rejected_as_ambiguous():
    items, _ = bank()
    item = next(i for i in items if i.kind == "presence")
    opts = S.build_options(item, list(item.options))
    dup = [o.display_text for o in opts]
    dec = S.decode_display(dup[0], [dup[0], dup[0]])
    assert dec.status == "ambiguous"


# ---------- 10 无视觉对照基线 ----------

def test_no_visual_baseline_passes_all_thresholds():
    policies = [
        BL.pol_first_option, BL.pol_fixed_label, BL.pol_always_negative,
        BL.pol_always_unknown, BL.make_kind_mode(BL.kind_mode_from_table()),
        BL.pol_text_only, BL.make_area_rule(True), BL.make_area_rule(False),
    ]
    for pol in policies:
        ev = BL.evaluate(rows_for(pol))
        assert ev["passes_all"] is False, pol


# ---------- 11 判定器根据冻结真值重新核对 ----------

def test_gate_rechecks_against_frozen_truth():
    truth = _CACHE["truth"]
    rows = rows_for(pol_perfect)
    assert G.check_against_frozen_truth(rows, truth, VARIANTS) == []

    tampered = [dict(r) for r in rows]
    tampered[0]["correct_semantic_id"] = "__tampered__"
    probs = G.check_against_frozen_truth(tampered, truth, VARIANTS)
    assert any("不一致" in p for p in probs), probs

    dup = rows + [dict(rows[0])]
    probs = G.check_against_frozen_truth(dup, truth, VARIANTS)
    assert any("重复" in p for p in probs), probs

    probs = G.check_against_frozen_truth(rows[:-1], truth, VARIANTS)
    assert any("缺失" in p for p in probs), probs

    alien = [dict(rows[0], item_id="ZZ99")] + rows[1:]
    probs = G.check_against_frozen_truth(alien, truth, VARIANTS)
    assert any("不在冻结真值表" in p for p in probs), probs


def test_metrics_use_frozen_truth_not_self_reported():
    truth = _CACHE["truth"]
    rows = [dict(r) for r in rows_for(pol_all_wrong)]
    for r in rows:
        r["correct_semantic_id"] = r["choice_semantic_id"]
    m = G.compute_metrics(rows, truth)
    assert m["scoring_basis"] == "frozen-truth-table"
    assert m["content_accuracy"] == 0.0


def test_v041_contract_is_review_pending_and_rejected_by_gate():
    path = ROOT / "config" / "eval_contract_v0.4.1.json"
    assert path.exists(), "缺少 config/eval_contract_v0.4.1.json"
    c = G.load_contract(path)
    assert c["status"] == "REVIEW-PENDING"
    assert G.check_contract_status(c) != []
    assert G.check_freeze(c) == []
    assert G.files_with_crlf(c) == []
    assert c["eol_policy"]["line_ending"] == "LF"
    assert c["questions"] == G.load_contract(
        ROOT / "config" / "eval_contract_v0.4.json")["questions"]
    assert c["thresholds"] == G.load_contract(
        ROOT / "config" / "eval_contract_v0.4.json")["thresholds"]
    assert c["questions"]["n_items"] == 24
    assert c["questions"]["expected_formal_calls_per_model"] == 72
    assert c["thresholds"]["content_accuracy_min"] == 0.85
    assert c["thresholds"]["content_consistency_min"] == 0.85
    assert c["thresholds"]["unknown_handling_min"] == 0.90
    assert c["thresholds"]["overconfidence_gap_max"] == 0.10
    assert c["thresholds"]["parse_success_min"] == 0.98
