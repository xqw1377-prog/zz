# -*- coding: utf-8 -*-
"""强模型小规模对照实验运行器（ZZ-P2-003 任务 E）。

设计纪律：
  - 默认只做计划（--dry-run）或离线 stub；真实推理必须显式传入 --allow-inference；
  - 适配器自身的授权检查仍然生效（本地仅回环；远程需 ZH_ALLOW_REMOTE=1）；
  - 本模块不向适配器暴露 kit.registry（真值只用于事后评分）；
  - 原始输出全文落盘，失败、拒答、解析失败一律记录，不得丢弃；
  - 解析失败率超过阈值即停止，避免用坏掉的接口继续消耗推理资源。

用法：
    python src/run_eval_adapter.py --adapter stub --out-dir work/eval_runs/stub
    python src/run_eval_adapter.py --adapter llamacpp --dry-run
    python src/run_eval_adapter.py --adapter llamacpp --allow-inference --max-calls 60 \
        --out-dir work/eval_runs/local_qwen
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_kit as K  # noqa: E402
from model_adapters import AdapterError, get_adapter  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def git_head() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=str(ROOT),
                             capture_output=True, text=True, timeout=15)
        return out.stdout.strip() or "unknown"
    except Exception:  # noqa: BLE001
        return "unknown"


def build_adapter(args):
    if args.adapter == "stub":
        return get_adapter("stub")
    if args.adapter == "llamacpp":
        return get_adapter("llamacpp", base_url=args.base_url, model=args.model,
                           max_tokens=args.max_tokens, temperature=args.temperature,
                           seed=args.seed)
    if args.adapter == "openai-compatible":
        key = os.environ.get(args.api_key_env, "")
        return get_adapter("openai-compatible", base_url=args.base_url, model=args.model,
                           api_key=key, max_tokens=args.max_tokens,
                           temperature=args.temperature)
    raise AdapterError("未知适配器：%s" % args.adapter)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--adapter", default="stub",
                    choices=["stub", "llamacpp", "openai-compatible"])
    ap.add_argument("--base-url", default="http://127.0.0.1:8089")
    ap.add_argument("--model", default="qwen3-vl-2b-instruct")
    ap.add_argument("--api-key-env", default="ZH_REMOTE_API_KEY")
    ap.add_argument("--max-tokens", type=int, default=200)
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--item-seed", type=int, default=20261217)
    ap.add_argument("--n-scene", type=int, default=4)
    ap.add_argument("--variants", type=int, default=3)
    ap.add_argument("--max-calls", type=int, default=0, help="0 表示不限制")
    ap.add_argument("--max-parse-fail-rate", type=float, default=0.2)
    ap.add_argument("--out-dir", default="work/eval_runs/stub")
    ap.add_argument("--allow-inference", action="store_true",
                    help="真实推理开关；未传入时只允许 stub 或 --dry-run")
    ap.add_argument("--dry-run", action="store_true", help="只生成计划，不调用适配器")
    args = ap.parse_args()

    if args.adapter != "stub" and not args.allow_inference and not args.dry_run:
        print("拒绝执行：真实推理需要 --allow-inference（负责人批准后使用）")
        return 2

    items = K.build_items(seed=args.item_seed, n_scene=args.n_scene)
    kit = K.Kit(seed=args.item_seed, variants=args.variants)
    specs = kit.plan(items)
    out_dir = ROOT / args.out_dir
    workdir = out_dir / "sheets"
    workdir.mkdir(parents=True, exist_ok=True)

    meta = {
        "generated_by": "src/run_eval_adapter.py",
        "git_head": git_head(),
        "adapter_name": args.adapter,
        "item_seed": args.item_seed,
        "n_scene": args.n_scene,
        "variants": args.variants,
        "n_items": len(items),
        "n_planned_calls": len(specs),
        "max_calls": args.max_calls,
        "allow_inference": bool(args.allow_inference),
        "dry_run": bool(args.dry_run),
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "note": "真值来自合成场景几何；适配器不读取 kit.registry",
    }

    if args.dry_run:
        meta["adapter_info"] = None
        meta["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        (out_dir / "run_meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({"dry_run": True, "n_planned_calls": len(specs),
                          "n_items": len(items), "out_dir": str(out_dir)},
                         ensure_ascii=False, indent=2))
        return 0

    try:
        adapter = build_adapter(args)
    except AdapterError as exc:
        print("适配器创建被拒绝：%s" % exc)
        return 2
    meta["adapter_info"] = adapter.describe()

    by_id = {i.item_id: i for i in items}
    results = []
    n_parse_fail = 0
    n_error = 0
    stopped_reason = None

    for idx, spec in enumerate(specs):
        if args.max_calls and idx >= args.max_calls:
            stopped_reason = "达到 --max-calls 上限"
            break
        item = by_id[spec["item_id"]]
        img_path = workdir / ("%s_v%d.jpg" % (item.item_id, spec["variant"]))
        K.render(item, spec["slot_of"], spec["label_of"], img_path)
        options = kit.prompt_options(item, spec["label_of"])
        t0 = time.time()
        try:
            ans = adapter.answer(img_path, item.prompt, options)
            err = None
        except Exception as exc:  # noqa: BLE001
            ans = {"choice": "", "confidence": 0.0, "raw": "", "parse": "exception"}
            err = repr(exc)
            n_error += 1
        latency = round(time.time() - t0, 3)
        choice = str(ans.get("choice", "")).strip()
        content = spec["label_of"].index(choice) if choice in spec["label_of"] else -1
        slot = (spec["slot_of"][content]
                if (content >= 0 and len(spec["slot_of"]) == len(spec["label_of"])) else -1)
        parse = str(ans.get("parse", ""))
        if content < 0:
            n_parse_fail += 1
        results.append({
            "item_id": item.item_id,
            "variant": spec["variant"],
            "kind": item.kind,
            "prompt": item.prompt,
            "options": options,
            "label_of": spec["label_of"],
            "slot_of": spec["slot_of"],
            "choice_label": choice,
            "choice_content": content,
            "option_index": options.index(choice) if choice in options else -1,
            "correct_content": item.correct,
            "slot": slot,
            "confidence": float(ans.get("confidence", 0.0) or 0.0),
            "parse": parse,
            "raw": str(ans.get("raw", "")),
            "error": err,
            "latency_sec": latency,
            "adapter": ans.get("adapter"),
        })
        done = idx + 1
        if done >= 10 and (n_parse_fail / done) > args.max_parse_fail_rate:
            stopped_reason = "解析失败率 %.2f 超过阈值 %.2f" % (
                n_parse_fail / done, args.max_parse_fail_rate)
            break

    with open(out_dir / "results.jsonl", "w", encoding="utf-8") as fh:
        for r in results:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")

    scored = K.score([{
        "item_id": r["item_id"], "variant": r["variant"], "kind": r["kind"],
        "choice_label": r["choice_label"], "choice_content": r["choice_content"],
        "option_index": r["option_index"], "correct_content": r["correct_content"],
        "slot": r["slot"], "confidence": r["confidence"], "raw": r["raw"][:200],
    } for r in results]) if results else {}

    meta.update({
        "n_calls": len(results),
        "n_parse_fail": n_parse_fail,
        "n_error": n_error,
        "stopped_reason": stopped_reason,
        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
    })
    (out_dir / "run_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "metrics.json").write_text(
        json.dumps(scored, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({"n_calls": len(results), "n_parse_fail": n_parse_fail,
                      "n_error": n_error, "stopped_reason": stopped_reason,
                      "content_accuracy": scored.get("content_accuracy"),
                      "out_dir": str(out_dir)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
