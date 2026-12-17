# 冻结合同变更申请 V0.2（已部分批准）

## 审查结论（Star，2026-12-17）

| 编号 | 裁决 |
| --- | --- |
| C1 执行路径改为 `src/run_eval_v2.py` | **批准** |
| C2 模拟运行一律 INVALID | **未批准，单独再议** |
| C3 冻结对象增加三个新文件哈希 | **批准** |
| C4 停止条件对齐 R1 额度 | **批准** |
| C5 冻结对象再增加 `src/gemini_http.py`、`src/run_eval_v2_real.py` | **批准**（2026-12-17T21:47:38+08:00） |

**当前生效规则**：题目、指标、评分方法与五项门槛以 V0.1（`config/eval_contract_frozen.json`）为准；
执行路径按 C1 使用 `src/run_eval_v2.py`；停止条件按 C4 使用 30 元 / 72 次正式调用 / 80 次总请求 / 并发 1 / 仅 `gemini-3.1-pro-preview`；
冻结校验对象按 C3 增加 `src/run_eval_v2.py`、`src/budget_guard.py`、`src/remote_executor.py`，按 C5 再增加 `src/gemini_http.py`、`src/run_eval_v2_real.py`。

**C2 未批准期间的临时控制**：不修改 `src/eval_gate.py`。模拟运行不得参与门槛判定；
任何结果提交前必须人工核对 `run_meta.simulated` 为 `false`，并在报告中写明。

## 原始申请

状态：**草案，未生效。** 当前生效合同仍是 `config/eval_contract_frozen.json`（V0.1）。

## 1. 为什么需要变更

工单要求「禁止未经预算控制器直接调用远程模型」。原 `src/run_eval_adapter.py` 直接调用适配器，预算控制器不在请求路径上。
因此新增 `src/run_eval_v2.py`：每次远程调用都经过「预留 → 传输 → 结算」。

**本轮未修改任何冻结对象**（`src/eval_kit.py`、`src/run_eval_adapter.py` 哈希未变，自检已验证）。

## 2. 变更内容

| 编号 | 变更 | 影响 |
| --- | --- | --- |
| C1 | 正式实验的执行路径改为 `src/run_eval_v2.py` | 不改变题目、指标、评分与阈值 |
| C2 | 新增判定规则：`run_meta.simulated=true` 的运行一律 INVALID | 属于判定逻辑变更，需审查；本轮未修改 `src/eval_gate.py` |
| C3 | 冻结对象清单增加 `src/run_eval_v2.py`、`src/budget_guard.py`、`src/remote_executor.py` 的哈希 | 仅增加校验对象 |
| C4 | 停止条件的额度口径对齐 R1：30 元硬上限、72 次正式调用、80 次总请求、并发 1、仅 `gemini-3.1-pro-preview`；删除 V0.1 中 216 次 / 240 次 / 300 元等旧口径 | 仅收紧停止条件，不改变题目、指标、评分与阈值 |

## 3. 不变的部分

题目种子、场景数、排列数、题目总数、每模型正式调用数、指标、评分方法、五项门槛——全部不变。

停止条件在 C4 中收紧。V0.1 的停止条件仍写「三个模型合计 216 次」「总请求 240 次」「第一批上限 300 元」，
而 `config/budget_authorization.json` 与 `src/budget_guard.py` 实际执行 30 元 / 72 次 / 80 次 / 并发 1。
执行时预算控制器更严格、会先停止，因此当前没有超支风险；此处仅为消除文档口径冲突。

## 4. 草案文件

`config/eval_contract_v0.2.json`（未生效）。

## 5. 请求审查

~~请审查 C1–C4。~~ 已于 2026-12-17 由 Star 审查：C1、C3、C4 批准，C2 单独再议。

C2 生效需要修改 `src/eval_gate.py`，属于冻结对象变更，需单独批准后才会动手。
