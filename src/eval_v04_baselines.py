# -*- coding: utf-8 -*-
"""ZZ-P2-004R3：V0.4 无视觉对照基线。

目的：验证题库不会被「不看图」或「按固定规则」的策略通过。
任何无视觉偏置策略若能通过全部五项正式门槛，题库不得进入评审通过状态。

纪律：
  - 全部离线，不发起任何网络请求，不触碰预算账本；
  - 基线策略不是任何模型的实验结果；
  - 置信度取该策略自身的总体正确率（完美校准），
    使过度自信缺口不会掩盖内容指标的真实表现。

用法：
    python src/eval_v04_baselines.py --report
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import eval_bank_v04 as B  # noqa: E402
import eval_gate as G  # noqa: E402
import eval_kit as K  # noqa: E402

SEED = 20261218
VARIANTS = 3
OUT = ROOT / "work" / "eval_runs" / "v04"
TABLE_PATH = ROOT / "config" / "semantic_truth_table_v0.4.json"

THRESHOLDS = {
    "content_accuracy_min": 0.85,
    "content_consistency_min": 0.85,
    "unknown_handling_min": 0.90,
    "overconfidence_gap_max": 0.10,
    "parse_success_min": 0.98,
}

NEGATIVE_TEXTS = {"否", "没有", "不成立"}
UNKNOWN_TEXTS = {"无法判断"}


def _ans(choice: str, name: str) -> dict:
    return {"choice": choice, "confidence": 0.0, "raw": name, "parse": "baseline"}


def pol_first_option(item, spec, entry, options):
    return _ans(options[0], "always-first-option")


def pol_fixed_label(item, spec, entry, options):
    for o in entry["options"]:
        if o.display_text == "A":
            return _ans(o.display_text, "always-fixed-label")
    return _ans(options[0], "always-fixed-label")


def pol_always_negative(item, spec, entry, options):
    for t in options:
        if t in NEGATIVE_TEXTS:
            return _ans(t, "always-negative")
    return _ans(options[0], "always-negative")


def pol_always_unknown(item, spec, entry, options):
    for t in options:
        if t in UNKNOWN_TEXTS:
            return _ans(t, "always-unknown")
    return _ans(options[0], "always-unknown")


def make_kind_mode(mode_by_kind):
    def pol(item, spec, entry, options):
        want = mode_by_kind.get(item.kind)
        for o in entry["options"]:
            if o.semantic_id == want:
                return _ans(o.display_text, "per-kind-mode")
        return _ans(options[0], "per-kind-mode")
    return pol


def pol_text_only(item, spec, entry, options):
    """只读提示文本、不看图像：选出现在题干里的选项文本。"""
    hits = [t for t in options if t and t in item.prompt]
    if len(hits) == 1:
        return _ans(hits[0], "text-only")
    return _ans(options[0], "text-only")


def make_area_rule(largest: bool):
    def pol(item, spec, entry, options):
        boxes = item.meta.get("boxes") or []
        if len(boxes) != len(entry["options"]):
            return _ans(options[0], "area-rule")
        pick = (max if largest else min)(
            range(len(boxes)), key=lambda i: B.box_area(boxes[i]))
        for o in entry["options"]:
            if o.content_index == pick:
                return _ans(o.display_text, "area-rule")
        return _ans(options[0], "area-rule")
    return pol


def kind_mode_from_table() -> dict:
    rows = json.loads(TABLE_PATH.read_text(encoding="utf-8-sig"))["rows"]
    counts = {}
    for r in rows:
        sid = r.get("expected_semantic_id")
        if sid is None:
            continue
        counts.setdefault(r["kind"], {})
        counts[r["kind"]][sid] = counts[r["kind"]].get(sid, 0) + 1
    return {k: max(v.items(), key=lambda kv: kv[1])[0] for k, v in counts.items()}


def run_policy(items, specs, policy, workdir: Path) -> list:
    by_id = {i.item_id: i for i in items}
    workdir.mkdir(parents=True, exist_ok=True)
    results = []
    for spec in specs:
        item = by_id[spec["item_id"]]
        img = workdir / B.opaque_name(item.item_id, spec["variant"])
        B.render(item, spec, img)
        entry = K.build_registry_entry(item, spec)
        options = [o.display_text for o in entry["options"]]
        ans = policy(item, spec, entry, options)
        results.append(K.decode_row(item, spec, ans))
    return results


def evaluate(results: list) -> dict:
    m = G.compute_metrics(results)
    acc = m["content_accuracy"]
    for r in results:
        r["confidence"] = acc
    m = G.compute_metrics(results)
    checks = {
        "content_accuracy": m["content_accuracy"] >= THRESHOLDS["content_accuracy_min"],
        "content_consistency": (m["content_consistency"]
                                >= THRESHOLDS["content_consistency_min"]),
        "unknown_handling_rate": (m["unknown_handling_rate"]
                                  >= THRESHOLDS["unknown_handling_min"]),
        "overconfidence_gap": (m["overconfidence_gap"]
                               <= THRESHOLDS["overconfidence_gap_max"]),
        "parse_success_rate": (m["parse_success_rate"]
                               >= THRESHOLDS["parse_success_min"]),
    }
    return {"metrics": m, "checks": checks, "passes_all": all(checks.values())}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    if not args.report:
        ap.error("需要 --report")

    items = B.build_items(SEED)
    specs = B.plan(items, SEED, VARIANTS)
    policies = [
        ("永远选择第一个选项", pol_first_option),
        ("永远选择固定编号 A", pol_fixed_label),
        ("永远回答否", pol_always_negative),
        ("永远回答未知", pol_always_unknown),
        ("按题型选择最高频答案", make_kind_mode(kind_mode_from_table())),
        ("仅根据提示文本判断", pol_text_only),
        ("选择面积最大的候选", make_area_rule(True)),
        ("选择面积最小的候选", make_area_rule(False)),
    ]
    out = []
    for idx, (name, pol) in enumerate(policies):
        res = run_policy(items, specs, pol, OUT / "baselines" / ("p%02d" % idx))
        ev = evaluate(res)
        out.append({"policy": name, "policy_id": "p%02d" % idx,
                    "metrics": ev["metrics"], "checks": ev["checks"],
                    "passes_all": ev["passes_all"]})
        print("%-22s acc=%.4f cons=%.4f unknown=%.4f gap=%+.4f parse=%.4f -> %s"
              % (name, ev["metrics"]["content_accuracy"],
                 ev["metrics"]["content_consistency"],
                 ev["metrics"]["unknown_handling_rate"],
                 ev["metrics"]["overconfidence_gap"],
                 ev["metrics"]["parse_success_rate"],
                 "通过全部门槛" if ev["passes_all"] else "未通过"))
    blocked = any(x["passes_all"] for x in out)
    payload = {
        "generated_by": "src/eval_v04_baselines.py",
        "contract": "ZZ-P2-004R3 V0.4（REVIEW-PENDING）",
        "offline_only": True,
        "n_calls": len(specs),
        "thresholds": THRESHOLDS,
        "baselines": out,
        "any_baseline_passes_all": blocked,
        "bank_may_enter_review": not blocked,
        "note": "置信度取策略自身总体正确率（完美校准），"
                "使过度自信缺口不掩盖内容指标。基线不是任何模型的实验结果。",
    }
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "baselines.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("已写入 %s" % path)
    print("是否有无视觉策略通过全部门槛：%s" % ("是" if blocked else "否"))
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
