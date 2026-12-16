# ZZ-P2-001 · 专业摄影审美引擎技术选型与能力验证

品牌：真真 ｜ 主广告语：拍出真实的世界 ｜ 产品定位：你的私人摄影 Agent
产品最高宪法：**真实人物不可篡改，真实景观不可篡改。**

本仓库是本轮研发工单 ZZ-P2-001 的全部交付物。本轮**不开发完整 APP**，不做产品级验收。

## 交付物索引

| 交付物 | 位置 |
|---|---|
| 环境检测报告 | \`docs/01_env_report.md\`（原始数据 \`logs/env_probe.json\`） |
| P0/P1 审计记录 | \`docs/00_p0p1_audit.md\`（结论：无审计对象） |
| 模型普查 | \`docs/02_model_survey.md\` |
| 商业授权核查 | \`docs/03_license_audit.md\` |
| 技术选型报告 | \`docs/04_tech_selection.md\` |
| 实验报告（量化结果） | \`docs/05_experiment_report.md\` |
| 实验源码 | \`src/\` |
| 真实摄影实验样本 | \`samples/\`（含来源与许可证清单） |
| 模型运行日志 | \`logs/\` |
| 量化测试结果 | \`results/\` |
| 失败案例 | \`results/crops_pos_failure_cases.json\` |
| 可重复测试脚本 | \`scripts/run_all.ps1\`、\`tests/\` |
| Git 变更记录 | 本仓库提交历史 |

## 关键结论（详见报告）

1. 本机无 GPU / CUDA / Linux，只能 CPU 推理。
2. ShutterMuse 无商业授权依据且本机无法运行；PhotoGuider 实时推理需要 Linux + CUDA + 约 75 GB，本机无法运行。
3. 本轮能跑起来的三个候选模型全部依赖 pyiqa，而 **pyiqa 是 PolyForm Noncommercial 许可，不可商用**。
   额外找到并实测了一个可商用且可运行的模型（Apache-2.0 的 NIMA-MobileNet），
   但它在同一批 608 个候选上的表现与其他模型一致地弱，说明结论与具体模型无关。
4. 通用 IQA/美学模型对构图排序的能力很弱：与摄影师原始取景的一致性 top1 仅 0%–15.8%，
   三个模型彼此秩相关仅 0.12–0.38，且无法区分同行评审过的优秀照片（AUC 0.47–0.59）。
5. 本轮没有任何"专门做构图"的开源模型能在本机运行。

## 复现方式

\`\`\`powershell
powershell -ExecutionPolicy Bypass -File scripts\run_all.ps1
\`\`\`

流程自检（不依赖模型权重）：

\`\`\`powershell
.\.venv\Scripts\python.exe -m pytest tests -q
\`\`\`

## 样本来源与合规

- 全部样本来自 Wikimedia Commons，许可证仅限 CC0 / 公有领域；
- 逐张记录标题、作者、许可证、许可 URL、SHA-256、来源页面，见 \`samples/manifest_pos.json\` 与 \`samples/manifest_neg.json\`；
- 人工目视核验与排除记录见 \`samples/curation.json\`；
- 实验只做裁切，不修改任何像素（\`tests/test_pipeline.py::test_crop_does_not_modify_pixels\` 验证）。

## 目录结构

\`\`\`
docs/      报告
src/       实验源码
tests/     流程自检
scripts/   一键复现
samples/   真实照片样本与清单
logs/      运行日志（含 superseded/ 作废记录）
results/   实验结果、指标、失败案例、候选框可视化（含 superseded/ 作废记录）
models/    模型权重（已 gitignore）
\`\`\`

## 已知遗留

- \`results/superseded/\` 与 \`logs/superseded/\` 中的文件是流程试跑与被取消运行的产物，
  不属于正式实验数据，保留仅为留痕（本机删除工具不可用，未能清理）。
- AVA、KonIQ-10k 的许可条款本轮未能核实，见 \`docs/03_license_audit.md\`。
