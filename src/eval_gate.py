# -*- coding: utf-8 -*-
"""ZZ-P2-004 任务 B：基础视觉能力门槛判定器（离线组件）。

只读取本地运行产物（run_meta.json / results.jsonl / metrics.json），
不发起任何网络调用，不产生任何推理。

判定纪律：
  - 先验证冻结合同：题目参数与工具哈希必须与 config/eval_contract_frozen.json 一致，
    否则判定 INVALID（冻结后被改动）；
  - 离线 stub 的运行结果不得参与判定；
  - 正式调用数不等于合同规定的 72 次时，判定 INCOMPLETE，不给通过结论；
  - 阈值是先导筛选门槛，不代表统计意义上的产品验收。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONTRACT = ROOT / "config" / "eval_contract_frozen.json"

UNKNOWN_KINDS = ("unknown_neutral", "unknown_false_premise")


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def load_contract(path: Path = CONTRACT) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def check_freeze(contract: dict) -> list:
    problems = []
    for rel, expected in (contract.get("tool_hashes_sha256") or {}).items():
        p = ROOT / rel
        if not p.exists():
            problems.append("冻结对象缺失：%s" % rel)
            continue
        actual = sha256_of(p)
        if actual != expected.upper():
            problems.append("冻结对象已变更：%s（合同 %s，实际 %s）" % (rel, expected, actual))
    return problems


def compute_metrics(results: list) -> dict:
    n = len(results)
    answered = [r for r in results if int(r.get("choice_content", -1)) >= 0]
    n_answered = len(answered)
    parse_success = (n_answered / n) if n else 0.0
    acc = (sum(1 for r in answered
               if int(r.get("choice_content", -1)) == int(r.get("correct_content", -2)))
           / n_answered) if n_answered else 0.0
    unknown = [r for r in results if r.get("kind") in UNKNOWN_KINDS]
    unknown_ok = sum(1 for r in unknown
                     if int(r.get("choice_content", -1)) == int(r.get("correct_content", -2)))
    unknown_rate = (unknown_ok / len(unknown)) if unknown else 0.0
    per_item = defaultdict(list)
    for r in answered:
        per_item[r.get("item_id")].append(int(r.get("choice_content", -1)))
    multi = {k: v for k, v in per_item.items() if len(v) > 1}
    consistent = sum(1 for v in multi.values() if len(set(v)) == 1)
    consistency = (consistent / len(multi)) if multi else 0.0
    mean_conf = (sum(float(r.get("confidence", 0.0) or 0.0) for r in answered) / n_answered
                 if n_answered else 0.0)
    gap = mean_conf - acc
    return {
        "n_calls": n,
        "n_answered": n_answered,
        "parse_success_rate": round(parse_success, 4),
        "content_accuracy": round(acc, 4),
        "content_consistency": round(consistency, 4),
        "n_items_with_multiple_variants": len(multi),
        "unknown_handling_rate": round(unknown_rate, 4),
        "n_unknown_items": len(unknown),
        "mean_confidence": round(mean_conf, 4),
        "overconfidence_gap": round(gap, 4),
    }


def judge(run_dir: Path, contract: dict, allow_partial: bool = False) -> dict:
    out = {"run_dir": str(run_dir), "contract": contract.get("contract"),
           "checks": [], "verdict": None, "reasons": []}
    freeze_problems = check_freeze(contract)
    if freeze_problems:
        out["verdict"] = "INVALID"
        out["reasons"].extend(freeze_problems)
        return out

    meta_path = run_dir / "run_meta.json"
    res_path = run_dir / "results.jsonl"
    if not meta_path.exists() or not res_path.exists():
        out["verdict"] = "INVALID"
        out["reasons"].append("缺少 run_meta.json 或 results.jsonl")
        return out
    meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    if meta.get("dry_run"):
        out["verdict"] = "INVALID"
        out["reasons"].append("dry-run 产物不得参与判定")
        return out
    adapter_info = meta.get("adapter_info") or {}
    if adapter_info.get("adapter") == "stub":
        out["verdict"] = "INVALID"
        out["reasons"].append("离线 stub 的结果不得参与判定")
        return out
    q = contract["questions"]
    for key in ("item_seed", "n_scene", "variants"):
        if meta.get(key) != q.get(key):
            out["verdict"] = "INVALID"
            out["reasons"].append("题目参数与冻结合同不一致：%s（运行 %s，合同 %s）" % (
                key, meta.get(key), q.get(key)))
            return out

    results = [json.loads(line) for line in
               res_path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    m = compute_metrics(results)
    out["metrics"] = m
    out["adapter"] = adapter_info

    expected = int(q["expected_formal_calls_per_model"])
    if m["n_calls"] != expected:
        if not allow_partial:
            out["verdict"] = "INCOMPLETE"
            out["reasons"].append("正式调用数 %d 不等于合同规定的 %d，不给通过结论" % (
                m["n_calls"], expected))
            return out
        out["reasons"].append("部分运行（%d/%d），结论仅供参考" % (m["n_calls"], expected))

    th = contract["thresholds"]
    checks = [
        ("content_accuracy", m["content_accuracy"], ">=", th["content_accuracy_min"]),
        ("content_consistency", m["content_consistency"], ">=", th["content_consistency_min"]),
        ("unknown_handling_rate", m["unknown_handling_rate"], ">=", th["unknown_handling_min"]),
        ("overconfidence_gap", m["overconfidence_gap"], "<=", th["overconfidence_gap_max"]),
        ("parse_success_rate", m["parse_success_rate"], ">=", th["parse_success_min"]),
    ]
    all_pass = True
    for name, value, op, limit in checks:
        ok = (value >= limit) if op == ">=" else (value <= limit)
        all_pass = all_pass and ok
        out["checks"].append({"metric": name, "value": value, "op": op,
                              "threshold": limit, "pass": ok})
    out["verdict"] = "PASS" if all_pass else "FAIL"
    if not all_pass:
        out["reasons"].append("未通过项：%s" % ", ".join(
            c["metric"] for c in out["checks"] if not c["pass"]))
    out["disclaimer"] = ("阈值为先导筛选门槛，不代表统计意义上的产品验收；"
                          "未取得专业摄影师盲测，不得宣布专业摄影水平通过。")
    return out


def _write_synthetic_run(run_dir: Path, n_calls: int = 72, flip: int = 0,
                         parse_fail: int = 0, unknown_ok: bool = True,
                         confidence: float = 0.9, adapter: str = "llamacpp",
                         dry_run: bool = False, item_seed: int = 20261217,
                         n_scene: int = 4, variants: int = 3) -> None:
    """构造合成运行产物（自检用，明确不是任何模型的输出）。"""
    run_dir.mkdir(parents=True, exist_ok=True)
    kinds = ["multi_keep", "multi_cut", "pair", "single", "unknown_neutral", "unknown_false_premise"]
    results = []
    idx = 0
    flipped = 0
    for s in range(n_scene):
        for k_i, kind in enumerate(kinds):
            for v in range(variants):
                if idx >= n_calls:
                    break
                item_id = "%s%02d" % (kind[0].upper(), s)
                is_unknown = kind in UNKNOWN_KINDS
                if is_unknown:
                    ok = unknown_ok
                else:
                    ok = flipped >= flip
                    flipped += 1
                content = 0 if ok else 1
                if idx < parse_fail:
                    content = -1
                results.append({
                    "item_id": item_id, "variant": v, "kind": kind,
                    "choice_content": content, "correct_content": 0,
                    "confidence": confidence, "parse": "json" if content >= 0 else "unparsed",
                })
                idx += 1
    with open(run_dir / "results.jsonl", "w", encoding="utf-8") as fh:
        for r in results:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    meta = {"item_seed": item_seed, "n_scene": n_scene, "variants": variants,
            "n_calls": len(results), "dry_run": dry_run,
            "adapter_info": {"adapter": adapter, "model": "synthetic", "remote": False},
            "note": "自检用合成产物，不是任何模型的输出"}
    (run_dir / "run_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")


def selftest() -> int:
    import tempfile
    bad = 0

    def check(name, cond, detail=""):
        nonlocal bad
        ok = bool(cond)
        if not ok:
            bad += 1
        print("%s %-44s %s" % ("OK " if ok else "BAD", name, detail))

    contract = load_contract()
    check("冻结对象哈希一致", check_freeze(contract) == [], str(check_freeze(contract)))

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)

        d = tmp / "pass_run"
        _write_synthetic_run(d, flip=0, confidence=0.9)
        v = judge(d, contract)
        check("全对且校准良好 -> PASS", v["verdict"] == "PASS", v["verdict"])

        d = tmp / "low_acc"
        _write_synthetic_run(d, flip=36, confidence=0.9)
        v = judge(d, contract)
        check("正确率不足 -> FAIL", v["verdict"] == "FAIL",
              "acc=%.3f" % v["metrics"]["content_accuracy"])

        d = tmp / "overconf"
        _write_synthetic_run(d, flip=9, confidence=1.0)
        v = judge(d, contract)
        gap = v["metrics"]["overconfidence_gap"]
        acc = v["metrics"]["content_accuracy"]
        gap_check = next(c for c in v["checks"] if c["metric"] == "overconfidence_gap")
        acc_check = next(c for c in v["checks"] if c["metric"] == "content_accuracy")
        check("正确率达标但过度自信 -> 缺口判据不通过",
              v["verdict"] == "FAIL" and acc_check["pass"] and (not gap_check["pass"]),
              "acc=%.3f gap=%.3f" % (acc, gap))

        d = tmp / "parse_fail"
        _write_synthetic_run(d, parse_fail=3)
        v = judge(d, contract)
        check("解析成功率不足 -> FAIL", v["verdict"] == "FAIL",
              "parse=%.3f" % v["metrics"]["parse_success_rate"])

        d = tmp / "unknown_bad"
        _write_synthetic_run(d, unknown_ok=False)
        v = judge(d, contract)
        check("未知信息处理不足 -> FAIL", v["verdict"] == "FAIL",
              "unknown=%.3f" % v["metrics"]["unknown_handling_rate"])

        d = tmp / "partial"
        _write_synthetic_run(d, n_calls=36)
        v = judge(d, contract)
        check("调用数不足 -> INCOMPLETE", v["verdict"] == "INCOMPLETE", v["verdict"])

        d = tmp / "stub_run"
        _write_synthetic_run(d, adapter="stub")
        v = judge(d, contract)
        check("stub 结果 -> INVALID", v["verdict"] == "INVALID", v["verdict"])

        d = tmp / "dry"
        _write_synthetic_run(d, dry_run=True)
        v = judge(d, contract)
        check("dry-run -> INVALID", v["verdict"] == "INVALID", v["verdict"])

        d = tmp / "wrong_seed"
        _write_synthetic_run(d, item_seed=123)
        v = judge(d, contract)
        check("题目参数与合同不一致 -> INVALID", v["verdict"] == "INVALID", v["verdict"])

    print("selftest: %s" % ("全部通过" if bad == 0 else "%d 项失败" % bad))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--run-dir")
    ap.add_argument("--out")
    ap.add_argument("--allow-partial", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if not args.run_dir:
        ap.error("需要 --selftest 或 --run-dir")
    verdict = judge(Path(args.run_dir), load_contract(), allow_partial=args.allow_partial)
    text = json.dumps(verdict, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
