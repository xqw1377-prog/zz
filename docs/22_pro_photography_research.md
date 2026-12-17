# ZZ-P2-003 任务 A：全球专业摄影技术研究报告

核查日期：2026-12-16。执行：MiniMax（独立执行）。

本报告只写经过一手来源核验的内容。凡未核验的，一律标注 `UNVERIFIED`，不得据此做技术决策。

## 0. 核查方法与证据规则

工单要求「不得仅根据论文摘要判断技术可用」「逐项核查源码、权重、数据、许可证及实际运行条件」。本轮按以下方式执行：

1. 论文层：只用 arXiv 官方 API（`export.arxiv.org/api/query`）取条目，不使用聚合站转述。
2. 代码层：直接读取仓库的 `README`、`LICENSE`、`requirements.txt`/`pyproject.toml` 原文（`raw.githubusercontent.com`）。
3. 权重与数据层：读取 HuggingFace 公共 API 的 `cardData.license`、`gated`、文件清单与卡片原文。
4. 上游依赖层：凡项目依赖第三方基座模型，一并核验基座许可证（例如 ViewRec3D 依赖的 VGGT-1B 为 CC-BY-NC-4.0）。
5. 结论层：只有「源码可获取 + 许可明确 + 运行条件满足」三者同时成立，才写「可用」；否则写明具体阻碍。

核验脚本与原始结果（可复跑）：

- `scripts/fetch_source_audit.py` → `work/audit/source_audit.json`
- `scripts/fetch_readme_audit.py` → `work/audit/readme_audit.json`
- `scripts/fetch_hf_cards.py` → `work/audit/hf_cards.json`
- `work/audit/github_repo_meta_remote.json`（远端读取的仓库星标/推送时间，本机 API 当时 403，见第 5 节）

本轮未下载任何权重或数据集文件，未运行任何第三方代码，未产生任何模型推理，未调用任何收费接口。

## 1. 总体结论

**结论一：九个方向都有论文，但没有一个开源项目提供真实摄影师的摄影行为数据。**
本轮核验到的全部可获取数据都是「结果态」：好坏成对图、美学评分、裁切框、合成退化图、虚拟 3D 场景。没有任何一个项目公开了摄影师「为什么选这个机位、放弃了哪些机位、如何指导人物、如何判断光线」的过程记录。这直接支持工单的判断：摄影决策数据必须自建（任务 C/D），而不是采购或复用现成数据集。

**结论二：授权是硬门槛，且普遍缺失。**
本轮核查的 15 个仓库中，只有 3 个带 `LICENSE` 文件（`PhotoFramer-Code`、`PhotoFramer-Assessment`、`PhotoFlow`，均为 MIT）。ShutterMuse 的 README 里 License 一节原文是 `TODO: Add license information before public release.`；Venus 的仓库与两个权重均无许可字段；PPC、ViewRec3D、PortraitCraft、personalizedImageAesthetics 均无 `LICENSE` 文件。无许可证不等于禁止使用，但在版权法默认规则下等于「未授权」，不能进入产品。

**结论三：资源门槛全部超出本机。**
可运行方案分别要求 8×A100、60GB 显存、2×RTX 5090、4×L20。本机无 GPU、物理内存 16GB（实测可用常低于 1.5GB），本轮核验的任何一个项目都无法在本机运行。这不是「调参能解决」的差距，是数量级差距。

**结论四：数据授权链条普遍依赖 Unsplash。**
ViewRecDB-100K、PPC、PortraitCraft 三条线都要求按 Unsplash 条款获取或使用原图。Unsplash 条款本轮未做法律核验（`UNVERIFIED`），因此这三条线在授权未澄清前都不能进入产品数据资产。

**结论五：真正可借鉴的是任务拆解方式，而不是模型或数据。**
本轮最值得真真吸收的是三套任务分解：
- PhotoFramer 把构图指导拆成 shift / zoom-in / view-change 三类子任务；
- ShutterMuse 把拍摄期指导拆成 photographer-side（构图决策与精修）与 subject-side（场景条件下的姿态推荐）；
- PhotoFlow 用 Director-Reviewer-Reflector 闭环做相机搜索。
这三套拆解与任务 C 的 PhotographerTrace 字段、任务 D 的五类素材设计方向一致，可以直接作为协议设计的参照。

## 2. 九个方向逐项核查

### 2.1 Camera viewpoint recommendation

**ViewRec3D（Learning to Recommend 3D Viewpoints for AI Photography）**
- 仓库：`anonymous1-submission/ViewRec3D`。README 首段原文为 `Review-only notice. This anonymous repository is provided solely to support the review of an ongoing academic submission. Please do not redistribute, mirror, or reuse this code outside the review process`。
- 代码：明确禁止在评审流程外复用 → 不可用。
- 数据：HuggingFace `anonymous-12314/ViewRecDB-100K`，`license: cc-by-4.0`，10 万文件，下载 8163。卡片原文说明：标注可按 CC-BY-4.0 使用，但**原图必须按 Unsplash Full Dataset 的再分发条款单独获取**。
- 上游依赖：`facebook/VGGT-1B`，HuggingFace 卡片许可为 **cc-by-nc-4.0（非商业）**。
- 运行条件：README 写明训练使用 `2 × NVIDIA RTX 5090 GPUs`。
- 判断：这是本轮找到的唯一「真实多视角照片 + 机位推荐标注」形态的数据，标注许可也最宽松；但代码禁止复用、基座非商业、原图需另申请。**只能作为「这种数据形态存在且可构造」的证据，不能直接使用。**

**PhotoFlow（Agentic 3D Virtual Photography Missions，NeurIPS 2026，arXiv 2605.23771）**
- 仓库：`Visionary-Laboratory/PhotoFlow`，`LICENSE` 为 MIT，`requirements.txt` 只有 `openai>=1.0,<2`。
- 数据：HuggingFace `sjijs/VPhotoBench`，`license: other`，47 个 Blender 场景、141 条语言条件任务；卡片列出素材许可分布为 CC-BY 22 / CC-BY-ND 1 / CC-BY-SA 12 / CC0 12，并要求使用者自行核对上游许可。
- 运行条件：README 要求 Blender 4.4.3 与一个 OpenAI 兼容 API 端点 → **依赖收费 API，本轮禁止**。
- 判断：虚拟场景，不是真实摄影；方法可借鉴，资产不可用作真实摄影行为数据。

### 2.2 Camera pose recommendation

**Towards Smart Point-and-Shoot Photography（SPAS，CVPR 2025，arXiv 2505.03638）**
- 论文摘要自述构建了 320K 图像的数据集，并 live 引导用户调整相机位姿。
- 代码：未找到官方实现（GitHub 搜索仅命中一个数据集仓库）。
- 数据：仅找到 `image0202/PCARD-dataset`（4 stars，无 LICENSE）。README 原文说明数据在百度网盘（提取码 cz1a），并自述「链接有时不可用，因为数据集无法通过百度网盘的非法数据审核」。
- 判断：**不可获取、不可复现**。这是本方向唯一直接做「实时相机位姿引导」的项目，但公开资产不可用。

**PPC（Photography Perspective Composition，NeurIPS 2025，arXiv 2505.20655，vivo）**
- 仓库：`vivoCameraResearch/PPC-Official`，42 stars，**无 LICENSE 文件**，无 `requirements.txt`（安装步骤写在 README 内）。
- 上游依赖：ViewCrafter、DUSt3R 权重、PyTorch3D、flash-attn、Wan-14B-I2V。
- 运行条件：README 原文写明 LoRA 训练 Wan-14B-I2V 处理 81 帧 480P **需要 60G 显存**。
- 数据：README 原文要求先向 Unsplash 申请数据集访问权限，再自行生成视角迁移序列。
- 判断：本机不可运行；无许可证；数据需外部申请。

### 2.3 Photography composition guidance

**PhotoFramer（CVPR 2026，arXiv 2512.00993）**
- 仓库：`zhiyuanyou/PhotoFramer-Code`（`LICENSE` 为 MIT，`requirements.txt` 齐全）、`zhiyuanyou/PhotoFramer-Assessment`（MIT）、`zhiyuanyou/photoframer`（README 仅 69 字节，无许可）。
- 权重：`zhiyuanyou/PhotoFramer-preview`（`license: mit`，3 个文件）；评估模型 `zhiyuanyou/Qwen2.5-VL-7B-GRPO-Composition-Score-Class`（`license: mit`，下载 407）。
- 数据：`zhiyuanyou/Datasets-PhotoFramer`（卡片**无 license 字段**，21 个文件）；`zhiyuanyou/Datasets-PhotoFramer-Assessment`（`license: mit`）。
- 上游依赖：`ByteDance-Seed/BAGEL-7B-MoT`（Apache-2.0）、`Qwen/Qwen2.5-VL-7B-Instruct`（Apache-2.0）。
- 运行条件：README 原文写明训练「requires at least 8 NVIDIA A100 GPUs」，评估「at least 8 A6000 GPUs or 4 A100 GPUs」。
- **关键限制**：其 view-change 数据是合成的——先训练一个构图退化模型，把好照片退化成差照片；shift 与 zoom-in 数据来自既有裁剪数据集。因此它**不是真实机位行为数据**。
- 判断：本轮唯一在代码、权重、评估数据三层都有明确 MIT 授权的构图指导项目。可作为方法与基线参考；但资源远超本机，且数据不能替代真实摄影行为数据。

**Venus（CVPR 2026，arXiv 2602.23980）**
- 仓库：`PKU-ICST-MIPL/Venus_CVPR2026`，README 6793 字节；`LICENSE`、`LICENSE.md`、`LICENSE.txt` 均返回 404。
- 权重：`popo28/Venus-Q-Stage1`、`popo28/Venus-Q-Stage2`，模型卡 license 字段**均为空**。
- 数据：AesGuide 需签署仓库内的 `agreement/Release_Agreement.pdf`（文件存在）并邮件发给作者。
- 上游依赖：基座为 `Qwen/Qwen-VL-Chat`，其模型卡原文为「允许商业使用，如需商用请填写问卷」。
- 评测可复现性：README 自述原用 gpt-3.5-turbo 的两个第三方服务已不再提供该模型，后端映射不公开，作者计划更换评测模型 → **其公开的 aesthetic guidance 分数当前不可复现**。
- 判断：不可作为本轮依赖（无许可 + 数据需申请 + 评测不可复现）。

**GeoComposer（arXiv 2609.26620）**
- 只找到项目主页 `geocomposer.github.io`，未找到代码仓库（GitHub 搜索 0 命中）。`UNVERIFIED`：未找到 ≠ 不存在。

### 2.4 Automatic portrait photography

**Before the Shutter（arXiv 2605.30318v2）**
- 仓库：`songrise/Before-the-Shutter`，7 stars，README 仅 498 字节（teaser 与 overview 图），无 `LICENSE`、无依赖文件、无运行说明。
- 判断：**不可复现**，不能引用为可用技术。

**PortraitBench（arXiv 2612.00832）**
- 仓库：`yzc-ippl/PortraitBench`，仓库体积 0 KB，README 仅 15 字节，无许可。
- 判断：空仓库，暂不可用。

**PortraitCraft（arXiv 2604.03611）**
- 仓库：`yytang25/PortraitCraft`，无 `LICENSE`，有 `requirements.txt`。
- 数据：`zijielou/PortraitCraft`，`license: cc-by-nc-4.0`，52744 个文件。卡片原文：`This dataset is for non-commercial academic evaluation purposes only. Commercial use is strictly prohibited.`；并禁止把数据上传到第三方云端图像处理引擎、禁止再分发；图片来自 Unsplash。
- 权重：`yytang225/PortraitCraft`，`license: apache-2.0`（含 optimizer 等训练态文件）。基座为 Qwen3-VL 与 Qwen-Image（均 Apache-2.0）。
- 运行条件：README 写明 Track 1 单张 L20 训练 0.5 epoch 约 2 小时；Track 2 四张 L20 训练 12000 步约 14 小时。
- 判断：数据非商业且限制再分发；权重许可清晰但资源超本机。

**PACR（Optimal Composition Recommendation for Portrait Photography，ACM DL 10.1145/3550082.3564206）**
- `UNVERIFIED`：本轮只从二手线索得知该论文存在，未抓取 ACM 原文，未核查代码与数据。

### 2.5 Photographer imitation learning

**本方向未找到任何以真实摄影师行为轨迹为模仿目标的公开项目。**
- arXiv 检索 `all:"photographer" AND all:"imitation learning"` 返回 0 条。
- arXiv 检索 `all:"photographer" AND all:"behavior" AND all:"learning"` 只返回无关条目（手物交互、皮肤色调、鱼类重识别等）。
- 检索 `all:"camera" AND all:"policy" AND all:"photograph"` 同样未命中摄影行为模仿工作。
- 判断：这是本轮最重要的空白结论。**「让 AI 学习专业摄影师」目前没有任何公开可复现的先例**，真真在这条线上没有现成资产可抄，也没有现成基线可比。

### 2.6 Human pose recommendation

**ShutterMuse（arXiv 2606.25763）**
- 仓库：`lijayuTnT/ShutterMuse`，124 stars，最后推送 2026-09-22，`requirements.txt` 完整（ModelScope Swift 训练栈）。
- 许可证：仓库无 `LICENSE` 文件；README 的 License 一节原文为 `TODO: Add license information before public release.`
- 权重：`ShutterMuse/ShutterMuse`（19 个文件，模型卡**无 license 字段**，下载 122）；另有第三方量化 `prithivMLmods/ShutterMuse-GGUF`（`license: other`，下载 9011，非官方）。
- 数据：`ShutterMuse/CaptureGuide-Bench`（1777 个文件，`license: other`），卡片原文为 `The benchmark is released for research use. Please check the project repository and dataset repository for the latest license and usage terms.`；README 自述训练数据 ShutterData 含 130K 原子样本。
- 运行条件：需 GPU；基于 Qwen-VL 基座 + LoRA；训练脚本为模板，需自设本地模型/数据/GPU 路径。
- 判断：任务定义最贴近真真（明确区分 photographer-side 与 subject-side），但**代码、权重、数据三层都没有可用的授权**。只能借鉴任务定义，不能使用其任何资产。

**Fashion-model pose recommendation and generation（arXiv 2303.08660）**
- `UNVERIFIED`：本轮未核查其代码与数据。

### 2.7 Active camera planning

**Take Your Best Shot（arXiv 2403.05477）**
- 代码：`laurenbramblett/NBV_Photography_Inspection`，MATLAB 两个脚本（`targetCoverage_NBV_Proposed.m` 与 `targetCoverage_withFrontiers.m`），README 812 字节，无 `LICENSE`。
- 场景：自主移动机器人巡检摄影，不是人像或景观创作。
- 判断：可读不可用（无许可、场景不匹配）。

**LookOut!（arXiv 2012.02087）**
- `UNVERIFIED`：本轮未核查其代码是否开源。

### 2.8 Real-time photography assistance

- SPAS / PCARD：见 2.2，数据不可获取。
- PicMe（CHI 2019，ACM DL 10.1145/3290605.3300625）：`UNVERIFIED`，本轮未抓取原文，未核查代码。
- A Real-Time Professional Photographing Guiding System（Springer 10.1007/978-3-319-57987-0_38）：`UNVERIFIED`，同上。
- 商业产品：本轮**未做**商业产品核查，不给结论。
- 判断：本方向公开可运行实现为零。

### 2.9 Personalized aesthetic preference learning

**Personalized Image Aesthetics（ICCV 2017）**
- 仓库：`alanspike/personalizedImageAesthetics`（48 stars，最后推送 2023-05-24），**无 LICENSE 文件**；`RandomAnass/personalizedImageAesthetics` 为同 README 的 fork。
- README 原文：`All the images are under Creative Commons license. The datasets are for research purpose only.`
- 数据：FLICKR-AES 与 REAL-CUR 通过 Google Drive 分发；HuggingFace 搜索未命中官方数据集（命中的均为无关条目）。
- 代码：只提供通用模型结构，无权重。
- 判断：学术经典，但**仅研究用途、无许可证、无权重**，不能作为产品资产。

**PARA（CVPR 2022，arXiv 2203.16754）**
- 论文自述 31,220 张图、438 名受试者标注。
- `UNVERIFIED`：本轮未找到官方分发仓库（GitHub 搜索 0 命中）。

**其他 PIAA 工作**：任务向量定制（arXiv 2407.07176）、AesBiasBench（arXiv 2509.11620）、LAPIS（arXiv 2504.07670，艺术画作非摄影）等本轮仅确认论文存在，**未逐项核查代码与授权**。

## 3. 对真真技术路线的直接影响

1. 任务 C/D 的自建行为数据不是重复造轮子，而是公开生态中确实缺失的资产。九个方向里没有任何一个项目提供「机位选择过程 + 放弃的机位 + 姿态指导过程 + 光线判断」的数据。
2. 现有可借鉴的是任务拆解与评测形态，不是模型或数据：PhotoFramer 的 shift/zoom-in/view-change、ShutterMuse 的 photographer-side/subject-side、PhotoFlow 的闭环相机搜索，都与 PhotographerTrace V0.1 的字段设计方向一致。
3. 授权结论意味着：**本轮不应把任何第三方摄影数据或权重纳入产品资产**。可进入产品的只有许可清晰的部分（PhotoFramer 代码与评估数据的 MIT、Qwen2.5-VL/Qwen3-VL 的 Apache-2.0）。
4. 资源结论意味着：任何「先训练再验证」的路线在本机不可行。任务 E 的强模型验证只能走「现成模型 + 统一适配器 + 小规模对照」，这一点已写入 `docs/24_strong_model_plan.md`。
5. 方向 2.5 的空白同时是风险与机会：真真如果率先把真实摄影师行为数据结构化，将获得公开生态中不存在的资产。

## 4. 未核实与局限

- 本机 GitHub API 在核验期间持续返回 403（未认证限额），因此 8 条仓库的星标/推送时间来自远端读取器，原始响应未落盘，见 `work/audit/github_repo_meta_remote.json`；其余 7 个仓库的元数据本轮未取得。
- 「未找到」不等于「不存在」。GeoComposer、SPAS 官方代码、PARA 分发渠道、Venus 之外的 aesthetic guidance 实现，都可能存在而本轮未检索到。
- Unsplash License 与 Unsplash Full Dataset 条款本轮未做法律核验。
- 商业产品（手机厂商相机、第三方 App）本轮未核查。
- 本报告不含任何模型推理结果，也不构成对任何项目技术质量的评价，只回答「能否合法、可复现地使用」。

## 5. 证据文件索引

| 文件 | 内容 |
| --- | --- |
| `work/audit/source_audit.json` | GitHub API 核验记录（含 403 限额证据）与搜索结果 |
| `work/audit/readme_audit.json` | 15 个仓库的 README 摘要、LICENSE 探测、依赖文件、关键词命中 |
| `work/audit/hf_cards.json` | 11 个 HuggingFace 模型/数据集的许可字段、文件数、卡片原文命中 |
| `work/audit/github_repo_meta_remote.json` | 远端读取的 8 条仓库元数据及其来源说明 |
| `scripts/fetch_source_audit.py` | 仓库与搜索核验脚本 |
| `scripts/fetch_readme_audit.py` | README/LICENSE/依赖核验脚本 |
| `scripts/fetch_hf_cards.py` | HuggingFace 卡片核验脚本 |
| `src/diagnostics/probe_extra_sources.py` | Venus / NBV / 上游基座许可补充探针 |
