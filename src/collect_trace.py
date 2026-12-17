# -*- coding: utf-8 -*-
"""PhotographerTrace 轻量采集工具（ZZ-P2-003 任务 D）。

设计原则：
  - 只记录操作者显式提供的信息；没有提供的一律 unknown，不做默认填充；
  - 每个写入的字段都必须同时给出来源（provenance），否则拒绝写入；
  - 从照片 EXIF 读取的焦距与曝光参数标记为 device_observed，并保留 exif 原始值；
  - 工具不生成任何摄影理由，摄影师理由必须由摄影师本人提供。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate_trace import SCHEMA, validate_one  # noqa: E402
from jsonschema import Draft202012Validator  # noqa: E402

PROV = ("device_observed", "independent_detection", "model_inference", "user_confirmed", "unknown")


def sourced(value=None, provenance="unknown", evidence=None, recorded_by=None) -> dict:
    d = {"value": value, "provenance": provenance}
    if evidence:
        d["evidence"] = evidence
    if recorded_by:
        d["recorded_by"] = recorded_by
    return d


def skeleton(trace_id: str, scene_id: str) -> dict:
    return {
        "schema_version": "photographer-trace-0.1",
        "trace_id": trace_id,
        "scene": {"scene_id": scene_id, "description": "",
                  "source": {"kind": "unknown", "reference": ""}},
        "task": {"brief": sourced(), "creative_intent": sourced()},
        "subjects": [],
        "camera": {"chosen": {"position": sourced(), "orientation": sourced(), "reason": sourced()},
                   "abandoned": [],
                   "lens": {"focal_length_mm": sourced(), "lens_model": sourced()},
                   "exposure": {"iso": sourced(), "shutter_s": sourced(), "aperture_f": sourced()}},
        "light": {"observed_conditions": sourced(), "time_of_day": sourced()},
        "pose_adjustments": [],
        "final_photo": {"media": sourced()},
        "photographer_reason": {"text": sourced()},
        "user_preference": {"text": sourced()},
        "unknowns": [],
        "authorization": {"status": "unknown"},
        "notes": []
    }


def set_path(doc: dict, path: str, value):
    parts = path.split(".")
    node = doc
    for p in parts[:-1]:
        if p.isdigit():
            node = node[int(p)]
        else:
            node = node.setdefault(p, {})
    last = parts[-1]
    if last.isdigit():
        node[int(last)] = value
    else:
        node[last] = value


def get_path(doc: dict, path: str):
    node = doc
    for p in path.split("."):
        node = node[int(p)] if p.isdigit() else node[p]
    return node


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_exif(path: Path) -> dict:
    from PIL import Image, ExifTags
    out = {}
    with Image.open(path) as im:
        raw = im.getexif()
        if not raw:
            return out
        for tag, val in raw.items():
            name = ExifTags.TAGS.get(tag, str(tag))
            out[name] = val
    return out


def unknown_paths(doc: dict) -> list[str]:
    """遍历所有来源为 unknown 的字段路径。"""
    from validate_trace import walk_sourced
    return [path for path, obj in walk_sourced(doc) if obj.get("provenance") == "unknown"]


def sync_unknowns(doc: dict) -> None:
    doc["unknowns"] = sorted(set(unknown_paths(doc)))


def cmd_init(args) -> int:
    doc = skeleton(args.trace_id, args.scene_id)
    if args.description:
        doc["scene"]["description"] = args.description
    sync_unknowns(doc)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print("created %s（全部字段为 unknown，已登记到 unknowns）" % args.out)
    return 0


def cmd_set(args) -> int:
    p = Path(args.trace)
    doc = json.loads(p.read_text(encoding="utf-8"))
    if args.provenance not in PROV:
        print("非法来源：%s" % args.provenance)
        return 2
    raw_value = args.value
    if args.value_file:
        raw_value = Path(args.value_file).read_text(encoding="utf-8-sig").strip()
    if args.provenance == "unknown" and raw_value not in (None, ""):
        print("来源为 unknown 时不得同时给值")
        return 2
    if args.provenance != "unknown" and raw_value in (None, ""):
        print("给了来源就必须给值；没有观察到请用 --provenance unknown")
        return 2
    val = None
    if raw_value is not None:
        try:
            val = json.loads(raw_value)
        except Exception:
            stripped = raw_value.strip()
            if stripped.startswith("{") or stripped.startswith("["):
                print("值看起来是 JSON 但解析失败，已拒绝写入：%s" % raw_value[:120])
                print("提示：Windows PowerShell 会破坏内联 JSON，请改用 --value-file")
                return 2
            val = raw_value
    node = sourced(val, args.provenance, args.evidence,
                    {"role": args.role, "provenance": args.provenance} if args.role else None)
    set_path(doc, args.path, node)
    if args.path == "photographer_reason.text" and args.role:
        doc["photographer_reason"]["recorded_by"] = {"role": args.role, "provenance": args.provenance}
    sync_unknowns(doc)
    if args.provenance == "model_inference":
        doc.setdefault("notes", []).append("%s 为模型推断，仅作建议，不作为事实" % args.path)
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print("set %s provenance=%s" % (args.path, args.provenance))
    return 0


def cmd_subject(args) -> int:
    p = Path(args.trace)
    doc = json.loads(p.read_text(encoding="utf-8"))
    doc["subjects"].append({"subject_id": args.subject_id, "kind": args.kind,
                            "real_position": sourced()})
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print("added subject %s（位置为 unknown，需单独填写）" % args.subject_id)
    return 0


def cmd_viewpoint(args) -> int:
    p = Path(args.trace)
    doc = json.loads(p.read_text(encoding="utf-8"))
    vp = {"position": sourced(), "orientation": sourced(), "reason": sourced()}
    if args.label:
        vp["label"] = args.label
    if args.abandoned:
        doc["camera"]["abandoned"].append(vp)
    else:
        doc["camera"]["chosen"] = vp
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print("added %s viewpoint（位置与朝向为 unknown）" % ("abandoned" if args.abandoned else "chosen"))
    return 0


def cmd_exif(args) -> int:
    p = Path(args.trace)
    doc = json.loads(p.read_text(encoding="utf-8"))
    photo = Path(args.photo)
    exif = read_exif(photo)
    if not exif:
        print("该照片没有 EXIF，焦距与曝光保持 unknown")
    else:
        ev = "EXIF: " + json.dumps({k: str(v) for k, v in list(exif.items())[:12]}, ensure_ascii=False)
        fl = exif.get("FocalLength")
        if fl is not None:
            doc["camera"]["lens"]["focal_length_mm"] = sourced(float(fl), "device_observed", ev)
        iso = exif.get("ISOSpeedRatings") or exif.get("ISO")
        if iso is not None:
            doc["camera"]["exposure"]["iso"] = sourced(int(iso), "device_observed", ev)
        if exif.get("ExposureTime") is not None:
            doc["camera"]["exposure"]["shutter_s"] = sourced(float(exif["ExposureTime"]), "device_observed", ev)
        if exif.get("FNumber") is not None:
            doc["camera"]["exposure"]["aperture_f"] = sourced(float(exif["FNumber"]), "device_observed", ev)
        doc["camera"]["exposure"]["exif_reference"] = str(photo)
    if args.as_final:
        doc["final_photo"]["media"] = sourced(
            {"path": str(photo), "sha256": sha256_of(photo)}, "device_observed", "文件哈希与 EXIF")
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print("exif applied: %d 个字段" % len(exif))
    return 0


def cmd_validate(args) -> int:
    p = Path(args.trace)
    doc = json.loads(p.read_text(encoding="utf-8"))
    validator = Draft202012Validator(json.loads(SCHEMA.read_text(encoding="utf-8")))
    rep = validate_one(doc, validator)
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if rep["valid"] else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="PhotographerTrace 轻量采集工具")
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("init")
    a.add_argument("--trace-id", required=True)
    a.add_argument("--scene-id", required=True)
    a.add_argument("--description", default="")
    a.add_argument("--out", required=True)
    a.set_defaults(func=cmd_init)

    a = sub.add_parser("set")
    a.add_argument("--trace", required=True)
    a.add_argument("--path", required=True, help="点号路径，例如 camera.chosen.position")
    a.add_argument("--value", default=None, help="JSON 值；来源为 unknown 时不要给")
    a.add_argument("--value-file", default=None, help="从文件读取 JSON 值（推荐，避免 shell 转义破坏）")
    a.add_argument("--provenance", required=True, choices=PROV)
    a.add_argument("--evidence", default=None)
    a.add_argument("--role", default=None, choices=["photographer", "user", "annotator", "operator", "model"])
    a.set_defaults(func=cmd_set)

    a = sub.add_parser("subject")
    a.add_argument("--trace", required=True)
    a.add_argument("--subject-id", required=True)
    a.add_argument("--kind", required=True,
                     choices=["person", "animal", "structure", "landscape_feature", "object", "other"])
    a.set_defaults(func=cmd_subject)

    a = sub.add_parser("viewpoint")
    a.add_argument("--trace", required=True)
    a.add_argument("--abandoned", action="store_true")
    a.add_argument("--label", default=None)
    a.set_defaults(func=cmd_viewpoint)

    a = sub.add_parser("exif")
    a.add_argument("--trace", required=True)
    a.add_argument("--photo", required=True)
    a.add_argument("--as-final", action="store_true")
    a.set_defaults(func=cmd_exif)

    a = sub.add_parser("validate")
    a.add_argument("--trace", required=True)
    a.set_defaults(func=cmd_validate)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
