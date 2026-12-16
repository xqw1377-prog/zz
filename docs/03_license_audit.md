# ZZ-P2-001 模型、权重与训练数据商业授权核查

核查日期：2026-12-16。核查人：本轮研发会话。
**本文件不是法律意见**；凡标注"禁止或未明确"的条目，必须由法务确认后才能进入商用产品。

## 0. 最重要的结论（先看这一条）

**本轮实际运行的三个候选模型，全部通过 pyiqa（IQA-PyTorch）加载，而 pyiqa 的许可证是 PolyForm Noncommercial 1.0.0——只允许非商业用途。**

证据：\`https://raw.githubusercontent.com/chaofengc/IQA-PyTorch/main/LICENSE\`（已读原文）。

这意味着：
- 本轮实验可以作为**研发评估**使用；
- 但**不能直接把这套实现放进商用产品**，需要换成许可允许的实现或另行取得授权；
- TOPIQ 的官方实现就是这个仓库，因此 TOPIQ 本身也落在同一限制下。

## 1. 主表

| 对象 | 类型 | 许可证 | 商用 | 关键限制 | 证据来源 | 核实状态 |
|---|---|---|---|---|---|---|
| pyiqa / IQA-PyTorch | 代码 | **PolyForm Noncommercial 1.0.0** | **禁止** | 仅限非商业用途；分发须附带条款 | GitHub LICENSE 原文 | 已读原文 |
| pyiqa 收集的数据集 | 数据 | 各自原始条款 | 需逐个判断 | README 原文："we only collect the datasets for academic, research, and educational purposes" | GitHub README 原文 | 已读原文 |
| TOPIQ-NR 权重 \`cfanet_nr_koniq_res50\` | 权重 | 未见独立许可声明 | **未明确** | 通过非商业工具链分发；训练数据含 KonIQ-10k | pyiqa 模型卡与下载目录 | 未核实 |
| MUSIQ 代码（google-research/musiq） | 代码 | Apache-2.0（仓库根 LICENSE） | 允许 | 仓库声明 "This is not an official Google product" | google-research LICENSE 原文 | 已读原文 |
| MUSIQ-AVA 权重 | 权重 | 未见独立许可声明 | **未明确** | 训练于 AVA 数据集，AVA 许可需单独确认 | google-research/musiq README | 已读原文（README 未写许可） |
| AVA 数据集 | 数据 | **未核实** | **未明确** | 第三方分发页标注 "No license specified" | 学术 Torrents 页面（二手） | **未核实** |
| KonIQ-10k 数据集 | 数据 | **未核实** | **未明确** | 官方 DaRUS 页面未取到许可条款正文 | DaRUS 页面（未取到条款） | **未核实** |
| LAION aesthetic predictor（V1 仓库） | 代码+权重 | MIT | 允许 | 需保留版权声明 | GitHub LICENSE 原文 | 已读原文 |
| improved-aesthetic-predictor（含 v2 头 \`sac+logos+ava1-l14-linearMSE.pth\`） | 代码+权重 | Apache-2.0 | 允许 | 需保留声明；训练数据含 AVA（见上） | GitHub LICENSE 原文 | 已读原文 |
| CLIP ViT-L/14 权重（openai/clip-vit-large-patch14） | 权重 | **HF 模型卡无 license 字段** | **未明确** | 模型卡原文："It was not developed for general model deployment" | HF 模型卡原文 | 已读原文 |
| OpenAI CLIP 代码 | 代码 | MIT | 允许 | — | PhotoGuider 第三方清单 | 二手（未复核） |
| open_clip | 代码 | MIT | 允许 | — | PhotoGuider 第三方清单 | 二手（未复核） |
| DINOv3 权重 | 权重 | **DINOv3 License（Meta 自定义）** | **需条件** | 非 OSI 标准许可；含禁止逆向、贸易管制、发布须致谢、Meta 可单方修改条款等条款 | GitHub LICENSE.md 原文 | 已读原文 |
| InSPyReNet 代码 | 代码 | MIT | 允许 | — | PhotoGuider 第三方清单 | 二手（未复核） |
| InSPyReNet 权重 | 权重 | **未声明** | **禁止/未明确** | PhotoGuider 清单标注 "Undeclared" | PhotoGuider THIRD_PARTY_LICENSES.md | 二手（未复核） |
| FGAesQ（FG-IAA） | 代码+权重 | **无 LICENSE 文件** | **禁止/未明确** | PhotoGuider 清单标注未声明条款 | PhotoGuider THIRD_PARTY_LICENSES.md | 二手（未复核） |
| Venus-Q-Stage2 | 权重 | **未声明** | **禁止/未明确** | HF 无模型卡、无 LICENSE | PhotoGuider THIRD_PARTY_LICENSES.md | 二手（未复核） |
| Segment Anything（SAM）代码与 ViT-B 权重 | 代码+权重 | Apache-2.0 | 允许 | — | PhotoGuider 第三方清单 | 二手（未复核） |
| Qwen2.5-VL-7B-Instruct | 权重 | Apache-2.0（HF 元数据） | 允许 | 无独立 LICENSE 文件 | PhotoGuider 第三方清单 | 二手（未复核） |
| Qwen3-VL-8B-Instruct（ShutterMuse 基座） | 权重 | Apache-2.0（HF 元数据） | 允许 | — | HF 模型卡原文 | 已读原文 |
| LightGBM / scikit-learn / transformers / PEFT / bitsandbytes | 代码 | MIT / BSD-3 / Apache-2.0 / Apache-2.0 / MIT | 允许 | — | PhotoGuider 第三方清单 | 二手（未复核） |
| FCDB 数据集 | 数据 | 标注 MIT；**图片仅限研究用途** | **禁止（图片）** | 作者镜像声明 "intended for research purposes only" | PhotoGuider DATA_TERMS.md | 二手（未复核） |
| FLMS 数据集 | 数据 | "only for research purpose" | **禁止** | — | PhotoGuider DATA_TERMS.md | 二手（未复核） |
| GAICD 数据集 | 数据 | **无数据集许可** | **禁止/未明确** | 仓库无 LICENSE；README 提及方法有 PCT 专利 | PhotoGuider DATA_TERMS.md | 二手（未复核） |
| Poly Haven HDRIs | 数据 | CC0 1.0 | 允许 | — | PhotoGuider DATA_TERMS.md | 二手（未复核） |
| ShutterMuse 代码 | 代码 | **未声明**（仓库 license 为 TODO） | **禁止/未明确** | — | GitHub 仓库信息与 README | 已读原文 |
| ShutterMuse 模型权重 | 权重 | **HF 模型卡无 license 字段** | **禁止/未明确** | — | HF 模型卡原文 | 已读原文 |
| CaptureGuide-Bench 数据集 | 数据 | \`other\`；模型卡写"research use" | **禁止** | — | HF 数据集卡原文 | 已读原文 |
| PhotoGuider 代码 | 代码 | Apache-2.0 | 允许 | — | GitHub README 原文 | 已读原文 |
| PhotoGuider 发布资产 | 衍生数据 | **研究用途限制** | **禁止** | DATA_TERMS.md 原文：含第三方研究数据集衍生材料的资产"for research purposes only" | PhotoGuider DATA_TERMS.md | 已读原文 |
| 本轮实验样本（Wikimedia Commons） | 数据 | CC0 / 公有领域 | 允许 | 逐张留档于 \`samples/manifest_*.json\` | Commons API extmetadata | 已读原文 |

## 2. 必须由法务确认的高风险项

1. **pyiqa / IQA-PyTorch：PolyForm Noncommercial 1.0.0**。本轮三个候选模型的运行全部依赖它。这是本轮最直接的商用阻断项。
2. **ShutterMuse 全家桶（代码、权重、数据集）均无商业授权依据**。仓库明确写着许可证"待补"。
3. **PhotoGuider 不是"Apache-2.0 所以可以商用"**：它的代码是 Apache-2.0，但它依赖的 DINOv3（自定义许可）、CLIP ViT-L/14 权重（无许可标签且模型卡声明非为部署而设计）、InSPyReNet 权重（未声明）、FGAesQ（无许可）、Venus（未声明）都是商用风险项；其发布资产本身还带研究用途限制。
4. **构图裁切领域的标准数据集（FCDB / FLMS / GAICD）全部不能商用**，其中 GAICD 还涉及方法专利。因此**不能用它们做产品级验收数据**。
5. **AVA 与 KonIQ-10k 的许可本轮未能核实**，而 MUSIQ-AVA、TOPIQ-NR 的训练数据都涉及它们。
6. **DINOv3 自定义许可**含"Meta 可单方修改条款"以及贸易管制条款，需法务逐条确认。

## 3. 核查方法与局限

- 已读原文的条目：直接读取了 GitHub 的 LICENSE 文件、README 原文、Hugging Face 模型卡原文。
- 标注"二手（未复核）"的条目：来自 PhotoGuider 仓库的 \`THIRD_PARTY_LICENSES.md\` 与 \`DATA_TERMS.md\`。该文档自述其条款核验日期为 2026-08-30。本轮**没有逐条回到原始来源复核**，因此只能作为线索，不能作为结论。
- **AVA 与 KonIQ-10k 的许可未能核实**：尝试读取 KonIQ 官方 DaRUS 页面未取到许可条款正文；AVA 仅取到第三方分发页的"No license specified"标注。
- 本轮没有核查：TOPIQ 论文中训练数据的完整构成、LAION aesthetic v2 头训练数据（SAC / LOGOS）的许可、Venus 与 FGAesQ 的一手仓库。
- 本文件不构成法律意见。
