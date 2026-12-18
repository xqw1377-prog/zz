# -*- coding: utf-8 -*-
"""ZZ-P2-005：登记 V0.4.1 的正式批准记录。

为什么生成独立文件而不是直接改写 config/eval_contract_v0.4.1.json：
  V0.4.1 合同登记了 22 个冻结对象的哈希，其中包含 src/eval_gate.py 与
  tests/test_eval_bank_v04.py；这两个冻结对象内部断言「V0.4.1 处于
  REVIEW-PENDING」。若直接改写合同状态，就必须同时改动这两个冻结对象，
  独立验收刚刚确认的 22/22 哈希会全部失效。
  因此冻结原件保持字节不变，批准记录写入独立文件，判定器通过
  --contract 指向批准记录即可放行。

本脚本只登记批准事实，不修改题目、语义真值、指标与五项门槛。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FROZEN = ROOT / "config" / "eval_contract_v0.4.1.json"
OUT = ROOT / "config" / "eval_contract_v0.4.1_approved.json"

APPROVAL = {
    "reviewer": "Star（ChatGPT 独立 Linux 环境验收）",
    "approval_source": "ZZ-P2-005 工单第一节：正式研发裁决",
    "approved_at": "2026-12-18",
    "verified_commit": "153817d",
    "freeze_tag": "ZZ-P2-004R3.1-V0.4.1",
    "verdict": "V0.4.1 APPROVED；D-002～D-008 CLOSED；评测系统继续扩建 STOP",
    "scope_verified": [
        "冻结工具及配置文件哈希 22/22 一致",
        "原始实验产物哈希 3/3 一致",
        "Linux 默认字体渲染成功",
        "Noto Sans CJK SC 实际渲染成功",
        "72 个变体语义验证 72/72",
        "独立真值表核对 0 项异常",
        "完美语义答案正确率 100%",
        "全错语义答案正确率 0%",
        "判定器自检全部通过",
        "无视觉偏置策略通过数 0/8",
        "五项原始验收阈值未改变",
    ],
    "scope_not_verified": [
        "独立环境缺少 pytest，未复跑全部 87 项测试",
        "核心评测链路、字体、冻结哈希与实验结果已完成独立复验",
    ],
    "non_blocking_difference": {
        "item": "重新生成的 report.json 哈希不同",
        "cause": "Windows 使用反斜杠记录文件路径，Linux 使用正斜杠",
        "impact": "两份报告仅存在路径分隔符差异，实验指标完全一致",
        "disposition": "后续运行产物使用独立目录，保留原始冻结证据，不为此再启动整改",
    },
}


def build() -> dict:
    c = json.loads(FROZEN.read_text(encoding="utf-8-sig"))
    c["contract"] = "ZZ-P2-004 任务 B 评测合同 V0.4.1（已批准）"
    c["status"] = "APPROVED"
    c["approval"] = APPROVAL
    c["frozen_original"] = {
        "path": "config/eval_contract_v0.4.1.json",
        "status_in_file": "REVIEW-PENDING",
        "why_unchanged": "该合同登记的 22 个冻结对象包含 src/eval_gate.py 与 "
                         "tests/test_eval_bank_v04.py，二者内部断言合同处于 "
                         "REVIEW-PENDING；直接改写状态会使独立验收确认的哈希全部失效。"
                         "冻结原件保持字节不变，批准事实记录在本文件。",
    }
    adm = dict(c["admission"])
    adm["v041_experiment_admission"] = "APPROVED（作为真真基础视觉能力评测合同）"
    adm["formal_72_calls"] = "HOLD"
    adm["real_remote_calls"] = "HOLD（ZZ-P2-005 不授权新增真实调用）"
    adm["remote_execution_binding"] = "GO（复用既有 GeminiTransport / BudgetGuard / RemoteExecutor）"
    adm["eval_system_expansion"] = "STOP"
    c["admission"] = adm
    c["remote_execution"] = {
        "runner": "src/run_eval_v041.py",
        "binding": "ZZ-P2-005 第二节：复用 GeminiTransport / BudgetGuard / "
                   "RemoteExecutor / C2 真实证据校验 / V0.4.1 题库、统一语义解码器、"
                   "独立语义真值表与判定器；未另建第二套评分器、预算控制器或实验框架",
        "verified_mode": "offline-simulation（--simulate；独立夹具预算守卫、独立价格表、独立账本）",
        "offline_validation_run_dir": "work/eval_runs/v041_sim",
        "real_calls": "HOLD（ZZ-P2-005 不授权新增真实调用；--real 必须显式 --allow-real-calls）",
        "simulated_result_policy": "模拟产物标记 simulated=true 且适配器名含 simulated，"
                                   "由 C2 闸门拒绝，结构上不可能取得正式实验 PASS",
        "protected_dirs": ["work/eval_runs/v04", "work/eval_runs/v03",
                           "work/eval_runs/v2_checkpoint", "work/eval_runs/v2_real",
                           "work/eval_runs/v2_selftest"],
    }
    c["review"] = {
        "status": "APPROVED",
        "reviewer": APPROVAL["reviewer"],
        "note": "批准来源、时间与审查范围见 approval 字段。",
    }
    return c


def main() -> int:
    payload = build()
    OUT.write_bytes(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
    print("已写入 %s（status=%s，冻结对象 %d 个）"
          % (OUT, payload["status"], len(payload["tool_hashes_sha256"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
