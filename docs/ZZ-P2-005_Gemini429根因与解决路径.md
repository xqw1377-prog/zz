# ZZ-P2-005｜Gemini 429 根因分析与解决路径

交付日期：2026-12-18
执行：MiniMax（工单 ZZ-P2-005 第 03 节）
范围：仅离线核实。本轮未发起任何真实调用，未更换模型，未创建收费项目，未扩大预算。

---

## 一、原始证据

### 1.1 唯一一次历史真实请求

来源：`work/budget/ledger.jsonl`（第 2 行 settle）与 `work/eval_runs/v2_checkpoint/checkpoint_report.json`。

| 项目 | 值 |
|---|---|
| 请求 ID | `checkpoint-a1-20261218-152741` |
| 时间 | 2026-12-18T15:27:41 → 15:27:42 |
| 模型 | `gemini-3.1-pro-preview` |
| 类型 | `probe`（非正式实验调用） |
| 输入 / 输出 token 估算 | 649 / 200（1 张合成图） |
| 结果 | `success = false`，`usage_known = false` |
| 结算 | 按保守上限结算 0.024821 元（**不等于供应商实际扣费**） |

### 1.2 错误正文（保存部分，原文照录）

```
HTTP 429：{
  "error": {
    "code": 429,
    "message": "You exceeded your current quota, please check your plan and billing details. For more information on this error, head to: https://aistudio.google.com/docs/rate-limits. To monitor your current usage, head to: https://aistudio.google.com/rate-limit. \n* 
```

### 1.3 关键证据缺口

`src/gemini_http.py` 第 29 行 `MAX_ERROR_CHARS = 300`，第 62 行对错误正文执行 `[:MAX_ERROR_CHARS]` 截断。

后果：

- 正文在 300 字符处被截断，**恰好截在 `\n* ` 之后**——即 Google 错误信息中 `* Quota exceeded for metric: ..., limit: N, model: X` 这一行刚开头、尚未出现的位置。
- `error.status`（应为 `RESOURCE_EXHAUSTED`）、`error.details`（含 `google.rpc.QuotaFailure` 的 `quotaMetric` / `quotaId` / `quotaDimensions` / `quotaValue`，以及 `google.rpc.RetryInfo` 的 `retryDelay`）**全部未被保存**。

因此：**quota metric、quota ID、limit、model、retryDelay 五类判定字段全部缺失**，无法离线完成最终定性。

`gemini_http.py` 属 C3 登记对象，本工单未授权修改，故未改动。

---

## 二、可以离线确定的结论

### 2.1 已排除的原因

| 候选原因 | 判定 | 依据 |
|---|---|---|
| 密钥无效 / 认证失败 | **排除** | 无效密钥返回 400 `API_KEY_INVALID` 或 403 `PERMISSION_DENIED`，本次返回的是 429 配额错误 |
| 网络不可达 / 服务中断 | **排除** | 请求确实到达 Google 并返回结构化 JSON 错误体 |
| 模型不存在 | **基本排除** | 不存在的模型返回 404 `NOT_FOUND`；本次为 429 |
| 速率限制（RPM / TPM 瞬时突发） | **排除** | 该请求是历史第 1 次真实调用，最大并发 1，无重试；首次调用不可能触发分钟级速率限制 |
| 每日配额已耗尽（PerDay 用尽） | **基本排除** | 历史真实请求总数仅 1 次，且即为本次；无历史消耗 |
| 供应商过载 | **排除** | 过载返回 503 `UNAVAILABLE`，本次为 429 |

### 2.2 仍然成立且无法离线区分的原因

| 候选原因 | 与现有证据的一致性 | 判定所需字段 |
|---|---|---|
| **零配额：当前服务层级对该模型配额为 0** | **最高**。首次调用即 429；目标模型为 Pro / preview 类，公开资料显示免费层对这类模型配额为 0，错误形式正是 `limit: 0` 的 429 | `limit`、`quotaId`、`model` |
| **账号计费：项目未关联有效计费账户** | 高。免费层下 Pro / preview 模型不可用；错误文案明确要求检查 plan and billing | 项目计费状态、服务层级 |
| **模型权限：项目未被授予该 preview 模型访问权** | 中。通常表现为 403，但配额维度的 `limit: 0` 也会以 429 呈现 | `quotaDimensions.model`、控制台模型可用性 |
| **区域限制** | 低。免费层不可用地区通常返回 400 `FAILED_PRECONDITION` 或 403，而非 429；但不能完全排除 | 控制台项目地区与服务层级 |
| **目标模型已下线 / 停止服务** | 低。模型下线通常返回 404；本次为 429 | 控制台模型列表 |

### 2.3 最可能根因（假设，非结论）

> **最可能：该项目处于免费层且未关联有效计费账户，导致 `gemini-3.1-pro-preview` 在该项目的可用配额为 0（`limit: 0`），因此第一次调用即返回 429，且等待与重试都不会恢复。**

支持证据：首次调用即失败、并发与重试均为最小、错误文案指向 plan and billing、目标模型属 Pro / preview 类。

**该假设未经证实**，因为判定所需的 `limit` / `quotaId` 字段在错误被保存前已被截断。按工单要求，最终定性必须由账号持有人核实。

---

## 三、OWNER-VERIFICATION-REQUIRED 清单

以下项目我无法访问控制台核实，需由 API Key 所属账号持有人逐项确认。

### 3.1 API Key 所属 Google Cloud 项目

- 入口：Google AI Studio → https://aistudio.google.com/ → 左侧 **API keys**
- 操作：查看该 Key 所在行的 **Project** 列，记录项目名称 / 项目 ID
- 入口（备选）：Google Cloud Console → https://console.cloud.google.com/ → 顶部项目选择器 → **IAM & Admin → Settings**，确认 **Project ID**
- 注意：配额按**项目**计，不按 Key 计；同一项目内新建 Key 不会增加配额

### 3.2 该项目是否实际关联有效计费账户

- 入口：Google Cloud Console → **Billing**（https://console.cloud.google.com/billing）
- 操作：确认该项目已关联 Billing Account，且账户状态为 **Active**（非 Closed / Suspended、无未结欠款）
- 入口（备选）：AI Studio → **Projects** 页，查看该项目 **Tier**（Free / Tier 1 / Tier 2 / Tier 3）
- 判定意义：免费层下 Pro / preview 模型配额通常为 0；关联计费账户后进入付费层级

### 3.3 当前服务层级与模型访问权限

- 入口：AI Studio → **Projects**（项目层级与 Tier）
- 操作：记录该项目当前 Tier，以及目标模型是否在该层级可用列表中

### 3.4 目标模型的具体请求配额

- 入口：AI Studio → **Rate limits**（https://aistudio.google.com/rate-limit）
- 操作：找到 `gemini-3.1-pro-preview`，记录 RPM / TPM / RPD 当前生效值；若显示 0，即为零配额
- 入口（备选）：Cloud Console → **IAM & Admin → Quotas**，筛选服务 **Generative Language API**，查看该模型的配额项与当前用量

### 3.5 429 原始错误中的 quota metric / quota ID / limit 等字段

- 现状：本地保存的错误正文在 300 字符处被截断，字段全部缺失
- 取得方式二选一：
  1. **不改代码**：由账号持有人在 AI Studio / Cloud Console 的用量与错误日志中查看该次失败请求的完整错误体（含 `details[].violations[].quotaId`、`quotaMetric`、`quotaValue`）
  2. **改代码（需 Star 批准）**：把 `src/gemini_http.py` 的 `MAX_ERROR_CHARS` 提升到足以容纳完整错误体，并把 `error.status` 与 `error.details` 原文写入 `raw_responses.jsonl`；此改动属 C3 对象，须先获批准
- 判定对照表：

| `quotaId` 含 | `limit` | 结论 | 处理 |
|---|---|---|---|
| `PerMinute` | > 0 | 分钟级速率限制 | 按 `retryDelay` 退避；但本次为首次调用，可能性极低 |
| `PerDay` | > 0 | 每日配额耗尽 | 等待重置或提升层级；本次无历史消耗，可能性极低 |
| 任意 | **0** | **该层级对该模型无配额** | 等待无效；需关联计费账户或更换有配额的模型 |
| `FreeTier` 字样 | 任意 | 处于免费层 | 关联计费账户后配额大幅提升 |

### 3.6 目标模型当前是否仍具有可用服务

- 入口：AI Studio → **Models** 列表 / https://ai.google.dev/gemini-api/docs/models
- 操作：确认 `gemini-3.1-pro-preview` 仍存在且未标注弃用或下线
- 备注：preview 类模型生命周期较短，需确认未被新版本替换

---

## 四、解决路径（按依赖顺序）

### 路径 A：确认零配额 / 无计费（最可能）

1. 账号持有人完成 3.1～3.4 核实，确认 Tier 与该模型配额。
2. 若确认为免费层零配额：**唯一合规解法是由账号持有人为该项目关联有效计费账户**。
   - 这属于账号与计费操作，**不在本工单授权范围内**；我不会代为创建收费项目，也不会扩大预算。
   - 关联计费后需重新核验 `config/model_prices.json` 中该模型价格与汇率是否仍然有效（当前核验日期 2026-12-17）。
3. 关联计费后，用**一次**探针调用验证通路。该次调用计入总请求上限 80 次（当前剩余 79 次）。

### 路径 B：确认为分钟级或每日速率限制

- 现有证据不支持该分支（首次调用、并发 1、无重试）。
- 若控制台证据推翻本判断：按 `retryDelay` 退避，但**禁止自动重试**（工单硬约束），须由 Star 裁决后手动重跑。

### 路径 C：确认模型已下线或项目无权限

- 不得擅自更换模型（工单明令禁止）。
- 需 Star 裁决：是否更换模型、是否调整预算授权中的 `models_allowed`、是否重新核验价格表。

### 路径 D：补齐错误证据能力（推荐，与 A/B/C 并行）

- 由 Star 批准后修改 `src/gemini_http.py`：解除 300 字符截断，完整保存 `error.status` 与 `error.details`。
- 价值：下一次真实调用若再出现 429，可直接离线定性，不再重复本轮的证据缺口。
- **本轮未执行该修改**（C3 对象，需批准）。

---

## 五、本轮明确未做的事

- 未发起任何真实调用（未消耗剩余 79 次请求额度）
- 未更换模型、未创建收费项目、未扩大预算
- 未修改 `src/gemini_http.py`（C3 对象）
- 未修改 `work/budget/ledger.jsonl`、`config/budget_authorization.json`、`config/model_prices.json`
- 未把 0.024821 元认定为供应商实际扣费（该金额为保守预算占用）

---

## 六、参考来源

- Google AI Studio《API errors》错误码表（429 RESOURCE_EXHAUSTED 的官方定义、402 预付余额耗尽、403 项目受限、400 免费层地区不可用）：https://aistudio.google.com/docs/api-errors
- Google AI Studio 速率限制入口：https://aistudio.google.com/rate-limit
- 错误文案中引用的官方说明页：https://aistudio.google.com/docs/rate-limits

补充说明（第三方资料，仅供定位字段结构，未作为判定依据）：多份公开复现报告指出，Pro / preview 类模型在免费层会返回 `limit: 0` 的 429，且 `retryDelay` 对零配额与每日配额都不具恢复意义；每日配额重置时刻在不同资料中存在「太平洋时间午夜」与「00:00 UTC」两种说法，本轮**未能核实**，若后续涉及每日配额再单独确认。
