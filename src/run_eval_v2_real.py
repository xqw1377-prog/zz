# -*- coding: utf-8 -*-
"""ZZ-P2-004R1：真实联调检查点 + 正式实验入口（新增文件，不修改任何冻结对象）。

为什么需要本文件：
  1. src/run_eval_v2.py 构造 GeminiTransport() 时没有注入 HTTP 实现，真实请求发不出去；
  2. 需要「首次真实请求作为联调检查点」：先发 1 次 probe（计入 80 次总请求上限，
     不计入 72 次正式调用），确认真实模型标识、响应格式、usage 计费字段、
     预留与结算链路正常之后，才允许继续剩余实验；
  3. 需要保留响应里的 modelVersion 与 finishReason，用于核对服务端实际返回的模型，
     并区分正常结束与被截断/被拦截。

本文件不修改 src/run_eval_v2.py、src/remote_executor.py、src/budget_guard.py，
因此 C3 已登记的三个哈希保持不变。

用法：
  1) 联调检查点（1 次 probe）：
     python src/run_eval_v2_real.py --checkpoint --out-dir work/eval_runs/v2_checkpoint
  2) 检查点通过后正式 72 次：
     python src/run_eval_v2_real.py --run --out-dir work/eval_runs/v2_real

纪律：
  - 检查点未通过时，--run 直接拒绝；
  - 检查点失败后重试必须显式指定 --attempt N（N 大于上一次），不做连续盲目重试；
  - 正式实验仍由 src/run_eval_v2.py 执行，本文件只注入真实 HTTP 实现。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_kit as K  # noqa: E402  冻结对象，只读使用
from model_adapters import build_prompt, parse_answer  # noqa: E402
from budget_guard import BudgetGuard  # noqa: E402
from remote_executor import GeminiTransport, RemoteExecutor  # noqa: E402
import run_eval_v2 as V2  # noqa: E402
from gemini_http import API_KEY_ENV, make_http_post  # noqa: E402
from eval_semantics import decode_answer  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "config" / "eval_contract_frozen.json"
REPORT_NAME = "checkpoint_report.json"
DEFAULT_CHECKPOINT_DIR = "work/eval_runs/v2_checkpoint"


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gemini-3.1-pro-preview")
    ap.add_argument("--checkpoint", action="store_true")
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--attempt", type=int, default=1)
    ap.add_argument("--run-id", default=time.strftime("real%Y%m%d-%H%M%S"))
    ap.add_argument("--out-dir", default="work/eval_runs/v2_checkpoint")
    ap.add_argument("--checkpoint-dir", default=DEFAULT_CHECKPOINT_DIR)
    ap.add_argument("--max-output-tokens", type=int, default=200)
    ap.add_argument("--max-parse-fail-rate", type=float, default=0.2)
    ap.add_argument("--authorization",
                    default=str(ROOT / "config" / "budget_authorization.json"))
    ap.add_argument("--prices", default=str(ROOT / "config" / "model_prices.json"))
    ap.add_argument("--ledger", default=str(ROOT / "work" / "budget" / "ledger.jsonl"))
    return ap


def _load_plan():
    contract = json.loads(CONTRACT.read_text(encoding="utf-8-sig"))
    q = contract["questions"]
    items = K.build_items(seed=q["item_seed"], n_scene=q["n_scene"])
    kit = K.Kit(seed=q["item_seed"], variants=q["variants"])
    specs = kit.plan(items)
    return contract, q, items, kit, specs


def run_checkpoint(args) -> int:
    contract, q, items, kit, specs = _load_plan()
    if len(specs) != int(q["expected_formal_calls_per_model"]):
        print("拒绝执行：计划调用数 %d 与冻结合同 %s 不一致"
              % (len(specs), q["expected_formal_calls_per_model"]))
        return 2

    out_dir = ROOT / args.out_dir
    report_path = out_dir / REPORT_NAME
    if report_path.exists():
        prev = json.loads(report_path.read_text(encoding="utf-8"))
        if prev.get("passed"):
            print("联调检查点已通过（attempt=%s），无需重复；正式实验请使用 --run"
                  % prev.get("attempt"))
            return 0
        last = int(prev.get("attempt", 1))
        if args.attempt <= last:
            print("拒绝重试：上一次检查点未通过（attempt=%d）。"
                  "如确需重试，请先人工确认失败原因，再显式指定 --attempt %d。"
                  % (last, last + 1))
            return 3

    if not os.environ.get(API_KEY_ENV):
        print("拒绝执行：缺少环境变量 %s（密钥不得写入代码、配置或仓库）" % API_KEY_ENV)
        return 4

    out_dir.mkdir(parents=True, exist_ok=True)
    workdir = out_dir / "sheets"
    workdir.mkdir(parents=True, exist_ok=True)
    raw_log = out_dir / "raw_responses.jsonl"

    spec = specs[0]
    item = {i.item_id: i for i in items}[spec["item_id"]]
    img_path = workdir / ("%s_v%d.jpg" % (item.item_id, spec["variant"]))
    K.render(item, spec["slot_of"], spec["label_of"], img_path)
    entry = K.build_registry_entry(item, spec)
    options = [o.display_text for o in entry["options"]]
    prompt = build_prompt(item.prompt, options)
    est_tokens = V2.image_tokens(img_path) + max(len(prompt), 100)
    request_id = "checkpoint-a%d-%s" % (args.attempt, time.strftime("%Y%m%d-%H%M%S"))

    guard = BudgetGuard(ledger_path=Path(args.ledger), prices_path=Path(args.prices),
                        authorization_path=Path(args.authorization))
    transport = GeminiTransport(http_post=make_http_post(raw_log=raw_log))
    executor = RemoteExecutor(guard, transport, image_policy="synthetic_only")

    payload = {"prompt": prompt, "images": [str(img_path)],
               "max_output_tokens": args.max_output_tokens}
    started = time.strftime("%Y-%m-%dT%H:%M:%S")

    try:
        r = executor.call(request_id, args.model, payload, kind="probe",
                          n_images=1, prompt_tokens=est_tokens,
                          max_output_tokens=args.max_output_tokens,
                          image_kind="synthetic")
    except Exception as exc:  # noqa: BLE001  检查点任何异常都立即停止，不重试
        report = {
            "generated_by": "src/run_eval_v2_real.py",
            "kind": "checkpoint", "attempt": args.attempt,
            "model_requested": args.model, "request_id": request_id,
            "started_at": started,
            "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "passed": False,
            "error": "%s: %s" % (type(exc).__name__, exc),
            "guard_status": guard.status(),
            "simulated": False,
            "note": "联调检查点异常，立即停止，不做连续重试。",
        }
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                               encoding="utf-8")
        print("联调检查点异常，已停止：%s" % report["error"])
        return 5

    raw = None
    if raw_log.exists():
        lines = [x for x in raw_log.read_text(encoding="utf-8").splitlines() if x.strip()]
        if lines:
            raw = json.loads(lines[-1])
    resp = (raw or {}).get("response") or {}
    model_version = resp.get("modelVersion")
    finish_reason = None
    try:
        finish_reason = (resp.get("candidates") or [{}])[0].get("finishReason")
    except Exception:  # noqa: BLE001
        finish_reason = None

    checks = []

    def check(name, cond, detail=""):
        checks.append({"name": name, "ok": bool(cond), "detail": str(detail)})

    text = r.get("text", "") or ""
    usage = r.get("usage") or {}
    ans = parse_answer(text, options)
    choice = str(ans.get("choice", "")).strip()
    dec = decode_answer(choice, entry["options"])
    status = guard.status()

    check("请求成功发出并返回", r.get("ok") is True, r.get("error"))
    check("按实际 usage 结算", r.get("settled") == "actual", r.get("settled"))
    check("usage 含输入与输出 token",
          usage.get("prompt_tokens", 0) > 0 and "output_tokens" in usage, usage)
    check("服务端返回模型标识", bool(model_version), model_version)
    check("服务端模型与请求模型一致",
          bool(model_version) and args.model in str(model_version), model_version)
    check("响应含 finishReason", bool(finish_reason), finish_reason)
    check("finishReason 为正常结束", str(finish_reason) == "STOP", finish_reason)
    check("返回文本非空", bool(text.strip()), len(text))
    check("输出可解码为唯一语义选项", dec.status == "ok",
          "%s / %s" % (dec.status, dec.detail or dec.display_text))
    check("结算费用为正且在硬上限内",
          0 < float(r.get("cost_cny") or 0) <= float(status["hard_limit_cny"]),
          r.get("cost_cny"))
    check("预留已结算无遗留", status["n_outstanding"] == 0, status["n_outstanding"])

    passed = all(c["ok"] for c in checks)
    report = {
        "generated_by": "src/run_eval_v2_real.py",
        "kind": "checkpoint",
        "attempt": args.attempt,
        "model_requested": args.model,
        "model_version_returned": model_version,
        "finish_reason": finish_reason,
        "request_id": request_id,
        "item_id": item.item_id,
        "variant": spec["variant"],
        "prompt": prompt,
        "options": options,
        "raw_text": text,
        "parsed": ans,
        "decode_status": dec.status,
        "decode_detail": dec.detail,
        "choice_semantic_id": dec.semantic_id,
        "usage": usage,
        "usage_metadata_raw": resp.get("usageMetadata"),
        "http_status": (raw or {}).get("http_status"),
        "cost_cny": r.get("cost_cny"),
        "settled": r.get("settled"),
        "latency_sec": r.get("latency_sec"),
        "started_at": started,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "checks": checks,
        "passed": passed,
        "guard_status": status,
        "simulated": False,
        "note": "联调检查点：1 次 probe，计入 80 次总请求上限，不计入 72 次正式调用。",
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2),
                           encoding="utf-8")

    for c in checks:
        print("%s %-34s %s" % ("OK " if c["ok"] else "BAD", c["name"], c["detail"]))
    print("联调检查点：%s" % ("通过" if passed else "未通过，已停止"))
    return 0 if passed else 5


def run_formal(args) -> int:
    cp_dir = ROOT / args.checkpoint_dir
    report_path = cp_dir / REPORT_NAME
    if not report_path.exists():
        print("拒绝执行：未找到联调检查点报告 %s；请先运行 --checkpoint" % report_path)
        return 6
    rep = json.loads(report_path.read_text(encoding="utf-8"))
    if not rep.get("passed"):
        print("拒绝执行：联调检查点未通过，不允许继续正式实验")
        return 6
    if rep.get("model_requested") != args.model:
        print("拒绝执行：检查点模型 %s 与本次模型 %s 不一致"
              % (rep.get("model_requested"), args.model))
        return 6
    if not os.environ.get(API_KEY_ENV):
        print("拒绝执行：缺少环境变量 %s" % API_KEY_ENV)
        return 4

    out_dir = ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    raw_log = out_dir / "raw_responses.jsonl"

    real_cls = V2.GeminiTransport
    V2.GeminiTransport = lambda: real_cls(http_post=make_http_post(raw_log=raw_log))
    try:
        v2args = argparse.Namespace(
            model=args.model, run_id=args.run_id, out_dir=args.out_dir,
            transport="gemini", max_output_tokens=args.max_output_tokens,
            dry_run=False, authorization=args.authorization, prices=args.prices,
            ledger=args.ledger, max_parse_fail_rate=args.max_parse_fail_rate,
            selftest=False,
        )
        return V2.execute(v2args)
    finally:
        V2.GeminiTransport = real_cls


def selftest() -> int:
    """离线自检：只验证闸门逻辑，不发起任何真实请求，不触碰真实账本。"""
    import tempfile
    bad = 0

    def check(name, cond, detail=""):
        nonlocal bad
        ok = bool(cond)
        if not ok:
            bad += 1
        print("%s %-46s %s" % ("OK " if ok else "BAD", name, detail))

    # 1. V0.4 登记哈希与当前文件一致；V0.1/V0.2/V0.3 登记哈希按预期失效
    import eval_gate as G
    contract = json.loads(CONTRACT.read_text(encoding="utf-8-sig"))
    v04 = ROOT / "config" / "eval_contract_v0.4.json"
    v041 = ROOT / "config" / "eval_contract_v0.4.1.json"
    if v041.exists():
        probs = G.check_freeze(G.load_contract(v041))
        check("V0.4.1 登记哈希与当前文件一致", probs == [], str(probs))
    else:
        check("V0.4.1 合同已登记", False, "缺少 config/eval_contract_v0.4.1.json")
    if v04.exists():
        check("V0.4 登记哈希已因 V0.4.1 收口失效（预期）",
              G.check_freeze(G.load_contract(v04)) != [],
              "V0.4.1 已变更字体选择与换行规范")
    v03 = ROOT / "config" / "eval_contract_v0.3.json"
    if v03.exists():
        check("V0.3 登记哈希已因 V0.4 修复失效（预期）",
              G.check_freeze(G.load_contract(v03)) != [],
              "V0.4 已变更 eval_semantics.py / eval_gate.py")

    v01_kit = (contract.get("tool_hashes_sha256") or {}).get("src/eval_kit.py", "")
    check("V0.1 登记的 eval_kit 哈希已因 V0.3 修复失效（预期）",
          G.sha256_of(ROOT / "src" / "eval_kit.py") != v01_kit.upper(),
          "V0.1=%s" % v01_kit[:16])

    v02 = ROOT / "config" / "eval_contract_v0.2.json"
    if v02.exists():
        c2 = json.loads(v02.read_text(encoding="utf-8-sig"))
        superseded = [rel for rel, exp in (c2.get("tool_hashes_sha256") or {}).items()
                      if G.sha256_of(ROOT / rel) != exp.upper()]
        check("V0.2 登记哈希已因 V0.3 修复失效（预期）", len(superseded) > 0,
              "失效项：%s" % ", ".join(superseded))

    base = build_parser().parse_args([])
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        # 2. 没有检查点报告时，--run 必须拒绝
        a = argparse.Namespace(**vars(base))
        a.run = True
        a.checkpoint_dir = str(tmp / "none")
        check("无检查点报告时拒绝正式实验", run_formal(a) == 6)

        # 3. 检查点未通过时，--run 必须拒绝
        d = tmp / "failed"
        d.mkdir(parents=True, exist_ok=True)
        (d / REPORT_NAME).write_text(json.dumps(
            {"passed": False, "attempt": 1, "model_requested": base.model},
            ensure_ascii=False), encoding="utf-8")
        a.checkpoint_dir = str(d)
        check("检查点未通过时拒绝正式实验", run_formal(a) == 6)

        # 4. 模型不一致时，--run 必须拒绝
        d2 = tmp / "othermodel"
        d2.mkdir(parents=True, exist_ok=True)
        (d2 / REPORT_NAME).write_text(json.dumps(
            {"passed": True, "attempt": 1, "model_requested": "some-other-model"},
            ensure_ascii=False), encoding="utf-8")
        a.checkpoint_dir = str(d2)
        check("检查点模型不一致时拒绝正式实验", run_formal(a) == 6)

        # 5. 检查点已通过时不得重复发送；失败后重试必须显式 --attempt
        out = tmp / "cp"
        out.mkdir(parents=True, exist_ok=True)
        (out / REPORT_NAME).write_text(json.dumps(
            {"passed": True, "attempt": 1, "model_requested": base.model},
            ensure_ascii=False), encoding="utf-8")
        a2 = argparse.Namespace(**vars(base))
        a2.checkpoint = True
        a2.out_dir = str(out)
        a2.attempt = 1
        a2.ledger = str(tmp / "ledger.jsonl")
        check("检查点已通过时不重复发送", run_checkpoint(a2) == 0)

        out2 = tmp / "cp2"
        out2.mkdir(parents=True, exist_ok=True)
        (out2 / REPORT_NAME).write_text(json.dumps(
            {"passed": False, "attempt": 1, "model_requested": base.model},
            ensure_ascii=False), encoding="utf-8")
        a3 = argparse.Namespace(**vars(a2))
        a3.out_dir = str(out2)
        a3.attempt = 1
        check("失败后不显式 --attempt 则拒绝重试", run_checkpoint(a3) == 3)

        # 6. 缺少密钥时检查点拒绝，且不触碰账本
        real_key = os.environ.get(API_KEY_ENV)
        os.environ.pop(API_KEY_ENV, None)
        try:
            a4 = argparse.Namespace(**vars(a2))
            a4.out_dir = str(tmp / "cp3")
            a4.attempt = 1
            a4.ledger = str(tmp / "ledger_nokey.jsonl")
            check("缺少密钥时拒绝且不发请求", run_checkpoint(a4) == 4)
            check("缺少密钥时未创建账本", not Path(a4.ledger).exists())
        finally:
            if real_key is not None:
                os.environ[API_KEY_ENV] = real_key

    print("selftest: %s" % ("全部通过" if bad == 0 else "%d 项失败" % bad))
    return 1 if bad else 0


def main() -> int:
    args = build_parser().parse_args()
    if args.selftest:
        return selftest()
    if args.checkpoint and args.run:
        print("拒绝执行：--checkpoint 与 --run 互斥")
        return 2
    if args.checkpoint:
        return run_checkpoint(args)
    if args.run:
        return run_formal(args)
    print("需要 --checkpoint、--run 或 --selftest 之一")
    return 2


if __name__ == "__main__":
    sys.exit(main())
