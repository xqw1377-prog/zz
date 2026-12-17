# -*- coding: utf-8 -*-
"""推理资源与成本报告（真实运行数据）。

统计口径：
  - 调用次数、token 用量、墙钟耗时全部来自真实运行日志；
  - 未调用任何收费 API，成本为 0；
  - 电力成本为估算值（按整机约 85 W、0.6 元/kWh），仅供量级参考。
"""
from __future__ import annotations

import json
import platform
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from rawlog import load_raw  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "results" / "p2"
PROBES = ROOT / "results" / "probes"

SYSTEM_WATTS = 85.0
PRICE_PER_KWH = 0.6


def load_jsonl(p: Path):
    if not p.exists():
        return []
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]


def summarize(records, key_wall="wall_s"):
    walls = [r[key_wall] for r in records if r.get(key_wall)]
    pts = [r["prompt_tokens"] for r in records if r.get("prompt_tokens")]
    cts = [r["completion_tokens"] for r in records if r.get("completion_tokens")]
    return {
        "calls": len(records),
        "total_wall_s": round(sum(walls), 1),
        "mean_wall_s": round(sum(walls) / len(walls), 2) if walls else None,
        "max_wall_s": round(max(walls), 2) if walls else None,
        "total_prompt_tokens": sum(pts),
        "total_completion_tokens": sum(cts),
    }


def main():
    exp, exp_stats = load_raw(OUT / "raw_model_outputs.jsonl")
    probes = load_jsonl(PROBES / "p2_capability_probes.jsonl") + load_jsonl(PROBES / "p2_capability_probes_r2.jsonl")

    by_arm = {}
    for arm in ("C", "D"):
        by_arm[arm] = summarize([r for r in exp if r.get("arm") == arm])

    total_wall = sum(v["total_wall_s"] for v in by_arm.values()) + \
        sum(r["wall_s"] for r in probes if r.get("wall_s"))
    kwh = total_wall / 3600.0 * SYSTEM_WATTS / 1000.0

    report = {
        "environment": {
            "platform": platform.platform(),
            "cpu": "Intel i5-12400T (6C/12T)",
            "gpu": "无独立 GPU，无 CUDA",
            "ram_total_gb": 16.0,
            "note": "实验期间可用物理内存长期低于 1.5 GB，依赖 36 GB 页面文件，耗时因此偏高",
        },
        "runtime": {
            "engine": "llama.cpp b13372 (Windows CPU 预编译)",
            "model": "Qwen3-VL-2B-Instruct Q4_K_M",
            "mmproj": "mmproj-Qwen3VL-2B-Instruct-Q8_0",
            "threads": 12,
            "image_max_tokens": 1024,
            "server_working_set_mb": 1991,
        },
        "experiment": by_arm,
        "experiment_log": exp_stats,
        "experiment_log_note": "统计按 (scene_id, arm) 取最后一次尝试；失败重试记录全部保留在原始日志中",
        "probes": summarize(probes),
        "total_inference_wall_s": round(total_wall, 1),
        "paid_api_calls": 0,
        "api_cost_cny": 0.0,
        "estimated_electricity_kwh": round(kwh, 4),
        "estimated_electricity_cost_cny": round(kwh * PRICE_PER_KWH, 4),
        "estimate_basis": "整机约 %d W，电价 %.2f 元/kWh，均为估算值" % (SYSTEM_WATTS, PRICE_PER_KWH),
    }
    (OUT / "cost_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                           encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
