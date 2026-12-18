# -*- coding: utf-8 -*-
"""ZZ-P2-004 任务 B：基础视觉能力门槛判定器（离线组件）。

只读取本地运行产物（run_meta.json / results.jsonl / metrics.json）与预算账本，
不发起任何网络调用，不产生任何推理。

判定纪律：
  - 先验证冻结合同：题目参数与工具哈希必须与 config/eval_contract_frozen.json 一致，
    否则判定 INVALID（冻结后被改动）；
  - C2（2026-12-17 获准实施）：模拟、stub、dry-run 及缺少真实调用证据的结果一律 INVALID，
    证据要求见 check_real_evidence()；
  - 正式调用数不等于合同规定的 72 次时，判定 INCOMPLETE，不给通过结论；
  - 阈值是先导筛选门槛，不代表统计意义上的产品验收。

本轮（C2）只增加证据闸门，不改变题目、评分方法与通过阈值。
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
DEFAULT_LEDGER = ROOT / "work" / "budget" / "ledger.jsonl"

# 未知信息题型：V0.3 的两类 + V0.4 的三态题型（presence / premise）
UNKNOWN_KINDS = ("unknown_neutral", "unknown_false_premise", "presence", "premise")
FAKE_ADAPTER_MARKERS = ("simulated", "stub", "mock", "fake", "offline", "dry")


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


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def eol_variants_sha256(path: Path) -> dict:
    """同一个文件在 LF 与 CRLF 两种换行格式下的 SHA-256。

    用于证明历史合同登记的哈希只是换行格式不同，没有内容篡改。
    """
    data = Path(path).read_bytes()
    lf = data.replace(b"\r\n", b"\n")
    crlf = lf.replace(b"\n", b"\r\n")
    return {"lf": sha256_bytes(lf), "crlf": sha256_bytes(crlf)}


def check_freeze_eol_only(contract: dict, rel: str) -> bool:
    """合同登记的 rel 哈希是否等于该文件 LF 或 CRLF 变体的哈希。"""
    expected = (contract.get("tool_hashes_sha256") or {}).get(rel)
    p = ROOT / rel
    if not expected or not p.exists():
        return False
    v = eol_variants_sha256(p)
    return expected.upper() in (v["lf"], v["crlf"])


def files_with_crlf(contract: dict) -> list:
    """冻结对象中仍然含有 CRLF 的文件（换行规范未落实）。"""
    bad = []
    for rel in (contract.get("tool_hashes_sha256") or {}):
        p = ROOT / rel
        if p.exists() and b"\r\n" in p.read_bytes():
            bad.append(rel)
    return bad


SEMANTIC_FIELDS = ("decode_status", "choice_semantic_id", "correct_semantic_id")

# 自检夹具使用的语义身份（仅用于验证闸门逻辑，不是任何题目的真值）
FIXTURE_CORRECT = {"multi_keep": "cand1", "multi_cut": "cand2", "pair": "cand0",
                   "single": "cut", "unknown_neutral": "no_car",
                   "unknown_false_premise": "no_position"}
FIXTURE_WRONG = {"multi_keep": "cand0", "multi_cut": "cand0", "pair": "cand1",
                 "single": "not_cut", "unknown_neutral": "has_car",
                 "unknown_false_premise": "has_position"}


def rows_missing_semantics(results: list) -> list:
    """返回缺少语义身份字段的结果行序号。

    V0.2 及更早的产物只有 choice_content / correct_content，
    不得在 V0.3 语义口径下被静默判分。
    """
    return [i for i, r in enumerate(results, 1)
            if any(f not in r for f in SEMANTIC_FIELDS)]


def check_contract_status(contract: dict) -> list:
    """合同状态闸门：只有已批准的合同才能作为判定依据。

    V0.1 冻结基线没有 status 字段，按冻结基线处理；
    V0.3 处于 REVIEW-PENDING 时必须拒绝，避免修复方自行批准。
    """
    status = contract.get("status")
    if status is None or status == "APPROVED":
        return []
    return ["合同状态为 %s，未获批准，不得作为判定依据" % status]


def selftest_contract(base: dict | None = None) -> dict:
    """自检夹具合同：以当前文件重算冻结清单，并显式标记为夹具。

    只用于验证闸门逻辑本身；判定输出会带 selftest_fixture 标记，
    不得作为任何实验的准入依据。
    """
    c = dict(base or load_contract())
    c["tool_hashes_sha256"] = {rel: sha256_of(ROOT / rel)
                               for rel in (c.get("tool_hashes_sha256") or {})}
    c["status"] = "APPROVED"
    c["selftest_fixture"] = True
    c["contract"] = (c.get("contract") or "") + "（自检夹具，非准入合同）"
    return c


def load_truth_table(path) -> dict:
    """读取冻结语义真值表，返回 {item_id: expected_semantic_id}。"""
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    return {r["item_id"]: r.get("expected_semantic_id") for r in data["rows"]}


def check_against_frozen_truth(results: list, truth: dict,
                               expected_variants: int | None = None) -> list:
    """用冻结真值表复核结果，不得仅依赖结果自带的 correct_semantic_id。

    同时检测：未知题目身份、重复题目变体、缺失变体、自带真值与冻结真值不一致。
    """
    problems = []
    seen = set()
    for i, r in enumerate(results, 1):
        iid = r.get("item_id")
        var = r.get("variant")
        if iid not in truth:
            problems.append("第 %d 条结果的题目身份 %r 不在冻结真值表中" % (i, iid))
            continue
        if (iid, var) in seen:
            problems.append("重复的题目变体：%s v%s" % (iid, var))
        seen.add((iid, var))
        if truth[iid] is None:
            problems.append("冻结真值表中 %s 没有唯一期望答案，无法判定" % iid)
        elif r.get("correct_semantic_id") != truth[iid]:
            problems.append("%s v%s 自带的 correct_semantic_id=%r 与冻结真值 %r 不一致"
                            % (iid, var, r.get("correct_semantic_id"), truth[iid]))
    if expected_variants is not None:
        missing = ["%s v%d" % (iid, v)
                   for iid in truth for v in range(expected_variants)
                   if (iid, v) not in seen]
        if missing:
            problems.append("缺失题目变体 %d 个：%s"
                            % (len(missing), ", ".join(missing[:10])))
    return problems


def compute_metrics(results: list, truth: dict | None = None) -> dict:
    """按稳定语义身份计算指标（V0.3 / V0.4）。

    评分、未知信息处理与跨排列一致性一律比较 semantic_id，
    不再比较显示位置或内容下标。

    truth 给定时，期望答案取自冻结真值表，而不是结果自带的字段。
    """
    n = len(results)
    answered = [r for r in results if r.get("decode_status") == "ok"]
    n_answered = len(answered)
    parse_success = (n_answered / n) if n else 0.0

    def expected(r):
        if truth is not None:
            return truth.get(r.get("item_id"))
        return r.get("correct_semantic_id")

    def is_ok(r) -> bool:
        return r.get("choice_semantic_id") == expected(r)

    acc = (sum(1 for r in answered if is_ok(r)) / n_answered) if n_answered else 0.0
    unknown = [r for r in results if r.get("kind") in UNKNOWN_KINDS]
    unknown_ok = sum(1 for r in unknown if is_ok(r))
    unknown_rate = (unknown_ok / len(unknown)) if unknown else 0.0
    per_item = defaultdict(list)
    for r in answered:
        per_item[r.get("item_id")].append(r.get("choice_semantic_id"))
    multi = {k: v for k, v in per_item.items() if len(v) > 1}
    consistent = sum(1 for v in multi.values() if len(set(v)) == 1)
    consistency = (consistent / len(multi)) if multi else 0.0
    mean_conf = (sum(float(r.get("confidence", 0.0) or 0.0) for r in answered) / n_answered
                 if n_answered else 0.0)
    gap = mean_conf - acc
    counts = {}
    for r in results:
        k = str(r.get("decode_status", ""))
        counts[k] = counts.get(k, 0) + 1
    return {
        "n_calls": n,
        "n_answered": n_answered,
        "n_decode_failed": n - n_answered,
        "decode_status_counts": counts,
        "scoring_basis": "frozen-truth-table" if truth is not None else "semantic_id",
        "parse_success_rate": round(parse_success, 4),
        "content_accuracy": round(acc, 4),
        "content_consistency": round(consistency, 4),
        "n_items_with_multiple_variants": len(multi),
        "unknown_handling_rate": round(unknown_rate, 4),
        "n_unknown_items": len(unknown),
        "mean_confidence": round(mean_conf, 4),
        "overconfidence_gap": round(gap, 4),
    }


def load_ledger(path: Path) -> list:
    p = Path(path)
    if not p.exists():
        return []
    return [json.loads(x) for x in
            p.read_text(encoding="utf-8-sig").splitlines() if x.strip()]


def check_real_evidence(meta: dict, results: list, ledger_path: Path) -> list:
    """C2：模拟、stub、dry-run 及缺少真实调用证据的结果一律拒绝。

    证据链要求：
      1. 运行元数据必须显式声明为真实远程调用（未知一律按不可信处理）；
      2. 每条结果必须带 request_id 与结算状态；按实际 usage 结算的必须带 usage 与费用；
      3. 预算账本必须为每条结果留下预留与结算记录，且模型一致。
    """
    problems = []

    if meta.get("simulated") is not False:
        problems.append("run_meta.simulated 必须显式为 false（当前 %r）：模拟运行不得参与判定"
                        % (meta.get("simulated"),))
    if meta.get("dry_run") is not False:
        problems.append("run_meta.dry_run 必须显式为 false（当前 %r）" % (meta.get("dry_run"),))

    ai = meta.get("adapter_info") or {}
    adapter = str(ai.get("adapter") or "").strip().lower()
    if not adapter:
        problems.append("缺少 adapter_info.adapter，无法确认调用来源")
    elif any(m in adapter for m in FAKE_ADAPTER_MARKERS):
        problems.append("适配器 %s 属于模拟/离线来源，不得参与判定" % adapter)
    if ai.get("remote") is not True:
        problems.append("adapter_info.remote 必须显式为 true（当前 %r）" % (ai.get("remote"),))

    if not results:
        problems.append("results.jsonl 为空，没有真实调用证据")
    if meta.get("n_calls") != len(results):
        problems.append("run_meta.n_calls=%r 与结果条数 %d 不一致"
                        % (meta.get("n_calls"), len(results)))

    by_rid = {}
    for i, r in enumerate(results, 1):
        rid = str(r.get("request_id") or "").strip()
        if not rid:
            problems.append("第 %d 条结果缺少 request_id" % i)
            continue
        if rid in by_rid:
            problems.append("request_id 重复：%s" % rid)
            continue
        by_rid[rid] = r
        settled = r.get("settled")
        if settled not in ("actual", "unknown"):
            problems.append("%s 缺少结算状态（settled=%r）" % (rid, settled))
            continue
        if settled == "actual":
            usage = r.get("usage")
            if (not isinstance(usage, dict) or "prompt_tokens" not in usage
                    or "output_tokens" not in usage):
                problems.append("%s 按实际 usage 结算但缺少 usage 字段" % rid)
            cost = r.get("cost_cny")
            if isinstance(cost, bool) or not isinstance(cost, (int, float)) or not float(cost) > 0:
                problems.append("%s 缺少有效费用（cost_cny=%r）" % (rid, cost))

    if ledger_path is None or not Path(ledger_path).exists():
        problems.append("缺少预算账本 %s，无法证明调用经过预算控制器" % ledger_path)
        return problems

    rows = load_ledger(Path(ledger_path))
    reserves = {x.get("request_id"): x for x in rows if x.get("type") == "reserve"}
    settles = {x.get("request_id"): x for x in rows if x.get("type") == "settle"}
    model = meta.get("model")
    for rid, row in by_rid.items():
        if rid not in reserves:
            problems.append("账本缺少 %s 的预留记录" % rid)
        if rid not in settles:
            problems.append("账本缺少 %s 的结算记录" % rid)
            continue
        rmodel = reserves.get(rid, {}).get("model")
        if model and rmodel is not None and rmodel != model:
            problems.append("%s 的账本模型 %r 与运行模型 %r 不一致" % (rid, rmodel, model))
        if row.get("settled") == "unknown":
            st = settles.get(rid) or {}
            if st.get("usage_known") is not False:
                problems.append("%s 标记为保守结算，但账本未记录 usage 未知" % rid)
            if not str(st.get("note") or "").strip():
                problems.append("%s 标记为保守结算，但账本缺少结算原因" % rid)
    return problems


def judge(run_dir: Path, contract: dict, allow_partial: bool = False,
          ledger_path: Path | None = None) -> dict:
    out = {"run_dir": str(run_dir), "contract": contract.get("contract"),
           "contract_status": contract.get("status", "FROZEN-BASELINE"),
           "selftest_fixture": bool(contract.get("selftest_fixture")),
           "checks": [], "verdict": None, "reasons": []}
    status_problems = check_contract_status(contract)
    if status_problems:
        out["verdict"] = "INVALID"
        out["reasons"].extend(status_problems)
        return out
    freeze_problems = check_freeze(contract)
    if freeze_problems:
        out["verdict"] = "INVALID"
        out["reasons"].extend(freeze_problems)
        return out

    ledger_path = Path(ledger_path) if ledger_path else DEFAULT_LEDGER
    meta_path = run_dir / "run_meta.json"
    res_path = run_dir / "results.jsonl"
    if not meta_path.exists() or not res_path.exists():
        out["verdict"] = "INVALID"
        out["reasons"].append("缺少 run_meta.json 或 results.jsonl")
        return out
    meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    results = [json.loads(line) for line in
               res_path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    missing = rows_missing_semantics(results)
    if missing:
        out["verdict"] = "INVALID"
        out["reasons"].append(
            "第 %s 条结果缺少语义身份字段（decode_status / choice_semantic_id / "
            "correct_semantic_id）：V0.2 及更早产物不得按 V0.3 语义口径判定"
            % "、".join(str(i) for i in missing[:10]))
        return out

    q = contract["questions"]
    for key in ("item_seed", "n_scene", "variants", "n_items"):
        if key in q and meta.get(key) != q.get(key):
            out["verdict"] = "INVALID"
            out["reasons"].append("题目参数与冻结合同不一致：%s（运行 %s，合同 %s）" % (
                key, meta.get(key), q.get(key)))
            return out

    truth = None
    tt = contract.get("truth_table")
    if tt:
        truth = load_truth_table(ROOT / tt)
        truth_problems = check_against_frozen_truth(results, truth, q.get("variants"))
        out["frozen_truth"] = {"path": tt, "n_items": len(truth),
                               "problems": truth_problems}
        if truth_problems:
            out["verdict"] = "INVALID"
            out["reasons"].extend(truth_problems)
            return out

    evidence_problems = check_real_evidence(meta, results, ledger_path)
    out["evidence"] = {"ledger": str(ledger_path), "n_results": len(results),
                       "problems": evidence_problems}
    if evidence_problems:
        out["verdict"] = "INVALID"
        out["reasons"].extend(evidence_problems)
        return out

    m = compute_metrics(results, truth)
    out["metrics"] = m
    out["adapter"] = meta.get("adapter_info") or {}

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
    if out["selftest_fixture"]:
        out["disclaimer"] += "本判定使用自检夹具合同，不得作为任何实验的准入依据。"
    return out


def _write_synthetic_run(run_dir: Path, n_calls: int = 72, flip: int = 0,
                         parse_fail: int = 0, unknown_ok: bool = True,
                         confidence: float = 0.9, adapter: str = "selftest-fixture",
                         dry_run: bool = False, item_seed: int = 20261217,
                         n_scene: int = 4, variants: int = 3,
                         simulated: bool = False, remote: bool = True,
                         evidence: bool = True, ledger_path: Path | None = None,
                         ledger_settle: bool = True, model: str = "selftest-model",
                         n_calls_override: int | None = None) -> None:
    """构造自检用运行产物。

    明确不是任何模型的输出；证据字段与账本同样为自检夹具，仅用于验证闸门逻辑，
    不构成任何真实调用证明。
    """
    run_dir.mkdir(parents=True, exist_ok=True)
    kinds = ["multi_keep", "multi_cut", "pair", "single", "unknown_neutral", "unknown_false_premise"]
    # 每个题型使用互不相同的前缀：早期夹具按首字母取号，multi_keep/multi_cut 与
    # unknown_neutral/unknown_false_premise 会撞成同一个 item_id，进而产生重复 request_id。
    kind_prefix = {"multi_keep": "MK", "multi_cut": "MC", "pair": "P", "single": "S",
                   "unknown_neutral": "UN", "unknown_false_premise": "UF"}
    results = []
    ledger_rows = []
    idx = 0
    flipped = 0
    for s in range(n_scene):
        for kind in kinds:
            for v in range(variants):
                if idx >= n_calls:
                    break
                item_id = "%s%02d" % (kind_prefix[kind], s)
                is_unknown = kind in UNKNOWN_KINDS
                if is_unknown:
                    ok = unknown_ok
                else:
                    ok = flipped >= flip
                    flipped += 1
                if idx < parse_fail:
                    choice_sid, status, parse = None, "invalid", "unparsed"
                else:
                    choice_sid = FIXTURE_CORRECT[kind] if ok else FIXTURE_WRONG[kind]
                    status, parse = "ok", "json"
                row = {
                    "item_id": item_id, "variant": v, "kind": kind,
                    "decode_status": status,
                    "choice_semantic_id": choice_sid,
                    "correct_semantic_id": FIXTURE_CORRECT[kind],
                    "confidence": confidence, "parse": parse,
                }
                if evidence:
                    rid = "%s-%s-v%d" % (run_dir.name, item_id, v)
                    row["request_id"] = rid
                    row["settled"] = "actual"
                    row["usage"] = {"prompt_tokens": 900, "output_tokens": 30}
                    row["cost_cny"] = 0.02
                    row["latency_sec"] = 1.0
                    row["raw"] = '{"choice": "A", "confidence": 0.9}'
                    ledger_rows.append({"type": "reserve", "request_id": rid,
                                        "model": model, "kind": "formal",
                                        "estimate_cny": 0.02})
                    if ledger_settle:
                        ledger_rows.append({"type": "settle", "request_id": rid,
                                            "model": model, "kind": "formal",
                                            "cost_cny": 0.02, "usage_known": True,
                                            "note": "selftest fixture"})
                results.append(row)
                idx += 1
    with open(run_dir / "results.jsonl", "w", encoding="utf-8") as fh:
        for r in results:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    meta = {"item_seed": item_seed, "n_scene": n_scene, "variants": variants,
            "n_items": n_scene * len(kinds),
            "n_calls": (n_calls_override if n_calls_override is not None else len(results)),
            "dry_run": dry_run, "simulated": simulated, "model": model,
            "adapter_info": {"adapter": adapter, "model": model, "remote": remote},
            "note": "自检用合成产物，不是任何模型的输出"}
    (run_dir / "run_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    if ledger_path is not None:
        Path(ledger_path).parent.mkdir(parents=True, exist_ok=True)
        with open(ledger_path, "a", encoding="utf-8") as fh:
            for e in ledger_rows:
                fh.write(json.dumps(e, ensure_ascii=False) + "\n")


def selftest() -> int:
    import tempfile
    bad = 0

    def check(name, cond, detail=""):
        nonlocal bad
        ok = bool(cond)
        if not ok:
            bad += 1
        print("%s %-44s %s" % ("OK " if ok else "BAD", name, detail))

    v01 = load_contract()
    v03_path = ROOT / "config" / "eval_contract_v0.3.json"
    v04_path = ROOT / "config" / "eval_contract_v0.4.json"
    v041_path = ROOT / "config" / "eval_contract_v0.4.1.json"
    if v041_path.exists():
        c041 = load_contract(v041_path)
        probs = check_freeze(c041)
        check("V0.4.1 登记哈希与当前文件一致", probs == [], str(probs))
        check("V0.4.1 未获批准前判定器拒绝",
              check_contract_status(c041) != [], "REVIEW-PENDING")
        crlf = files_with_crlf(c041)
        check("V0.4.1 冻结对象全部为 LF 换行", crlf == [], str(crlf))
    else:
        check("V0.4.1 合同已登记", False, "缺少 config/eval_contract_v0.4.1.json")
    if v04_path.exists():
        check("V0.4 登记哈希已因 V0.4.1 收口失效（预期）",
              check_freeze(load_contract(v04_path)) != [],
              "V0.4.1 已变更字体选择与换行规范")
        check("V0.4 未获批准前判定器拒绝",
              check_contract_status(load_contract(v04_path)) != [], "REVIEW-PENDING")
    else:
        check("V0.4 合同已登记", False, "缺少 config/eval_contract_v0.4.json")
    check("V0.1 冻结哈希已因 V0.3/V0.4 修复失效（预期）", check_freeze(v01) != [],
          "V0.1 登记的 eval_kit.py 已变更")
    if v03_path.exists():
        check("V0.3 登记哈希已因 V0.4 修复失效（预期）",
              check_freeze(load_contract(v03_path)) != [],
              "V0.3 登记的 eval_semantics.py / eval_gate.py 已变更")
        check("V0.3 未获批准前判定器拒绝",
              check_contract_status(load_contract(v03_path)) != [], "REVIEW-PENDING")

    # D-008：历史合同登记的哈希只应因换行格式不同而失效，不得是内容篡改
    for label, path, rel in (
        ("V0.3", v03_path, "config/semantic_truth_table_v0.3.json"),
        ("V0.4", v04_path, "config/semantic_truth_table_v0.4.json"),
    ):
        if not path.exists():
            continue
        v = eol_variants_sha256(ROOT / rel)
        check("%s 登记的 %s 哈希仅因换行符不同" % (label, rel),
              check_freeze_eol_only(load_contract(path), rel),
              "LF=%s CRLF=%s" % (v["lf"][:8], v["crlf"][:8]))

    contract = selftest_contract(v01)

    def run(tmp, name, **kw):
        d = tmp / name
        ledger = d / "ledger.jsonl"
        _write_synthetic_run(d, ledger_path=ledger, **kw)
        return judge(d, contract, ledger_path=ledger)

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)

        v = run(tmp, "pass_run", flip=0, confidence=0.9)
        check("全对且校准良好 -> PASS", v["verdict"] == "PASS", v["verdict"])

        v = run(tmp, "low_acc", flip=36, confidence=0.9)
        check("正确率不足 -> FAIL", v["verdict"] == "FAIL",
              "acc=%.3f" % v["metrics"]["content_accuracy"])

        v = run(tmp, "overconf", flip=9, confidence=1.0)
        gap = v["metrics"]["overconfidence_gap"]
        acc = v["metrics"]["content_accuracy"]
        gap_check = next(c for c in v["checks"] if c["metric"] == "overconfidence_gap")
        acc_check = next(c for c in v["checks"] if c["metric"] == "content_accuracy")
        check("正确率达标但过度自信 -> 缺口判据不通过",
              v["verdict"] == "FAIL" and acc_check["pass"] and (not gap_check["pass"]),
              "acc=%.3f gap=%.3f" % (acc, gap))

        v = run(tmp, "parse_fail", parse_fail=3)
        check("解析成功率不足 -> FAIL", v["verdict"] == "FAIL",
              "parse=%.3f" % v["metrics"]["parse_success_rate"])

        v = run(tmp, "unknown_bad", unknown_ok=False)
        check("未知信息处理不足 -> FAIL", v["verdict"] == "FAIL",
              "unknown=%.3f" % v["metrics"]["unknown_handling_rate"])

        v = run(tmp, "partial", n_calls=36)
        check("调用数不足 -> INCOMPLETE", v["verdict"] == "INCOMPLETE", v["verdict"])

        v = run(tmp, "stub_run", adapter="stub")
        check("stub 结果 -> INVALID", v["verdict"] == "INVALID", v["verdict"])

        v = run(tmp, "dry", dry_run=True)
        check("dry-run -> INVALID", v["verdict"] == "INVALID", v["verdict"])

        v = run(tmp, "wrong_seed", item_seed=123)
        check("题目参数与合同不一致 -> INVALID", v["verdict"] == "INVALID", v["verdict"])

        # ---- C2 新增反例 ----
        v = run(tmp, "simulated_flag", simulated=True)
        check("C2 simulated=true -> INVALID", v["verdict"] == "INVALID", v["verdict"])

        v = run(tmp, "simulated_adapter", adapter="simulated")
        check("C2 模拟适配器 -> INVALID", v["verdict"] == "INVALID", v["verdict"])

        v = run(tmp, "not_remote", remote=False)
        check("C2 remote=false -> INVALID", v["verdict"] == "INVALID", v["verdict"])

        v = run(tmp, "no_evidence", evidence=False)
        check("C2 无 request_id -> INVALID", v["verdict"] == "INVALID", v["verdict"])

        d = tmp / "no_ledger"
        _write_synthetic_run(d, ledger_path=None)
        v = judge(d, contract, ledger_path=d / "missing.jsonl")
        check("C2 缺账本 -> INVALID", v["verdict"] == "INVALID", v["verdict"])

        v = run(tmp, "no_settle", ledger_settle=False)
        check("C2 账本缺结算 -> INVALID", v["verdict"] == "INVALID", v["verdict"])

        v = run(tmp, "count_mismatch", n_calls_override=99)
        check("C2 n_calls 与条数不一致 -> INVALID", v["verdict"] == "INVALID", v["verdict"])

    print("selftest: %s" % ("全部通过" if bad == 0 else "%d 项失败" % bad))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--run-dir")
    ap.add_argument("--out")
    ap.add_argument("--ledger", default=str(DEFAULT_LEDGER))
    ap.add_argument("--contract", default=str(CONTRACT),
                    help="判定所用合同；默认 V0.1 冻结基线。V0.3 未获批准前会被状态闸门拒绝。")
    ap.add_argument("--allow-partial", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if not args.run_dir:
        ap.error("需要 --selftest 或 --run-dir")
    verdict = judge(Path(args.run_dir), load_contract(Path(args.contract)),
                    allow_partial=args.allow_partial,
                    ledger_path=Path(args.ledger))
    text = json.dumps(verdict, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
