# -*- coding: utf-8 -*-
"""
同行评审标签判别实验的评估。

标签来源（独立于模型）：
  正类 = Wikimedia Commons Featured Picture（社区同行评审通过）
  负类 = 未经 Featured / Quality / Valued 评审的 Commons 图片
指标：每个评分器对"全画幅"打分后区分两类的 AUC（Mann-Whitney U 统计量），
以及两类的均值/中位数。

必须同时阅读 results/full_*_metrics.json 里的 limitations 字段：
该标签噪声较大（未评审不等于低质量），且对照集存在来源聚类混淆，
因此 AUC 只能作为参考性指标，不能当作模型美学能力的结论。
"""
import argparse
import json
import os
from collections import defaultdict

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(tag):
    p = os.path.join(ROOT, "results", "%s_records.jsonl" % tag)
    rows = [json.loads(l) for l in open(p, encoding="utf-8")]
    return [r for r in rows if r["cand_id"] == 0]


def auc(pos, neg):
    pos = np.asarray(pos, float)
    neg = np.asarray(neg, float)
    if len(pos) == 0 or len(neg) == 0:
        return None
    u = 0.0
    for a in pos:
        u += np.sum(a > neg) + 0.5 * np.sum(a == neg)
    return float(u / (len(pos) * len(neg)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pos-tag", default="full_pos")
    ap.add_argument("--neg-tag", default="full_neg")
    args = ap.parse_args()

    pos = load(args.pos_tag)
    neg = load(args.neg_tag)

    scorers = {"rule": lambda r: r["features"]["rule_score"],
               "topiq_nr": lambda r: r["scores"].get("topiq_nr"),
               "musiq-ava": lambda r: r["scores"].get("musiq-ava"),
               "laion_aes": lambda r: r["scores"].get("laion_aes")}

    out = {"n_pos": len(pos), "n_neg": len(neg), "scorers": {}}
    for name, fn in scorers.items():
        pv = [fn(r) for r in pos if fn(r) is not None]
        nv = [fn(r) for r in neg if fn(r) is not None]
        out["scorers"][name] = {
            "n_pos": len(pv), "n_neg": len(nv),
            "auc": None if not pv or not nv else round(auc(pv, nv), 4),
            "pos_mean": round(float(np.mean(pv)), 5) if pv else None,
            "neg_mean": round(float(np.mean(nv)), 5) if nv else None,
            "pos_median": round(float(np.median(pv)), 5) if pv else None,
            "neg_median": round(float(np.median(nv)), 5) if nv else None,
        }
    out["limitations"] = [
        "负类标签为'未经评审'，不等于低质量；对照集中存在质量并不差的照片，标签噪声大。",
        "对照集大量来自同一批拍摄设备与相近题材，存在来源聚类混淆，AUC 可能被题材差异而非美学差异驱动。",
        "正类为 Commons Featured Picture，评审标准包含技术质量与构图，但不等于专业摄影评分。",
        "样本量小（正负各十余张），AUC 的置信区间很宽，不应据此下强结论。",
    ]
    path = os.path.join(ROOT, "results", "peer_review_discrimination.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
