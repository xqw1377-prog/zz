# -*- coding: utf-8 -*-
"""任务 F：真实性与可执行性校验，汇总失败案例。

检查项：
  1. 方案结构与语义约束（调用 validate_plan）。
  2. 模型输出失败：JSON 解析失败、非法候选、拒答。
  3. 主体幻觉：模型声明 person_primary/mutual_narrative，但独立检测器未检出人物。
  3b. 主体定位：模型给出的主体框是否退化为整幅画面；模型主体框与独立检测框是否一致。
     其中「与检测框不一致」不等于幻觉：模型可能指向另一处合理主体，
     因此按模型是否明确以人物为主体，拆成 person-box-mismatch 与 subject-differs-from-detector。
  4. 光线判断不稳定：同一场景 C、D 两组给出的光线方向不一致。
  5. 自提案（free_box）统计：模型是否提出候选集之外的取景。
  6. 不可执行建议：动作中包含无法在单次拍摄中完成的要求。
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_plan import load_kb_ids, validate_one  # noqa: E402
from rawlog import load_raw  # noqa: E402
from jsonschema import Draft202012Validator  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCENES = ROOT / "samples" / "p2" / "scenes.json"
PLANS = ROOT / "results" / "p2" / "plans.jsonl"
RAW = ROOT / "results" / "p2" / "raw_model_outputs.jsonl"
ASM = ROOT / "results" / "p2" / "assembly_log.jsonl"
SCHEMA = ROOT / "schema" / "photography_plan_v0.1.schema.json"
OUT = ROOT / "results" / "p2"


def iou(a, b):
    ix1 = max(a[0], b[0]); iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2]); iy2 = min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    ab = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    bb = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    u = ab + bb - inter
    return inter / u if u > 0 else 0.0


def main():
    scenes = {s["scene_id"]: s for s in json.loads(SCENES.read_text(encoding="utf-8"))["scenes"]}
    plans = [json.loads(l) for l in PLANS.read_text(encoding="utf-8").splitlines() if l.strip()]
    raw, raw_stats = load_raw(RAW)
    asm = [json.loads(l) for l in ASM.read_text(encoding="utf-8").splitlines() if l.strip()] if ASM.exists() else []

    validator = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    kb_ids = load_kb_ids()
    # 基线组（A/B/B2）本来就不产生摄影意图、主体与推理，只做候选选择；
    # 对它们做方案结构校验没有意义，因此只校验模型组 C/D，基线方案单独计数。
    model_plans = [p for p in plans if p["created_by"]["arm"] in ("C", "D")]
    baseline_plans = [p for p in plans if p["created_by"]["arm"] not in ("C", "D")]
    reports = [validate_one(p, validator, kb_ids) for p in model_plans]

    failures = {
        "model_output": [],
        "subject_hallucination": [],
        "subject_localization": [],
        "light_inconsistency": [],
        "unexecutable_actions": [],
        "schema_or_semantic": [],
    }

    for r in raw:
        if not r.get("ok"):
            failures["model_output"].append({"scene_id": r["scene_id"], "arm": r["arm"],
                                              "type": "request-failed", "detail": r.get("error")})
            continue
        if r.get("parse_error"):
            failures["model_output"].append({"scene_id": r["scene_id"], "arm": r["arm"],
                                              "type": "json-parse-failed", "detail": r["parse_error"],
                                              "raw_text": r["raw_text"][:200]})
            continue
        p = r.get("parsed") or {}
        sel = str(p.get("selected_candidate", "")).strip().upper()
        if sel not in ("A", "B", "C", "D", "E", "F"):
            failures["model_output"].append({"scene_id": r["scene_id"], "arm": r["arm"],
                                              "type": "invalid-selection", "detail": sel,
                                              "raw_text": r["raw_text"][:200]})
        if not str(p.get("intent", "")).strip():
            failures["model_output"].append({"scene_id": r["scene_id"], "arm": r["arm"],
                                              "type": "missing-intent", "detail": ""})

        scene = scenes.get(r["scene_id"])
        det = scene.get("subject_detection") if scene else None
        has_det = isinstance(det, dict) and det.get("box")
        has_person = bool(scene.get("has_person")) if scene else False
        rel = str(p.get("subject_relation", "")).strip()
        if rel in ("person_primary", "mutual_narrative") and not has_person:
            failures["subject_hallucination"].append({
                "scene_id": r["scene_id"], "arm": r["arm"], "type": "person-claimed-without-detection",
                "detail": rel})
        sb = p.get("subject_box")
        if isinstance(sb, list) and len(sb) == 4:
            try:
                b = [float(x) for x in sb]
                if max(b) > 1.5:
                    b = [x / 1000.0 for x in b]
                area = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
                if area >= 0.9:
                    failures["subject_localization"].append({
                        "scene_id": r["scene_id"], "arm": r["arm"],
                        "type": "subject-box-degenerate",
                        "detail": {"model_box": b, "area": round(area, 3),
                                   "primary_subject": p.get("primary_subject")}})
                elif has_det and iou(b, det["box"]) < 0.1:
                    # 模型选择的主体与检测器给出的主体不同，不等于幻觉：
                    # 模型可能指向另一处同样合理的画面主体。只有当模型明确以人物为主体时，
                    # 才记为人物定位不一致。
                    says_person = rel in ("person_primary", "mutual_narrative")
                    failures["subject_localization"].append({
                        "scene_id": r["scene_id"], "arm": r["arm"],
                        "type": "person-box-mismatch" if says_person else "subject-differs-from-detector",
                        "detail": {"iou": round(iou(b, det["box"]), 3), "model_box": b,
                                   "detector_box": det["box"],
                                   "detector_label": det.get("label"),
                                   "primary_subject": p.get("primary_subject"),
                                   "subject_relation": rel}})
            except Exception:
                pass

        for act in (p.get("actions") or []):
            text = str(act)
            if any(k in text for k in ("等待", "多次", "连续拍摄", "换机位", "第二天", "改天")):
                failures["unexecutable_actions"].append({
                    "scene_id": r["scene_id"], "arm": r["arm"], "type": "multi-step-or-conditional",
                    "detail": text})

    light_by_scene = {}
    for r in raw:
        if not r.get("parsed"):
            continue
        d = str(r["parsed"].get("light_direction", "unknown")).strip().lower()
        light_by_scene.setdefault(r["scene_id"], {})[r["arm"]] = d
    for sid, d in light_by_scene.items():
        vals = {k: v for k, v in d.items() if v != "unknown"}
        if len(set(vals.values())) > 1:
            failures["light_inconsistency"].append({"scene_id": sid, "type": "arms-disagree",
                                                  "detail": vals})

    for rep in reports:
        if not rep["valid"]:
            failures["schema_or_semantic"].append({
                "plan_id": rep["plan_id"], "arm": rep["arm"],
                "schema_valid": rep["schema_valid"],
                "schema_errors": rep["schema_errors"][:3],
                "semantic_errors": rep["semantic_errors"][:5]})

    free_boxes = [p for p in model_plans if p["framing"].get("free_box")]
    notes_model = Counter(n.split(":")[0] for rec in asm if rec.get("arm") in ("C", "D")
                          for n in rec.get("notes", []))
    notes_baseline = Counter(n.split(":")[0] for rec in asm if rec.get("arm") not in ("C", "D")
                             for n in rec.get("notes", []))
    summary = {
        "model_plans_total": len(model_plans),
        "model_plans_valid": sum(1 for r in reports if r["valid"]),
        "baseline_plans_total": len(baseline_plans),
        "baseline_note": "基线组不产生摄影意图与主体，不参与方案结构校验",
        "inference_log": raw_stats,
        "failure_counts": {k: len(v) for k, v in failures.items()},
        "free_box_count": len(free_boxes),
        "assembly_notes_model": dict(notes_model),
        "assembly_notes_baseline": dict(notes_baseline),
        "human_eval_status": "HUMAN-EVAL-PENDING",
    }
    (OUT / "failure_cases.json").write_text(
        json.dumps({"summary": summary, "failures": failures}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
