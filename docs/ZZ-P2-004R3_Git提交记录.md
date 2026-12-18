# ZZ-P2-004R3 · Git 提交记录与交付清单

- 分支：`master`
- 基线提交（冻结）：`9f1c52f` — ZZ-P2-004R2 V0.3（状态 REVIEW-PENDING，实验准入 REJECTED）
- 本轮提交：`2af60514a8171ece90f1200219c14b41b639f4af`（2026-12-18 17:10:10 +0800）
- 提交标题：`ZZ-P2-004R3: 评测题库有效性修复 V0.4（状态 REVIEW-PENDING）`
- 变更规模：75 个文件，6446 行新增，35 行删除

---

## 一、提交内容

### 新增源码

| 文件 | 作用 |
|---|---|
| `src/eval_bank_v04.py` | V0.4 题库：候选生成、三态题型、排列、不透明文件名、渲染 |
| `src/eval_truth_v04.py` | 独立语义真值表（独立几何 + 渲染像素分析 + 泄露检查） |
| `src/eval_v04_baselines.py` | 8 项无视觉对照基线 |
| `src/eval_v04_report.py` | 72 变体验证报告、24 题复核包、多随机种子属性测试 |
| `src/make_contract_v04.py` | 生成 V0.4 合同与哈希清单 |

### 修改源码

| 文件 | 改动 |
|---|---|
| `src/eval_semantics.py` | 登记 `presence` / `premise` 三态语义表；V0.3 条目保留 |
| `src/eval_gate.py` | 新增 `load_truth_table()` / `check_against_frozen_truth()`；`compute_metrics(results, truth)`；`UNKNOWN_KINDS` 扩展；自检指向 V0.4 |
| `src/run_eval_v2.py` | 自检指向 V0.4（V0.3 哈希按预期失效） |
| `src/run_eval_v2_real.py` | 自检指向 V0.4（V0.3 哈希按预期失效） |

### 新增配置与测试

- `config/eval_contract_v0.4.json`（status = `REVIEW-PENDING`，20 个工具哈希 + 3 个证据哈希）
- `config/semantic_truth_table_v0.4.json`（24 行）
- `tests/test_eval_bank_v04.py`（25 项）

### 新增交付文档

- `docs/ZZ-P2-004R3_缺陷修复说明.md`
- `docs/ZZ-P2-004R3_72变体逐项验证报告.md`
- `docs/ZZ-P2-004R3_无视觉基线对照.md`
- `docs/ZZ-P2-004R3_多随机种子属性测试报告.md`
- `docs/ZZ-P2-004R3_全量回归结果.md`
- `docs/ZZ-P2-004R3_24题人工复核清单.md`（由 `--review-pack` 生成）

### 新增证据产物

- `work/eval_runs/v04/report.json`（72 变体逐项检查）
- `work/eval_runs/v04/baselines.json`（8 项无视觉基线）
- `work/eval_runs/v04/property_report.json`（5 个种子的属性测试）
- `work/eval_runs/v04/review_contact_sheet.jpg`（24 题复核拼图）
- `work/eval_runs/v04/review/`（24 题变体 0 渲染图）
- `work/eval_runs/v04/render_check/`（24 题渲染检查图）

可重新生成的离线渲染图（`work/eval_runs/v04/stubs/`、`baselines/`、`property/`）已加入 `.gitignore`，与 V0.3 的既有做法一致。

### 未提交

- `work/explore_m4/` 保持未提交（沿用 R2 的处置）。

---

## 二、工单交付物对照

| 工单 10 节交付物 | 位置 |
|---|---|
| V0.4 合同与哈希清单 | `config/eval_contract_v0.4.json` |
| 全部题目及语义真值 | `config/semantic_truth_table_v0.4.json` |
| 24 题人工复核拼图 | `docs/ZZ-P2-004R3_24题人工复核清单.md` + `work/eval_runs/v04/review_contact_sheet.jpg` |
| 72 变体逐项验证结果 | `work/eval_runs/v04/report.json` + `docs/ZZ-P2-004R3_72变体逐项验证报告.md` |
| 无视觉基线对照结果 | `work/eval_runs/v04/baselines.json` + `docs/ZZ-P2-004R3_无视觉基线对照.md` |
| 多随机种子属性测试报告 | `work/eval_runs/v04/property_report.json` + `docs/ZZ-P2-004R3_多随机种子属性测试报告.md` |
| 全量回归结果 | `docs/ZZ-P2-004R3_全量回归结果.md` |
| 缺陷修复说明 | `docs/ZZ-P2-004R3_缺陷修复说明.md` |
| Git 提交记录 | 本文件 |

---

## 三、复现命令

```powershell
.\.venv\Scripts\python.exe src\eval_truth_v04.py --write
.\.venv\Scripts\python.exe src\eval_truth_v04.py --verify
.\.venv\Scripts\python.exe src\eval_v04_baselines.py --report
.\.venv\Scripts\python.exe src\eval_v04_report.py --report
.\.venv\Scripts\python.exe src\eval_v04_report.py --review-pack
.\.venv\Scripts\python.exe src\eval_v04_report.py --property
.\.venv\Scripts\python.exe src\make_contract_v04.py
.\.venv\Scripts\python.exe -m pytest -q --ignore=models --ignore=.venv
```

注意：`make_contract_v04.py` 会重新登记哈希，必须在任何被登记文件改动之后重新运行。

---

## 四、停止声明

本轮交付完成，立即停止，等待独立验收。

- V0.4 合同状态：`REVIEW-PENDING`，**未自行批准**。
- 真实模型调用：0 次；72 次正式实验：HOLD；新增 API 费用：0 元。
- 未开发 APP，未增加无关模块。
