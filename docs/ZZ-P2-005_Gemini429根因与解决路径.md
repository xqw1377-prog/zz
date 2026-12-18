# ZZ-P2-005｜Gemini 429 根因分析与解决路径

交付日期：2026-12-18（ZZ-P2-005）
**修订：2026-12-18（ZZ-P2-005R，按 Star 审查意见纠正判断）**
执行：MiniMax（工单 ZZ-P2-005 第 03 节 / ZZ-P2-005R）
范围：仅离线核实。本轮未发起任何真实调用，未更换模型，未创建收费项目，未扩大预算。

---

## 〇、修订说明（ZZ-P2-005R）

本文件初版对部分原因下了「排除」结论，**过于肯定**。Star 审查指出并已确认：

1. Google 官方明确说明 **API 配额按项目计算，同一项目下的不同 API Key 共享相关限制**。因此本地账本只有一次请求，**不能排除项目级配额已被其他 Key 或其他用途耗尽**。
2. 官方弃用页面**尚未公布 `gemini-3.1-pro-preview` 的下线日期**，目前没有充分理由更换模型。
3. 必须排查**密钥所属项目与付费项目是否同一个项目**。

下表为修订后的当前判断：

| 可能原因 | 当前判断 |
|---|---|
| 项目未关联有效计费账户 | **优先排查** |
| 目标模型配额为零 | **优先排查** |
| 项目共享配额耗尽 | **尚未排除** |
| 速率限制 | **尚未排除** |
| 模型已经下线 | 官方未公布下线日期，暂不作为更换模型的理由 |
| 密钥所属项目与付费项目不同 | **需要排查** |

参考：配额按项目计算 — https://aistudio.google.com/docs/rate-limits ；模型弃用信息 — https://aistudio.google.com/docs/deprecations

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

### 1.3 证据缺口（历史事实，已在 ZZ-P2-005R 修复）

当时 `src/gemini_http.py` 的 `MAX_ERROR_CHARS = 300` 在解析之前就截断了正文，截断位置恰好在 `\n* ` 之后——即 Google 错误信息中 `* Quota exceeded for metric: …, limit: N, model: X` 那一行刚开头的位置。

因此 `error.status` 与 `error.details`（`quotaMetric` / `quotaId` / `quotaDimensions` / `quotaValue` / `retryDelay`）**全部未被保存**，无法离线完成最终定性。

**ZZ-P2-005R 已修复该缺陷**：现在先完整读取并解析错误响应，再统一脱敏，提取结构化诊断字段（详见 `docs/ZZ-P2-005R_首次真实联调收口.md`）。历史那一次请求的字段仍然缺失，只能靠控制台侧核实。

---

## 二、可以离线确定的部分

### 2.1 仍然成立的排除项（依据本次响应本身）

| 候选原因 | 判定 | 依据 |
|---|---|---|
| 密钥无效 / 认证失败 | 排除 | 无效密钥返回 400 `API_KEY_INVALID` 或 403 `PERMISSION_DENIED`，本次返回的是 429 配额错误 |
| 网络不可达 / 服务中断 | 排除 | 请求确实到达 Google 并返回结构化 JSON 错误体 |
| 模型不存在 | 排除 | 不存在的模型返回 404 `NOT_FOUND`；本次为 429 |
| 供应商过载 | 排除 | 过载返回 503 `UNAVAILABLE`，本次为 429 |

### 2.2 尚未排除的原因（修订后）

| 候选原因 | 与现有证据的一致性 | 判定所需信息 |
|---|---|---|
| **项目未关联有效计费账户** | 高。错误文案明确要求检查 plan and billing；免费层下 Pro / preview 类模型通常无可用配额 | 项目计费状态、服务层级 |
| **目标模型配额为零（limit: 0）** | 高。首次调用即 429 | `quotaValue` / `limit`、`quotaId` |
| **项目共享配额耗尽** | **尚未排除**。配额按项目计，同项目其他 Key 或其他用途的消耗不在本地账本中 | 项目用量、控制台配额页、该模型的 RPD/RPM 实际值 |
| **速率限制（RPM / TPM）** | **尚未排除**。本次为单次调用、并发 1，但项目级分钟配额可能被同项目其他调用占满 | `quotaId` 是否含 `PerMinute`、`retryDelay`、项目用量 |
| **密钥所属项目与付费项目不同** | **需要排查**。密钥可能属于一个未计费项目，而计费账户挂在另一个项目上 | 密钥所属项目 ID、计费账户关联的项目 |
| 模型权限 / 区域限制 | 中。区域不可用通常返回 400 或 403，但配额维度的 `limit: 0` 也会以 429 呈现 | 控制台模型可用性、项目地区 |
| 模型已下线 | 低。官方未公布下线日期；下线通常返回 404 | 官方弃用页 |

### 2.3 现阶段表述

> **当前证据不足以判定单一根因。** 优先排查方向为「项目未关联有效计费账户」与「该模型在本项目配额为零」；「项目共享配额耗尽」「速率限制」「密钥项目与付费项目不一致」均未排除，需账号持有人在控制台核实。

**在获得完整诊断字段之前，不得据本次证据更换模型、调整预算或重试。**

---

## 三、OWNER-VERIFICATION-REQUIRED 清单

以下项目我无法访问控制台核实，需由 API Key 所属账号持有人确认。**三个官方入口**：

| 入口 | 核查内容 |
|---|---|
| Google AI Studio API Keys — https://aistudio.google.com/apikey | 当前密钥所属项目 |
| Google AI Studio 使用情况 — https://aistudio.google.com/usage | 模型配额、使用情况及服务层级 |
| Google Cloud Billing — https://console.cloud.google.com/billing | 对应项目是否关联有效计费账户 |

**关键：三个页面必须指向同一个 Google Cloud 项目。**

### 3.1 密钥所属项目与付费项目是否一致

- 记录 API Keys 页面显示的项目名称 / 项目 ID。
- 在 Billing 页面确认**同一个项目**已关联有效计费账户（状态 Active、无未结欠款）。
- 若密钥项目与计费项目不是同一个：密钥所在项目仍处于免费层，需由账号持有人决定是否迁移或重新签发密钥（属账号操作，不在本工单授权范围内）。

### 3.2 服务层级与模型访问权限

- AI Studio → Projects / Usage 页，查看该项目 Tier（Free / Tier 1 / Tier 2 / Tier 3）。
- 确认 `gemini-3.1-pro-preview` 在该层级是否可用。

### 3.3 目标模型的具体请求配额与当前用量

- AI Studio → Rate limits（https://aistudio.google.com/rate-limit）：查看该模型 RPM / TPM / RPD 生效值。
- 若显示 0，即为零配额。
- **同时查看项目当前用量**：若 RPD 已被同项目其他调用消耗，即使本地账本只有 1 次请求，也会 429。

### 3.4 429 原始错误中的 quota metric / quota ID / limit 等字段

- 历史那一次请求的字段已丢失，只能在控制台侧查看该次失败请求的完整错误体。
- **下一次探针已可自动保留**：ZZ-P2-005R 修复后，`--probe` 会把 `quotaId` / `quotaMetric` / `quotaValue(limit)` / `quotaDimensions(model)` / `retryDelay` / `ErrorInfo` 完整写入检查点与原始日志（已脱敏）。

判定对照表：

| `quotaId` 含 | `limit` | 结论 | 处理 |
|---|---|---|---|
| `PerMinute` | > 0 | 分钟级速率限制 | 按 `retryDelay` 退避；禁止自动重试，须由 Star 裁决 |
| `PerDay` | > 0 | 每日配额耗尽 | 等待重置或提升层级；须核实项目用量 |
| 任意 | **0** | 该层级对该模型无配额 | 等待无效；需关联计费账户（账号持有人操作） |
| `FreeTier` 字样 | 任意 | 处于免费层 | 关联计费账户后配额大幅提升 |

### 3.5 目标模型当前是否仍具有可用服务

- 官方模型页 / 弃用页确认 `gemini-3.1-pro-preview` 仍存在。
- 官方目前**未公布下线日期**，因此不构成更换模型的理由。

---

## 四、解决路径（按依赖顺序）

### 路径 A：账号侧核实（当前唯一阻塞项）

1. 账号持有人打开上述三个入口，确认指向同一项目，并记录：项目 ID、Tier、计费状态、该模型配额与当前用量。
2. 若确认为免费层 / 零配额：**唯一合规解法是由账号持有人为该项目关联有效计费账户**。这属于账号与计费操作，**不在本工单授权范围内**；我不会代为创建收费项目，也不会扩大预算。
3. 若确认为项目共享配额耗尽：等待重置或由账号持有人调整项目用量；不得自动重试。
4. 若密钥项目与计费项目不一致：由账号持有人决定迁移或重新签发密钥。
5. 关联计费后需重新核验 `config/model_prices.json` 中该模型价格与汇率是否仍然有效（当前核验日期 2026-12-17）。

### 路径 B：一次真实联调探针（需 Star 授权）

- 授权后执行 `python src/run_eval_v041.py --probe --allow-real-calls`：
  - 单次调用、`kind="probe"`、计入总请求上限（剩余 79 → 78），**不占用 72 次正式额度**；
  - 不自动重试；
  - 写出 `work/eval_runs/v041_probe/checkpoint.json`，含完整 429 诊断字段或成功证据。
- 若仍 429：检查点为 `FAILED`，诊断字段可直接定性，正式入口保持拒绝。

### 路径 C：正式实验（检查点通过后，仍需单独授权）

- 检查点 `PASS` 且绑定模型、合同版本、调用证据一致后，`--real` 才允许执行；`--real` 仍需 `--allow-real-calls`。
- 真实运行必须指定独立产物目录，不得覆盖既有运行证据。

---

## 五、本轮明确未做的事

- 未发起任何真实调用（未消耗剩余 79 次请求额度）
- 未更换模型、未创建收费项目、未扩大预算
- 未修改 `work/budget/ledger.jsonl`、`config/budget_authorization.json`、`config/model_prices.json`
- 未把 0.024821 元认定为供应商实际扣费（该金额为保守预算占用）
- 未修改评测题库、评分标准与验收阈值

---

## 六、参考来源

- Google AI Studio《API errors》错误码表：https://aistudio.google.com/docs/api-errors
- Google AI Studio 速率限制（配额按项目计算）：https://aistudio.google.com/docs/rate-limits
- Google AI Studio 速率限制用量页：https://aistudio.google.com/rate-limit
- Google AI Studio 模型弃用信息：https://aistudio.google.com/docs/deprecations
- Google AI Studio API Keys：https://aistudio.google.com/apikey
- Google AI Studio 使用情况：https://aistudio.google.com/usage
- Google Cloud Billing：https://console.cloud.google.com/billing
