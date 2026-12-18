# -*- coding: utf-8 -*-
"""ZZ-P2-005：V0.4.1 远程执行链路绑定。

复用既有组件，不另建第二套评分器、预算控制器或实验框架：
  - GeminiTransport / SimulatedTransport（remote_executor）
  - BudgetGuard（budget_guard）
  - RemoteExecutor（remote_executor）
  - C2 真实证据校验与冻结真值复核（eval_gate）
  - V0.4.1 题库与渲染（eval_bank_v04）
  - 统一语义解码（eval_kit.decode_row -> eval_semantics.decode_answer）
  - V0.4.1 独立语义真值表（config/semantic_truth_table_v0.4.json）

纪律：
  - 默认只允许 --plan 与 --simulate；
    真实调用必须显式传入 --allow-real-calls，
    而 ZZ-P2-005 工单不授权新增真实调用，因此本轮不执行真实调用；
  - --simulate 使用独立夹具预算守卫与独立账本，绝不触碰 work/budget/ledger.jsonl；
  - 运行产物写入独立目录，不覆盖历史冻结证据（work/eval_runs/v04 等）；
  - 模拟结果一律标记 simulated=true，判定器按 C2 拒绝，
    因此模拟运行不可能取得正式实验 PASS。

用法：
    python src/run_eval_v041.py --plan
    python src/run_eval_v041.py --simulate --out-dir work/eval_runs/v041_sim
    python src/run_eval_v041.py --judge --run-dir work/eval_runs/v041_sim \
        --ledger work/eval_runs/v041_sim/ledger.jsonl
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_bank_v04 as B  # noqa: E402
import eval_gate as G  # noqa: E402
import eval_kit as K  # noqa: E402
import run_eval_v2 as V2  # noqa: E402  只复用 image_tokens 估算
from budget_guard import BudgetGuard  # noqa: E402
from gemini_http import API_KEY_ENV, make_http_post  # noqa: E402
from model_adapters import build_prompt, parse_answer  # noqa: E402
from remote_executor import (GeminiTransport, RemoteExecutor,  # noqa: E402
                             SimulatedTransport)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONTRACT = "config/eval_contract_v0.4.1_approved.json"
DEFAULT_OUT = "work/eval_runs/v041_sim"

# 历史冻结证据目录：运行产物不得写入
PROTECTED_DIRS = ("work/eval_runs/v04", "work/eval_runs/v03",
                  "work/eval_runs/v2_checkpoint", "work/eval_runs/v2_real",
                  "work/eval_runs/v2_selftest")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser()
    ap.add_argument("--contract", default=DEFAULT_CONTRACT)
    ap.add_argument("--model", default="gemini-3.1-pro-preview")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--simulate", action="store_true")
    ap.add_argument("--real", action="store_true")
    ap.add_argument("--allow-real-calls", action="store_true",
                    help="真实调用开关；ZZ-P2-005 不授权，本轮不得传入")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--run-id", default=time.strftime("v041-%Y%m%d-%H%M%S"))
    ap.add_argument("--out-dir", default=DEFAULT_OUT)
    ap.add_argument("--run-dir", default=DEFAULT_OUT)
    ap.add_argument("--max-output-tokens", type=int, default=200)
    ap.add_argument("--max-parse-fail-rate", type=float, default=0.2)
    ap.add_argument("--max-calls", type=int, default=0, help="0 表示不限制")
    ap.add_argument("--authorization",
                    default=str(ROOT / "config" / "budget_authorization.json"))
    ap.add_argument("--prices", default=str(ROOT / "config" / "model_prices.json"))
    ap.add_argument("--ledger", default=str(ROOT / "work" / "budget" / "ledger.jsonl"))
    return ap


def _guard_out_dir(out_dir: Path) -> None:
    rel = out_dir.resolve().relative_to(ROOT).as_posix()
    for p in PROTECTED_DIRS:
        if rel == p or rel.startswith(p + "/"):
            raise SystemExit("拒绝执行：运行产物不得写入历史冻结证据目录 %s" % p)
    if (out_dir / "report.json").exists() and "v04" in rel:
        raise SystemExit("拒绝执行：目标目录含冻结证据")


def _load(contract_rel: str):
    contract = G.load_contract(ROOT / contract_rel)
    q = contract["questions"]
    items = B.build_items(int(q["item_seed"]))
    specs = B.plan(items, int(q["item_seed"]), int(q["variants"]))
    return contract, q, items, specs


def _sim_guard(out_dir: Path, model: str, n_calls: int) -> BudgetGuard:
    """离线模拟专用夹具：独立价格、独立授权、独立账本。"""
    prices = {
        "note": "离线模拟专用合成价格表，非真实报价；仅用于验证执行链路",
        "fx": {"usd_to_cny": 7.0, "source_url": "https://example.invalid/fx",
               "verified_on": "2026-12-18"},
        "models": {model: {"currency": "CNY", "input_per_1k_tokens": 0.01,
                           "output_per_1k_tokens": 0.03, "image_per_image": 0.0,
                           "source_url": "https://example.invalid/pricing",
                           "verified_on": "2026-12-18"}},
    }
    auth = {
        "status": "APPROVED",
        "approved_by": "offline-simulation-fixture",
        "approved_at": "2026-12-18",
        "hard_limit_cny": 30.0,
        "formal_calls": n_calls,
        "max_requests": n_calls,
        "max_concurrency": 1,
        "models_allowed": [model],
        "reserve_extra_budget_allowed": False,
        "note": "离线模拟夹具；与 config/budget_authorization.json 无关，"
                "绝不触碰真实账本 work/budget/ledger.jsonl",
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "sim_prices.json").write_bytes(
        json.dumps(prices, ensure_ascii=False, indent=2).encode("utf-8"))
    (out_dir / "sim_authorization.json").write_bytes(
        json.dumps(auth, ensure_ascii=False, indent=2).encode("utf-8"))
    return BudgetGuard(ledger_path=out_dir / "ledger.jsonl",
                       prices_path=out_dir / "sim_prices.json",
                       authorization_path=out_dir / "sim_authorization.json",
                       lock_path=out_dir / "ledger.lock")


def run(args) -> int:
    contract, q, items, specs = _load(args.contract)
    expected = int(q["expected_formal_calls_per_model"])
    if len(specs) != expected:
        print("拒绝执行：计划调用数 %d 与合同 %d 不一致" % (len(specs), expected))
        return 2

    out_dir = ROOT / args.out_dir
    _guard_out_dir(out_dir)

    if args.real:
        if not args.allow_real_calls:
            print("拒绝执行：真实调用需要 --allow-real-calls；"
                  "ZZ-P2-005 不授权新增真实调用")
            return 3
        if not os.environ.get(API_KEY_ENV):
            print("拒绝执行：缺少环境变量 %s（密钥不得写入代码、配置或仓库）"
                  % API_KEY_ENV)
            return 4
        guard = BudgetGuard(ledger_path=Path(args.ledger), prices_path=Path(args.prices),
                            authorization_path=Path(args.authorization))
        transport = GeminiTransport(
            http_post=make_http_post(raw_log=out_dir / "raw_responses.jsonl"))
        adapter_info = {"adapter": "gemini-generateContent", "model": args.model,
                        "remote": True}
        simulated = False
    else:
        n_plan = args.max_calls or len(specs)
        guard = _sim_guard(out_dir, args.model, n_plan)
        transport = SimulatedTransport("ok")
        adapter_info = {"adapter": "simulated-transport", "model": args.model,
                        "remote": False}
        simulated = True

    out_dir.mkdir(parents=True, exist_ok=True)
    workdir = out_dir / "sheets"
    workdir.mkdir(parents=True, exist_ok=True)
    executor = RemoteExecutor(guard, transport, image_policy="synthetic_only")
    by_id = {i.item_id: i for i in items}

    results = []
    n_parse_fail = 0
    stopped_reason = None
    started = time.strftime("%Y-%m-%dT%H:%M:%S")

    for idx, spec in enumerate(specs):
        if args.max_calls and idx >= args.max_calls:
            stopped_reason = "达到 --max-calls 上限"
            break
        item = by_id[spec["item_id"]]
        img = workdir / B.opaque_name(item.item_id, spec["variant"])
        B.render(item, spec, img)
        entry = K.build_registry_entry(item, spec)
        options = [o.display_text for o in entry["options"]]
        prompt = build_prompt(item.prompt, options)
        est = V2.image_tokens(img) + max(len(prompt), 100)
        request_id = "%s-%s-v%d" % (args.run_id, item.item_id, spec["variant"])
        payload = {"prompt": prompt, "images": [str(img)],
                   "max_output_tokens": args.max_output_tokens}
        if simulated:
            payload["simulated_choice"] = options[0]
        try:
            r = executor.call(request_id, args.model, payload, kind="formal",
                              n_images=1, prompt_tokens=est,
                              max_output_tokens=args.max_output_tokens,
                              image_kind="synthetic")
        except Exception as exc:  # noqa: BLE001  任何异常立即停止，不自动重试
            stopped_reason = "%s: %s" % (type(exc).__name__, exc)
            break
        ans = parse_answer(r.get("text", "") or "", options)
        row = K.decode_row(item, spec, ans)
        row["request_id"] = r.get("request_id")
        row["settled"] = r.get("settled")
        row["usage"] = r.get("usage")
        row["cost_cny"] = r.get("cost_cny")
        row["latency_sec"] = r.get("latency_sec")
        row["error"] = r.get("error")
        row["model"] = args.model
        row["raw"] = str(row.get("raw", ""))[:200]
        results.append(row)
        if row["decode_status"] != "ok":
            n_parse_fail += 1
        done = idx + 1
        if done >= 10 and (n_parse_fail / done) > args.max_parse_fail_rate:
            stopped_reason = "解析失败率 %.2f 超过阈值 %.2f" % (
                n_parse_fail / done, args.max_parse_fail_rate)
            break

    with open(out_dir / "results.jsonl", "w", encoding="utf-8", newline="\n") as fh:
        for r in results:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    meta = {
        "generated_by": "src/run_eval_v041.py",
        "contract": contract.get("contract"),
        "contract_status": contract.get("status"),
        "item_seed": q["item_seed"],
        "variants": q["variants"],
        "n_items": q["n_items"],
        "n_calls": len(results),
        "n_parse_fail": n_parse_fail,
        "model": args.model,
        "run_id": args.run_id,
        "simulated": simulated,
        "dry_run": False,
        "adapter_info": adapter_info,
        "stopped_reason": stopped_reason,
        "started_at": started,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "guard_status": guard.status(),
        "note": "模拟运行不是任何模型的实验结果；判定器按 C2 拒绝模拟产物。",
    }
    (out_dir / "run_meta.json").write_bytes(
        json.dumps(meta, ensure_ascii=False, indent=2).encode("utf-8"))

    if simulated:
        truth = G.load_truth_table(ROOT / contract["truth_table"])
        m = G.compute_metrics(results, truth)
        (out_dir / "metrics_simulated.json").write_bytes(json.dumps(
            {"note": "离线模拟指标，仅用于验证执行链路与解码链路，"
                     "不得作为任何模型的实验结果，也不得用于正式实验判定",
             "metrics": m}, ensure_ascii=False, indent=2).encode("utf-8"))

    print(json.dumps({"n_calls": len(results), "n_parse_fail": n_parse_fail,
                      "simulated": simulated, "stopped_reason": stopped_reason,
                      "out_dir": str(out_dir)}, ensure_ascii=False, indent=2))
    return 0


def plan(args) -> int:
    contract, q, items, specs = _load(args.contract)
    kinds = {}
    for i in items:
        kinds[i.kind] = kinds.get(i.kind, 0) + 1
    print(json.dumps({
        "contract": contract.get("contract"),
        "contract_status": contract.get("status"),
        "n_items": len(items),
        "n_variants": len(specs),
        "expected_formal_calls_per_model": q["expected_formal_calls_per_model"],
        "by_kind": kinds,
        "truth_table": contract.get("truth_table"),
        "note": "只生成计划，不发起任何调用",
    }, ensure_ascii=False, indent=2))
    return 0


def judge(args) -> int:
    contract = G.load_contract(ROOT / args.contract)
    verdict = G.judge(ROOT / args.run_dir, contract, ledger_path=Path(args.ledger))
    text = json.dumps(verdict, ensure_ascii=False, indent=2)
    out = ROOT / args.run_dir / "verdict.json"
    out.write_bytes(text.encode("utf-8"))
    print(text)
    return 0


def main() -> int:
    args = build_parser().parse_args()
    modes = [args.plan, args.simulate, args.real, args.judge]
    if sum(1 for m in modes if m) != 1:
        print("需要且只需要 --plan、--simulate、--real 或 --judge 之一")
        return 2
    if args.plan:
        return plan(args)
    if args.judge:
        return judge(args)
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
