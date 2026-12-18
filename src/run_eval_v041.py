# -*- coding: utf-8 -*-
"""ZZ-P2-005 / ZZ-P2-005R：V0.4.1 远程执行链路绑定。

复用既有组件，不另建第二套评分器、预算控制器或实验框架：
  - GeminiTransport / SimulatedTransport（remote_executor）
  - BudgetGuard（budget_guard）
  - RemoteExecutor（remote_executor）
  - C2 真实证据校验与冻结真值复核（eval_gate）
  - V0.4.1 题库与渲染（eval_bank_v04）
  - 统一语义解码（eval_kit.decode_row -> eval_semantics.decode_answer）
  - V0.4.1 独立语义真值表（config/semantic_truth_table_v0.4.json）

纪律：
  - 默认只允许 --plan、--simulate、--judge 与 --selftest（全部离线）；
  - 真实调用（--probe / --real）必须显式传入 --allow-real-calls；
  - --probe 是独立入口，按 kind="probe" 计入预算账本，不占用 72 次正式额度，
    单次调用、不自动重试，并写出真实联调检查点；
  - --real 必须先核验检查点通过状态，并绑定模型、合同版本与对应调用证据；
  - --simulate 使用独立夹具预算守卫与独立账本，绝不触碰 work/budget/ledger.jsonl；
  - 运行产物写入独立目录，不覆盖历史冻结证据（work/eval_runs/v04 等）；
  - 模拟结果一律标记 simulated=true，判定器按 C2 拒绝，
    因此模拟运行不可能取得正式实验 PASS。

用法：
    python src/run_eval_v041.py --plan
    python src/run_eval_v041.py --simulate --out-dir work/eval_runs/v041_sim
    python src/run_eval_v041.py --judge --run-dir work/eval_runs/v041_sim \
        --ledger work/eval_runs/v041_sim/ledger.jsonl
    python src/run_eval_v041.py --selftest
    python src/run_eval_v041.py --probe --allow-real-calls      # 需 Star 授权
    python src/run_eval_v041.py --real --allow-real-calls \
        --out-dir work/eval_runs/v041_real                       # 需检查点通过
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_bank_v04 as B  # noqa: E402
import eval_gate as G  # noqa: E402
import eval_kit as K  # noqa: E402
import gemini_http as H  # noqa: E402
import run_eval_v2 as V2  # noqa: E402  只复用 image_tokens 估算
from budget_guard import BudgetGuard  # noqa: E402
from gemini_http import API_KEY_ENV, make_http_post  # noqa: E402
from model_adapters import build_prompt, parse_answer  # noqa: E402
from remote_executor import (GeminiTransport, RemoteExecutor,  # noqa: E402
                             SimulatedTransport)

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONTRACT = "config/eval_contract_v0.4.1_approved.json"
DEFAULT_OUT = "work/eval_runs/v041_sim"
DEFAULT_PROBE_OUT = "work/eval_runs/v041_probe"
DEFAULT_CHECKPOINT = "work/eval_runs/v041_probe/checkpoint.json"
CHECKPOINT_NAME = "checkpoint.json"

EXIT_REFUSE_REAL = 3
EXIT_NO_KEY = 4
EXIT_CHECKPOINT_MISSING = 5
EXIT_CHECKPOINT_INVALID = 6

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
    ap.add_argument("--probe", action="store_true",
                    help="独立真实联调探针：kind=probe，单次调用，写出检查点")
    ap.add_argument("--judge", action="store_true")
    ap.add_argument("--selftest", action="store_true",
                    help="离线自检：429 / 正常响应 / 检查点缺失 / 检查点失败")
    ap.add_argument("--allow-real-calls", action="store_true",
                    help="真实调用开关；未获 Star 授权时不得传入")
    ap.add_argument("--run-id", default=time.strftime("v041-%Y%m%d-%H%M%S"))
    ap.add_argument("--out-dir", default=DEFAULT_OUT)
    ap.add_argument("--probe-out-dir", default=DEFAULT_PROBE_OUT)
    ap.add_argument("--run-dir", default=DEFAULT_OUT)
    ap.add_argument("--checkpoint", default=DEFAULT_CHECKPOINT)
    ap.add_argument("--max-output-tokens", type=int, default=200)
    ap.add_argument("--max-parse-fail-rate", type=float, default=0.2)
    ap.add_argument("--max-calls", type=int, default=0, help="0 表示不限制")
    ap.add_argument("--authorization",
                    default=str(ROOT / "config" / "budget_authorization.json"))
    ap.add_argument("--prices", default=str(ROOT / "config" / "model_prices.json"))
    ap.add_argument("--ledger", default=str(ROOT / "work" / "budget" / "ledger.jsonl"))
    return ap


def _guard_out_dir(out_dir: Path) -> None:
    resolved = out_dir.resolve()
    for p in PROTECTED_DIRS:
        target = (ROOT / p).resolve()
        if resolved == target or target in resolved.parents:
            raise SystemExit("拒绝执行：运行产物不得写入历史冻结证据目录 %s" % p)
    if (out_dir / "report.json").exists() and "v04" in resolved.as_posix():
        raise SystemExit("拒绝执行：目标目录含冻结证据")


def _load(contract_rel: str):
    contract = G.load_contract(ROOT / contract_rel)
    q = contract["questions"]
    items = B.build_items(int(q["item_seed"]))
    specs = B.plan(items, int(q["item_seed"]), int(q["variants"]))
    return contract, q, items, specs


# ---------- 合同与真值指纹（与换行格式无关） ----------

def _fingerprint(obj) -> str:
    blob = json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(blob).hexdigest().upper()


def contract_fingerprint(contract: dict) -> str:
    """合同版本指纹：只取决定实验语义与冻结范围的字段。

    使用规范化 JSON 而非文件字节，避免 Windows / Linux 换行差异导致检查点误判失效。
    """
    return _fingerprint({
        "contract": contract.get("contract"),
        "status": contract.get("status"),
        "questions": contract.get("questions"),
        "thresholds": contract.get("thresholds"),
        "truth_table": contract.get("truth_table"),
        "tool_hashes_sha256": contract.get("tool_hashes_sha256"),
        "evidence_hashes_sha256": contract.get("evidence_hashes_sha256"),
    })


def truth_fingerprint(truth_rel: str) -> str:
    table = G.load_truth_table(ROOT / truth_rel)
    return _fingerprint(table)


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


# ---------- 真实联调检查点 ----------

def _ledger_rows(ledger_path: Path) -> list:
    if not ledger_path.exists():
        return []
    rows = []
    for line in ledger_path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def verify_checkpoint(ckpt_path: Path, *, model: str, contract: dict, contract_path: str,
                      ledger_path: Path, allow_fixture: bool = False) -> dict:
    """核验真实联调检查点是否通过，并绑定模型、合同版本与调用证据。

    allow_fixture 仅供离线自检验证「通过分支」使用；正式运行永远为 False。
    """
    ckpt_path = Path(ckpt_path)
    if not ckpt_path.exists():
        return {"ok": False, "missing": True,
                "problems": ["检查点缺失：%s" % ckpt_path], "checkpoint": None}
    try:
        ck = json.loads(ckpt_path.read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "missing": False,
                "problems": ["检查点无法解析：%s" % exc], "checkpoint": None}

    problems = []
    if ck.get("status") != "PASS":
        problems.append("检查点未通过（status=%r）" % ck.get("status"))
    if not allow_fixture:
        if ck.get("selftest_fixture"):
            problems.append("检查点为自检夹具，不得用于正式运行")
        if ck.get("simulated") is not False:
            problems.append("检查点 simulated 必须显式为 false（当前 %r）" % ck.get("simulated"))
        if (ck.get("adapter_info") or {}).get("remote") is not True:
            problems.append("检查点 adapter_info.remote 必须显式为 true")
    if ck.get("kind") != "probe":
        problems.append("检查点调用类型必须为 probe（当前 %r）" % ck.get("kind"))
    if ck.get("model") != model:
        problems.append("检查点模型 %r 与本次运行模型 %r 不一致" % (ck.get("model"), model))
    if ck.get("contract_path") != contract_path:
        problems.append("检查点合同路径 %r 与本次运行 %r 不一致"
                        % (ck.get("contract_path"), contract_path))
    if ck.get("contract_status") != "APPROVED":
        problems.append("检查点合同状态必须为 APPROVED（当前 %r）" % ck.get("contract_status"))
    if ck.get("contract_fingerprint") != contract_fingerprint(contract):
        problems.append("检查点合同版本指纹与当前合同不一致")
    if ck.get("truth_fingerprint") != truth_fingerprint(contract["truth_table"]):
        problems.append("检查点真值表指纹与当前冻结真值表不一致")
    if not (ck.get("evidence") or {}).get("text_sha256"):
        problems.append("检查点缺少响应证据（evidence.text_sha256）")

    declared = ck.get("ledger")
    if declared:
        try:
            if Path(declared).resolve() != Path(ledger_path).resolve():
                problems.append("检查点账本路径与本次运行账本不一致")
        except Exception:  # noqa: BLE001
            problems.append("检查点账本路径无法解析")

    rid = ck.get("request_id")
    if not rid:
        problems.append("检查点缺少 request_id")
    else:
        rows = _ledger_rows(Path(ledger_path))
        reserves = [r for r in rows if r.get("type") == "reserve" and r.get("request_id") == rid]
        settles = [r for r in rows if r.get("type") == "settle" and r.get("request_id") == rid]
        if not reserves:
            problems.append("账本缺少 request_id %s 的预留记录" % rid)
        else:
            if reserves[-1].get("kind") != "probe":
                problems.append("账本中该请求类型不是 probe（当前 %r）" % reserves[-1].get("kind"))
            if reserves[-1].get("model") != model:
                problems.append("账本中该请求模型与本次运行不一致")
        if not settles:
            problems.append("账本缺少 request_id %s 的结算记录" % rid)
        elif not (settles[-1].get("success") is True and settles[-1].get("usage_known") is True):
            problems.append("账本结算未成功或 usage 未知，不能作为联调通过证据")

    return {"ok": not problems, "missing": False, "problems": problems, "checkpoint": ck}


def probe(args, *, transport=None, guard=None, out_dir=None, ledger_path=None,
          fixture: bool = False, simulated: bool = False, adapter_info=None) -> dict:
    """独立真实联调探针：单次调用、kind=probe、不重试，写出检查点。

    注入 transport / guard 时仅用于离线自检（必须同时标记 fixture / simulated）。
    """
    contract, q, items, specs = _load(args.contract)
    out_dir = Path(out_dir) if out_dir is not None else (ROOT / args.probe_out_dir)
    _guard_out_dir(out_dir)

    if transport is None:
        if not args.allow_real_calls:
            return {"refused": "真实探针需要 --allow-real-calls；未获授权不得发起真实调用",
                    "code": EXIT_REFUSE_REAL}
        if not os.environ.get(API_KEY_ENV):
            return {"refused": "缺少环境变量 %s（密钥不得写入代码、配置或仓库）" % API_KEY_ENV,
                    "code": EXIT_NO_KEY}
        ledger_path = Path(args.ledger)
        guard = BudgetGuard(ledger_path=ledger_path, prices_path=Path(args.prices),
                            authorization_path=Path(args.authorization))
        transport = GeminiTransport(
            http_post=make_http_post(raw_log=out_dir / "raw_responses.jsonl"))
        adapter_info = {"adapter": "gemini-generateContent", "model": args.model,
                        "remote": True}
        simulated = False
        fixture = False
    else:
        ledger_path = Path(ledger_path)

    out_dir.mkdir(parents=True, exist_ok=True)
    workdir = out_dir / "sheets"
    workdir.mkdir(parents=True, exist_ok=True)
    executor = RemoteExecutor(guard, transport, image_policy="synthetic_only")
    by_id = {i.item_id: i for i in items}

    spec = specs[0]
    item = by_id[spec["item_id"]]
    img = workdir / B.opaque_name(item.item_id, spec["variant"])
    B.render(item, spec, img)
    entry = K.build_registry_entry(item, spec)
    options = [o.display_text for o in entry["options"]]
    prompt = build_prompt(item.prompt, options)
    est = V2.image_tokens(img) + max(len(prompt), 100)
    request_id = "probe-%s" % args.run_id
    payload = {"prompt": prompt, "images": [str(img)],
               "max_output_tokens": args.max_output_tokens}

    r = executor.call(request_id, args.model, payload, kind="probe",
                      n_images=1, prompt_tokens=est,
                      max_output_tokens=args.max_output_tokens,
                      image_kind="synthetic")

    text = r.get("text") or ""
    passed = bool(r.get("ok")) and r.get("settled") == "actual" and text.strip() != ""
    ck = {
        "checkpoint": "ZZ-P2-005R 真实联调检查点",
        "status": "PASS" if passed else "FAILED",
        "generated_by": "src/run_eval_v041.py --probe",
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "model": args.model,
        "kind": "probe",
        "request_id": request_id,
        "simulated": simulated,
        "selftest_fixture": fixture,
        "adapter_info": adapter_info,
        "contract_path": args.contract,
        "contract_name": contract.get("contract"),
        "contract_status": contract.get("status"),
        "contract_fingerprint": contract_fingerprint(contract),
        "truth_table": contract.get("truth_table"),
        "truth_fingerprint": truth_fingerprint(contract["truth_table"]),
        "ledger": str(ledger_path),
        "evidence": {
            "ok": bool(r.get("ok")),
            "settled": r.get("settled"),
            "cost_cny": r.get("cost_cny"),
            "usage": r.get("usage"),
            "latency_sec": r.get("latency_sec"),
            "text_sha256": (hashlib.sha256(text.encode("utf-8")).hexdigest().upper()
                            if text else ""),
            "text_preview": text[:200],
        },
        "error": r.get("error"),
        "error_diagnostics": r.get("error_diagnostics"),
        "guard_status": guard.status(),
        "note": "探针按 kind=probe 计入账本，不占用 72 次正式额度；单次调用，不自动重试。",
    }
    ck_path = out_dir / CHECKPOINT_NAME
    ck_path.write_bytes(json.dumps(ck, ensure_ascii=False, indent=2).encode("utf-8"))
    return {"ok": passed, "status": ck["status"], "checkpoint": str(ck_path),
            "request_id": request_id, "error": r.get("error"),
            "error_diagnostics": r.get("error_diagnostics"), "code": 0 if passed else 1}


def run(args) -> int:
    contract, q, items, specs = _load(args.contract)
    expected = int(q["expected_formal_calls_per_model"])
    if len(specs) != expected:
        print("拒绝执行：计划调用数 %d 与合同 %d 不一致" % (len(specs), expected))
        return 2

    out_dir = ROOT / args.out_dir
    _guard_out_dir(out_dir)
    if args.real and not args.allow_real_calls:
        print("拒绝执行：真实调用需要 --allow-real-calls；未获授权不得发起真实调用")
        return EXIT_REFUSE_REAL
    if (out_dir / "run_meta.json").exists() or (out_dir / "results.jsonl").exists():
        print("拒绝执行：目标目录已存在运行产物，请使用新的 --out-dir（不覆盖既有运行证据）")
        return 2

    checkpoint_binding = None
    if args.real:
        if not args.allow_real_calls:
            print("拒绝执行：真实调用需要 --allow-real-calls；未获授权不得发起真实调用")
            return EXIT_REFUSE_REAL
        if not os.environ.get(API_KEY_ENV):
            print("拒绝执行：缺少环境变量 %s（密钥不得写入代码、配置或仓库）" % API_KEY_ENV)
            return EXIT_NO_KEY
        ck_path = ROOT / args.checkpoint
        res = verify_checkpoint(ck_path, model=args.model, contract=contract,
                                contract_path=args.contract, ledger_path=Path(args.ledger))
        if not res["ok"]:
            print("拒绝执行：真实联调检查点未通过，不得发起正式调用")
            for p in res["problems"]:
                print("  - %s" % p)
            return EXIT_CHECKPOINT_MISSING if res["missing"] else EXIT_CHECKPOINT_INVALID
        ck = res["checkpoint"]
        checkpoint_binding = {
            "path": str(ck_path),
            "status": ck.get("status"),
            "request_id": ck.get("request_id"),
            "model": ck.get("model"),
            "contract_path": ck.get("contract_path"),
            "contract_fingerprint": ck.get("contract_fingerprint"),
            "truth_fingerprint": ck.get("truth_fingerprint"),
            "created_at": ck.get("created_at"),
        }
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
        row["error_diagnostics"] = r.get("error_diagnostics")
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
        "contract_fingerprint": contract_fingerprint(contract),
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
        "checkpoint": checkpoint_binding,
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
                      "checkpoint": checkpoint_binding,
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


# ---------- 离线自检 ----------

def selftest() -> int:
    """离线验证：429、正常响应、检查点缺失、检查点失败。

    全部使用假 urlopen 与夹具账本，不产生任何真实网络请求，不触碰真实账本。
    """
    import tempfile
    bad = 0

    def check(name, cond, detail=""):
        nonlocal bad
        ok = bool(cond)
        if not ok:
            bad += 1
        print("%s %-46s %s" % ("OK " if ok else "BAD", name, detail))

    real_urlopen = urllib.request.urlopen
    real_key = os.environ.get(API_KEY_ENV)
    os.environ[API_KEY_ENV] = "selftest-not-a-real-key"
    url = "https://example.invalid/v1beta/models/selftest-model:generateContent"
    ok_payload = {"candidates": [{"content": {"parts": [
        {"text": '{"choice": "A", "confidence": 0.5}'}]}}],
        "usageMetadata": {"promptTokenCount": 900, "candidatesTokenCount": 30},
        "modelVersion": "selftest-model"}
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)

            def make_args(run_id, **kw):
                argv = ["--run-id", run_id]
                for k, v in kw.items():
                    argv += ["--" + k.replace("_", "-"), str(v)]
                return build_parser().parse_args(argv)

            # --- 场景 A：429 ---
            def raise_429(req, timeout=None):
                err = urllib.error.HTTPError(url, 429, "Too Many Requests", {}, None)
                err.read = lambda: H.QUOTA_429_BODY.encode("utf-8")
                raise err
            urllib.request.urlopen = raise_429
            out_a = tmp / "probe_429"
            guard_a = _sim_guard(out_a, "gemini-3.1-pro-preview", 1)
            transport_a = GeminiTransport(
                http_post=H.make_http_post(raw_log=out_a / "raw_responses.jsonl"))
            res_a = probe(make_args("selftest-429"), transport=transport_a, guard=guard_a,
                          out_dir=out_a, ledger_path=out_a / "ledger.jsonl",
                          fixture=True, simulated=True,
                          adapter_info={"adapter": "selftest-fake-http",
                                        "model": "gemini-3.1-pro-preview", "remote": True})
            ck_a = out_a / CHECKPOINT_NAME
            check("429 探针判定为 FAILED", res_a["status"] == "FAILED", res_a["status"])
            diag_a = res_a.get("error_diagnostics") or {}
            check("429 诊断含 quotaId",
                  (diag_a.get("quota_violations") or [{}])[0].get("quota_id")
                  == "GenerateRequestsPerDayPerProjectPerModel-FreeTier")
            check("429 诊断含 limit=0",
                  (diag_a.get("quota_violations") or [{}])[0].get("quota_value") == "0")
            check("429 诊断含 retryDelay", diag_a.get("retry_delay") == "41s")
            st_a = guard_a.status()
            check("探针按 probe 计入账本且不占正式额度",
                  st_a["total_requests"] == 1 and st_a["formal_calls"] == 0,
                  "total=%d formal=%d" % (st_a["total_requests"], st_a["formal_calls"]))
            raw_a = (out_a / "raw_responses.jsonl").read_text(encoding="utf-8")
            check("429 原始诊断已落盘且不含密钥",
                  "quota_violations" in raw_a
                  and "selftest-not-a-real-key" not in raw_a)

            # --- 场景 B：正常响应 ---
            urllib.request.urlopen = lambda req, timeout=None: H._FakeResp(
                200, json.dumps(ok_payload, ensure_ascii=False))
            out_b = tmp / "probe_ok"
            guard_b = _sim_guard(out_b, "gemini-3.1-pro-preview", 1)
            transport_b = GeminiTransport(
                http_post=H.make_http_post(raw_log=out_b / "raw_responses.jsonl"))
            res_b = probe(make_args("selftest-ok"), transport=transport_b, guard=guard_b,
                          out_dir=out_b, ledger_path=out_b / "ledger.jsonl",
                          fixture=True, simulated=True,
                          adapter_info={"adapter": "selftest-fake-http",
                                        "model": "gemini-3.1-pro-preview", "remote": True})
            ck_b = out_b / CHECKPOINT_NAME
            check("正常响应探针判定为 PASS", res_b["status"] == "PASS", res_b["status"])
            st_b = guard_b.status()
            check("正常探针按实际 usage 结算",
                  st_b["total_requests"] == 1 and st_b["formal_calls"] == 0
                  and st_b["spent_cny"] > 0, "spent=%.6f" % st_b["spent_cny"])

            contract = G.load_contract(ROOT / DEFAULT_CONTRACT)
            common = dict(model="gemini-3.1-pro-preview", contract=contract,
                          contract_path=DEFAULT_CONTRACT)

            # --- 场景 C：检查点缺失 ---
            res_missing = verify_checkpoint(tmp / "no_such_checkpoint.json",
                                            ledger_path=out_b / "ledger.jsonl", **common)
            check("检查点缺失被识别", res_missing["missing"] is True
                  and not res_missing["ok"])

            # --- 场景 D：检查点失败（429） ---
            res_failed = verify_checkpoint(ck_a, ledger_path=out_a / "ledger.jsonl", **common)
            check("失败检查点被拒绝",
                  not res_failed["ok"]
                  and any("未通过" in p for p in res_failed["problems"]),
                  "; ".join(res_failed["problems"])[:60])

            # --- 夹具 / 模拟检查点不得冒充真实检查点 ---
            res_fixture = verify_checkpoint(ck_b, ledger_path=out_b / "ledger.jsonl", **common)
            check("自检夹具检查点被正式入口拒绝",
                  not res_fixture["ok"]
                  and any("夹具" in p for p in res_fixture["problems"])
                  and any("simulated" in p for p in res_fixture["problems"]))

            # --- 通过分支（仅自检内部，allow_fixture=True） ---
            res_pass = verify_checkpoint(ck_b, ledger_path=out_b / "ledger.jsonl",
                                         allow_fixture=True, **common)
            check("证据一致时检查点核验通过", res_pass["ok"],
                  "; ".join(res_pass["problems"])[:80])

            # --- 绑定核验：模型 / 合同 / 调用证据 ---
            tampered = json.loads(ck_b.read_text(encoding="utf-8"))
            tampered["model"] = "other-model"
            (tmp / "ck_model.json").write_bytes(
                json.dumps(tampered, ensure_ascii=False).encode("utf-8"))
            res_model = verify_checkpoint(tmp / "ck_model.json",
                                          ledger_path=out_b / "ledger.jsonl",
                                          allow_fixture=True, **common)
            check("模型不一致被拒绝", not res_model["ok"]
                  and any("模型" in p for p in res_model["problems"]))

            tampered2 = json.loads(ck_b.read_text(encoding="utf-8"))
            tampered2["contract_fingerprint"] = "0" * 64
            (tmp / "ck_contract.json").write_bytes(
                json.dumps(tampered2, ensure_ascii=False).encode("utf-8"))
            res_contract = verify_checkpoint(tmp / "ck_contract.json",
                                             ledger_path=out_b / "ledger.jsonl",
                                             allow_fixture=True, **common)
            check("合同版本指纹不一致被拒绝", not res_contract["ok"]
                  and any("合同版本指纹" in p for p in res_contract["problems"]))

            tampered3 = json.loads(ck_b.read_text(encoding="utf-8"))
            tampered3["request_id"] = "probe-not-in-ledger"
            (tmp / "ck_evidence.json").write_bytes(
                json.dumps(tampered3, ensure_ascii=False).encode("utf-8"))
            res_evidence = verify_checkpoint(tmp / "ck_evidence.json",
                                             ledger_path=out_b / "ledger.jsonl",
                                             allow_fixture=True, **common)
            check("缺少调用证据被拒绝", not res_evidence["ok"]
                  and any("账本缺少" in p for p in res_evidence["problems"]))

            # --- 正式入口：检查点缺失 / 未通过时必须拒绝，且不发起任何请求 ---
            calls = {"n": 0}

            def counting_urlopen(req, timeout=None):
                calls["n"] += 1
                return H._FakeResp(200, json.dumps(ok_payload, ensure_ascii=False))
            urllib.request.urlopen = counting_urlopen

            args_missing = make_args("selftest-formal-missing",
                                     checkpoint=str(tmp / "no_such_checkpoint.json"),
                                     ledger=str(out_b / "ledger.jsonl"),
                                     out_dir=str(tmp / "formal_out"))
            args_missing.allow_real_calls = True
            args_missing.real = True
            code = run(args_missing)
            check("正式入口：检查点缺失时拒绝", code == EXIT_CHECKPOINT_MISSING, "code=%d" % code)

            args_failed = make_args("selftest-formal-failed",
                                    checkpoint=str(ck_a),
                                    ledger=str(out_a / "ledger.jsonl"),
                                    out_dir=str(tmp / "formal_out"))
            args_failed.allow_real_calls = True
            args_failed.real = True
            code = run(args_failed)
            check("正式入口：检查点失败时拒绝", code == EXIT_CHECKPOINT_INVALID, "code=%d" % code)

            args_fixture = make_args("selftest-formal-fixture",
                                     checkpoint=str(ck_b),
                                     ledger=str(out_b / "ledger.jsonl"),
                                     out_dir=str(tmp / "formal_out"))
            args_fixture.allow_real_calls = True
            args_fixture.real = True
            code = run(args_fixture)
            check("正式入口：夹具检查点被拒绝", code == EXIT_CHECKPOINT_INVALID, "code=%d" % code)
            check("正式入口拒绝路径未发出任何请求", calls["n"] == 0, "calls=%d" % calls["n"])

            # --- 未授权时 --probe 与 --real 均拒绝 ---
            args_noauth = make_args("selftest-noauth")
            res_noauth = probe(args_noauth)
            check("未授权时探针拒绝执行", res_noauth.get("code") == EXIT_REFUSE_REAL)
            args_noauth2 = make_args("selftest-noauth2", out_dir=str(tmp / "formal_out2"))
            args_noauth2.real = True
            check("未授权时正式入口拒绝执行", run(args_noauth2) == EXIT_REFUSE_REAL)
    finally:
        urllib.request.urlopen = real_urlopen
        if real_key is None:
            os.environ.pop(API_KEY_ENV, None)
        else:
            os.environ[API_KEY_ENV] = real_key

    print("selftest: %s" % ("全部通过" if bad == 0 else "%d 项失败" % bad))
    return 1 if bad else 0


def main() -> int:
    args = build_parser().parse_args()
    modes = [args.plan, args.simulate, args.real, args.probe, args.judge, args.selftest]
    if sum(1 for m in modes if m) != 1:
        print("需要且只需要 --plan、--simulate、--real、--probe、--judge 或 --selftest 之一")
        return 2
    if args.selftest:
        return selftest()
    if args.plan:
        return plan(args)
    if args.judge:
        return judge(args)
    if args.probe:
        res = probe(args)
        if "refused" in res:
            print("拒绝执行：%s" % res["refused"])
            return res["code"]
        print(json.dumps({k: v for k, v in res.items() if k != "code"},
                         ensure_ascii=False, indent=2))
        return res["code"]
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
