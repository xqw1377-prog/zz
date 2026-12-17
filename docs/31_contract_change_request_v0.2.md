# 冻结合同变更申请 V0.2（已全部批准并实施）

## 审查结论（Star，2026-12-17）

| 编号 | 裁决 |
| --- | --- |
| C1 执行路径改为 `src/run_eval_v2.py` | **批准** |
| C2 判定器自动拒绝模拟 / stub / dry-run / 缺真实调用证据的结果 | **批准并实施**（工单 ZZ-P2-004R1 · CHECKPOINT 第 3 条） |
| C3 冻结对象增加三个新文件哈希 | **批准** |
| C4 停止条件对齐 R1 额度 | **批准** |
| C5 冻结对象再增加 `src/gemini_http.py`、`src/run_eval_v2_real.py` | **批准**（2026-12-17T21:47:38+08:00） |

**当前生效规则**：题目、指标、评分方法与五项门槛以 V0.1（`config/eval_contract_frozen.json`）为准，该文件未被修改；
执行路径按 C1 使用 `src/run_eval_v2.py`；停止条件按 C4 使用 30 元 / 72 次正式调用 / 80 次总请求 / 并发 1 / 仅 `gemini-3.1-pro-preview`；
冻结校验对象按 C3、C5 增加 `src/run_eval_v2.py`、`src/budget_guard.py`、`src/remote_executor.py`、`src/gemini_http.py`、`src/run_eval_v2_real.py`，按 C2 增加 `src/eval_gate.py`。

## C2 实施说明

实现位置：`src/eval_gate.py` 的 `check_real_evidence()`，在题目参数校验之后、指标计算之前执行；任何一项不满足即判 INVALID。

证据链要求：

1. 运行元数据必须显式声明为真实远程调用：`run_meta.simulated` 与 `run_meta.dry_run` 必须显式为 `false`（缺失一律按不可信处理）；适配器名不得含 simulated / stub / mock / fake / offline / dry；`adapter_info.remote` 必须为 `true`。
2. 每条结果必须带唯一 `request_id` 与结算状态（`actual` / `unknown`）；按实际 usage 结算的必须带 `usage` 与大于 0 的 `cost_cny`。
3. 预算账本必须为每条 `request_id` 留下预留与结算记录，且模型与运行模型一致；按保守上限结算的，账本必须记录 `usage_known=false` 与结算原因。
4. `run_meta.n_calls` 必须等于结果条数。

反例测试：`tests/test_eval_gate_c2.py`，21 项，全部通过。判定器自检由 10 项增至 17 项，全部通过。

### 顺带修复的既有缺陷

自检夹具按题型首字母生成 `item_id`，`multi_keep`/`multi_cut` 与 `unknown_neutral`/`unknown_false_premise` 撞号，
72 条结果只有 16 个 `item_id`、48 个 `request_id`。旧判定器不查证据，该缺陷一直被掩盖；
C2 的重复 `request_id` 规则将其暴露，现已改为按题型独立前缀。

真实评测题目不受影响：已核验 24 个 `item_id`、72 个 `request_id` 全部唯一。

该修复只改自检夹具，不改变题目、指标、评分方法与五项门槛。

## 1. 为什么需要变更

工单要求「禁止未经预算控制器直接调用远程模型」。原 `src/run_eval_adapter.py` 直接调用适配器，预算控制器不在请求路径上。
因此新增 `src/run_eval_v2.py`：每次远程调用都经过「预留 → 传输 → 结算」。

## 2. 变更内容

| 编号 | 变更 | 影响 |
| --- | --- | --- |
| C1 | 正式实验的执行路径改为 `src/run_eval_v2.py` | 不改变题目、指标、评分与阈值 |
| C2 | 判定器自动拒绝 simulated / stub / dry-run 及缺真实调用证据的结果 | 判定逻辑变更，已批准实施；不改变题目、指标、评分与阈值 |
| C3 | 冻结对象清单增加 `src/run_eval_v2.py`、`src/budget_guard.py`、`src/remote_executor.py` 的哈希 | 仅增加校验对象 |
| C4 | 停止条件的额度口径对齐 R1：30 元硬上限、72 次正式调用、80 次总请求、并发 1、仅 `gemini-3.1-pro-preview`；删除 V0.1 中 216 次 / 240 次 / 300 元等旧口径 | 仅收紧停止条件 |
| C5 | 冻结对象清单再增加 `src/gemini_http.py`、`src/run_eval_v2_real.py` | 仅增加校验对象 |

## 3. 不变的部分

题目种子、场景数、排列数、题目总数、每模型正式调用数、指标、评分方法、五项门槛——全部不变。

停止条件在 C4 中收紧。V0.1 的停止条件仍写「三个模型合计 216 次」「总请求 240 次」「第一批上限 300 元」，
而 `config/budget_authorization.json` 与 `src/budget_guard.py` 实际执行 30 元 / 72 次 / 80 次 / 并发 1。
执行时预算控制器更严格、会先停止，因此当前没有超支风险；此处仅为消除文档口径冲突。

## 4. 合同文件

- `config/eval_contract_frozen.json`（V0.1）：题目、指标、评分方法与五项门槛的来源，**未被修改**。
- `config/eval_contract_v0.2.json`（V0.2）：C1–C5 已全部批准并实施。
