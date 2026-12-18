# -*- coding: utf-8 -*-
r"""C2 反例测试：模拟、stub、dry-run 及缺少真实调用证据的结果必须被判定器拒绝。

运行：.\.venv\Scripts\python.exe -m pytest tests/test_eval_gate_c2.py -q

全部使用自检夹具，不发起任何网络请求，不触碰真实预算账本。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import eval_gate as G  # noqa: E402


def _make(tmp_path, name, **kw):
    d = tmp_path / name
    ledger = d / "ledger.jsonl"
    G._write_synthetic_run(d, ledger_path=ledger, **kw)
    return d, ledger


def _judge(d, ledger):
    return G.judge(d, G.selftest_contract(), ledger_path=ledger)


def _rows(d):
    return [json.loads(x) for x in
            (d / "results.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]


def _write_rows(d, rows):
    with open(d / "results.jsonl", "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def _meta(d):
    return json.loads((d / "run_meta.json").read_text(encoding="utf-8"))


def _write_meta(d, meta):
    (d / "run_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2),
                                     encoding="utf-8")


def _ledger_rows(ledger):
    return [json.loads(x) for x in
            ledger.read_text(encoding="utf-8").splitlines() if x.strip()]


def _write_ledger(ledger, rows):
    with open(ledger, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def _assert_invalid(v, keyword):
    assert v["verdict"] == "INVALID", v
    assert v["reasons"], v
    assert any(keyword in r for r in v["reasons"]), v["reasons"]


# ---------- 正例：证据完整时不被误杀 ----------

def test_evidence_complete_run_is_not_invalid(tmp_path):
    d, ledger = _make(tmp_path, "ok")
    v = _judge(d, ledger)
    assert v["verdict"] == "PASS", v
    assert v["evidence"]["problems"] == []


# ---------- 运行元数据层反例 ----------

def test_simulated_flag_rejected(tmp_path):
    d, ledger = _make(tmp_path, "sim", simulated=True)
    _assert_invalid(_judge(d, ledger), "simulated")


def test_simulated_adapter_rejected(tmp_path):
    d, ledger = _make(tmp_path, "simadapter", adapter="simulated")
    _assert_invalid(_judge(d, ledger), "模拟/离线来源")


def test_stub_adapter_rejected(tmp_path):
    d, ledger = _make(tmp_path, "stub", adapter="stub")
    _assert_invalid(_judge(d, ledger), "模拟/离线来源")


def test_dry_run_rejected(tmp_path):
    d, ledger = _make(tmp_path, "dry", dry_run=True)
    _assert_invalid(_judge(d, ledger), "dry_run")


def test_remote_false_rejected(tmp_path):
    d, ledger = _make(tmp_path, "local", remote=False)
    _assert_invalid(_judge(d, ledger), "remote")


def test_missing_simulated_key_rejected(tmp_path):
    d, ledger = _make(tmp_path, "nosimkey")
    meta = _meta(d)
    meta.pop("simulated", None)
    _write_meta(d, meta)
    _assert_invalid(_judge(d, ledger), "simulated")


def test_missing_dry_run_key_rejected(tmp_path):
    d, ledger = _make(tmp_path, "nodrykey")
    meta = _meta(d)
    meta.pop("dry_run", None)
    _write_meta(d, meta)
    _assert_invalid(_judge(d, ledger), "dry_run")


def test_missing_adapter_rejected(tmp_path):
    d, ledger = _make(tmp_path, "noadapter")
    meta = _meta(d)
    meta["adapter_info"] = {"model": meta["model"], "remote": True}
    _write_meta(d, meta)
    _assert_invalid(_judge(d, ledger), "adapter")


def test_n_calls_mismatch_rejected(tmp_path):
    d, ledger = _make(tmp_path, "count", n_calls_override=99)
    _assert_invalid(_judge(d, ledger), "n_calls")


# ---------- 结果行层反例 ----------

def test_rows_without_request_id_rejected(tmp_path):
    d, ledger = _make(tmp_path, "norid", evidence=False)
    _assert_invalid(_judge(d, ledger), "request_id")


def test_duplicate_request_id_rejected(tmp_path):
    d, ledger = _make(tmp_path, "duprid")
    rows = _rows(d)
    rows[1]["request_id"] = rows[0]["request_id"]
    _write_rows(d, rows)
    _assert_invalid(_judge(d, ledger), "重复")


def test_missing_settled_rejected(tmp_path):
    d, ledger = _make(tmp_path, "nosettled")
    rows = _rows(d)
    rows[0].pop("settled", None)
    _write_rows(d, rows)
    _assert_invalid(_judge(d, ledger), "结算状态")


def test_actual_settlement_without_usage_rejected(tmp_path):
    d, ledger = _make(tmp_path, "nousage")
    rows = _rows(d)
    rows[0].pop("usage", None)
    _write_rows(d, rows)
    _assert_invalid(_judge(d, ledger), "usage")


def test_actual_settlement_without_cost_rejected(tmp_path):
    d, ledger = _make(tmp_path, "nocost")
    rows = _rows(d)
    rows[0]["cost_cny"] = 0
    _write_rows(d, rows)
    _assert_invalid(_judge(d, ledger), "费用")


def test_empty_results_rejected(tmp_path):
    d, ledger = _make(tmp_path, "empty")
    _write_rows(d, [])
    meta = _meta(d)
    meta["n_calls"] = 0
    _write_meta(d, meta)
    _assert_invalid(_judge(d, ledger), "没有真实调用证据")


# ---------- 预算账本层反例 ----------

def test_missing_ledger_rejected(tmp_path):
    d, _ = _make(tmp_path, "noledger")
    v = G.judge(d, G.selftest_contract(), ledger_path=d / "missing.jsonl")
    _assert_invalid(v, "预算账本")


def test_ledger_missing_reserve_rejected(tmp_path):
    d, ledger = _make(tmp_path, "noreserve")
    rows = [x for x in _ledger_rows(ledger) if x.get("type") != "reserve"]
    _write_ledger(ledger, rows)
    _assert_invalid(_judge(d, ledger), "预留记录")


def test_ledger_missing_settle_rejected(tmp_path):
    d, ledger = _make(tmp_path, "nosettle")
    rows = [x for x in _ledger_rows(ledger) if x.get("type") != "settle"]
    _write_ledger(ledger, rows)
    _assert_invalid(_judge(d, ledger), "结算记录")


def test_ledger_model_mismatch_rejected(tmp_path):
    d, ledger = _make(tmp_path, "othermodel")
    rows = _ledger_rows(ledger)
    rows[0]["model"] = "some-other-model"
    _write_ledger(ledger, rows)
    _assert_invalid(_judge(d, ledger), "不一致")


def test_unknown_settlement_without_reason_rejected(tmp_path):
    d, ledger = _make(tmp_path, "unknownsettle")
    rows = _rows(d)
    rows[0]["settled"] = "unknown"
    rows[0].pop("usage", None)
    rows[0].pop("cost_cny", None)
    _write_rows(d, rows)
    lrows = _ledger_rows(ledger)
    for x in lrows:
        if x.get("request_id") == rows[0]["request_id"] and x.get("type") == "settle":
            x["usage_known"] = True
            x["note"] = ""
    _write_ledger(ledger, lrows)
    _assert_invalid(_judge(d, ledger), "保守结算")


# ---------- V0.3 新增反例：语义身份与合同状态 ----------

def test_v02_rows_without_semantics_rejected(tmp_path):
    """V0.2 产物只有 choice_content / correct_content，不得按 V0.3 语义口径判定。"""
    d, ledger = _make(tmp_path, "v02rows")
    rows = _rows(d)
    for r in rows:
        r.pop("decode_status", None)
        r.pop("choice_semantic_id", None)
        r.pop("correct_semantic_id", None)
        r["choice_content"] = 0
        r["correct_content"] = 0
    _write_rows(d, rows)
    _assert_invalid(_judge(d, ledger), "语义身份字段")


def test_partially_missing_semantics_rejected(tmp_path):
    d, ledger = _make(tmp_path, "partialsem")
    rows = _rows(d)
    rows[3].pop("choice_semantic_id", None)
    _write_rows(d, rows)
    _assert_invalid(_judge(d, ledger), "语义身份字段")


def test_review_pending_contract_rejected(tmp_path):
    """V0.3 处于 REVIEW-PENDING 时，判定器必须拒绝，修复方不得自行批准。"""
    d, ledger = _make(tmp_path, "pending")
    c = G.selftest_contract()
    c["status"] = "REVIEW-PENDING"
    v = G.judge(d, c, ledger_path=ledger)
    _assert_invalid(v, "未获批准")


def test_semantic_scoring_ignores_display_position(tmp_path):
    """语义正确但显示位置不同的答案必须判对；位置不能进入评分。"""
    d, ledger = _make(tmp_path, "semantic")
    rows = _rows(d)
    for i, r in enumerate(rows):
        r["choice_semantic_id"] = r["correct_semantic_id"]
        r["decode_status"] = "ok"
        r["choice_display_index"] = i % 2
    _write_rows(d, rows)
    v = _judge(d, ledger)
    assert v["metrics"]["content_accuracy"] == 1.0, v["metrics"]
    assert v["metrics"]["scoring_basis"] == "semantic_id"


def test_wrong_semantics_not_rescued_by_position(tmp_path):
    d, ledger = _make(tmp_path, "wrongsem", flip=36)
    rows = _rows(d)
    for r in rows:
        r["choice_display_index"] = 0
    _write_rows(d, rows)
    v = _judge(d, ledger)
    assert v["metrics"]["content_accuracy"] < 1.0, v["metrics"]
    assert v["verdict"] == "FAIL", v

