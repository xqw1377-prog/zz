# ZZ-P2-003 任务 A：开源项目及数据集授权清单

核查日期：2026-12-16。配套报告：`docs/22_pro_photography_research.md`。

判定口径：

- **可商用**：许可明确允许商业使用，且不依赖未澄清的第三方条款。
- **仅研究**：明确限制为研究/非商业用途。
- **未授权**：仓库或权重没有任何许可声明（版权法默认「未授权」）。
- **不可用**：明确禁止复用，或资产不可获取。
- **UNVERIFIED**：本轮未核验，不得据此决策。

## 1. 代码仓库

| 项目 | 仓库 | LICENSE 文件 | 许可结论 | 阻碍 |
| --- | --- | --- | --- | --- |
| PhotoFramer（训练/推理） | `zhiyuanyou/PhotoFramer-Code` | 有，MIT | 可商用（代码层） | 训练需 8×A100；数据见第 2 节 |
| PhotoFramer（构图评估） | `zhiyuanyou/PhotoFramer-Assessment` | 有，MIT | 可商用（代码层） | 评估需 8×A6000 或 4×A100 |
| PhotoFramer（主页仓库） | `zhiyuanyou/photoframer` | 无 | 未授权 | README 仅 69 字节 |
| PhotoFlow | `Visionary-Laboratory/PhotoFlow` | 有，MIT | 可商用（代码层） | 运行依赖 OpenAI 兼容 API（本轮禁止收费调用）；场景为虚拟 3D |
| ShutterMuse | `lijayuTnT/ShutterMuse` | 无 | 未授权 | README 原文 `License TODO: Add license information before public release.` |
| Venus | `PKU-ICST-MIPL/Venus_CVPR2026` | 无（LICENSE/LICENSE.md/LICENSE.txt 均 404） | 未授权 | 数据需签 `agreement/Release_Agreement.pdf`；评测依赖付费 GPT 且后端模型已漂移 |
| PPC | `vivoCameraResearch/PPC-Official` | 无 | 未授权 | 需 60GB 显存；数据需向 Unsplash 申请 |
| ViewRec3D | `anonymous1-submission/ViewRec3D` | 无 | 不可用 | README 原文禁止在评审流程外复用 |
| Before the Shutter | `songrise/Before-the-Shutter` | 无 | 不可用 | README 仅 498 字节，无代码与运行说明 |
| PortraitBench | `yzc-ippl/PortraitBench` | 无 | 不可用 | 仓库体积 0 KB |
| PortraitCraft | `yytang25/PortraitCraft` | 无 | 未授权 | 数据为 CC-BY-NC-4.0；训练需 L20 级 GPU |
| Personalized Image Aesthetics | `alanspike/personalizedImageAesthetics` | 无 | 仅研究 | README 原文 `The datasets are for research purpose only.` |
| 同上（fork） | `RandomAnass/personalizedImageAesthetics` | 无 | 仅研究 | 与上游同 README |
| PCARD 数据集 | `image0202/PCARD-dataset` | 无 | 不可用 | 数据在百度网盘，README 自述链接常失效 |
| NBV 摄影巡检 | `laurenbramblett/NBV_Photography_Inspection` | 无 | 未授权 | MATLAB 脚本，场景为巡检非人像 |
| SmartCrop（Venus 第三方落地） | `MoYvSu/SmartCrop` | 无 | 仅研究 | README 自述「不用于发布或商业化」 |

统计：核查 15 个仓库，仅 3 个带 LICENSE 文件，均为 MIT。

## 2. 权重

| 权重 | HuggingFace ID | 卡片许可 | 结论 | 备注 |
| --- | --- | --- | --- | --- |
| PhotoFramer 预览权重 | `zhiyuanyou/PhotoFramer-preview` | `mit` | 可商用 | 3 个文件 |
| PhotoFramer 构图评分模型 | `zhiyuanyou/Qwen2.5-VL-7B-GRPO-Composition-Score-Class` | `mit` | 可商用 | 基于 Qwen2.5-VL-7B（Apache-2.0） |
| ShutterMuse | `ShutterMuse/ShutterMuse` | 无 license 字段 | 未授权 | 19 个文件，下载 122 |
| ShutterMuse GGUF（第三方量化） | `prithivMLmods/ShutterMuse-GGUF` | `other` | 未授权 | 非官方量化，下载 9011 |
| Venus Stage1 | `popo28/Venus-Q-Stage1` | 无 license 字段 | 未授权 | 基座 Qwen-VL-Chat |
| Venus Stage2 | `popo28/Venus-Q-Stage2` | 无 license 字段 | 未授权 | 基座 Qwen-VL-Chat |
| PortraitCraft | `yytang225/PortraitCraft` | `apache-2.0` | 可商用（权重层） | 含 optimizer 等训练态文件；基座 Qwen3-VL / Qwen-Image |

## 3. 数据集

| 数据集 | HuggingFace / 渠道 | 卡片许可 | 结论 | 关键限制（卡片或 README 原文） |
| --- | --- | --- | --- | --- |
| Datasets-PhotoFramer | `zhiyuanyou/Datasets-PhotoFramer` | 无 license 字段 | 未授权 | 21 个文件；view-change 数据为合成退化 |
| Datasets-PhotoFramer-Assessment | `zhiyuanyou/Datasets-PhotoFramer-Assessment` | `mit` | 可商用 | 13 个文件 |
| CaptureGuide-Bench | `ShutterMuse/CaptureGuide-Bench` | `other` | 仅研究 | `The benchmark is released for research use.` |
| ViewRecDB-100K | `anonymous-12314/ViewRecDB-100K` | `cc-by-4.0` | 标注可商用、原图不可用 | 原图须按 Unsplash Full Dataset 再分发条款单独获取 |
| VPhotoBench | `sjijs/VPhotoBench` | `other` | 需逐项核对 | 47 个 Blender 场景；CC-BY 22 / CC-BY-ND 1 / CC-BY-SA 12 / CC0 12；卡片要求使用者自行核对上游许可 |
| PortraitCraft | `zijielou/PortraitCraft` | `cc-by-nc-4.0` | 仅研究 | `Commercial use is strictly prohibited.`；禁止上传第三方云端图像处理引擎；禁止再分发；图片来自 Unsplash |
| FLICKR-AES / REAL-CUR | Google Drive（ICCV 2017 仓库） | 无 | 仅研究 | `The datasets are for research purpose only.` |
| AesGuide | 需签署 Release Agreement | 无 | 未授权 | 需邮件申请 |
| PCARD | 百度网盘 | 无 | 不可用 | README 自述链接常失效 |
| PARA | `UNVERIFIED` | `UNVERIFIED` | `UNVERIFIED` | 本轮未找到官方分发渠道 |

## 4. 上游基座模型许可（影响下游可用性）

| 模型 | HuggingFace ID | 卡片许可 | 结论 |
| --- | --- | --- | --- |
| Qwen2.5-VL-7B-Instruct | `Qwen/Qwen2.5-VL-7B-Instruct` | `apache-2.0` | 可商用 |
| Qwen3-VL-8B-Instruct | `Qwen/Qwen3-VL-8B-Instruct` | `apache-2.0` | 可商用 |
| Qwen-Image | `Qwen/Qwen-Image` | `apache-2.0` | 可商用 |
| BAGEL-7B-MoT | `ByteDance-Seed/BAGEL-7B-MoT` | `apache-2.0` | 可商用 |
| VGGT-1B | `facebook/VGGT-1B` | `cc-by-nc-4.0` | **仅研究**（ViewRec3D 因此不可商用） |
| Qwen-VL-Chat | `Qwen/Qwen-VL-Chat` | 卡片无 license 字段 | 需申请：模型卡原文「允许商业使用，如需商用请填写问卷」 |

## 5. 汇总判断

1. **可进入产品资产的第三方摄影数据：本轮为零。** 唯一许可清晰的数据是 PhotoFramer 的评估数据集（MIT），但它是构图评分数据，不是摄影行为数据。
2. **可进入产品的第三方代码**：PhotoFramer-Code、PhotoFramer-Assessment、PhotoFlow（均 MIT）。三者本机均不可运行。
3. **必须排除**：ShutterMuse、Venus、PPC、ViewRec3D、PortraitCraft 数据、FLICKR-AES/REAL-CUR、PCARD。
4. **需负责人决策后另行核验**：Unsplash 条款（影响 ViewRecDB-100K、PPC、PortraitCraft 三条线）、PARA 分发渠道、Qwen-VL-Chat 商用问卷。

## 6. 证据位置

- 仓库 README/LICENSE/依赖原文：`work/audit/readme_audit.json`
- HuggingFace 卡片许可与原文命中：`work/audit/hf_cards.json`
- GitHub API 记录与 403 限额证据：`work/audit/source_audit.json`
- 远端读取的仓库元数据：`work/audit/github_repo_meta_remote.json`
- 核验脚本：`scripts/fetch_source_audit.py`、`scripts/fetch_readme_audit.py`、`scripts/fetch_hf_cards.py`、`src/diagnostics/probe_extra_sources.py`
