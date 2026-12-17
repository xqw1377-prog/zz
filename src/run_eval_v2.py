# -*- coding: utf-8 -*-
"""ZZ-P2-004R1：接入预算执行链路的评测运行器 V2。

本文件是新增文件，不修改任何冻结对象（src/eval_kit.py、src/run_eval_adapter.py 保持原样）。
与 V1 的区别：每一次远程调用都必须经过 BudgetGuard 预留 -> 传输 -> 结算，
因此预算控制器位于实际网络请求路径上，而不是独立组件。

纪律：
  - 题目、指标、评分方法与阈值沿用冻结评测合同，本运行器不得修改；
  - 题目参数必须与 config/eval_contract_frozen.json 一致，否则拒绝执行；
  - 未获得授权时拒绝执行（BudgetGuard 会抛 AuthorizationRequired）；
  - 只允许合成场景图；禁止上传真人照片；
  - 原始输出全文落盘，失败、拒答、解析失败全部记录。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_kit as K  # noqa: E402  冻结对象，只读使用
from model_adapters import build_prompt, parse_answer  # noqa: E402
from budget_guard import BudgetError, BudgetGuard, AuthorizationRequired  # noqa: E402
from remote_executor import (GeminiTransport, RemoteExecutor,  # noqa: E402
                              SimulatedTransport)

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "config" / "eval_contract_frozen.json"
TOKENS_PER_TILE = 258


def image_tokens(path: Path) -> int:
    """按官方规则估算图片 token：<=384 像素为 258；更大按 768x768 切片。"""
    from PIL import Image
    with Image.open(path) as im:
        w, h = im.size
    if w <= 384 and h <= 384:
        return TOKENS_PER_TILE
    tiles = -(-w // 768) * -(-h // 768)
    return tiles * TOKENS_PER_TILE


def load_contract(path: Path = CONTRACT) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gemini-3.1-pro-preview")
    ap.add_argument("--run-id", default=time.strftime("run%Y%m%d-%H%M%S"))
    ap.add_argument("--out-dir", default="work/eval_runs/v2")
    ap.add_argument("--transport", default="gemini", choices=["gemini", "simulated"])
    ap.add_argument("--max-output-tokens", type=int, default=200)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--authorization", default=str(ROOT / "config" / "budget_authorization.json"))
    ap.add_argument("--prices", default=str(ROOT / "config" / "model_prices.json"))
    ap.add_argument("--ledger", default=str(ROOT / "work" / "budget" / "ledger.jsonl"))
    ap.add_argument("--max-parse-fail-rate", type=float, default=0.2)
    ap.add_argument("--selftest", action="store_true")
    return ap


def execute(args) -> int:
    contract = load_contract()
    q = contract["questions"]
    items = K.build_items(seed=q["item_seed"], n_scene=q["n_scene"])
    kit = K.Kit(seed=q["item_seed"], variants=q["variants"])
    specs = kit.plan(items)
    expected = int(q["expected_formal_calls_per_model"])

    out_dir = ROOT / args.out_dir
    workdir = out_dir / "sheets"
    workdir.mkdir(parents=True, exist_ok=True)

    meta = {
        "generated_by": "src/run_eval_v2.py",
        "run_id": args.run_id,
        "item_seed": q["item_seed"],
        "n_scene": q["n_scene"],
        "variants": q["variants"],
        "n_items": len(items),
        "n_planned_calls": len(specs),
        "expected_formal_calls": expected,
        "model": args.model,
        "transport": args.transport,
        "simulated": args.transport == "simulated",
        "dry_run": bool(args.dry_run),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "note": "真值来自合成场景几何；适配器不读取 kit.registry；"
                "模拟传输的运行结果不得作为模型能力证据。",
    }

    if len(specs) != expected:
        print("拒绝执行：计划调用数 %d 与冻结合同 %d 不一致" % (len(specs), expected))
        return 2

    if args.dry_run:
        meta["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        (out_dir / "run_meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"dry_run": True, "n_planned_calls": len(specs),
                          "model": args.model, "out_dir": str(out_dir)},
                         ensure_ascii=False, indent=2))
        return 0

    guard = BudgetGuard(ledger_path=Path(args.ledger), prices_path=Path(args.prices),
                        authorization_path=Path(args.authorization))
    transport = (SimulatedTransport("ok") if args.transport == "simulated"
                else GeminiTransport())
    executor = RemoteExecutor(guard, transport, image_policy="synthetic_only")
    meta["adapter_info"] = {"adapter": args.transport, "model": args.model,
                            "remote": args.transport != "simulated"}

    by_id = {i.item_id: i for i in items}
    results = []
    n_parse_fail = 0
    stopped_reason = None

    for idx, spec in enumerate(specs):
        item = by_id[spec["item_id"]]
        img_path = workdir / ("%s_v%d.jpg" % (item.item_id, spec["variant"]))
        K.render(item, spec["slot_of"], spec["label_of"], img_path)
        options = kit.prompt_options(item, spec["label_of"])
        prompt = build_prompt(item.prompt, options)
        est_tokens = image_tokens(img_path) + max(len(prompt), 100)
        request_id = "%s-%s-v%d" % (args.run_id, item.item_id, spec["variant"])
        payload = {"prompt": prompt, "images": [str(img_path)],
                   "max_output_tokens": args.max_output_tokens}
        if args.transport == "simulated":
            payload["simulated_choice"] = options[0]
        try:
            r = executor.call(request_id, args.model, payload,
                              kind="formal", n_images=1, prompt_tokens=est_tokens,
                              max_output_tokens=args.max_output_tokens,
                              image_kind="synthetic")
        except AuthorizationRequired as exc:
            stopped_reason = "未获授权：%s" % exc
            break
        except BudgetError as exc:
            stopped_reason = "预算控制器拦截：%s" % exc
            break
        ans = parse_answer(r.get("text", ""), options)
        choice = str(ans.get("choice", "")).strip()
        content = spec["label_of"].index(choice) if choice in spec["label_of"] else -1
        slot = (spec["slot_of"][content]
                if (content >= 0 and len(spec["slot_of"]) == len(spec["label_of"])) else -1)
        if content < 0:
            n_parse_fail += 1
        results.append({
            "item_id": item.item_id, "variant": spec["variant"], "kind": item.kind,
            "prompt": prompt, "options": options,
            "label_of": spec["label_of"], "slot_of": spec["slot_of"],
            "choice_label": choice, "choice_content": content,
            "option_index": options.index(choice) if choice in options else -1,
            "correct_content": item.correct, "slot": slot,
            "confidence": float(ans.get("confidence", 0.0) or 0.0),
            "parse": str(ans.get("parse", "")),
            "raw": str(r.get("text", "")),
            "request_id": request_id,
            "settled": r.get("settled"),
            "cost_cny": r.get("cost_cny"),
            "usage": r.get("usage"),
            "latency_sec": r.get("latency_sec"),
            "error": r.get("error"),
        })
        done = idx + 1
        if done >= 10 and (n_parse_fail / done) > args.max_parse_fail_rate:
            stopped_reason = "解析失败率 %.2f 超过阈值 %.2f" % (
                n_parse_fail / done, args.max_parse_fail_rate)
            break

    with open(out_dir / "results.jsonl", "w", encoding="utf-8") as fh:
        for row in results:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    scored = K.score([{
        "item_id": r["item_id"], "variant": r["variant"], "kind": r["kind"],
        "choice_label": r["choice_label"], "choice_content": r["choice_content"],
        "option_index": r["option_index"], "correct_content": r["correct_content"],
        "slot": r["slot"], "confidence": r["confidence"], "raw": r["raw"][:200],
    } for r in results]) if results else {}

    meta.update({
        "n_calls": len(results),
        "n_parse_fail": n_parse_fail,
        "stopped_reason": stopped_reason,
        "guard_status": guard.status(),
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    (out_dir / "run_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "metrics.json").write_text(
        json.dumps(scored, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({"n_calls": len(results), "n_parse_fail": n_parse_fail,
                      "stopped_reason": stopped_reason,
                      "content_accuracy": scored.get("content_accuracy"),
                      "out_dir": str(out_dir)}, ensure_ascii=False, indent=2))
    return 0


def selftest() -> int:
    """离线全链路自检：临时授权 + 模拟传输，验证预算控制器位于实际请求路径上。

    不产生任何真实网络请求，不读取任何 API 密钥。
    """
    import tempfile
    bad = 0

    def check(name, cond, detail=""):
        nonlocal bad
        ok = bool(cond)
        if not ok:
            bad += 1
        print("%s %-46s %s" % ("OK " if ok else "BAD", name, detail))

    contract = load_contract()
    q = contract["questions"]
    model = "gemini-3.1-pro-preview"
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        pending = {
            "status": "PENDING", "approved_by": None, "approved_at": None,
            "hard_limit_cny": 30.0, "formal_calls": 72, "max_requests": 80,
            "max_concurrency": 1, "models_allowed": [model],
            "reserve_extra_budget_allowed": False,
        }
        approved = dict(pending, status="APPROVED", approved_by="selftest",
                        approved_at="2026-12-17")
        (tmp / "auth_pending.json").write_text(
            json.dumps(pending, ensure_ascii=False, indent=2), encoding="utf-8")
        (tmp / "auth_approved.json").write_text(
            json.dumps(approved, ensure_ascii=False, indent=2), encoding="utf-8")

        base = build_parser().parse_args([])

        # 1. 未授权：整条链路必须拒绝，且不产生任何调用
        args = argparse.Namespace(**vars(base))
        args.model = model
        args.run_id = "selftest-pending"
        args.out_dir = "work/eval_runs/v2_selftest_pending"
        args.transport = "simulated"
        args.dry_run = False
        args.authorization = str(tmp / "auth_pending.json")
        args.ledger = str(tmp / "ledger_pending.jsonl")
        execute(args)
        meta = json.loads((ROOT / args.out_dir / "run_meta.json").read_text(encoding="utf-8"))
        check("未授权时链路拒绝且零调用",
              meta["n_calls"] == 0 and meta["stopped_reason"]
              and "未获授权" in str(meta["stopped_reason"]),
              str(meta["stopped_reason"])[:40])

        # 2. 授权 + 模拟传输：72 次调用全部经过预留与结算
        args2 = argparse.Namespace(**vars(base))
        args2.model = model
        args2.run_id = "selftest-approved"
        args2.out_dir = "work/eval_runs/v2_selftest"
        args2.transport = "simulated"
        args2.dry_run = False
        args2.authorization = str(tmp / "auth_approved.json")
        args2.ledger = str(tmp / "ledger_approved.jsonl")
        execute(args2)
        meta2 = json.loads((ROOT / args2.out_dir / "run_meta.json").read_text(encoding="utf-8"))
        gs = meta2["guard_status"]
        check("72 次调用全部完成", meta2["n_calls"] == 72 and meta2["stopped_reason"] is None,
              "n_calls=%d" % meta2["n_calls"])
        check("账本记录 72 次正式调用", gs["formal_calls"] == 72 and gs["total_requests"] == 72,
              "formal=%d total=%d" % (gs["formal_calls"], gs["total_requests"]))
        check("预留全部结算且无遗留", gs["n_outstanding"] == 0 and gs["spent_cny"] > 0,
              "spent=%.6f" % gs["spent_cny"])
        check("费用未超出 30 元硬上限", gs["spent_cny"] <= 30.0,
              "spent=%.6f" % gs["spent_cny"])
        rows = [json.loads(x) for x in
                (ROOT / args2.out_dir / "results.jsonl").read_text(encoding="utf-8").splitlines()
                if x.strip()]
        check("每条结果都带 request_id 与结算状态",
              len(rows) == 72 and all(r.get("request_id") and r.get("settled") for r in rows))
        check("运行产物标记为模拟", meta2.get("simulated") is True)

        # 3. 题目参数与冻结合同一致
        check("题目参数与冻结合同一致",
              meta2["item_seed"] == q["item_seed"] and meta2["n_scene"] == q["n_scene"]
              and meta2["variants"] == q["variants"])

        # 4. 解析失败率超阈值时自动停止，且已发出的调用全部结算
        args3 = argparse.Namespace(**vars(base))
        args3.model = model
        args3.run_id = "selftest-parsefail"
        args3.out_dir = "work/eval_runs/v2_selftest_parsefail"
        args3.transport = "simulated"
        args3.dry_run = False
        args3.authorization = str(tmp / "auth_approved.json")
        args3.ledger = str(tmp / "ledger_parsefail.jsonl")
        module = sys.modules[__name__]
        real_transport_cls = module.SimulatedTransport
        try:
            module.SimulatedTransport = lambda mode="ok": real_transport_cls("invalid_choice")
            execute(args3)
        finally:
            module.SimulatedTransport = real_transport_cls
        meta3 = json.loads((ROOT / args3.out_dir / "run_meta.json").read_text(encoding="utf-8"))
        check("解析失败率超阈值自动停止",
              meta3["n_calls"] >= 10 and meta3["n_calls"] < 72
              and "解析失败率" in str(meta3["stopped_reason"]),
              "n_calls=%d" % meta3["n_calls"])
        check("停止时已发出的调用全部结算",
              meta3["guard_status"]["n_outstanding"] == 0,
              "outstanding=%d" % meta3["guard_status"]["n_outstanding"])

        # 5. 冻结对象未被修改
        import hashlib
        ok_hash = True
        for rel, expected_hash in (contract.get("tool_hashes_sha256") or {}).items():
            actual = hashlib.sha256((ROOT / rel).read_bytes()).hexdigest().upper()
            ok_hash = ok_hash and actual == expected_hash.upper()
        check("冻结工具哈希未变", ok_hash)

    print("selftest: %s" % ("全部通过" if bad == 0 else "%d 项失败" % bad))
    return 1 if bad else 0


def main() -> int:
    ap = build_parser()
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    return execute(args)


if __name__ == "__main__":
    sys.exit(main())
