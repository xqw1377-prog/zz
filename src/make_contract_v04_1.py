# -*- coding: utf-8 -*-
"""ZZ-P2-004R3.1：生成 config/eval_contract_v0.4.1.json。

只做两件事：
  D-007 跨平台字体兼容；
  D-008 冻结哈希跨环境一致（以 Git 可复现字节为冻结依据，统一 LF）。

不修改题目内容与配比、不修改语义真值、不修改五项阈值、不新增评测维度。
题目、阈值与真值表字段直接沿用 V0.4 合同，不在本脚本内重新定义。

状态固定为 REVIEW-PENDING，本脚本不提供任何批准入口。
V0.1、V0.2、V0.3、V0.4 合同文件不被改写。
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "config" / "eval_contract_v0.4.1.json"
V04 = ROOT / "config" / "eval_contract_v0.4.json"

REGISTERED = [
    ".gitattributes",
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
    "src/make_contract_v04_1.py",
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

EOL_POLICY = {
    "frozen_basis": "Git 可复现字节（工作区字节 == Git blob 字节）",
    "line_ending": "LF",
    "enforced_by": ".gitattributes",
    "rules": [
        "/.gitattributes text eol=lf",
        "/src/*.py text eol=lf",
        "/tests/*.py text eol=lf",
        "/config/semantic_truth_table_v0.3.json text eol=lf",
        "/config/semantic_truth_table_v0.4.json text eol=lf",
        "/config/eval_contract_v0.4.1.json text eol=lf",
        "/work/eval_runs/v04/*.json text eol=lf",
    ],
    "historical_contracts": "V0.1 / V0.2 / V0.3 / V0.4 合同原件不在 .gitattributes 范围内，"
                            "保持原样不改写，其登记哈希作为历史记录保留。",
    "note": "冻结依据不再是开发者本地工作区的换行格式；"
            "任何平台全新检出后，冻结文件哈希都必须与本合同一致。",
}


def sha256_of(rel: str) -> str:
    return hashlib.sha256((ROOT / rel).read_bytes()).hexdigest().upper()


def guard_lf(rels: list) -> None:
    """冻结对象必须全部为 LF；发现 CRLF 直接失败，不得带病生成合同。"""
    bad = [rel for rel in rels if b"\r\n" in (ROOT / rel).read_bytes()]
    if bad:
        raise SystemExit("以下冻结对象仍含 CRLF，换行规范未落实：%s" % "、".join(bad))


def reconcile(v04: dict) -> list:
    """保留 V0.4 登记的历史哈希，并说明与 V0.4.1 的差异来源。"""
    rows = []
    old = v04.get("tool_hashes_sha256") or {}
    for rel, exp in old.items():
        p = ROOT / rel
        if not p.exists():
            rows.append({"file": rel, "v04_registered": exp, "v041_registered": None,
                         "v04_matches": "missing"})
            continue
        data = p.read_bytes()
        lf = data.replace(b"\r\n", b"\n")
        crlf = lf.replace(b"\n", b"\r\n")
        h_lf = hashlib.sha256(lf).hexdigest().upper()
        h_crlf = hashlib.sha256(crlf).hexdigest().upper()
        if exp.upper() == h_lf:
            how = "lf"
        elif exp.upper() == h_crlf:
            how = "crlf"
        else:
            how = "content-changed"
        rows.append({"file": rel, "v04_registered": exp,
                     "v041_registered": sha256_of(rel), "v04_matches": how})
    return rows


def build() -> dict:
    v04 = json.loads(V04.read_text(encoding="utf-8-sig"))
    return {
        "contract": "ZZ-P2-004 任务 B 评测合同 V0.4.1（跨环境一致性收口）",
        "status": "REVIEW-PENDING",
        "based_on": list(v04["based_on"]) + ["config/eval_contract_v0.4.json (V0.4)"],
        "prepared_on": "2026-12-18",
        "prepared_by": "MiniMax（ZZ-P2-004R3.1）",
        "reason": "V0.4 的题库与语义评分设计通过独立复核，但存在两个跨环境工程缺陷："
                  "字体选择依赖 Windows 字体（D-007）；"
                  "冻结合同登记的是开发者本地工作区的 CRLF 字节，"
                  "其他环境检出同一 Git 提交会被判 INVALID（D-008）。",
        "questions": v04["questions"],
        "thresholds": v04["thresholds"],
        "thresholds_source": v04["thresholds_source"],
        "truth_table": v04["truth_table"],
        "unchanged": {
            "questions": "题目内容与配比不变：24 道独立题 / 72 个变体，种子 20261218",
            "semantic_truth": "语义真值不变；仅换行格式由 CRLF 规范为 LF",
            "thresholds": "五项门槛数值不变，未根据任何模型表现调整",
            "semantic_scoring": "沿用 V0.3/V0.4：评分与跨排列一致性一律基于 semantic_id",
            "evaluation_dimensions": "不新增评测维度",
            "budget": "新增 API 费用为 0；真实模型调用与 72 次正式实验继续 HOLD",
        },
        "changes": [
            {"id": "R3.1-1",
             "change": "src/eval_bank_v04.py 的字体选择改为跨平台：保留已验证的 Windows 中文字体，"
                       "新增 Linux Noto Sans CJK SC、思源黑体、文泉驿、Droid Sans Fallback "
                       "与 macOS 苹方等候选；可用性改用实际字形渲染结果判定"
                       "（「左」「右」必须渲染出不同字形且非空白）；"
                       "支持用环境变量 ZH_EVAL_FONT 显式指定字体；"
                       "找不到可用中文字体时直接抛错，禁止静默回退到无中文字形的默认字体。",
             "impact": "修复 D-007；题注不可读时不再生成无效题目。"},
            {"id": "R3.1-2",
             "change": "新增 .gitattributes：冻结范围文件统一 text eol=lf；"
                       "所有产物改用 write_bytes 写 LF；"
                       "src/eval_gate.py 新增 eol_variants_sha256 / check_freeze_eol_only / "
                       "files_with_crlf，用于证明历史合同哈希差异仅来自换行格式；"
                       "本合同的冻结依据为 Git 可复现字节。",
             "impact": "修复 D-008；任何平台全新检出后冻结哈希一致。"},
            {"id": "R3.1-3",
             "change": "src/make_contract_v04.py 改为拒绝覆盖已存在的 V0.4 合同，"
                       "历史合同原件与历史哈希记录得以保留。",
             "impact": "防止历史记录被静默改写。"},
        ],
        "eol_policy": EOL_POLICY,
        "v04_hash_reconciliation": reconcile(v04),
        "no_visual_baseline": v04["no_visual_baseline"],
        "property_testing": v04["property_testing"],
        "remote_execution": v04["remote_execution"],
        "tool_hashes_sha256": {rel: sha256_of(rel) for rel in REGISTERED},
        "evidence_hashes_sha256": {rel: sha256_of(rel) for rel in EVIDENCE},
        "review": {
            "status": "PENDING",
            "reviewer": None,
            "note": "等待独立审查；MiniMax 不得自行批准。",
        },
        "admission": {
            "v02_experiment_admission": v04["admission"]["v02_experiment_admission"],
            "v03_experiment_admission": v04["admission"]["v03_experiment_admission"],
            "v03_semantic_mapping_fix": v04["admission"]["v03_semantic_mapping_fix"],
            "v04_bank_and_scoring_design": "APPROVED（Star 2026-12-18 裁决）",
            "v04_cross_environment_engineering": "NOT-APPROVED（Star 2026-12-18 裁决）",
            "v041_experiment_admission": "NOT-ADMITTED（REVIEW-PENDING）",
            "formal_72_calls": "HOLD",
            "real_remote_calls": "FORBIDDEN（本轮零新增 API 费用）",
            "budget": "30 元原授权不扩大",
        },
        "gemini_429": v04["gemini_429"],
        "notes": [
            "阈值为先导筛选门槛，不代表统计意义上的产品验收。",
            "未取得专业摄影师盲测，不得宣布专业摄影水平通过。",
            "完美模型与偏置模型仅用于离线验证评分器，不得作为真实模型实验结果。",
            "V0.4.1 只做跨环境一致性收口；评测基础设施不再扩建。",
        ],
    }


def main() -> int:
    guard_lf(REGISTERED + EVIDENCE)
    payload = build()
    OUT.write_bytes(json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
    print("已写入 %s（status=%s，登记 %d 个工具哈希 + %d 个证据哈希）"
          % (OUT, payload["status"], len(payload["tool_hashes_sha256"]),
             len(payload["evidence_hashes_sha256"])))
    how = {}
    for row in payload["v04_hash_reconciliation"]:
        how[row["v04_matches"]] = how.get(row["v04_matches"], 0) + 1
    print("V0.4 历史哈希对账：%s" % json.dumps(how, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
