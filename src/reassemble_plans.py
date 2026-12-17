# -*- coding: utf-8 -*-
"""确定性地重新组装方案，不重新推理。

用途：组装逻辑修正后，用已落盘的原始模型输出重新生成 plans.jsonl。
  - 模型组 C/D：完全由 raw_model_outputs.jsonl 的最后一次尝试决定；
  - 基线组 A/B/B2：沿用原 plans.jsonl 中的选择结果，不重新抽样；
  - 原 plans.jsonl 归档保留，不删除。
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from rawlog import load_raw  # noqa: E402
from run_p2_experiment import assemble_plan, load_kb, select_kb  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCENES = ROOT / "samples" / "p2" / "scenes.json"
OUT = ROOT / "results" / "p2"


def main() -> int:
    scenes = {s["scene_id"]: s for s in json.loads(SCENES.read_text(encoding="utf-8"))["scenes"]}
    backup = OUT / "plans_before_reassemble.jsonl"
    src = backup if backup.exists() else (OUT / "plans.jsonl")
    old_plans = [json.loads(l) for l in src.read_text(encoding="utf-8").splitlines() if l.strip()]
    raw, _ = load_raw(OUT / "raw_model_outputs.jsonl")
    kb = load_kb()

    raw_by_key = {(r["scene_id"], r["arm"]): r for r in raw}
    old_by_key = {(p["scene_id"], p["created_by"]["arm"]): p for p in old_plans}

    old_asm = {}
    asm_path = OUT / "assembly_log.jsonl"
    if asm_path.exists():
        for line in asm_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                old_asm[(rec["scene_id"], rec["arm"])] = rec
    asm_backup = OUT / "assembly_log_before_reassemble.jsonl"
    if asm_path.exists() and not asm_backup.exists():
        shutil.copyfile(asm_path, asm_backup)

    new_plans = []
    new_asm = []
    changed = 0
    for key in sorted(old_by_key):
        sid, arm = key
        scene = scenes[sid]
        old = old_by_key[key]
        selected = old["framing"]["selected_candidate_id"]
        kb_ids = select_kb(scene, kb)
        notes: list[str] = []
        model_out = None
        if arm in ("C", "D"):
            rec = raw_by_key.get(key)
            if rec is None:
                raise SystemExit("缺少原始输出: %s" % (key,))
            model_out = rec.get("parsed") or {}
            sel = str(model_out.get("selected_candidate") or "").strip().upper()
            if sel != selected:
                raise SystemExit("选择与原方案不一致: %s %s vs %s" % (key, sel, selected))
        plan = assemble_plan(scene, arm, selected, model_out, kb_ids, notes)
        if plan != old:
            changed += 1
        new_plans.append(plan)
        prev = old_asm.get(key, {})
        if arm in ("C", "D"):
            rec = raw_by_key.get(key) or {}
            timing = {"wall_s": rec.get("wall_s"), "prompt_tokens": rec.get("prompt_tokens"),
                      "completion_tokens": rec.get("completion_tokens"),
                      "ok": rec.get("ok"), "error": rec.get("error")}
            out_notes = notes
        else:
            timing = {}
            out_notes = prev.get("notes", [])
        new_asm.append({"scene_id": sid, "arm": arm, "selected": selected,
                        "notes": out_notes, "timing": timing, "reassembled": True})

    if not backup.exists():
        shutil.copyfile(OUT / "plans.jsonl", backup)
    with (OUT / "plans.jsonl").open("w", encoding="utf-8") as fh:
        for p in new_plans:
            fh.write(json.dumps(p, ensure_ascii=False) + "\n")
    with asm_path.open("w", encoding="utf-8") as fh:
        for rec in new_asm:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print("plans=%d changed=%d backup=%s" % (len(new_plans), changed, backup))
    return 0


if __name__ == "__main__":
    sys.exit(main())
