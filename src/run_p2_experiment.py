# -*- coding: utf-8 -*-
"""ZZ-P2-002 对照实验：A/B/C/D 四组在同一批候选上的构图决策。

A 随机选择（固定随机种子）
B 规则基线（主体保留比例 + 是否切断 + 边缘余量；事后发现仍在构造上偏向最大取景）
B2 面积中性诊断基线（只用「不切断主体」过滤，其余随机；B 退化后补充，不参与主结论）
C 多模态模型直接决策（Qwen3-VL-2B-Instruct，无摄影知识注入）
D 多模态模型 + 专业摄影知识（同一模型、同一图像、同一系统提示，仅在用户消息注入知识条目）

C 与 D 的系统提示完全相同，使 llama.cpp 的前缀缓存可以复用图像编码；
两组的唯一差异是用户消息中的知识条目与使用纪律说明。

所有模型输出原样落盘，方案由 assemble_plan 组装；组装只做字段搬运与未知标注，
不生成任何模型没有给出的内容。
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from vlm_client import VLMClient, extract_json  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SCENES = ROOT / "samples" / "p2" / "scenes.json"
KB = ROOT / "knowledge" / "kb_v0.1.json"
OUT_DIR = ROOT / "results" / "p2"

MODEL_ID = "Qwen3-VL-2B-Instruct (Q4_K_M, llama.cpp b13372)"

SYSTEM_PROMPT = (
    "你是一名专业摄影师的助手。你将看到同一场景的 6 个候选取景，标记为 A 到 F。"
    "它们裁自同一张真实照片，画幅与分辨率完全相同。"
    "请选择最值得拍摄的一个取景，并给出可执行的拍摄方案。"
    "只输出一个 JSON 对象，不要输出任何其他文字。"
)

USER_BASE = """场景编号：{scene_id}
候选取景：A 到 F（见对比图）。

请输出一个 JSON 对象，字段如下：
selected_candidate: 字符串，A 到 F 之一
intent: 一句话摄影意图
why: 为什么这个场景值得这样拍
style: 画面风格
subject_relation: person_primary 或 landscape_primary 或 mutual_narrative 或 no_person 或 unknown
primary_subject: 主体名称
subject_box: 主体在图中的位置 [x1,y1,x2,y2]，坐标范围 0 到 1000
light_direction: left 或 right 或 top 或 front 或 back 或 unknown
light_time: 光线时段描述
light_confidence: 0 到 1 的小数
person_position: 人物站位（没有人物填空字符串）
person_pose: 人物姿态（没有人物填空字符串）
actions: 可执行动作数组
focal_length_mm: 建议焦距，不确定填 null
unknowns: 未知信息数组
confidence: 0 到 1 的小数
own_box: 如果六个候选都不理想，给出你自己的取景框 [x1,y1,x2,y2]（0 到 1000），否则填 null
"""

KNOWLEDGE_HEADER = """以下是专业摄影知识条目。它们是条件性知识，不是绝对规则：
若当前场景不满足适用条件或命中反例，应当忽略该条；不得编造画面中看不到的事实。

"""

KNOWLEDGE_FOOTER = """
使用要求：先判断每条知识是否适用于当前场景，再决定取舍；你的选择理由必须能指向画面中可见的证据。
"""

CORE_KB = ["K-SUBJ-001", "K-SUBJ-005", "K-FDP-001", "K-LGT-004", "K-FAIL-003"]
PERSON_KB = ["K-EP-001", "K-PLR-002", "K-PPP-003"]
NOPERSON_KB = ["K-SUBJ-003", "K-FMB-001", "K-FMB-002"]


def load_kb() -> dict:
    return {e["id"]: e for e in json.loads(KB.read_text(encoding="utf-8"))["entries"]}


def select_kb(scene: dict, kb: dict) -> list[str]:
    has_person = scene.get("has_person", scene.get("subject_kind") == "person")
    ids = list(CORE_KB) + (PERSON_KB if has_person else NOPERSON_KB)
    return [i for i in ids if i in kb]


def render_kb(ids: list[str], kb: dict) -> str:
    parts = []
    for i in ids:
        e = kb[i]
        ce = e.get("counterexamples") or []
        ac = e.get("actionable") or []
        parts.append(
            "[%s] %s\n  适用：%s\n  反例：%s"
            % (i, e["statement"],
               e.get("applicable_conditions", [""])[0],
               ce[0] if ce else "无")
        )
    return "\n".join(parts)


def arm_random(scene: dict, rng: random.Random) -> dict:
    cands = scene["candidates"]
    pick = rng.choice(cands)
    return {"arm": "A", "selected": pick["id"], "source": "random", "raw": None}


def arm_rules(scene: dict, rng: random.Random) -> dict:
    """去全画幅偏置的规则基线。

    特征只包含主体保留比例、是否切断主体、主体边缘余量；
    不包含面积、像素量或任何在全画幅处必然取最优的量。
    无主体标注时退化为随机，并在记录中注明。
    """
    cands = scene["candidates"]
    scored = []
    for c in cands:
        if c.get("subject_retained") is None:
            return {"arm": "B", "selected": rng.choice(cands)["id"],
                    "source": "rules-degenerate-random", "raw": None,
                    "note": "无主体标注，规则基线无信号，退化为随机"}
        score = (c["subject_retained"]
                 - (1.0 if c["subject_cut"] else 0.0)
                 + 0.3 * (c.get("edge_clearance") or 0.0))
        scored.append((round(score, 6), c["id"]))
    best = max(s for s in scored)[0]
    tied = [cid for sc, cid in scored if sc == best]
    return {"arm": "B", "selected": rng.choice(tied), "source": "rules",
            "raw": {"scores": scored, "tied": tied}}


def arm_rules_feasible(scene: dict, rng: random.Random) -> dict:
    """诊断基线 B2：只用「不切断主体」这一条硬约束过滤，剩余候选随机。

    与 B 的区别：B 的三个特征（保留比例、是否切断、边缘余量）全部随取景变大而
    单调变优，因此在构造上必然偏向最大取景；B2 去掉所有打分项，只保留可行性过滤，
    因此不含任何面积或像素量偏好。
    若所有候选都切断主体，则退化为全随机并在记录中注明。
    """
    cands = scene["candidates"]
    feasible = [c for c in cands if c.get("subject_cut") is False]
    if not feasible:
        return {"arm": "B2", "selected": rng.choice(cands)["id"],
                "source": "feasible-empty-random",
                "raw": {"feasible": []},
                "note": "所有候选均切断主体，约束无可行解，退化为随机"}
    pick = rng.choice(feasible)
    return {"arm": "B2", "selected": pick["id"], "source": "feasible-random",
            "raw": {"feasible": [c["id"] for c in feasible]}}


def parse_box_1000(val):
    if not isinstance(val, list) or len(val) != 4:
        return None
    try:
        b = [float(v) for v in val]
    except Exception:  # noqa: BLE001
        return None
    if max(b) > 1.5:  # 模型使用 0-1000 约定
        b = [v / 1000.0 for v in b]
    if not all(0.0 <= v <= 1.0 for v in b):
        return None
    if b[0] >= b[2] or b[1] >= b[3]:
        return None
    return [round(v, 5) for v in b]


def assemble_plan(scene: dict, arm: str, selected: str, model_out: dict | None,
                  kb_ids: list[str], notes: list[str]) -> dict:
    """把模型紧凑输出组装为 PhotographyPlan V0.1；只搬运，不创作。"""
    m = model_out or {}
    unknowns = [str(u) for u in (m.get("unknowns") or []) if str(u).strip()]
    ev = []
    subj_box = parse_box_1000(m.get("subject_box"))
    # 主体框覆盖画面九成以上时无法作为「可见区域」证据，按未核验处理。
    subj_degenerate = bool(subj_box) and (
        (subj_box[2] - subj_box[0]) * (subj_box[3] - subj_box[1]) >= 0.9)
    primary_label = str(m.get("primary_subject") or "").strip()
    if primary_label:
        ev.append({"claim": "主体为 %s" % primary_label,
                   "basis": "visible_region" if (subj_box and not subj_degenerate) else "unverified",
                   "ref": json.dumps(subj_box) if subj_box else ""})
    else:
        notes.append("模型未给出主体名称")
        unknowns.append("主体名称未给出")

    relation = str(m.get("subject_relation") or "unknown").strip()
    if relation not in ("person_primary", "landscape_primary", "mutual_narrative",
                        "no_person", "unknown"):
        notes.append("subject_relation 非法值 %r，已置为 unknown" % relation)
        relation = "unknown"
    if relation == "unknown":
        unknowns.append("人物与景观关系未判定")

    light_dir = str(m.get("light_direction") or "unknown").strip().lower()
    if light_dir not in ("left", "right", "top", "front", "back", "unknown"):
        notes.append("light_direction 非法值 %r，已置为 unknown" % light_dir)
        light_dir = "unknown"
    if light_dir == "unknown":
        unknowns.append("光线方向未知")
    light_time = str(m.get("light_time") or "").strip()
    if not light_time:
        unknowns.append("光线时段未给出")
    try:
        light_conf = float(m.get("light_confidence", 0.0))
    except Exception:  # noqa: BLE001
        light_conf = 0.0
        notes.append("light_confidence 非数值，置 0")
    light_conf = min(max(light_conf, 0.0), 1.0)

    focal = m.get("focal_length_mm")
    focal_basis = "unknown"
    if isinstance(focal, (int, float)) and 1 <= float(focal) <= 2000:
        focal_basis = "suggestion"
    else:
        focal = None
        unknowns.append("焦距未确定")

    position = str(m.get("person_position") or "").strip()
    pose = str(m.get("person_pose") or "").strip()
    actions = [str(a) for a in (m.get("actions") or []) if str(a).strip()]
    # 人物是否在场，只依据模型自己的陈述：以人物为主体，或给出了站位/姿态。
    # 不能用「关系不是 no_person」推断，否则判为景观主体的方案也会被标成有人。
    person_present = relation in ("person_primary", "mutual_narrative") or bool(position or pose)
    if relation in ("person_primary", "mutual_narrative") and not (position or pose):
        notes.append("模型以人物为主体但未给出站位与姿态")
        unknowns.append("人物站位与姿态未给出")
    # actions 多数是相机与拍摄动作，不应因「无人物」而清空；只有人物动作需要清空。
    person_actions = actions if person_present else []
    if not person_present:
        position, pose = "", ""

    own_box = parse_box_1000(m.get("own_box"))

    try:
        overall = float(m.get("confidence", 0.0))
    except Exception:  # noqa: BLE001
        overall = 0.0
        notes.append("confidence 非数值，置 0")
    overall = min(max(overall, 0.0), 1.0)

    intent_stmt = str(m.get("intent") or "").strip()
    if not intent_stmt:
        notes.append("模型未给出摄影意图")
        unknowns.append("摄影意图未给出")
        intent_stmt = "未提供"
    why = str(m.get("why") or "").strip() or "未提供"
    style = str(m.get("style") or "").strip() or "未声明"

    plan = {
        "schema_version": "photography-plan-0.1",
        "plan_id": "%s-%s" % (scene["scene_id"], arm),
        "scene_id": scene["scene_id"],
        "created_by": {"model": MODEL_ID if arm in ("C", "D") else "baseline", "arm": arm},
        "intent": {"statement": intent_stmt, "subject_relation": relation,
                   "style": style, "why_this_scene": why},
        "subject": {"primary": {"label": primary_label or "未提供",
                                "evidence_region": subj_box,
                                "evidence_basis": "visible" if (subj_box and not subj_degenerate) else "unknown"}},
        "framing": {
            "aspect_ratio": "3:2",
            "composition_note": why,
            "selected_candidate_id": selected,
            "candidate_boxes": [{"id": c["id"], "box": c["box"], "note": c["note"]}
                                for c in scene["candidates"]],
            "free_box": own_box,
        },
        "lens": {"focal_length_mm": focal, "focal_length_basis": focal_basis,
                 "shooting_distance_m": None, "distance_basis": "unknown",
                 "perspective_note": "模型未给出拍摄距离，透视判断不可用"},
        "person": {"present": person_present, "position": position, "pose": pose,
                   "actions": person_actions},
        # 光线方向只有模型自述，没有 EXIF 或独立测量可核验；能力探针显示该模型的光线判断
        # 不可靠，因此一律记为 assumed，不记为 observed。
        "light": {"direction": light_dir, "time_of_day": light_time or "未提供",
                  "quality": "未提供", "confidence": round(light_conf, 4),
                  "basis": "assumed"},
        "execution": {
            "actions": actions if actions else [],
            "equipment": [],
            "camera_position": {
                "status": "not_captured",
                "note": "当前场景只有一张已采集影像；任何其他机位均为未采集建议，尚未验证可达性",
            },
        },
        "evidence": ev if ev else [{"claim": "模型未给出可核验依据", "basis": "unverified", "ref": ""}],
        "unknowns": sorted(set(unknowns)),
        "confidence": {"overall": round(overall, 4)},
        "constraints": {
            "truthfulness": {"no_person_tampering": True, "no_landscape_tampering": True,
                             "no_unobserved_space": True},
            "executability": {"reachable": "unverified",
                              "note": "机位与器材均未实地验证"},
        },
        "knowledge_refs": kb_ids if arm == "D" else [],
        "human_eval_status": "HUMAN-EVAL-PENDING",
    }
    if arm in ("A", "B", "B2"):
        plan["intent"]["statement"] = "基线方案（无摄影意图推理）"
        plan["intent"]["style"] = "未声明"
        plan["intent"]["why_this_scene"] = "基线选择，不提供理由"
        plan["evidence"] = [{"claim": "基线选择，无模型推理", "basis": "unverified", "ref": ""}]
        plan["confidence"] = {"overall": 0.0}
    return plan


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--arms", default="A,B,C,D")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--seed", type=int, default=20261216)
    ap.add_argument("--max-tokens", type=int, default=450)
    ap.add_argument("--out-dir", default=str(OUT_DIR))
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    arms = [a.strip().upper() for a in args.arms.split(",") if a.strip()]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    scenes = json.loads(SCENES.read_text(encoding="utf-8"))["scenes"]
    if args.limit:
        scenes = scenes[:args.limit]
    kb = load_kb()
    client = VLMClient()

    raw_path = out_dir / "raw_model_outputs.jsonl"
    plans_path = out_dir / "plans.jsonl"
    asm_path = out_dir / "assembly_log.jsonl"
    done = set()
    if plans_path.exists():
        for line in plans_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rec = json.loads(line)
                done.add((rec["scene_id"], rec["created_by"]["arm"]))

    # 模型已明确响应但给出的候选非法（温度 0、种子固定，结果可复现），
    # 继续重试只会重复同一次失败。这类组合记为模型失败，不再重试。
    settled_failures = set()
    if raw_path.exists():
        for line in raw_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            if not rec.get("ok") or rec.get("parse_error"):
                continue
            parsed = rec.get("parsed") or {}
            sel = str(parsed.get("selected_candidate") or "").strip().upper()
            if sel not in ("A", "B", "C", "D", "E", "F"):
                settled_failures.add((rec["scene_id"], rec["arm"]))

    for si, scene in enumerate(scenes):
        rng = random.Random(args.seed + si)
        kb_ids = select_kb(scene, kb)
        kb_text = render_kb(kb_ids, kb)
        for arm in arms:
            key = (scene["scene_id"], arm)
            if key in done:
                continue
            if key in settled_failures:
                print("[%s] %s 此前已返回非法候选，记为模型失败，不再重试" % (scene["scene_id"], arm),
                      flush=True)
                continue
            model_out = None
            notes: list[str] = []
            timing = {}
            if arm == "A":
                res = arm_random(scene, rng)
                selected = res["selected"]
            elif arm == "B":
                res = arm_rules(scene, rng)
                selected = res["selected"]
                notes.append("rule_source=%s" % res.get("source"))
            elif arm == "B2":
                res = arm_rules_feasible(scene, rng)
                selected = res["selected"]
                notes.append("rule_source=%s" % res.get("source"))
                if res.get("note"):
                    notes.append(res["note"])
            else:
                user = USER_BASE.format(scene_id=scene["scene_id"])
                if arm == "D":
                    user = KNOWLEDGE_HEADER + kb_text + KNOWLEDGE_FOOTER + "\n" + user
                r = client.chat(user, images=[ROOT / scene["sheet"]], system_text=SYSTEM_PROMPT,
                                max_tokens=args.max_tokens, temperature=0.0, seed=0, json_mode=True)
                parsed, perr = extract_json(r.text)
                if parsed is None:
                    notes.append("JSON 解析失败: %s" % perr)
                model_out = parsed or {}
                cand_ids = [c["id"] for c in scene["candidates"]]
                sel = str(model_out.get("selected_candidate") or "").strip().upper()
                if sel not in cand_ids:
                    notes.append("selected_candidate 非法 %r，按解析失败处理" % (sel,))
                    selected = None
                else:
                    selected = sel
                timing = {"wall_s": round(r.wall_s, 2), "prompt_tokens": r.prompt_tokens,
                          "completion_tokens": r.completion_tokens, "ok": r.ok, "error": r.error}
                with raw_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps({
                        "scene_id": scene["scene_id"], "arm": arm, "image": scene["sheet"],
                        "kb_ids": kb_ids if arm == "D" else [], "raw_text": r.text,
                        "parsed": parsed, "parse_error": perr, **timing,
                    }, ensure_ascii=False) + "\n")
                if selected is None:
                    print("[%s] %s 模型未给出合法候选，跳过方案落盘" % (scene["scene_id"], arm), flush=True)
                    continue

            plan = assemble_plan(scene, arm, selected, model_out, kb_ids, notes)
            with plans_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(plan, ensure_ascii=False) + "\n")
            with asm_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps({"scene_id": scene["scene_id"], "arm": arm,
                                     "selected": selected, "notes": notes, "timing": timing},
                                    ensure_ascii=False) + "\n")
            print("[%d/%d] %s arm=%s -> %s %s" % (si + 1, len(scenes), scene["scene_id"], arm,
                                                 selected, timing.get("wall_s", "")), flush=True)
    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
