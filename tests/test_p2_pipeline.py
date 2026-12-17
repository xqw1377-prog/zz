# -*- coding: utf-8 -*-
"""ZZ-P2-002 管线自检：知识库、数据合同、JSON 提取、候选规格。"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from validate_plan import load_kb_ids, semantic_checks, validate_one  # noqa: E402
from vlm_client import extract_json  # noqa: E402

SCHEMA = json.loads((ROOT / "schema" / "photography_plan_v0.1.schema.json").read_text(encoding="utf-8"))
KB = json.loads((ROOT / "knowledge" / "kb_v0.1.json").read_text(encoding="utf-8"))
SOURCES = json.loads((ROOT / "knowledge" / "sources.json").read_text(encoding="utf-8"))


def valid_plan() -> dict:
    return {
        "schema_version": "photography-plan-0.1",
        "plan_id": "S001-C",
        "scene_id": "S001",
        "created_by": {"model": "test", "arm": "C"},
        "intent": {"statement": "以人物背影对照海岸的体量", "subject_relation": "mutual_narrative",
                   "style": "自然纪实", "why_this_scene": "人物提供尺度"},
        "subject": {"primary": {"label": "人物", "evidence_region": [0.6, 0.6, 0.7, 0.8],
                                  "evidence_basis": "visible"}},
        "framing": {"aspect_ratio": "3:2", "composition_note": "人物置于右下",
                     "selected_candidate_id": "D",
                     "candidate_boxes": [{"id": "D", "box": [0.2, 0.2, 0.8, 0.8]},
                                         {"id": "A", "box": [0.0, 0.0, 1.0, 1.0]}],
                     "free_box": None},
        "lens": {"focal_length_mm": None, "focal_length_basis": "unknown",
                 "shooting_distance_m": None, "distance_basis": "unknown",
                 "perspective_note": "未知"},
        "person": {"present": True, "position": "画面右下", "pose": "面向海岸",
                   "actions": ["转身面向海岸站立"]},
        "light": {"direction": "left", "time_of_day": "日落前", "quality": "柔和",
                  "confidence": 0.5, "basis": "observed"},
        "execution": {"actions": ["在当前位置按下快门"], "equipment": [],
                       "camera_position": {"status": "not_captured", "note": "未采集"}},
        "evidence": [{"claim": "主体为人物", "basis": "visible_region", "ref": "[0.6,0.6,0.7,0.8]"}],
        "unknowns": ["拍摄距离未知"],
        "confidence": {"overall": 0.5},
        "constraints": {"truthfulness": {"no_person_tampering": True,
                                          "no_landscape_tampering": True,
                                          "no_unobserved_space": True},
                        "executability": {"reachable": "unverified", "note": "未验证"}},
        "knowledge_refs": [],
        "human_eval_status": "HUMAN-EVAL-PENDING",
    }


def test_kb_entries_have_required_fields():
    for e in KB["entries"]:
        for field in ("id", "category", "statement", "applicable_conditions",
                      "counterexamples", "actionable", "evidence_level", "source_ids"):
            assert field in e, e.get("id")


def test_kb_sources_resolve():
    ids = {s["id"] for s in SOURCES["sources"]}
    for e in KB["entries"]:
        for sid in e["source_ids"]:
            assert sid in ids, (e["id"], sid)


def test_kb_no_absolute_aesthetic_rules():
    banned = ("永远", "唯一正确", "最佳构图", "一定要")
    for e in KB["entries"]:
        text = e["statement"] + e["title"]
        for word in banned:
            assert word not in text, (e["id"], word)


def test_valid_plan_passes():
    v = Draft202012Validator(SCHEMA)
    rep = validate_one(valid_plan(), v, load_kb_ids())
    assert rep["valid"], rep


def test_plan_rejects_tampering_action():
    p = valid_plan()
    p["execution"]["actions"] = ["把背景里的人修掉"]
    issues = semantic_checks(p, load_kb_ids())
    assert any(i["rule"] == "R12" for i in issues)


def test_plan_rejects_confirmed_reach_without_capture():
    p = valid_plan()
    p["constraints"]["executability"]["reachable"] = "confirmed"
    issues = semantic_checks(p, load_kb_ids())
    assert any(i["rule"] == "R8" for i in issues)


def test_plan_rejects_focal_value_without_basis():
    p = valid_plan()
    p["lens"]["focal_length_mm"] = 35
    issues = semantic_checks(p, load_kb_ids())
    assert any(i["rule"] == "R6" for i in issues)


def test_plan_rejects_unknown_candidate():
    p = valid_plan()
    p["framing"]["selected_candidate_id"] = "Z"
    issues = semantic_checks(p, load_kb_ids())
    assert any(i["rule"] == "R2" for i in issues)


def test_plan_rejects_person_fields_when_absent():
    p = valid_plan()
    p["intent"]["subject_relation"] = "no_person"
    p["person"]["present"] = False
    issues = semantic_checks(p, load_kb_ids())
    assert any(i["rule"] in ("R9", "R13") for i in issues)


def test_schema_forbids_human_eval_claim():
    p = valid_plan()
    p["human_eval_status"] = "APPROVED"
    v = Draft202012Validator(SCHEMA)
    assert list(v.iter_errors(p)), "伪造人工评价状态必须被 Schema 拒绝"


def test_extract_json_plain_and_fenced():
    obj, err = extract_json('{"a": 1}')
    assert err == "" and obj == {"a": 1}
    fence = chr(96) * 3 + "json\n{\"b\": 2}\n" + chr(96) * 3
    obj2, err2 = extract_json(fence)
    assert err2 == "" and obj2 == {"b": 2}
    obj3, err3 = extract_json("没有 JSON")
    assert obj3 is None and err3


def test_candidates_share_aspect_and_size():
    scenes_path = ROOT / "samples" / "p2" / "scenes.json"
    if not scenes_path.exists():
        pytest.skip("候选尚未生成")
    scenes = json.loads(scenes_path.read_text(encoding="utf-8"))["scenes"]
    assert scenes, "场景列表为空"
    for s in scenes:
        sizes = {tuple(c["pixel_size"]) for c in s["candidates"]}
        assert sizes == {(900, 600)}, (s["scene_id"], sizes)
        for c in s["candidates"]:
            b = c["box"]
            assert 0.0 <= b[0] < b[2] <= 1.0 and 0.0 <= b[1] < b[3] <= 1.0
            ratio = (b[2] - b[0]) * s["source_size"][0] / ((b[3] - b[1]) * s["source_size"][1])
            assert abs(ratio - 1.5) < 0.02, (s["scene_id"], c["id"], ratio)
