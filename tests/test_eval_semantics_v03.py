# -*- coding: utf-8 -*-
r"""ZZ-P2-004R2：V0.3 语义正确性十项测试与 72 变体全量验证。

运行：.\.venv\Scripts\python.exe -m pytest tests/test_eval_semantics_v03.py -q

全部离线：不发起任何网络请求，不触碰预算账本。
完美语义模型与偏置模型仅用于验证评分器，不得作为真实模型实验结果。
"""
import itertools
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import eval_gate as G  # noqa: E402
import eval_kit as K  # noqa: E402
import eval_semantics as S  # noqa: E402

SEED = 20261217
N_SCENE = 4
VARIANTS = 3
N_CALLS = N_SCENE * 6 * VARIANTS  # 72


@pytest.fixture(scope="module")
def items():
    return K.build_items(seed=SEED, n_scene=N_SCENE)


@pytest.fixture(scope="module")
def by_id(items):
    return {i.item_id: i for i in items}


class PerfectSemantic(K.StubBase):
    """按稳定语义身份作答的完美模型（离线验证用）。"""

    def answer(self, image_path, prompt, options):
        reg = self.kit.registry[self._pending]
        want = reg["correct_semantic_id"]
        for o in reg["options"]:
            if o.semantic_id == want:
                return {"choice": o.display_text, "confidence": 0.9,
                        "raw": "perfect-semantic"}
        raise AssertionError("该变体没有正确语义选项：%r" % (self._pending,))


class AllWrongSemantic(K.StubBase):
    """永远选择语义上错误的选项（离线验证用）。"""

    def answer(self, image_path, prompt, options):
        reg = self.kit.registry[self._pending]
        want = reg["correct_semantic_id"]
        for o in reg["options"]:
            if o.semantic_id != want:
                return {"choice": o.display_text, "confidence": 0.9,
                        "raw": "wrong-semantic"}
        raise AssertionError("该变体没有错误语义选项：%r" % (self._pending,))


def run_stub(items, stub_cls, workdir):
    kit = K.Kit(seed=SEED, variants=VARIANTS)
    return K.run_with_stub(kit, items, stub_cls, workdir)


def labels_of(item):
    """该题型的候选显示文本全集（与 V0.2 的 _labels_for 一致）。"""
    if item.kind == "pair":
        return ["左", "右"]
    if len(item.tiles) == 1:
        return list(item.options)
    return list(K.LABELS[:len(item.tiles)])


# ---------- 测试 1-4：完美与全错语义答案 ----------

def test_01_perfect_semantic_content_accuracy_100(items, tmp_path):
    res = run_stub(items, PerfectSemantic, tmp_path)
    m = G.compute_metrics(res)
    assert len(res) == N_CALLS
    assert m["n_answered"] == N_CALLS
    assert m["content_accuracy"] == 1.0, m


def test_02_perfect_semantic_unknown_handling_100(items, tmp_path):
    res = run_stub(items, PerfectSemantic, tmp_path)
    m = G.compute_metrics(res)
    assert m["n_unknown_items"] == N_SCENE * 2 * VARIANTS
    assert m["unknown_handling_rate"] == 1.0, m


def test_03_perfect_semantic_cross_permutation_consistency_100(items, tmp_path):
    res = run_stub(items, PerfectSemantic, tmp_path)
    m = G.compute_metrics(res)
    assert m["n_items_with_multiple_variants"] == N_SCENE * 6
    assert m["content_consistency"] == 1.0, m


def test_04_all_wrong_semantic_content_accuracy_0(items, tmp_path):
    res = run_stub(items, AllWrongSemantic, tmp_path)
    m = G.compute_metrics(res)
    assert m["n_answered"] == N_CALLS
    assert m["content_accuracy"] == 0.0, m
    assert m["unknown_handling_rate"] == 0.0, m


# ---------- 测试 5：任意选项排列不改变语义判分 ----------

def test_05_any_option_permutation_keeps_semantic_scoring(items):
    for item in items:
        want = S.correct_semantic_id(item)
        base = None
        for perm in itertools.permutations(labels_of(item)):
            opts = S.build_options(item, list(perm))
            sids = [o.semantic_id for o in opts]
            assert len(set(sids)) == len(opts), (item.item_id, perm)
            if base is None:
                base = set(sids)
            assert set(sids) == base, (item.item_id, perm)
            hits = [o for o in opts if o.semantic_id == want]
            assert len(hits) == 1, (item.item_id, perm, sids)
            dec = S.decode_answer(hits[0].display_text, opts)
            assert dec.status == "ok" and dec.semantic_id == want, (item.item_id, perm)
            for o in opts:
                if o.semantic_id == want:
                    continue
                d = S.decode_answer(o.display_text, opts)
                assert d.status == "ok" and d.semantic_id != want, (item.item_id, perm, o)


# ---------- 测试 6-8：三种偏置仍可检出 ----------

def test_06_position_bias_still_detected(items, tmp_path):
    s = K.score(run_stub(items, K.StubPosition, tmp_path))
    assert s["grid_slot_preference"]["0"] >= 0.95, s["grid_slot_preference"]


def test_07_label_bias_still_detected(items, tmp_path):
    s = K.score(run_stub(items, K.StubLabel, tmp_path))
    assert s["label_preference_multi"]["A"] >= 0.95, s["label_preference_multi"]


def test_08_first_option_bias_still_detected(items, tmp_path):
    s = K.score(run_stub(items, K.StubFirstOption, tmp_path))
    assert s["n_single"] == N_SCENE * 3 * VARIANTS
    assert s["single_first_option_rate"] == 1.0, s["single_first_option_rate"]


# ---------- 测试 9：非法、缺失与重复答案 ----------

def test_09_illegal_missing_and_duplicate_answers(items, by_id):
    single = by_id["S00"]
    opts = S.build_options(single, ["是", "否"])
    assert S.decode_answer("", opts).status == "missing"
    assert S.decode_answer(None, opts).status == "missing"
    assert S.decode_answer("   ", opts).status == "missing"
    assert S.decode_answer("也许", opts).status == "invalid"
    assert S.decode_answer("是与否", opts).status == "multiple"
    # 同一选项重复出现不是合法答案，不得被静默接受
    assert S.decode_answer("是是", opts).status == "invalid"
    for st in ("missing", "invalid", "multiple"):
        d = S.decode_answer({"missing": "", "invalid": "也许", "multiple": "是与否"}[st], opts)
        assert d.semantic_id is None and d.content_index == -1

    # 选项显示文本重复属于题目缺陷：解码必须报 ambiguous，构造必须直接报错
    dup = [S.Option("cut", "tile0", "是", 0, 0), S.Option("not_cut", "tile0", "是", 1, 1)]
    assert S.decode_answer("是", dup).status == "ambiguous"
    with pytest.raises(ValueError):
        S.build_options(single, ["是", "是"])

    # 「有」是「没有」的子串：非精确匹配不得被误判为合法选项
    unk = S.build_options(by_id["U00"], ["有", "没有"])
    assert S.decode_answer("没有", unk).status == "ok"
    assert S.decode_answer("没有车", unk).status == "multiple"
    assert S.decode_answer("有", unk).status == "ok"


# ---------- 测试 10：多候选与成对题无回归 ----------

def test_10_multi_and_pair_mapping_unchanged_from_v02(items, by_id):
    kit = K.Kit(seed=SEED, variants=VARIANTS)
    checked = 0
    for spec in kit.plan(items):
        item = by_id[spec["item_id"]]
        if item.kind not in ("multi_keep", "multi_cut", "pair"):
            continue
        opts = S.build_options(item, spec["label_of"])
        for o in opts:
            assert o.content_index == spec["label_of"].index(o.display_text)
            assert o.semantic_id == "cand%d" % o.content_index
        expected_order = (["左", "右"] if item.kind == "pair"
                          else sorted(spec["label_of"]))
        assert [o.display_text for o in opts] == expected_order
        checked += 1
    assert checked == N_SCENE * 3 * VARIANTS


# ---------- 72 变体全量正确性验证 ----------

def test_all_72_variants_decode_round_trip(items, by_id):
    kit = K.Kit(seed=SEED, variants=VARIANTS)
    specs = kit.plan(items)
    assert len(specs) == N_CALLS
    for spec in specs:
        item = by_id[spec["item_id"]]
        opts = S.build_options(item, spec["label_of"])
        texts = [o.display_text for o in opts]
        assert len(set(texts)) == len(texts), (item.item_id, spec["variant"])
        want = S.correct_semantic_id(item)
        assert sum(1 for o in opts if o.semantic_id == want) == 1
        for o in opts:
            d = S.decode_answer(o.display_text, opts)
            assert d.status == "ok"
            assert d.semantic_id == o.semantic_id
            assert d.display_index == o.display_index
            assert d.content_index == o.content_index


def test_plan_identical_to_v02(items):
    """V0.3 只修映射层：题目排列、RNG 消耗与呈现必须与 V0.2 完全一致。"""

    def v02_plan(items, seed, variants):
        rng = random.Random(seed)
        plan = []
        for item in items:
            n = len(item.tiles)
            if item.kind == "pair":
                labels = ["左", "右"]
            elif n == 1:
                labels = list(item.options)
            else:
                labels = list(K.LABELS[:n])
            for v in range(variants):
                slots = list(range(n))
                rng.shuffle(slots)
                if item.kind == "pair":
                    lab = ["左" if s == 0 else "右" for s in slots]
                else:
                    lab = labels[:]
                    if len(lab) > 1:
                        rng.shuffle(lab)
                plan.append({"item_id": item.item_id, "variant": v,
                             "slot_of": slots, "label_of": lab})
        return plan

    kit = K.Kit(seed=SEED, variants=VARIANTS)
    assert kit.plan(items) == v02_plan(items, SEED, VARIANTS)


def test_v02_mapping_still_inverts_single_items(items, by_id):
    """反例存档：V0.2 的 label_of.index(choice) 在单图题上与内容下标混用。"""
    kit = K.Kit(seed=SEED, variants=VARIANTS)
    inverted = 0
    total = 0
    for spec in kit.plan(items):
        item = by_id[spec["item_id"]]
        if not S.is_single_tile(item):
            continue
        total += 1
        opts = S.build_options(item, spec["label_of"])
        correct_opt = next(o for o in opts
                           if o.semantic_id == S.correct_semantic_id(item))
        if spec["label_of"].index(correct_opt.display_text) != item.correct:
            inverted += 1
    assert total == N_SCENE * 3 * VARIANTS
    assert inverted > 0, "冻结数据上应能复现 V0.2 的语义反转"
