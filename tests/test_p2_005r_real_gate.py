# -*- coding: utf-8 -*-
"""ZZ-P2-005R：真实调用链路收口的单元测试。

覆盖：
  - HTTP 错误响应先完整解析、再脱敏保留配额诊断字段；
  - 真实联调检查点的核验：缺失、失败、夹具/模拟、模型不一致、合同版本不一致、缺少调用证据；
  - 正式入口在检查点未通过时必须拒绝，且不得发出任何请求。

全部离线：不发起任何网络请求，不触碰真实预算账本。
"""
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import eval_gate as G  # noqa: E402
import gemini_http as H  # noqa: E402
import run_eval_v041 as R  # noqa: E402

MODEL = "gemini-3.1-pro-preview"
CONTRACT_REL = "config/eval_contract_v0.4.1_approved.json"


@pytest.fixture()
def contract():
    return G.load_contract(ROOT / CONTRACT_REL)


def _ledger(tmp_path, request_id, model=MODEL, kind="probe",
            success=True, usage_known=True):
    rows = [
        {"type": "reserve", "request_id": request_id, "model": model, "kind": kind,
         "estimate_cny": 0.01},
        {"type": "settle", "request_id": request_id, "model": model, "kind": kind,
         "cost_cny": 0.01, "success": success, "usage_known": usage_known},
    ]
    path = tmp_path / "ledger.jsonl"
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows),
                    encoding="utf-8")
    return path


def _checkpoint(tmp_path, contract, ledger, request_id="probe-t1", model=MODEL, **over):
    ck = {
        "status": "PASS",
        "model": model,
        "kind": "probe",
        "request_id": request_id,
        "simulated": False,
        "selftest_fixture": False,
        "adapter_info": {"adapter": "gemini-generateContent", "model": model,
                         "remote": True},
        "contract_path": CONTRACT_REL,
        "contract_status": "APPROVED",
        "contract_fingerprint": R.contract_fingerprint(contract),
        "truth_table": contract["truth_table"],
        "truth_fingerprint": R.truth_fingerprint(contract["truth_table"]),
        "ledger": str(ledger),
        "evidence": {"text_sha256": "AB" * 32},
    }
    ck.update(over)
    path = tmp_path / "checkpoint.json"
    path.write_text(json.dumps(ck, ensure_ascii=False), encoding="utf-8")
    return path


def _verify(path, contract, ledger, **kw):
    return R.verify_checkpoint(path, model=MODEL, contract=contract,
                               contract_path=CONTRACT_REL, ledger_path=ledger, **kw)


# ---------- HTTP 错误诊断 ----------

def test_429_diagnostics_keep_quota_fields():
    diag = H.parse_error_diagnostics(H.QUOTA_429_BODY, 429)
    assert diag["parsed"] is True
    assert diag["grpc_status"] == "RESOURCE_EXHAUSTED"
    assert diag["body_truncated"] is False
    v = diag["quota_violations"][0]
    assert v["quota_id"] == "GenerateRequestsPerDayPerProjectPerModel-FreeTier"
    assert str(v["quota_metric"]).endswith("generate_content_free_tier_requests")
    assert v["quota_value"] == "0"
    assert v["quota_dimensions"]["model"] == MODEL
    assert diag["retry_delay"] == "41s"
    assert diag["error_info"][0]["reason"] == "RATE_LIMIT_EXCEEDED"
    assert diag["message_quota"]["limit"] == 0


def test_diagnostics_redact_key_and_key_like_token():
    body = json.dumps({"error": {
        "code": 400, "status": "INVALID_ARGUMENT",
        "message": "key SECRET-KEY-123 and AIzaSyDUMMYDUMMYDUMMY1234 rejected",
        "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo",
                     "reason": "API_KEY_INVALID",
                     "metadata": {"key": "AIzaSyDUMMYDUMMYDUMMY1234"}}]}})
    diag = H.parse_error_diagnostics(body, 400, "SECRET-KEY-123")
    blob = json.dumps(diag, ensure_ascii=False)
    assert "SECRET-KEY-123" not in blob
    assert "AIzaSyDUMMYDUMMYDUMMY1234" not in blob
    assert "API_KEY_INVALID" in blob


def test_diagnostics_survive_body_longer_than_summary_limit():
    body = json.dumps({"error": {"code": 429, "status": "RESOURCE_EXHAUSTED",
                                 "message": "x" * (H.MAX_ERROR_CHARS * 5),
                                 "details": []}})
    diag = H.parse_error_diagnostics(body, 429)
    assert diag["parsed"] is True
    assert len(diag["message"]) > H.MAX_ERROR_CHARS


def test_http_post_attaches_diagnostics(monkeypatch):
    monkeypatch.setenv(H.API_KEY_ENV, "selftest-not-a-real-key")

    def raise_429(req, timeout=None):
        err = urllib.error.HTTPError("https://example.invalid", 429, "Too Many", {}, None)
        err.read = lambda: H.QUOTA_429_BODY.encode("utf-8")
        raise err

    monkeypatch.setattr(urllib.request, "urlopen", raise_429)
    post = H.make_http_post()
    with pytest.raises(Exception) as exc:
        post("https://example.invalid/x", {}, {"contents": []}, 5)
    diag = getattr(exc.value, "diagnostics", None)
    assert isinstance(diag, dict)
    assert diag["quota_violations"][0]["quota_value"] == "0"
    assert "selftest-not-a-real-key" not in json.dumps(diag, ensure_ascii=False)


# ---------- 检查点核验 ----------

def test_checkpoint_pass(tmp_path, contract):
    ledger = _ledger(tmp_path, "probe-t1")
    ck = _checkpoint(tmp_path, contract, ledger)
    res = _verify(ck, contract, ledger)
    assert res["ok"] is True, res["problems"]


def test_checkpoint_missing(tmp_path, contract):
    res = _verify(tmp_path / "nope.json", contract, _ledger(tmp_path, "probe-t1"))
    assert res["ok"] is False and res["missing"] is True


def test_checkpoint_failed_status(tmp_path, contract):
    ledger = _ledger(tmp_path, "probe-t1", success=False, usage_known=False)
    ck = _checkpoint(tmp_path, contract, ledger, status="FAILED")
    res = _verify(ck, contract, ledger)
    assert res["ok"] is False
    assert any("未通过" in p for p in res["problems"])
    assert any("账本结算" in p for p in res["problems"])


def test_checkpoint_fixture_and_simulated_rejected(tmp_path, contract):
    ledger = _ledger(tmp_path, "probe-t1")
    ck = _checkpoint(tmp_path, contract, ledger, selftest_fixture=True, simulated=True)
    res = _verify(ck, contract, ledger)
    assert res["ok"] is False
    assert any("夹具" in p for p in res["problems"])
    assert any("simulated" in p for p in res["problems"])
    # 自检内部允许夹具时，仍应通过其余绑定核验
    assert _verify(ck, contract, ledger, allow_fixture=True)["ok"] is True


def test_checkpoint_remote_must_be_true(tmp_path, contract):
    ledger = _ledger(tmp_path, "probe-t1")
    ck = _checkpoint(tmp_path, contract, ledger,
                     adapter_info={"adapter": "x", "model": MODEL, "remote": False})
    res = _verify(ck, contract, ledger)
    assert res["ok"] is False
    assert any("remote" in p for p in res["problems"])


def test_checkpoint_model_mismatch(tmp_path, contract):
    ledger = _ledger(tmp_path, "probe-t1")
    ck = _checkpoint(tmp_path, contract, ledger, model="other-model")
    res = _verify(ck, contract, ledger)
    assert res["ok"] is False
    assert any("模型" in p for p in res["problems"])


def test_checkpoint_contract_fingerprint_mismatch(tmp_path, contract):
    ledger = _ledger(tmp_path, "probe-t1")
    ck = _checkpoint(tmp_path, contract, ledger, contract_fingerprint="0" * 64)
    res = _verify(ck, contract, ledger)
    assert res["ok"] is False
    assert any("合同版本指纹" in p for p in res["problems"])


def test_checkpoint_truth_fingerprint_mismatch(tmp_path, contract):
    ledger = _ledger(tmp_path, "probe-t1")
    ck = _checkpoint(tmp_path, contract, ledger, truth_fingerprint="0" * 64)
    res = _verify(ck, contract, ledger)
    assert res["ok"] is False
    assert any("真值表指纹" in p for p in res["problems"])


def test_checkpoint_requires_probe_kind(tmp_path, contract):
    ledger = _ledger(tmp_path, "probe-t1", kind="formal")
    ck = _checkpoint(tmp_path, contract, ledger, kind="formal")
    res = _verify(ck, contract, ledger)
    assert res["ok"] is False
    assert any("probe" in p for p in res["problems"])


def test_checkpoint_requires_ledger_evidence(tmp_path, contract):
    ledger = _ledger(tmp_path, "probe-t1")
    ck = _checkpoint(tmp_path, contract, ledger, request_id="probe-not-in-ledger")
    res = _verify(ck, contract, ledger)
    assert res["ok"] is False
    assert any("账本缺少" in p for p in res["problems"])


def test_checkpoint_requires_response_evidence(tmp_path, contract):
    ledger = _ledger(tmp_path, "probe-t1")
    ck = _checkpoint(tmp_path, contract, ledger, evidence={})
    res = _verify(ck, contract, ledger)
    assert res["ok"] is False
    assert any("响应证据" in p for p in res["problems"])


def test_checkpoint_ledger_path_must_match(tmp_path, contract):
    ledger = _ledger(tmp_path, "probe-t1")
    other = tmp_path / "other_ledger.jsonl"
    other.write_text(ledger.read_text(encoding="utf-8"), encoding="utf-8")
    ck = _checkpoint(tmp_path, contract, other)
    res = _verify(ck, contract, ledger)
    assert res["ok"] is False
    assert any("账本路径" in p for p in res["problems"])


# ---------- 正式入口 ----------

def _args(tmp_path, **kw):
    argv = ["--run-id", "pytest"]
    for k, v in kw.items():
        argv += ["--" + k.replace("_", "-"), str(v)]
    args = R.build_parser().parse_args(argv)
    args.real = True
    return args


def test_formal_entry_refuses_without_checkpoint(tmp_path, contract, monkeypatch):
    monkeypatch.setenv(H.API_KEY_ENV, "selftest-not-a-real-key")

    def boom(*a, **kw):
        raise AssertionError("正式入口在检查点未通过时不得发出任何请求")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    ledger = _ledger(tmp_path, "probe-t1")
    args = _args(tmp_path, checkpoint=str(tmp_path / "nope.json"),
                 ledger=str(ledger), out_dir=str(tmp_path / "out"))
    args.allow_real_calls = True
    assert R.run(args) == R.EXIT_CHECKPOINT_MISSING


def test_formal_entry_refuses_failed_checkpoint(tmp_path, contract, monkeypatch):
    monkeypatch.setenv(H.API_KEY_ENV, "selftest-not-a-real-key")

    def boom(*a, **kw):
        raise AssertionError("正式入口在检查点未通过时不得发出任何请求")

    monkeypatch.setattr(urllib.request, "urlopen", boom)
    ledger = _ledger(tmp_path, "probe-t1", success=False, usage_known=False)
    ck = _checkpoint(tmp_path, contract, ledger, status="FAILED")
    args = _args(tmp_path, checkpoint=str(ck), ledger=str(ledger),
                 out_dir=str(tmp_path / "out"))
    args.allow_real_calls = True
    assert R.run(args) == R.EXIT_CHECKPOINT_INVALID


def test_formal_entry_requires_allow_flag(tmp_path, monkeypatch):
    args = _args(tmp_path, out_dir=str(tmp_path / "out"))
    args.allow_real_calls = False
    assert R.run(args) == R.EXIT_REFUSE_REAL


def test_probe_refuses_without_allow_flag(tmp_path):
    args = R.build_parser().parse_args(["--run-id", "pytest"])
    res = R.probe(args)
    assert res["code"] == R.EXIT_REFUSE_REAL
