# -*- coding: utf-8 -*-
"""运行位置偏置探针：同一场景、同一提示、同一候选，仅候选排列顺序不同。

系统提示与用户消息与正式实验 C 组完全一致（USER_BASE、SYSTEM_PROMPT 直接复用），
唯一差异是对比图中候选的排列顺序与字母编号。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_p2_experiment import SYSTEM_PROMPT, USER_BASE  # noqa: E402
from vlm_client import VLMClient, extract_json  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
MAP_PATH = ROOT / "samples" / "p2" / "shuffled_map.json"
OUT = ROOT / "results" / "p2" / "position_probe.jsonl"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-tokens", type=int, default=450)
    args = ap.parse_args()

    mapping = json.loads(MAP_PATH.read_text(encoding="utf-8"))["scenes"]
    done = set()
    if OUT.exists():
        for line in OUT.read_text(encoding="utf-8").splitlines():
            if line.strip():
                done.add(json.loads(line)["scene_id"])

    client = VLMClient()
    for sid in sorted(mapping):
        if sid in done:
            continue
        info = mapping[sid]
        user = USER_BASE.format(scene_id=sid)
        r = client.chat(user, images=[ROOT / info["sheet"]], system_text=SYSTEM_PROMPT,
                        max_tokens=args.max_tokens, temperature=0.0, seed=0, json_mode=True)
        parsed, perr = extract_json(r.text)
        sel = str((parsed or {}).get("selected_candidate") or "").strip().upper()
        mapped = info["letter_to_candidate"].get(sel)
        rec = {
            "scene_id": sid, "arm": "C-shuffled", "sheet": info["sheet"],
            "letter_to_candidate": info["letter_to_candidate"],
            "selected_letter": sel, "selected_candidate": mapped,
            "original_c_choice": info["original_c_choice"],
            "same_candidate_as_original": (mapped == info["original_c_choice"]) if mapped else None,
            "raw_text": r.text, "parsed": parsed, "parse_error": perr,
            "wall_s": round(r.wall_s, 2), "prompt_tokens": r.prompt_tokens,
            "completion_tokens": r.completion_tokens, "ok": r.ok, "error": r.error,
        }
        with OUT.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print("%s 字母=%s -> 原始候选=%s 原C=%s %s" % (
            sid, sel, mapped, info["original_c_choice"],
            "一致" if rec["same_candidate_as_original"] else "不一致"), flush=True)
    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
