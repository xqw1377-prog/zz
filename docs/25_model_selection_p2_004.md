# ZZ-P2-004 任务 A：强模型选型与授权报告

核查日期：2026-12-17。**本轮为离线核查：未调用任何模型 API，未产生任何费用，未上传任何图片。**

## 0. 结论摘要

1. **三个 P0 供应商中，只有 Google 一家在本轮完成了全部核验**（型号、价格、视觉输入能力、图片计费规则、数据条款）。
2. **阿里云百炼（Qwen）**：视觉理解模型名称与 OpenAI 兼容接入方式已核验；**价格未核验**（价格信息需登录控制台）。
3. **OpenAI**：官网已确认存在 GPT-6.2 Astra / GPT-6.3 Astra / GPT-6.1 等型号；但**开发者文档在本环境持续返回 403**，价格与视觉输入细节未核实。
4. **关键隐私结论**：Gemini 条款把免费层（Unpaid Services）与付费层（Paid Services）分开。免费层原文要求 `Do not submit sensitive, confidential, or personal information to the Unpaid Services.`，且内容会被用于改进产品并可能由人工审阅；付费层不使用提示（含图片）与响应改进产品。**因此任何含真人照片的实验必须走付费层，并且仍需人物授权。**
5. **费用结论**：按冻结合同的 72 次调用估算，单模型一次完整实验约 **¥0.52–¥2.79**；三个模型合计约 **¥5–¥9**，远低于第一批上限 ¥300。**预算不是瓶颈，授权与条款才是。**
6. **任务 B 不涉及真人照片**：评测题目使用合成场景图，因此基础视觉能力门槛实验不触发真人照片授权问题。这是本轮协议设计的一个直接收益。

## 1. 核查方法

- 只读取官方公开页面：`ai.google.dev`（价格、模型规格、图片理解、条款）、`help.aliyun.com`（模型大全与视觉理解文档）、`openai.com`（官网型号与价格页）。
- 不使用聚合站转述；凡未读到原文的，一律标注 `UNVERIFIED`。
- 价格写入 `config/model_prices.json`，每条带来源 URL 与核验日期；预算控制器对无来源、无日期、已过期、缺汇率的条目一律拒绝记账。
- 费用估算脚本：`src/diagnostics/estimate_run_cost.py`（离线计算）。

## 2. 逐供应商核验

### 2.1 Google Gemini（已核验）

来源：`https://ai.google.dev/gemini-api/docs/pricing`、`https://ai.google.dev/gemini-api/docs/models/gemini-4-carbon`、`https://ai.google.dev/gemini-api/docs/image-understanding`、`https://ai.google.dev/gemini-api/terms`（均为 2026-12-17 读取）。

| 型号 | 输入价（每百万 token） | 输出价（每百万 token） | 免费层 | 备注 |
| --- | --- | --- | --- | --- |
| `gemini-4-carbon` | $4.00 | $20.00 | 不可用 | 官方描述为最强推理模型；输出价含 thinking tokens |
| `gemini-4-neon` | $3.00 | $15.00 | 不可用 | 输出价含 thinking tokens |
| `gemini-4-hydrogen` | $1.50 | $7.50 | 可用 | — |
| `gemini-3.1-pro-preview` | $2.00（提示 ≤200k）/ $4.00（>200k） | $12.00 / $18.00 | 不可用 | 官方描述为「3rd generation Pro model, built for multimodal understanding」 |
| `gemini-3.8-flash` | $0.75（至 2026-12-31） | $3.75（至 2026-12-31） | 可用 | 2027-01-01 起为 $1.50 / $7.50 |

视觉输入能力（`gemini-4-carbon` 型号页原文）：输入支持 `Text, Image, Video, Audio, and Documents`，输出为 Text；上下文窗口 1,048,576 token；最大输出 65,536（默认同步）。

图片计费（图片理解文档原文）：`258 tokens if both dimensions <= 384 pixels. Larger images are tiled into 768x768 pixel tiles, each costing 258 tokens.`；单请求最多 3,600 张图片；`media_resolution` 参数控制每张图的最大 token 分配。

数据条款（条款页原文要点）：

- 免费层（Unpaid Services）：Google 使用提交内容与响应来提供、改进和开发产品与技术；`human reviewers may read, annotate, and process your API input and output`；并明确 `Do not submit sensitive, confidential, or personal information to the Unpaid Services.`
- 付费层（Paid Services）：`Google doesn't use your prompts (including associated system instructions, cached content, and files such as images, videos, or documents) or responses to improve our products`；但会为检测违规而在有限时间内记录提示与响应。
- 其他限制：`You may not use the Services to develop models that compete with the Services`；面向 EEA/瑞士/英国用户提供 API 客户端时只能使用付费服务。

### 2.2 阿里云百炼 Qwen（部分核验）

来源：`https://help.aliyun.com/zh/model-studio/models`、`https://help.aliyun.com/zh/model-studio/vision`（2026-12-17 读取）。

- 模型大全把 `qwen4-max`（复杂推理与编程）与 `qwen3.7-plus`（性能、速度与成本均衡）列入「视觉理解」类别。
- 视觉理解文档示例使用 OpenAI 兼容端点（`compatible-mode/v1`）与 `model="qwen4-max"`，支持单图或多图输入。
- **价格未核验**：模型大全页面未给出单价明细，价格位于需登录的模型详情页。`UNVERIFIED`。
- 数据与隐私条款：**未核验**。

### 2.3 OpenAI（部分核验）

- `openai.com` 页面已确认存在 `GPT-6.3 Astra`、`GPT-6.2 Astra`、`GPT-6.2 Sol`、`GPT-6.1` 等型号名称。
- 价格页（`openai.com/business/pricing`）内嵌数据中读到 `Input: $8.00 / 1M tokens`、`Cached input: $0.40 / 1M tokens`、`Output: $40.00 / 1M tokens` 等数值，**但模型名与价格的对应关系未能可靠解析**，因此不写入价格表。`UNVERIFIED`。
- `developers.openai.com` 与 `platform.openai.com` 在本环境返回 403 / 反爬拦截，**视觉输入能力、速率限制、图像计费均未核实**。
- 数据条款：仅从搜索摘要看到「自 2023 年 3 月 1 日起 API 数据默认不用于训练」「滥用监测日志最长保留 30 天」「零数据保留需申请」，**属二手线索，未核验**。

### 2.4 Anthropic Claude / MiniMax（P1，未核验）

本轮抓取只得到导航内容或与视觉无关的计费表，**未核实其视觉输入能力、价格与数据条款**。按工单优先级为 P1，本轮不纳入实验组合。

## 3. 费用估算（按冻结合同 72 次调用）

估算口径：`n_scene=4`、`variants=3`、每场景 6 题，共 72 次调用；图片 token 按 768×768 切片规则计算；提示文本按每调用 100 token 保守估计；输出按 200 token 上限。

| 型号 | 估算费用（人民币） |
| --- | --- |
| `gemini-3.8-flash` | ¥0.52 |
| `gemini-3.1-pro-preview` | ¥1.59 |
| `gemini-4-neon` | ¥2.09 |
| `gemini-4-carbon` | ¥2.79 |

三个模型合计约 **¥5–¥9**，即使考虑重试与探针，也远低于第一批上限 ¥300。

**估算的已知偏差**：图片 token 规则只核验到文档前两句；Gemini 4 系列输出价包含 thinking tokens，实际费用可能显著高于本估算。正式实验必须以接口返回的实际 usage 记账，不得用本估算替代。

复现：`python src/diagnostics/estimate_run_cost.py`。

## 4. 建议的实验组合（待批准）

工单要求「至少选择三个不同供应商」。当前核验状态下：

| 角色 | 候选 | 状态 |
| --- | --- | --- |
| M1 | `gemini-3.1-pro-preview` | 型号、价格、视觉、数据条款全部已核验 |
| M2 | `qwen4-max` 或 `qwen3.7-plus` | 型号与视觉能力已核验，**价格与数据条款待补** |
| M3 | OpenAI GPT-6.x 高能力视觉模型 | **条款与价格待补**；若补不齐，则「三个不同供应商」无法满足，需负责人决定替代方案 |

备选（不满足「不同供应商」要求，需负责人明确批准）：用 `gemini-4-carbon` 作为前沿能力参照，与 M1 同供应商。

## 5. 启动前必须补齐的核验项

- [ ] 阿里云百炼：`qwen4-max` / `qwen3.7-plus` 的单价、图片计费方式、速率限制、数据与隐私条款；
- [ ] OpenAI：具体型号的视觉输入能力、单价、速率限制、图像数据条款（需可访问的官方文档）；
- [ ] 确认三家服务条款均允许把评测图片用于研发评测；
- [ ] 确认付费账户与结算方式，且密钥只通过环境变量注入，不写入代码、日志或 Git；
- [ ] 若任务 C 使用真人照片：取得人物授权，并确认使用付费层（不得使用免费层）。

## 6. 本轮未做的事

- 未调用任何模型 API，未产生任何费用，未上传任何图片；
- 未取得预算与远程调用授权，因此未启动任务 B 的正式实验；
- 未核验 Anthropic 与 MiniMax；
- 未对任何模型的实际延迟与吞吐做测量（需真实调用）。
