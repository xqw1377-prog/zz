# -*- coding: utf-8 -*-
"""
评估 Apache-2.0 NIMA-MobileNet 在与主实验完全相同的候选上的表现，
并与主实验四个评分器做一致性比较。

输出：results/nima_apache_metrics.json
"""
import json
import os
from collections import defaultdict

import numpy as np
from scipy.stats import spearmanr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def rank_desc(vals):
    order = np.argsort(-np.asarray(vals, dtype=float), kind="stable")
    ranks = np.empty(len(vals), dtype=float)
    ranks[order] = np.arange(1, len(vals) + 1)
    return ranks


def main():
    base = [json.loads(l) for l in open(os.path.join(ROOT, "results", "crops_pos_records.jsonl"),
                                        encoding="utf-8")]
    nima = {}
    p = os.path.join(ROOT, "results", "nima_apache_records.jsonl")
    for l in open(p, encoding="utf-8"):
        d = json.loads(l)
        nima[(d["photo_index"], d["cand_id"])] = d

    by_photo = defaultdict(list)
    for r in base:
        by_photo[r["photo_index"]].append(r)

    per_photo = []
    covered = 0
    total = 0
    for pid, rs in sorted(by_photo.items()):
        rs = sorted(rs, key=lambda r: r["cand_id"])
        have = [r for r in rs if (pid, r["cand_id"]) in nima]
        total += len(rs)
        covered += len(have)
        if len(have) < len(rs):
            per_photo.append({"photo_index": pid, "status": "incomplete",
                              "have": len(have), "need": len(rs)})
            continue
        n = len(rs)
        vals = {"nima_apache": [nima[(pid, r["cand_id"])]["score"] for r in rs],
                "rule": [r["features"]["rule_score"] for r in rs],
                "topiq_nr": [r["scores"]["topiq_nr"] for r in rs],
                "musiq-ava": [r["scores"]["musiq-ava"] for r in rs],
                "laion_aes": [r["scores"]["laion_aes"] for r in rs]}
        ranks = {k: rank_desc(v) for k, v in vals.items()}
        degenerate = np.array([(r["features"]["small_area"] == 1.0 or r["features"]["aspect_ok"] == 0.0)
                               for r in rs])
        rf = int(ranks["nima_apache"][0])
        rec = {"photo_index": pid, "title": rs[0]["photo_title"], "n_candidates": n,
               "n_degenerate": int(degenerate.sum()),
               "nima_apache": {
                   "full_rank": rf, "top1": rf == 1, "top3": rf <= 3,
                   "degenerate_mean_pct": float(np.mean(ranks["nima_apache"][degenerate] / n)) if degenerate.any() else None,
                   "degenerate_in_top3": int(np.sum(ranks["nima_apache"][degenerate] <= 3)) if degenerate.any() else 0,
               }}
        pairs = {}
        for other in ("rule", "topiq_nr", "musiq-ava", "laion_aes"):
            rho = spearmanr(vals["nima_apache"], vals[other]).statistic
            pairs["nima_apache~" + other] = None if np.isnan(rho) else round(float(rho), 4)
        rec["spearman"] = pairs
        best_i = int(np.argmin(ranks["nima_apache"]))
        rec["top1_candidate"] = {"cand_id": rs[best_i]["cand_id"], "box": rs[best_i]["box"],
                                 "area_ratio": rs[best_i]["area_ratio"],
                                 "subj_cut": rs[best_i]["features"]["subj_cut"],
                                 "score": vals["nima_apache"][best_i]}
        per_photo.append(rec)

    ok = [p for p in per_photo if "nima_apache" in p]
    N = float(np.mean([p["n_candidates"] for p in ok])) if ok else 0.0
    summary = {"scorer": "nima_apache (volflow/image-quality-assessment, Apache-2.0, MobileNet+AVA aesthetic)",
               "coverage": {"candidates_scored": covered, "candidates_total": total,
                            "photos_complete": len(ok), "photos_total": len(by_photo)},
               "n_candidates_per_photo": N,
               "chance": {"top1": 1.0 / N if N else None, "top3": 3.0 / N if N else None,
                          "mean_rank": (N + 1) / 2.0 if N else None}}
    if ok:
        fr = [p["nima_apache"]["full_rank"] for p in ok]
        deg = [p["nima_apache"]["degenerate_mean_pct"] for p in ok
               if p["nima_apache"]["degenerate_mean_pct"] is not None]
        summary["nima_apache"] = {
            "top1_rate": round(float(np.mean([p["nima_apache"]["top1"] for p in ok])), 4),
            "top3_rate": round(float(np.mean([p["nima_apache"]["top3"] for p in ok])), 4),
            "mean_rank": round(float(np.mean(fr)), 3),
            "median_rank": float(np.median(fr)),
            "worst_rank": int(np.max(fr)),
            "degenerate_mean_pct": round(float(np.mean(deg)), 4) if deg else None,
            "degenerate_in_top3_total": int(sum(p["nima_apache"]["degenerate_in_top3"] for p in ok)),
        }
        pairs = defaultdict(list)
        for p in ok:
            for k, v in p["spearman"].items():
                if v is not None:
                    pairs[k].append(v)
        summary["spearman_mean"] = {k: round(float(np.mean(v)), 4) for k, v in sorted(pairs.items())}

    with open(os.path.join(ROOT, "results", "nima_apache_metrics.json"), "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "per_photo": per_photo}, f, ensure_ascii=False, indent=2)
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
