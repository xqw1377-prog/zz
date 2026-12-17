# 真真 · 研发仓库

品牌：真真 ｜ 主广告语：拍出真实的世界 ｜ 产品定位：你的私人摄影 Agent
产品最高宪法：**真实人物不可篡改，真实景观不可篡改。**

本仓库包含四轮研发工单的全部交付物。四轮都**不开发完整 APP**，不做产品级验收。

## ZZ-P2-004 · 强视觉模型能力边界与真实摄影价值验证（当前轮）

阶段裁决：ZZ-P2-003 研究交付 PASS；继续大范围开源普查 STOP；小参数 CPU 模型重复实验 STOP；
强视觉模型实验准备 GO；付费远程调用 WAIT-AUTHORIZATION；真实摄影师数据采集 WAIT-CONSENT；完整 APP 开发 HOLD。

冻结 `933e98a`（标签 `zz-p2-003-freeze`）。

**本轮状态：只完成离线准备。未获得预算与远程调用授权，因此未调用任何模型 API、未产生任何费用、未上传任何图片、未采集任何真实摄影数据。**

### 本轮离线交付

| 交付物 | 位置 |
| --- | --- |
| 工单原文 | `docs/00_work_order_zz_p2_004.md` |
| 模型选型与授权报告（任务 A） | `docs/25_model_selection_p2_004.md`、`config/model_prices.json` |
| 冻结评测合同（任务 B） | `protocol/eval_contract_frozen_v0.1.md`、`config/eval_contract_frozen.json` |
| 门槛判定器（任务 B） | `src/eval_gate.py` |
| 摄影决策验证协议草案（任务 C） | `docs/26_photography_decision_protocol.md`（未执行） |
| PhotographyPlan V0.2 校验原型（任务 D） | `src/validate_plan_v02.py`、`docs/27_photography_plan_v0.2.md` |
| 预算与调用次数控制器（任务 E） | `src/budget_guard.py` |
| 实拍实验筹备 | `docs/28_field_experiment_p2_004.md` |
| 费用估算 | `src/diagnostics/estimate_run_cost.py` |

### 本轮已核验的关键结论

1. 三个 P0 供应商中只有 Google 完成全部核验（型号、价格、视觉输入、图片计费、数据条款）；
   阿里云 Qwen 的价格、OpenAI 的条款与价格映射本轮未核实。
2. Gemini 条款要求免费层不得提交个人敏感信息，且内容会被用于改进产品；付费层不使用提示与图片改进产品。
   **含真人照片的实验必须走付费层，并且仍需人物授权。**
3. 按冻结合同 72 次调用估算，单模型一次完整实验约 ¥0.52–¥2.79，三个模型合计约 ¥5–¥9，
   远低于第一批上限 ¥300。**预算不是瓶颈，授权与条款才是。**
4. 任务 B 使用合成场景图，不含真人照片，不触发真人照片授权问题。

### 本轮自检（不产生任何推理与费用）

```powershell
.\.venv\Scripts\python.exe src\budget_guard.py --selftest        # 17 项，含未授权拒绝与币种校验
.\.venv\Scripts\python.exe src\eval_gate.py --selftest            # 10 项，含 INVALID/INCOMPLETE 判定
.\.venv\Scripts\python.exe src\validate_plan_v02.py --selftest    # 9 类反例全部命中
.\.venv\Scripts\python.exe src\diagnostics\estimate_run_cost.py  # 费用估算
```

## ZZ-P2-003 · 专业摄影行为研究与视觉能力验证（上一轮）

阶段裁决：ZZ-P2-002 实验交付 PASS；当前摄影决策模型 FAIL；知识注入路线 STOP；
专业摄影行为研究 GO；摄影决策数据建设 GO；完整 APP 开发 HOLD；商业部署 DENIED。

冻结 `cb15588`（标签 `zz-p2-002-freeze`），保留全部正面及负面实验结果。

本轮纪律：不开发 APP、不做大规模 CPU 推理、不训练自研大模型、不产生外部费用；
**本轮未产生任何模型推理调用，未调用任何收费 API，未采集任何真实摄影数据。**

### 本轮结论

1. **全球专业摄影技术研究**：九个方向都有论文，但没有任何开源项目提供真实摄影师的摄影行为数据
   （机位选择过程、放弃的机位、姿态指导过程、光线判断）。可获取数据全部是「结果态」：
   好坏成对图、美学评分、裁切框、合成退化图、虚拟 3D 场景。「让 AI 学习摄影师」目前没有公开可复现的先例。
2. **授权是硬门槛**：核查 15 个仓库，只有 3 个带 LICENSE 文件（均为 MIT）。
   可进入产品的第三方摄影数据为零。详见 `docs/23_license_inventory.md`。
3. **资源门槛全部超出本机**：可运行方案分别要求 8×A100、60GB 显存、2×RTX 5090、4×L20。
4. **评测方法已修复**：格子位置与编号用两个独立随机排列赋值，可分别估计位置偏置与编号偏置；
   工具自检 4/4 通过，能分别检出位置偏置、编号偏置与置信度失准。
5. **数据合同与采集工具就绪，但未采集任何真实数据**：真实拍摄需负责人安排摄影师、场地与人物授权。
6. **强模型验证未启动**：适配器与运行器就绪；本机没有可用的强模型候选，远程需授权与预算。

### 本轮交付物索引

| 交付物 | 位置 |
|---|---|
| 工单原文 | `docs/00_work_order_zz_p2_003.md` |
| 专业摄影行为技术研究报告（任务 A） | `docs/22_pro_photography_research.md` |
| 开源项目及数据集授权清单（任务 A） | `docs/23_license_inventory.md` |
| 一手来源核验脚本与原始结果 | `scripts/fetch_source_audit.py`、`scripts/fetch_readme_audit.py`、`scripts/fetch_hf_cards.py`、`work/audit/` |
| 修订后的视觉能力评测协议（任务 B） | `protocol/visual_capability_eval_protocol_v0.1.md`、`src/eval_kit.py` |
| PhotographerTrace V0.1 数据合同（任务 C） | `schema/photographer_trace_v0.1.schema.json`、`src/validate_trace.py`、`docs/21_photographer_trace.md` |
| 专业摄影师实拍实验协议（任务 D） | `protocol/field_experiment_protocol.md` |
| 轻量级数据采集工具（任务 D） | `src/collect_trace.py`（演示记录 `work/trace_tool_demo.json`，合成数据，非真实） |
| 强模型对照实验计划（任务 E） | `docs/24_strong_model_plan.md`、`src/model_adapters.py`、`src/run_eval_adapter.py` |
| 真实性架构修订说明（任务 F） | `docs/20_truthfulness_architecture.md` |

### 本轮自检（不产生任何模型推理）

```powershell
.\.venv\Scripts\python.exe src\validate_trace.py --selftest   # 13/13
.\.venv\Scripts\python.exe src\eval_kit.py --selftest         # 4/4
.\.venv\Scripts\python.exe src\model_adapters.py --selftest   # 含两条拒绝用例
.\.venv\Scripts\python.exe src\run_eval_adapter.py --adapter stub --out-dir work\eval_runs\stub_smoke
.\.venv\Scripts\python.exe -m pytest tests -q                 # 20 passed
```

## ZZ-P2-002 · 专业摄影推理引擎技术验证（上一轮）

阶段裁决：ZZ-P2-001 实验交付通过；通用美学模型作为核心决策引擎 DENIED；
专业摄影推理技术研究 GO。本轮核心假设是「多模态模型 + 结构化摄影知识
可能比通用美学评分模型更适合承担摄影决策任务」，该假设必须由真实实验验证。

### 本轮结论（详见 `docs/15_experiment_report.md`）

1. **核心假设未被证实，在当前实验条件下被证伪。** Qwen3-VL-2B-Instruct（4-bit，CPU）
   在 6 选 1 构图决策上的选择与候选内容无关：打乱候选排列后仍选同一候选的比例为 12.5%，
   低于 16.7% 的随机水平；打乱后仍有 50% 选择第一个格子。模型跟随的是格子位置。
2. 注入 8 条专业摄影知识确实被读取并被引用（60/60 次理由中显式引用条目编号），
   但决策几乎不变（C 与 D 一致率 80%），选最大取景的比例反而从 50% 升到 65%。
3. 真实性未通过：1 例虚构人物主体、27 例人物定位与独立检测框不一致、19 例主体框退化为整幅画面。
4. 置信度严重虚高：均值 0.96，98% 的方案 ≥ 0.9，而决策接近随机。
5. 模型从不提出候选集之外的取景（自提案 0%）。
6. 专业摄影审美：**未验证**，`HUMAN-EVAL-PENDING`；实时摄影能力：**未验证**。
7. 商业模型授权：**未解决**，见 `docs/11_model_selection.md` 第 6 节。

### 本轮交付物索引

| 交付物 | 位置 |
|---|---|
| 专业摄影知识库 V0.1（50 条） | `knowledge/kb_v0.1.json`、`knowledge/kb_v0.1.md`、`knowledge/sources.json` |
| 模型授权核查与技术选型报告 | `docs/11_model_selection.md` |
| PhotographyPlan V0.1 数据合同 | `schema/photography_plan_v0.1.schema.json`、`docs/12_photography_plan.md` |
| 独立实验数据集与来源 | `samples/p2/`、`docs/13_dataset.md` |
| 对照实验源码 | `src/run_p2_experiment.py`、`src/evaluate_p2.py`、`src/make_candidates.py` 等 |
| 真实运行日志与结果 | `logs/p2/`、`results/p2/` |
| 人工盲测协议与盲测包 | `protocol/blind_eval_protocol.md`、`protocol/blind_pack/` |
| 失败案例报告 | `docs/16_failure_cases.md`、`results/p2/failure_cases.json` |
| 推理资源与成本报告 | `results/p2/cost_report.json` |
| 缺陷记录（本轮自己引入并修复的问题） | `docs/14_defect_log.md` |
| 实验报告 | `docs/15_experiment_report.md` |

### 本轮实验规模

- 81 个真实场景入库，实验取前 60 个；每场景 6 个候选，统一 3:2、统一 900×600。
- 5 组对照：A 随机、B 规则基线、B2 面积中性诊断基线、C 模型直接决策、D 模型加摄影知识。
- 120 次真实模型调用，全部 JSON 解析成功、候选合法；300 条方案全部通过 Schema 与语义校验。
- 另做 16 个场景的位置偏置控制实验。
- 未调用任何收费 API。

### 复现方式

```powershell
# 1. 启动推理服务（需先下载权重，见 docs/11_model_selection.md）
& models\llamacpp\llama-server.exe -m models\qwen3vl\Qwen3VL-2B-Instruct-Q4_K_M.gguf `
  --mmproj models\qwen3vl\mmproj-Qwen3VL-2B-Instruct-Q8_0.gguf `
  -c 4096 --image-max-tokens 1024 -t 12 -tb 12 --host 127.0.0.1 --port 8089 --jinja

# 2. 生成候选与对比图
.\.venv\Scripts\python.exe src\make_candidates.py --curation samples\p2\curation.json

# 3. 运行对照实验（可断点续跑）
.\.venv\Scripts\python.exe src\run_p2_experiment.py --limit 60 --arms A,B,B2,C,D

# 4. 统计、真实性校验、盲测包、成本报告
.\.venv\Scripts\python.exe src\evaluate_p2.py
.\.venv\Scripts\python.exe src\check_truthfulness.py
.\.venv\Scripts\python.exe src\make_blind_pack.py
.\.venv\Scripts\python.exe src\cost_report.py

# 5. 位置偏置控制实验
.\.venv\Scripts\python.exe src\make_shuffled_sheets.py
.\.venv\Scripts\python.exe src\run_position_probe.py
```

流程自检（不依赖模型权重）：

```powershell
.\.venv\Scripts\python.exe -m pytest tests -q
```

## ZZ-P2-001 · 专业摄影审美引擎技术选型与能力验证（上一轮）

结论：通用 IQA/美学模型对构图排序能力很弱，与摄影师原始取景的一致性 top1 仅 0%–15.8%；
三个模型彼此秩相关仅 0.12–0.38，且无法区分同行评审过的优秀照片（AUC 0.47–0.59）。
该轮 19 张照片在本轮仅作探索样本，不进入任何统计。

| 交付物 | 位置 |
|---|---|
| 环境检测报告 | `docs/01_env_report.md`（原始数据 `logs/env_probe.json`） |
| P0/P1 审计记录 | `docs/00_p0p1_audit.md` |
| 模型普查 | `docs/02_model_survey.md` |
| 商业授权核查 | `docs/03_license_audit.md` |
| 技术选型报告 | `docs/04_tech_selection.md` |
| 实验报告（量化结果） | `docs/05_experiment_report.md` |
| 失败案例 | `results/crops_pos_failure_cases.json` |
| 可重复测试脚本 | `scripts/run_all.ps1`、`tests/` |

保留提交 `11671a9` 及全部原始实验结果，未覆盖、未删除任何负面结果。

## 样本来源与合规

- 全部样本来自 Wikimedia Commons；逐张记录标题、作者、许可证、许可 URL、SHA-256、来源页面。
- 景观样本仅 CC0 / 公有领域；人物场景放宽到 CC BY / CC BY-SA，并逐张记录作者以便署名。
- 实验只做裁切，不修改任何像素。
- 采集与核验中剔除过 1 张含裸露真人的样本，记录在案。

## 目录结构

```
config/    冻结合同与已核验价格表
docs/      报告
knowledge/ 摄影知识库与来源
schema/    PhotographyPlan 与 PhotographerTrace 数据合同
protocol/  人工盲测协议、视觉能力评测协议、实拍实验协议
src/       实验源码（src/diagnostics/ 为诊断脚本）
tests/     流程自检
scripts/   一键复现与来源核验脚本
work/      工具演示、评测运行与核验结果（含 work/audit/ 一手来源证据）
samples/   真实照片样本与清单
logs/      运行日志（含 superseded/ 作废记录）
results/   实验结果、指标、失败案例（含 superseded/ 作废记录）
models/    模型权重（已 gitignore）
```

## 已知遗留

- `results/superseded/`、`logs/superseded/`、`results/p2_superseded_candidates_v1/`、
  `results/p2_ab_superseded_candidates_v1/` 中的文件是被替换的旧候选集产物与流程试跑产物，
  不属于正式实验数据，保留仅为留痕（本机删除工具不可用，未能清理）。
- `results/p2/plans_before_reassemble.jsonl` 与 `assembly_log_before_reassemble.jsonl` 是
  组装逻辑修正前的方案，留作对照。
- AVA、KonIQ-10k 的许可条款未能核实，见 `docs/03_license_audit.md`。
