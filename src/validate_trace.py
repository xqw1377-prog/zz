# -*- coding: utf-8 -*-
"""PhotographerTrace V0.1 校验器（ZZ-P2-003 任务 C）。

三层校验：
  结构层：JSON Schema；
  来源层：每个事实性字段是否带来源、来源是否合法、是否被禁止；
  事实层：是否虚构、是否与已知证据矛盾、是否把模型输出当作事实。

核心纪律：
  - 未观察到的信息必须为 unknown，禁止默认值与推断填充；
  - 摄影师选择理由只能来自摄影师本人，严禁模型生成；
  - 真实位置、机位、姿态指令、用户偏好禁止使用 model_inference。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "schema" / "photographer_trace_v0.1.schema.json"

POSITION_PATHS = (
    "subjects[].real_position",
    "camera.chosen.position",
    "camera.chosen.orientation",
    "camera.abandoned[].position",
    "camera.abandoned[].orientation",
)
HUMAN_ONLY = (
    "photographer_reason.text",
    "pose_adjustments[].instruction",
    "user_preference.text",
    "camera.chosen.reason",
    "camera.abandoned[].reason",
)


def walk_sourced(node, path=""):
    """遍历所有带 value/provenance 的字段，返回 (路径, 对象) 列表。"""
    out = []
    if isinstance(node, dict):
        if "provenance" in node and "value" in node:
            out.append((path, node))
        for k, v in node.items():
            if k in ("value", "provenance"):
                continue
            child = "%s.%s" % (path, k) if path else k
            out.extend(walk_sourced(v, child))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            out.extend(walk_sourced(v, "%s[]" % path))
    return out


def norm(path: str) -> str:
    """把 subjects.0.real_position 归一为 subjects[].real_position。"""
    parts = []
    for seg in path.split("."):
        if seg.isdigit():
            continue
        parts.append(seg)
    return ".".join(parts)


def canon(path: str) -> str:
    """把带下标的路径统一成不带下标的形式：a.b[0].c -> a.b[].c。"""
    return re.sub(r"\[\d+\]", "[]", path)


def validate_one(trace: dict, validator) -> dict:
    errors: list[str] = []
    warnings: list[str] = []

    for e in validator.iter_errors(trace):
        errors.append("T1 schema: %s @ %s" % (e.message, "/".join(str(x) for x in e.path)))

    sourced = walk_sourced(trace)
    unknown_paths = []
    model_paths = []
    for path, obj in sourced:
        prov = obj.get("provenance")
        val = obj.get("value")
        if prov == "unknown":
            unknown_paths.append(path)
        if prov == "model_inference":
            model_paths.append(path)
        # T2 空值必须标 unknown
        if (val is None or val == "" or val == [] or val == {}) and prov != "unknown":
            errors.append("T2 字段为空但来源为 %s：%s" % (prov, path))
        if prov == "unknown" and val not in (None, "", [], {}):
            errors.append("T2 来源为 unknown 但有值：%s" % path)

    # T3 摄影师理由必须来自摄影师本人
    pr = trace.get("photographer_reason", {})
    pr_text = pr.get("text", {})
    if pr_text.get("provenance") != "user_confirmed":
        errors.append("T3 摄影师选择理由的来源必须是 user_confirmed，实际为 %s" % pr_text.get("provenance"))
    rb = pr.get("recorded_by") or {}
    if rb.get("role") not in ("photographer",):
        errors.append("T3 摄影师选择理由的记录者角色必须是 photographer，实际为 %s" % rb.get("role"))

    # T4 真实位置与机位禁止模型推断
    for path, obj in sourced:
        if norm(path) in POSITION_PATHS and obj.get("provenance") == "model_inference":
            errors.append("T4 真实位置或机位不得来自模型推断：%s" % path)

    # T5 人物主体必须有授权
    persons = [s for s in trace.get("subjects", []) if s.get("kind") == "person"]
    auth = trace.get("authorization", {})
    if persons:
        if auth.get("status") != "authorized" or not str(auth.get("person_consent") or "").strip():
            errors.append("T5 存在人物主体但授权状态不是 authorized 或缺少 person_consent")

    # T6 设备来源的镜头与曝光必须有证据
    cam = trace.get("camera", {})
    exif_ref = str((cam.get("exposure") or {}).get("exif_reference") or "").strip()
    for path, obj in sourced:
        if norm(path).startswith("camera.lens") or norm(path).startswith("camera.exposure"):
            if obj.get("provenance") == "device_observed" and not str(obj.get("evidence") or "").strip() and not exif_ref:
                errors.append("T6 设备来源的镜头或曝光参数缺少 evidence 或 exif_reference：%s" % path)

    # T7 姿态指令必须来自真人且主体存在
    subj_ids = {s.get("subject_id") for s in trace.get("subjects", [])}
    for i, pa in enumerate(trace.get("pose_adjustments", [])):
        ins = pa.get("instruction", {})
        if ins.get("provenance") == "model_inference":
            errors.append("T7 姿态调整指令不得来自模型推断：pose_adjustments[%d]" % i)
        if pa.get("subject_id") not in subj_ids:
            errors.append("T7 姿态调整引用了不存在的主体：%s" % pa.get("subject_id"))

    # T8 用户偏好禁止模型推断
    up = (trace.get("user_preference") or {}).get("text", {})
    if up.get("provenance") == "model_inference":
        errors.append("T8 用户偏好不得来自模型推断")

    # T9 unknowns 必须覆盖所有 unknown 字段
    declared = {canon(x) for x in trace.get("unknowns", [])}
    for path in unknown_paths:
        if canon(path) not in declared and norm(path) not in declared:
            errors.append("T9 字段来源为 unknown 但未写入 unknowns：%s" % path)

    # T10 至少要有可复用信息
    chosen_pos = ((cam.get("chosen") or {}).get("position") or {})
    final_media = ((trace.get("final_photo") or {}).get("media") or {})
    if chosen_pos.get("provenance") == "unknown" and final_media.get("provenance") == "unknown":
        errors.append("T10 选定机位与最终照片均为 unknown，该记录没有可复用信息")

    # T11 主体编号唯一
    ids = [s.get("subject_id") for s in trace.get("subjects", [])]
    if len(ids) != len(set(ids)):
        errors.append("T11 subject_id 重复")

    # T12 放弃的机位不能等于选定机位
    if chosen_pos.get("provenance") not in (None, "unknown"):
        for i, ab in enumerate(cam.get("abandoned", [])):
            apos = ab.get("position", {})
            if apos.get("provenance") not in (None, "unknown") and apos.get("value") == chosen_pos.get("value"):
                errors.append("T12 放弃的机位与选定机位完全相同：camera.abandoned[%d]" % i)

    # T13 最终照片必须可追溯
    if final_media.get("provenance") == "device_observed":
        val = final_media.get("value")
        if not (isinstance(val, dict) and (val.get("path") or val.get("sha256"))):
            errors.append("T13 最终照片缺少 path 或 sha256")

    # T15 混入模型推断时必须显式声明
    if model_paths and not trace.get("notes"):
        errors.append("T15 存在 model_inference 字段但 notes 为空，未声明其仅为建议")

    return {"trace_id": trace.get("trace_id"), "valid": not errors,
            "errors": errors, "warnings": warnings}


def selftest() -> int:
    validator = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    base = {
        "schema_version": "photographer-trace-0.1",
        "trace_id": "SELFTEST-001",
        "scene": {"scene_id": "S", "description": "合成校验夹具，非真实数据",
                  "source": {"kind": "field_capture", "reference": "selftest"}},
        "task": {"brief": {"value": "拍摄环境人像", "provenance": "user_confirmed"},
                  "creative_intent": {"value": "人物与山体形成对比", "provenance": "user_confirmed"}},
        "subjects": [{"subject_id": "P1", "kind": "person",
                       "real_position": {"value": {"x_m": 1.0, "y_m": 2.0}, "provenance": "user_confirmed"}}],
        "camera": {"chosen": {"position": {"value": {"x_m": 0.0, "y_m": 0.0}, "provenance": "device_observed"},
                              "orientation": {"value": {"yaw_deg": 90.0}, "provenance": "device_observed"},
                              "reason": {"value": "低机位突出山体", "provenance": "user_confirmed"}},
                   "abandoned": [{"position": {"value": {"x_m": 3.0, "y_m": 1.0}, "provenance": "device_observed"},
                                   "orientation": {"value": None, "provenance": "unknown"},
                                   "reason": {"value": "背景杂乱", "provenance": "user_confirmed"}}],
                   "lens": {"focal_length_mm": {"value": 35, "provenance": "device_observed", "evidence": "EXIF"}},
                   "exposure": {"iso": {"value": 200, "provenance": "device_observed", "evidence": "EXIF"},
                                 "shutter_s": {"value": 0.005, "provenance": "device_observed", "evidence": "EXIF"},
                                 "aperture_f": {"value": 2.8, "provenance": "device_observed", "evidence": "EXIF"}}},
        "light": {"observed_conditions": {"value": "侧光", "provenance": "user_confirmed"}},
        "pose_adjustments": [{"subject_id": "P1",
                                "instruction": {"value": "转身 30 度", "provenance": "user_confirmed"}}],
        "final_photo": {"media": {"value": {"path": "a.jpg", "sha256": "0" * 64}, "provenance": "device_observed"}},
        "photographer_reason": {"text": {"value": "因为侧光能把人物从背景里分离出来", "provenance": "user_confirmed"},
                                 "recorded_by": {"role": "photographer", "provenance": "user_confirmed"}},
        "user_preference": {"text": {"value": None, "provenance": "unknown"}},
        "unknowns": ["camera.abandoned[0].orientation", "user_preference.text"],
        "authorization": {"status": "authorized", "person_consent": "书面同意"}
    }
    cases = []

    def case(name, mutate, expect_ok):
        t = json.loads(json.dumps(base))
        mutate(t)
        rep = validate_one(t, validator)
        cases.append((name, expect_ok, rep["valid"], rep["errors"]))

    case("合法最小记录", lambda t: None, True)
    case("摄影师理由来自模型", lambda t: t["photographer_reason"]["text"].update(provenance="model_inference"), False)
    case("机位来自模型", lambda t: t["camera"]["chosen"]["position"].update(provenance="model_inference"), False)
    case("人物位置来自模型", lambda t: t["subjects"][0]["real_position"].update(provenance="model_inference"), False)
    case("空值却标了设备来源", lambda t: t["camera"]["abandoned"][0]["orientation"].update(provenance="device_observed"), False)
    case("人物缺少授权", lambda t: t["authorization"].update(status="pending", person_consent=""), False)
    case("unknown 未登记", lambda t: t["unknowns"].remove("user_preference.text"), False)
    case("姿态指令来自模型", lambda t: t["pose_adjustments"][0]["instruction"].update(provenance="model_inference"), False)
    case("用户偏好来自模型", lambda t: t["user_preference"]["text"].update(value="喜欢暖色", provenance="model_inference"), False)
    case("机位与照片都未知", lambda t: (t["camera"]["chosen"]["position"].update(value=None, provenance="unknown"),
                                        t["final_photo"]["media"].update(value=None, provenance="unknown"),
                                        t["unknowns"].extend(["camera.chosen.position", "final_photo.media"])), False)
    case("放弃机位等于选定机位", lambda t: t["camera"]["abandoned"][0]["position"].update(value={"x_m": 0.0, "y_m": 0.0}), False)
    case("主体编号重复", lambda t: t["subjects"].append(json.loads(json.dumps(t["subjects"][0]))), False)
    case("设备来源缺证据", lambda t: t["camera"]["lens"]["focal_length_mm"].pop("evidence"), False)

    bad = 0
    for name, expect_ok, got_ok, errs in cases:
        mark = "OK " if expect_ok == got_ok else "BAD"
        if expect_ok != got_ok:
            bad += 1
        print("%s %-18s 期望=%s 实际=%s" % (mark, name, expect_ok, got_ok))
        if expect_ok != got_ok:
            for e in errs:
                print("      ", e)
    print("selftest: %d/%d 通过" % (len(cases) - bad, len(cases)))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--input", help="JSON 或 JSONL 文件")
    args = ap.parse_args()
    if args.selftest:
        return selftest()
    if not args.input:
        ap.error("需要 --input 或 --selftest")
    validator = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    p = Path(args.input)
    text = p.read_text(encoding="utf-8")
    if p.suffix == ".jsonl":
        traces = [json.loads(l) for l in text.splitlines() if l.strip()]
    else:
        traces = [json.loads(text)]
    reports = [validate_one(t, validator) for t in traces]
    ids = [r["trace_id"] for r in reports]
    dup = {i for i in ids if ids.count(i) > 1}
    for r in reports:
        if r["trace_id"] in dup:
            r["errors"].append("T14 trace_id 重复")
            r["valid"] = False
    out = {"total": len(reports), "valid": sum(1 for r in reports if r["valid"]),
           "reports": reports}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out["valid"] == out["total"] else 1


if __name__ == "__main__":
    sys.exit(main())
