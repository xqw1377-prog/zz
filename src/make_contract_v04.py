# -*- coding: utf-8 -*-
"""ZZ-P2-004R3：生成 config/eval_contract_v0.4.json。

状态固定为 REVIEW-PENDING，本脚本不提供任何批准入口：
只有独立审查把状态改为 APPROVED 之后，判定器才会接受 V0.4。
V0.1、V0.2、V0.3 合同文件不被改写。

V0.4 是当前合成评测框架的最后一轮集中整改：
本轮只修复题库有效性（D-002～D-005）与评分真值复核，不扩建评测系统。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "config" / "eval_contract_v0.4.json"
TRUTH_TABLE = "config/semantic_truth_table_v0.4.json"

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
    "src/eval_bank_v04.py",
    "src/eval_truth_v04.py",
    "src/eval_v04_baselines.py",
    "src/eval_v04_report.py",
    "src/make_contract_v04.py",
    "config/semantic_truth_table_v0.3.json",
    "config/semantic_truth_table_v0.4.json",
    "tests/test_eval_semantics_v03.py",
    "tests/test_eval_gate_c2.py",
    "tests/test_eval_bank_v04.py",
]

EVIDENCE = [
    "work/eval_runs/v04/report.json",
    "work/eval_runs/v04/baselines.json",
    "work/eval_runs/v04/property_report.json",
]


def sha256_of(rel: str) -> str:
    return hashlib.sha256((ROOT / rel).read_bytes()).hexdigest().upper()


def build() -> dict:
    v01 = json.loads((ROOT / "config" / "eval_contract_frozen.json")
                     .read_text(encoding="utf-8-sig"))
    baselines = json.loads((ROOT / "work" / "eval_runs" / "v04" / "baselines.json")
                           .read_text(encoding="utf-8-sig"))
    return {
        "contract": "ZZ-P2-004 任务 B 评测合同 V0.4（评测题库有效性修复）",
        "status": "REVIEW-PENDING",
        "based_on": ["config/eval_contract_frozen.json (V0.1)",
                     "config/eval_contract_v0.2.json (V0.2)",
                     "config/eval_contract_v0.3.json (V0.3)"],
        "prepared_on": "2026-12-18",
        "prepared_by": "MiniMax（ZZ-P2-004R3）",
        "reason": "V0.3 的语义映射修复通过独立复核，但题库本身无效："
                  "多候选题答案不唯一（D-002）、单图题注泄露选项（D-003）、"
                  "未知信息题并非真正不可判断（D-004）、"
                  "虚假前提题题干与答案集合不一致（D-005）。"
                  "V0.4 重做题库并加入无视觉对照基线。",
        "questions": {
            "item_seed": 20261218,
            "variants": 3,
            "n_items": 24,
            "expected_formal_calls_per_model": 72,
            "bank_generator": "src/eval_bank_v04.py: build_items / plan / render",
            "bank_plan": "multi_keep 3 / multi_cut 3 / pair 2 / single 4（2 正 2 负）/ "
                         "presence 6（2/2/2）/ premise 6（2/2/2）",
            "item_id_policy": "题号 Q00–Q23 为不透明编号，不向适配器暴露；"
                              "文件名使用 img_<sha256前16位>.jpg",
            "note": "V0.4 不再使用 V0.1 的 n_scene 概念：每道题独立生成场景，"
                    "因此合同不登记 n_scene，判定器也不会校验该字段。",
        },
        "thresholds": v01["thresholds"],
        "thresholds_source": v01["thresholds_source"],
        "truth_table": TRUTH_TABLE,
        "unchanged": {
            "thresholds": "五项门槛数值不变，未根据任何模型表现调整",
            "semantic_scoring": "沿用 V0.3 的 eval_semantics：评分与跨排列一致性一律基于 semantic_id",
            "randomization": "选项随机化保留，仍用于检测选项顺序偏置",
            "scale": "24 道独立题 / 72 个变体不变，未扩大远程调用额度",
            "budget": "新增 API 费用为 0；真实模型调用与 72 次正式实验继续 HOLD",
        },
        "changes": [
            {"id": "R3-1",
             "change": "新增 src/eval_bank_v04.py：候选生成重做。完整保留题恰好一个候选完整保留主体；"
                       "切断题恰好一个候选满足切断条件；全部候选都含主体；"
                       "候选框整数像素且宽高比恒为 3:2（裁切后等比例缩放，不产生拉伸线索）；"
                       "正确答案既非面积最大也非面积最小；答案不唯一时生成阶段立即拒绝该样本。",
             "impact": "修复 D-002；题面直读正确率上限不再受歧义限制。"},
            {"id": "R3-2",
             "change": "单图题渲染不画任何题注带；文件名改为不透明哈希；"
                       "不写入任何图像元数据；提示词与适配器可见字段不含题号、题型或答案线索。",
             "impact": "修复 D-003；选项随机化能力保留在提示中。"},
            {"id": "R3-3",
             "change": "新增 presence 题型，建立 PRESENT / ABSENT / UNKNOWN 三个独立语义状态；"
                       "UNKNOWN 由可见的灰色斜纹遮挡块制造，画面未出现不再等同于现实不存在。",
             "impact": "修复 D-004；固定拒答策略无法获得高分。"},
            {"id": "R3-4",
             "change": "新增 premise 题型，题干、视觉输入与答案集合语义一致，"
                       "同时覆盖前提成立、前提不成立与无法确认三种状态。",
             "impact": "修复 D-005。"},
            {"id": "R3-5",
             "change": "新增 src/eval_v04_baselines.py：8 项无视觉对照策略，"
                       "逐项报告客观正确率、跨排列一致率、未知处理率与最终判定。",
             "impact": "任何无视觉偏置策略通过全部正式门槛时，题库不得进入评审通过状态。"},
            {"id": "R3-6",
             "change": "新增 src/eval_truth_v04.py 与 config/semantic_truth_table_v0.4.json："
                       "期望答案由独立几何复算与渲染像素分析得出，不读取生成器声明状态，"
                       "不调用被测评分器的映射逻辑。",
             "impact": "建立 V0.4 独立真值基准。"},
            {"id": "R3-7",
             "change": "src/eval_gate.py 新增 load_truth_table() / check_against_frozen_truth()："
                       "判定器按冻结真值表重新核对结果中的 correct_semantic_id，"
                       "并检测未知题目身份、重复题目变体与缺失变体；"
                       "compute_metrics(results, truth) 的期望答案取自冻结真值表。",
             "impact": "不得仅依赖结果文件自带的 correct_semantic_id 作为最终真值。"},
            {"id": "R3-8",
             "change": "src/eval_semantics.py 登记 presence / premise 三态语义表；"
                       "V0.3 的 unknown_neutral / unknown_false_premise 条目保留。",
             "impact": "V0.3 历史测试与证据仍可复现。"},
            {"id": "R3-9",
             "change": "新增 src/eval_v04_report.py：72 变体逐项检查、24 题人工复核包、"
                       "多随机种子属性测试（种子 20261218–20261222，正式实验种子单独冻结）。",
             "impact": "题库不变量在多组种子上离线验证。"},
        ],
        "defect_fixes": [
            {"id": "D-002", "status": "FIXED",
             "evidence": "src/eval_bank_v04.py、work/eval_runs/v04/report.json、"
                         "work/eval_runs/v04/property_report.json"},
            {"id": "D-003", "status": "FIXED",
             "evidence": "src/eval_bank_v04.py render()、src/eval_truth_v04.py render_checks()"},
            {"id": "D-004", "status": "FIXED",
             "evidence": "src/eval_bank_v04.py build_presence()、"
                         "config/semantic_truth_table_v0.4.json"},
            {"id": "D-005", "status": "FIXED",
             "evidence": "src/eval_bank_v04.py build_premise()、"
                         "config/semantic_truth_table_v0.4.json"},
        ],
        "no_visual_baseline": {
            "n_policies": len(baselines["baselines"]),
            "any_baseline_passes_all": baselines["any_baseline_passes_all"],
            "max_content_accuracy": max(b["metrics"]["content_accuracy"]
                                        for b in baselines["baselines"]),
            "policy": "任何无视觉偏置策略通过全部正式门槛时，题库不得进入评审通过状态。",
        },
        "property_testing": {
            "seeds": [20261218, 20261219, 20261220, 20261221, 20261222],
            "formal_seed": 20261218,
            "note": "正式实验种子单独冻结为 20261218；其余种子仅用于离线属性测试。",
        },
        "remote_execution": {
            "runner": "NOT-BOUND",
            "note": "本轮不新建远程运行器；远程执行路径在准入批准后再绑定。"
                    "真实模型调用与 72 次正式实验继续 HOLD。",
        },
        "tool_hashes_sha256": {rel: sha256_of(rel) for rel in REGISTERED},
        "evidence_hashes_sha256": {rel: sha256_of(rel) for rel in EVIDENCE},
        "review": {
            "status": "PENDING",
            "reviewer": None,
            "note": "等待独立审查；MiniMax 不得自行批准。",
        },
        "admission": {
            "v02_experiment_admission": "REVOKED（Star 2026-12-18 裁决）",
            "v03_experiment_admission": "REJECTED（Star 2026-12-18 裁决）",
            "v03_semantic_mapping_fix": "PASS（Star 2026-12-18 裁决）",
            "v04_experiment_admission": "NOT-ADMITTED（REVIEW-PENDING）",
            "formal_72_calls": "HOLD",
            "real_remote_calls": "FORBIDDEN（本轮零新增 API 费用）",
            "budget": "30 元原授权不扩大",
        },
        "gemini_429": {
            "ledger": "保持现有账本，不清空、不重试、不替换模型",
            "historical_requests": 1,
            "conservative_budget_hold_cny": 0.024821,
            "note": "该金额为保守预算占用，不得认定为供应商实际扣费；"
                    "账号计费状态与具体模型配额仍须另行核实。",
        },
        "notes": [
            "阈值为先导筛选门槛，不代表统计意义上的产品验收。",
            "未取得专业摄影师盲测，不得宣布专业摄影水平通过。",
            "完美模型与偏置模型仅用于离线验证评分器，不得作为真实模型实验结果。",
            "V0.4 是当前合成评测框架的最后一轮集中整改；"
            "除非发现新的实质性错误，不再扩建评测系统。",
        ],
    }


def main() -> int:
    if OUT.exists():
        print("保留历史合同原件，不覆盖：%s" % OUT)
        print("V0.4 已被 V0.4.1 取代；如需新合同请运行 src/make_contract_v04_1.py")
        return 0
    payload = build()
    OUT.write_bytes(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
    print("已写入 %s（status=%s，登记 %d 个工具哈希 + %d 个证据哈希）"
          % (OUT, payload["status"], len(payload["tool_hashes_sha256"]),
             len(payload["evidence_hashes_sha256"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
