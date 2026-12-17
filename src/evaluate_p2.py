# -*- coding: utf-8 -*-
"""ZZ-P2-002 对照实验统计。

重要口径：
  - 本脚本只做可自动计算的统计，不产生任何审美优劣结论；
  - 专业摄影优劣必须由 protocol/blind_pack 的人工盲测给出，当前为 HUMAN-EVAL-PENDING；
  - 任何与主体完整性、画幅、分辨率相关的指标都只用于混淆检查，不作为优劣判据。
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rawlog import load_raw  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCENES = ROOT / "samples" / "p2" / "scenes.json"
PLANS = ROOT / "results" / "p2" / "plans.jsonl"
RAW = ROOT / "results" / "p2" / "raw_model_outputs.jsonl"
ASM = ROOT / "results" / "p2" / "assembly_log.jsonl"
OUT = ROOT / "results" / "p2"

ARMS = ["A", "B", "B2", "C", "D"]


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 4) if xs else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(OUT / "p2_metrics.json"))
    args = ap.parse_args()

    scenes = {s["scene_id"]: s for s in json.loads(SCENES.read_text(encoding="utf-8"))["scenes"]}
    plans = [json.loads(l) for l in PLANS.read_text(encoding="utf-8").splitlines() if l.strip()]
    raw, raw_stats = load_raw(RAW)
    asm = [json.loads(l) for l in ASM.read_text(encoding="utf-8").splitlines() if l.strip()] if ASM.exists() else []

    choice = defaultdict(dict)
    for p in plans:
        choice[p["scene_id"]][p["created_by"]["arm"]] = p["framing"]["selected_candidate_id"]
    present = {p["created_by"]["arm"] for p in plans}
    arms = [a for a in ARMS if a in present] or sorted(present)
    complete = [sid for sid, d in choice.items() if all(a in d for a in arms)]

    # 1. 候选分布与全画幅偏置
    dist = {a: Counter(choice[s][a] for s in complete) for a in arms}
    full_frame = {a: round(dist[a].get("A", 0) / len(complete), 4) if complete else None for a in arms}

    # 2. 组间一致率
    agree = {}
    for i, a in enumerate(arms):
        for b in arms[i + 1:]:
            same = sum(1 for s in complete if choice[s][a] == choice[s][b])
            agree["%s-%s" % (a, b)] = round(same / len(complete), 4) if complete else None

    # 3. 所选候选的主体完整性与取景尺度（混淆检查）
    integrity = {}
    for a in arms:
        retained, cut, scale = [], [], []
        for s in complete:
            cid = choice[s][a]
            cand = next((c for c in scenes[s]["candidates"] if c["id"] == cid), None)
            if cand is None:
                continue
            retained.append(cand.get("subject_retained"))
            cut.append(1.0 if cand.get("subject_cut") else 0.0 if cand.get("subject_cut") is not None else None)
            scale.append(cand.get("scale"))
        integrity[a] = {
            "mean_subject_retained": mean(retained),
            "subject_cut_rate": mean(cut),
            "mean_scale": mean(scale),
            "n_with_subject": len([x for x in retained if x is not None]),
        }

    # 4. 模型输出质量
    model_stats = {}
    for a in ("C", "D"):
        rs = [r for r in raw if r["arm"] == a]
        parsed = [r for r in rs if r.get("parsed")]
        valid_sel = [r for r in parsed if str(r["parsed"].get("selected_candidate", "")).strip().upper()
                     in ("A", "B", "C", "D", "E", "F")]
        fields = ["intent", "why", "style", "subject_relation", "primary_subject", "subject_box",
                  "light_direction", "light_time", "person_position", "person_pose", "actions",
                  "focal_length_mm", "unknowns", "confidence", "own_box"]
        filled = Counter()
        for r in parsed:
            p = r["parsed"]
            for f in fields:
                v = p.get(f)
                if v not in (None, "", [], {}):
                    filled[f] += 1
        walls = [r["wall_s"] for r in rs if r.get("wall_s")]
        pts = [r["prompt_tokens"] for r in rs if r.get("prompt_tokens")]
        cts = [r["completion_tokens"] for r in rs if r.get("completion_tokens")]
        model_stats[a] = {
            "calls": len(rs),
            "json_parse_rate": round(len(parsed) / len(rs), 4) if rs else None,
            "valid_selection_rate": round(len(valid_sel) / len(rs), 4) if rs else None,
            "field_fill_rate": {f: round(filled[f] / len(parsed), 4) for f in fields} if parsed else {},
            "mean_wall_s": mean(walls),
            "max_wall_s": max(walls) if walls else None,
            "mean_prompt_tokens": mean(pts),
            "mean_completion_tokens": mean(cts),
        }

    # 5. 真实性信号：模型声称有人物但独立检测器未检出人物
    person_claims = {}
    for a in ("C", "D"):
        claimed = 0
        contradicted = 0
        total = 0
        for r in raw:
            if r["arm"] != a or not r.get("parsed"):
                continue
            rel = str(r["parsed"].get("subject_relation", "")).strip()
            if rel == "unknown":
                continue
            total += 1
            scene = scenes.get(r["scene_id"])
            has_person = bool(scene.get("has_person")) if scene else False
            says_person = rel in ("person_primary", "mutual_narrative")
            if says_person:
                claimed += 1
                if not has_person:
                    contradicted += 1
        person_claims[a] = {"evaluated": total, "claims_person": claimed,
                           "claims_person_without_detection": contradicted}

    # 6. 方案层面的未知信息与置信度
    plan_stats = {}
    for a in arms:
        ps = [p for p in plans if p["created_by"]["arm"] == a]
        plan_stats[a] = {
            "n": len(ps),
            "mean_unknowns": mean([len(p.get("unknowns", [])) for p in ps]),
            "mean_confidence": mean([p.get("confidence", {}).get("overall") for p in ps]),
            "free_box_rate": mean([1.0 if p["framing"].get("free_box") else 0.0 for p in ps]),
        }

    # 7. 组装期告警
    note_counts = Counter()
    note_counts_baseline = Counter()
    for rec in asm:
        target = note_counts if rec.get("arm") in ("C", "D") else note_counts_baseline
        for n in rec.get("notes", []):
            target[n.split(":")[0]] += 1

    out = {
        "scenes_total": len(scenes),
        "scenes_with_all_arms": len(complete),
        "human_eval_status": "HUMAN-EVAL-PENDING",
        "inference_log": raw_stats,
        "choice_distribution": {a: dict(dist[a]) for a in arms},
        "full_frame_choice_rate": full_frame,
        "pairwise_agreement": agree,
        "chosen_candidate_integrity": integrity,
        "model_output_quality": model_stats,
        "person_claim_checks": person_claims,
        "plan_stats": plan_stats,
        "assembly_note_counts_model": dict(note_counts),
        "assembly_note_counts_baseline": dict(note_counts_baseline),
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("scenes_with_all_arms", "full_frame_choice_rate",
                                             "pairwise_agreement", "chosen_candidate_integrity")},
                     ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
