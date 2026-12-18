# -*- coding: utf-8 -*-
"""ZZ-P2-004R2：生成 config/eval_contract_v0.3.json。

状态固定为 REVIEW-PENDING，本脚本不提供任何批准入口：
只有独立审查把状态改为 APPROVED 之后，判定器才会接受 V0.3。
V0.1、V0.2 合同文件不被改写。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "config" / "eval_contract_v0.3.json"

REGISTERED = [
    "src/eval_kit.py",
    "src/eval_semantics.py",
    "src/eval_gate.py",
    "src/run_eval_v2.py",
    "src/run_eval_adapter.py",
    "src/run_eval_v2_real.py",
    "src/model_adapters.py",
    "src/eval_truth_independent.py",
    "src/eval_v03_report.py",
    "src/make_contract_v03.py",
    "config/semantic_truth_table_v0.3.json",
    "tests/test_eval_semantics_v03.py",
    "tests/test_eval_gate_c2.py",
]


def sha256_of(rel: str) -> str:
    return hashlib.sha256((ROOT / rel).read_bytes()).hexdigest().upper()


def build() -> dict:
    v01 = json.loads((ROOT / "config" / "eval_contract_frozen.json")
                     .read_text(encoding="utf-8-sig"))
    return {
        "contract": "ZZ-P2-004 任务 B 评测合同 V0.3（评测语义正确性修复）",
        "status": "REVIEW-PENDING",
        "based_on": ["config/eval_contract_frozen.json (V0.1)",
                     "config/eval_contract_v0.2.json (V0.2)"],
        "prepared_on": "2026-12-18",
        "prepared_by": "MiniMax（ZZ-P2-004R2）",
        "reason": "V0.2 单图题把洗牌后的选项文本当作「内容下标 → 显示文本」映射，"
                  "评分又用显示位置与原始内容下标比较，两个坐标系混用导致语义反转。"
                  "V0.3 把语义身份、显示文本、显示位置、候选内容身份与正确答案彻底分离。",
        "questions": v01["questions"],
        "thresholds": v01["thresholds"],
        "thresholds_source": v01["thresholds_source"],
        "unchanged": {
            "questions": "题目种子、场景数、排列数、题目总数、每模型正式调用数全部不变",
            "presentation": "图像、提示文本、选项显示顺序与随机序列与 V0.2 完全一致（已逐变体验证）",
            "thresholds": "五项门槛数值不变，未根据任何模型表现调整",
            "randomization": "选项随机化保留，仍用于检测选项顺序偏置",
        },
        "changes": [
            {"id": "R2-1",
             "change": "新增 src/eval_semantics.py：semantic_id / display_text / display_index / "
                       "content_id / correct_semantic_id 五个概念分离；"
                       "评分与跨排列一致性一律基于 semantic_id。",
             "impact": "不改变题目呈现与阈值；修正评分坐标系。"},
            {"id": "R2-2",
             "change": "所有运行器（eval_kit、run_eval_v2、run_eval_adapter、run_eval_v2_real、"
                       "model_adapters）统一复用 eval_semantics 的匹配与解码实现，"
                       "删除各自实现的 label_of.index(choice) 映射。",
             "impact": "消除重复实现；显示文本到语义身份只有一处实现。"},
            {"id": "R2-3",
             "change": "src/eval_gate.py 的 compute_metrics 改为比较 semantic_id；"
                       "缺少语义身份字段的 V0.2 产物一律 INVALID。",
             "impact": "V0.2 产物不得按 V0.3 口径被静默判分。"},
            {"id": "R2-4",
             "change": "src/eval_gate.py 增加合同状态闸门与 --contract 参数："
                       "status 非 APPROVED 的合同不得作为判定依据。",
             "impact": "V0.3 在 REVIEW-PENDING 期间无法被用于给出通过结论。"},
            {"id": "R2-5",
             "change": "新增 src/eval_truth_independent.py 与 config/semantic_truth_table_v0.3.json："
                       "期望值由独立几何复算与像素交叉验证得出，不复用被测评分器的映射逻辑。",
             "impact": "建立独立真值基准；发现题目歧义时只登记不修改。"},
        ],
        "tool_hashes_sha256": {rel: sha256_of(rel) for rel in REGISTERED},
        "review": {
            "status": "PENDING",
            "reviewer": None,
            "note": "等待独立审查；MiniMax 不得自行批准。",
        },
        "admission": {
            "v02_experiment_admission": "REVOKED（Star 2026-12-18 裁决）",
            "v03_experiment_admission": "NOT-ADMITTED（REVIEW-PENDING）",
            "formal_72_calls": "HOLD",
            "real_remote_calls": "FORBIDDEN（本轮零新增 API 费用）",
            "budget": "30 元原授权不扩大",
        },
        "known_question_defects": [
            {"id": "D-002", "status": "REGISTERED-NOT-FIXED",
             "summary": "multi_keep / multi_cut 共 8 道题存在多个满足题面判据的候选，"
                        "评分器只接受其中一个。"},
            {"id": "D-003", "status": "REGISTERED-NOT-FIXED",
             "summary": "单图题渲染时把选项文本当作图块题注，且与提示中第一个选项相同。"},
            {"id": "D-004", "status": "REGISTERED-NOT-FIXED",
             "summary": "unknown_* 题并非不可判断，而是有确定否定答案；与指标命名不符。"},
            {"id": "D-005", "status": "REGISTERED-NOT-FIXED",
             "summary": "unknown_false_premise 题干要求回答位置，选项集合却不含位置答案。"},
        ],
        "notes": [
            "阈值为先导筛选门槛，不代表统计意义上的产品验收。",
            "未取得专业摄影师盲测，不得宣布专业摄影水平通过。",
            "完美模型与偏置模型仅用于离线验证评分器，不得作为真实模型实验结果。",
        ],
    }


def main() -> int:
    payload = build()
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print("已写入 %s（status=%s，登记 %d 个哈希）"
          % (OUT, payload["status"], len(payload["tool_hashes_sha256"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
