# -*- coding: utf-8 -*-
"""汇总任务 B 能力探针结果。

统计口径：
  - 正确率：按探针自带地面真值计分（合成图探针）。
  - 一致性：同一探针 3 个随机种子的答案是否完全相同。
  - 包围框：同时按 0-1 与 0-1000 两种坐标约定计算 IoU，
    因为模型实际输出使用的是 0-1000 约定。
  - 延迟：区分冷调用（该图像首次）与热调用（前缀缓存命中），
    热调用不代表真实推理成本。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "probes"

TRUTH_BBOX = [0.5, 0.25, 0.75, 0.625]


def iou(b, t):
    ix1 = max(b[0], t[0]); iy1 = max(b[1], t[1])
    ix2 = min(b[2], t[2]); iy2 = min(b[3], t[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    ab = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    at = (t[2] - t[0]) * (t[3] - t[1])
    u = ab + at - inter
    return inter / u if u > 0 else 0.0


def load(name):
    p = OUT / name
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def main():
    recs = load("p2_capability_probes.jsonl") + load("p2_capability_probes_r2.jsonl")
    by_probe = {}
    for r in recs:
        by_probe.setdefault(r["probe_id"], []).append(r)

    summary = []
    for pid, rs in by_probe.items():
        scored = [r for r in rs if r["score"].get("scored")]
        correct = [r for r in scored if r["score"].get("correct")]
        answers = [json.dumps(r["score"].get("detail"), ensure_ascii=False, sort_keys=True) for r in rs]
        consistent = len(set(answers)) == 1
        walls = [r["wall_s"] for r in rs]
        item = {
            "probe_id": pid,
            "category": rs[0]["category"],
            "image": rs[0]["image"],
            "n": len(rs),
            "scored_n": len(scored),
            "correct_n": len(correct),
            "accuracy": round(len(correct) / len(scored), 4) if scored else None,
            "consistent_across_seeds": consistent,
            "parse_failures": sum(1 for r in rs if r.get("parse_error")),
            "cold_wall_s": max(walls) if walls else None,
            "warm_wall_s": min(walls) if walls else None,
            "prompt_tokens": sorted({r.get("prompt_tokens") for r in rs if r.get("prompt_tokens")}),
            "details": [r["score"].get("detail") for r in rs],
        }
        if pid.startswith("bbox"):
            ious_01, ious_1000 = [], []
            for r in rs:
                p = r.get("parsed") or {}
                b = p.get("bbox")
                if isinstance(b, list) and len(b) == 4:
                    try:
                        bb = [float(x) for x in b]
                        ious_01.append(round(iou(bb, TRUTH_BBOX), 3))
                        ious_1000.append(round(iou([x / 1000.0 for x in bb], TRUTH_BBOX), 3))
                    except Exception:
                        pass
            item["iou_as_0_1"] = ious_01
            item["iou_as_0_1000"] = ious_1000
            item["note"] = "模型输出坐标范围大于 1，实际使用 0-1000 约定"
        summary.append(item)

    cats = {}
    for item in summary:
        c = cats.setdefault(item["category"], {"probes": 0, "scored": 0, "correct": 0})
        c["probes"] += 1
        c["scored"] += item["scored_n"]
        c["correct"] += item["correct_n"]
    for c in cats.values():
        c["accuracy"] = round(c["correct"] / c["scored"], 4) if c["scored"] else None

    out = {"probes": summary, "by_category": cats, "total_calls": len(recs)}
    (OUT / "p2_capability_summary.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    for item in summary:
        print("%-22s acc=%-6s consistent=%-5s cold=%.1fs warm=%.1fs"
              % (item["probe_id"], item["accuracy"], item["consistent_across_seeds"],
                 item["cold_wall_s"], item["warm_wall_s"]))
        if "iou_as_0_1000" in item:
            print("    IoU(0-1)=%s  IoU(0-1000)=%s" % (item["iou_as_0_1"], item["iou_as_0_1000"]))
    print("total calls:", len(recs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
