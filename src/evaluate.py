# -*- coding: utf-8 -*-
"""
ZZ-P2-001 评估：把候选裁切记录聚合成量化指标。

评分器：rule（规则基线）、topiq_nr、musiq-ava、laion_aes，以及 rank 融合（各评分器名次平均）。

指标（全部相对"摄影师原始全画幅"这一人类专家构图代理标签）：
  full_rank        全画幅候选在该照片全部候选中的名次（1=最好）
  top1_rate        全画幅被排第一的照片比例
  top3_rate        全画幅进入前三的照片比例
  mean_rank        全画幅平均名次
  随机基线          top1=1/N，top3=3/N，mean_rank=(N+1)/2
退化裁切（先验定义：面积比例<0.30 或 宽高比不在常见集合）：
  degenerate_mean_pct  退化候选的平均名次百分位（越高越好=被排在后面）
  degenerate_in_top3   进入前三的退化候选数量（越低越好）
一致性：各评分器之间的 Spearman 秩相关（逐照片计算后取平均）
单项特征诊断：逐个规则特征单独排序，检验规则基线的优势是否来自构造性因素
"""
import argparse
import json
import os
from collections import defaultdict

import numpy as np
from scipy.stats import spearmanr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCORERS = ["rule", "topiq_nr", "musiq-ava", "laion_aes"]
SINGLE_FEATURES = [("subj_keep", 1), ("subj_cut", -1), ("thirds_dist", -1),
                   ("sharp_ratio", 1), ("exposure_pen", -1), ("area_ratio", 1)]


def rank_desc(vals):
    order = np.argsort(-np.asarray(vals, dtype=float), kind="stable")
    ranks = np.empty(len(vals), dtype=float)
    ranks[order] = np.arange(1, len(vals) + 1)
    return ranks


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", default="results/crops_pos_records.jsonl")
    ap.add_argument("--tag", default="crops_pos")
    args = ap.parse_args()

    rows = [json.loads(l) for l in open(os.path.join(ROOT, args.records), encoding="utf-8")]
    by_photo = defaultdict(list)
    for r in rows:
        by_photo[r["photo_index"]].append(r)

    per_photo = []
    for pid, rs in sorted(by_photo.items()):
        rs = sorted(rs, key=lambda r: r["cand_id"])
        n = len(rs)
        vals = {"rule": [r["features"]["rule_score"] for r in rs]}
        for m in ("topiq_nr", "musiq-ava", "laion_aes"):
            vals[m] = [r["scores"].get(m, np.nan) for r in rs]
        ranks = {k: rank_desc(v) for k, v in vals.items()}
        fused = np.mean([ranks[k] for k in SCORERS], axis=0)
        ranks["fusion"] = rank_desc(-fused)

        degenerate = np.array([(r["features"]["small_area"] == 1.0 or r["features"]["aspect_ok"] == 0.0)
                               for r in rs])
        rec = {"photo_index": pid, "title": rs[0]["photo_title"], "n_candidates": n,
               "n_degenerate": int(degenerate.sum())}
        for k in SCORERS + ["fusion"]:
            r_full = int(ranks[k][0])
            rec[k] = {
                "full_rank": r_full,
                "top1": r_full == 1,
                "top3": r_full <= 3,
                "degenerate_mean_pct": (float(np.mean(ranks[k][degenerate] / n)) if degenerate.any() else None),
                "degenerate_in_top3": int(np.sum(ranks[k][degenerate] <= 3)) if degenerate.any() else 0,
            }
        pair = {}
        for a, b in (("rule", "topiq_nr"), ("rule", "musiq-ava"), ("rule", "laion_aes"),
                     ("topiq_nr", "musiq-ava"), ("topiq_nr", "laion_aes"), ("musiq-ava", "laion_aes")):
            va, vb = np.asarray(vals[a], float), np.asarray(vals[b], float)
            if np.isnan(va).any() or np.isnan(vb).any():
                pair[a + "~" + b] = None
            else:
                rho = spearmanr(va, vb).statistic
                pair[a + "~" + b] = None if np.isnan(rho) else round(float(rho), 4)
        rec["spearman"] = pair

        worst = {}
        for m in ("topiq_nr", "musiq-ava", "laion_aes"):
            if np.isnan(vals[m]).any():
                continue
            best_i = int(np.argmin(ranks[m]))
            worst[m] = {
                "cand_id": rs[best_i]["cand_id"],
                "box": rs[best_i]["box"],
                "area_ratio": rs[best_i]["area_ratio"],
                "subj_cut": rs[best_i]["features"]["subj_cut"],
                "subj_keep": rs[best_i]["features"]["subj_keep"],
                "score": rs[best_i]["scores"].get(m),
            }
        rec["model_top1"] = worst
        per_photo.append(rec)

    N = float(np.mean([p["n_candidates"] for p in per_photo]))
    summary = {"tag": args.tag, "n_photos": len(per_photo),
               "n_candidates_per_photo": N,
               "chance": {"top1": 1.0 / N, "top3": 3.0 / N, "mean_rank": (N + 1) / 2.0},
               "scorers": {}}
    for k in SCORERS + ["fusion"]:
        fr = [p[k]["full_rank"] for p in per_photo]
        deg = [p[k]["degenerate_mean_pct"] for p in per_photo if p[k]["degenerate_mean_pct"] is not None]
        summary["scorers"][k] = {
            "top1_rate": round(float(np.mean([p[k]["top1"] for p in per_photo])), 4),
            "top3_rate": round(float(np.mean([p[k]["top3"] for p in per_photo])), 4),
            "mean_rank": round(float(np.mean(fr)), 3),
            "median_rank": float(np.median(fr)),
            "worst_rank": int(np.max(fr)),
            "degenerate_mean_pct": round(float(np.mean(deg)), 4) if deg else None,
            "degenerate_in_top3_total": int(sum(p[k]["degenerate_in_top3"] for p in per_photo)),
        }

    pairs = defaultdict(list)
    for p in per_photo:
        for k, v in p["spearman"].items():
            if v is not None:
                pairs[k].append(v)
    summary["spearman_mean"] = {k: round(float(np.mean(v)), 4) for k, v in sorted(pairs.items())}
    summary["spearman_n"] = {k: len(v) for k, v in sorted(pairs.items())}

    single = {}
    for fname, sign in SINGLE_FEATURES:
        per = []
        for pid, rs in sorted(by_photo.items()):
            rs = sorted(rs, key=lambda r: r["cand_id"])
            if fname == "area_ratio":
                v = [r["area_ratio"] for r in rs]
            else:
                v = [r["features"][fname] for r in rs]
            per.append(int(rank_desc([sign * x for x in v])[0]))
        single[fname] = {"full_top1_rate": round(float(np.mean([p == 1 for p in per])), 4),
                         "full_mean_rank": round(float(np.mean(per)), 3)}
    summary["single_feature_diagnostics"] = single
    summary["single_feature_note"] = (
        "subj_keep 与 area_ratio 在全画幅上取最大值，单独使用必然倾向全画幅；"
        "subj_cut 在全画幅上恒为 0。这三项是规则基线优势的来源之一，属于构造性优势，"
        "不应解读为规则基线更懂构图。"
    )

    deg_frac = float(np.mean([p["n_degenerate"] / float(p["n_candidates"]) for p in per_photo]))
    summary["degenerate_random_expectation"] = {
        "degenerate_fraction": round(deg_frac, 4),
        "expected_in_top3_per_photo": round(3 * deg_frac, 3),
        "expected_in_top3_total": round(3 * deg_frac * len(per_photo), 2),
    }

    failures = []
    for p in per_photo:
        for k in ("topiq_nr", "musiq-ava", "laion_aes", "rule"):
            if p[k]["full_rank"] > p["n_candidates"] / 2.0:
                failures.append({"photo_index": p["photo_index"], "title": p["title"],
                                 "scorer": k, "full_rank": p[k]["full_rank"],
                                 "n_candidates": p["n_candidates"],
                                 "model_top1": p["model_top1"]})
    cut_failures = []
    for p in per_photo:
        for m, info in p["model_top1"].items():
            if info["subj_cut"] > 0.30:
                cut_failures.append({"photo_index": p["photo_index"], "title": p["title"],
                                     "scorer": m, **info})

    out_dir = os.path.join(ROOT, "results")
    with open(os.path.join(out_dir, "%s_metrics.json" % args.tag), "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "per_photo": per_photo}, f, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "%s_failure_cases.json" % args.tag), "w", encoding="utf-8") as f:
        json.dump({"full_frame_ranked_low": failures, "top1_cuts_subject": cut_failures},
                  f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
