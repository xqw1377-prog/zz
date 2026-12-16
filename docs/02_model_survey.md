# ZZ-P2-001 模型普查与本机可运行性评估

评估基准：本机纯 CPU（i5-12400T 6 核 12 线程，15.69 GB 内存，49 GB 可用磁盘，无 GPU，无 CUDA，无可用 Linux）。

## 1. 结论先行

- **在本机真正跑起来的**：只有通用图像质量/美学评分模型（TOPIQ-NR、MUSIQ-AVA、LAION 美学头），且必须固定输入尺寸。
- **在本机跑不起来的**：ShutterMuse、PhotoGuider 的实时推理、以及所有需要 GPU 的方案。
- **本轮没有任何一个"专门做构图"的开源模型能在本机运行**。这是本阶段最重要的结构性结论。

## 2. 候选总表

| 名称 | 方向 | 论文/来源 | 代码仓库 | 权重可获取性 | 代码许可证 | 本机 CPU 可行性 |
|---|---|---|---|---|---|---|
| ShutterMuse | 拍摄时构图决策 + 人物姿态推荐 | arXiv 2606.25763（复旦 + StepFun） | github.com/lijayuTnT/ShutterMuse | HF ShutterMuse/ShutterMuse | **未声明**（仓库 license 字段为 TODO） | **不可行** |
| PhotoGuider | 构图感知裁切 + 360° 取景 | arXiv 2611.02897（联发科 + 台大 + 阳明交大） | github.com/NTUneillee/PhotoGuider | Release Assets | Apache-2.0（代码） | **实时推理不可行**；仅 CPU 基准复现路径 |
| TOPIQ-NR | 无参考图像质量 | arXiv 2308.03060 | github.com/chaofengc/IQA-PyTorch | pyiqa 自动下载 | **PolyForm Noncommercial 1.0.0** | **可运行**（0.99 秒/候选） |
| MUSIQ-AVA（经 pyiqa） | 美学评分（AVA 训练） | arXiv 2108.05997 | google-research/musiq | pyiqa 自动下载 | google-research 仓库 Apache-2.0 | **可运行**（0.71 秒/候选） |
| MUSIQ 官方实现（google-research） | 美学评分 | arXiv 2108.05997 | google-research/musiq | GCS 官方 ava_ckpt.npz | Apache-2.0 | **不可运行**（依赖已移除的旧版 flax API） |
| NIMA-MobileNet 美学分支（volflow） | 美学评分（AVA 训练） | arXiv 1609.03924 | github.com/volflow/image-quality-assessment | 仓库自带 hdf5 权重 | **Apache-2.0** | **可运行**（实测 224×224） |
| LAION aesthetic predictor | 美学评分（CLIP 特征上的线性头） | LAION-AI/aesthetic-predictor | github.com/LAION-AI/aesthetic-predictor | pyiqa 自动下载 | MIT（V1 仓库） | **可运行**（2.23 秒/候选） |
| NIMA | 美学评分 | arXiv 1609.03924 | pyiqa 实现 | pyiqa 自动下载 | 同 pyiqa | 可运行（0.72 秒） |
| CLIP-IQA | 无参考质量（CLIP 提示） | arXiv 2207.00696 | pyiqa 实现 | pyiqa 自动下载 | 同 pyiqa | 可运行（1.63 秒） |
| HyperIQA | 无参考质量 | arXiv 2006.04738 | pyiqa 实现 | pyiqa 自动下载 | 同 pyiqa | 勉强（5.6 秒） |
| MANIQA | 无参考质量 | arXiv 2204.08984 | pyiqa 实现 | pyiqa 自动下载 | 同 pyiqa | **不可行**（51–64 秒/张） |
| InSPyReNet | 主体分割 | — | github.com/plemeri/InSPyReNet | 随 transparent-background 自动下载 | 代码 MIT，**权重许可未声明** | 未在本轮验证 |
| DINOv3 | 显著性/特征 | Meta | github.com/facebookresearch/dinov3 | HF 需授权（gated） | **DINOv3 License（自定义）** | 未在本轮验证 |

说明：本轮只对 TOPIQ-NR、MUSIQ-AVA、LAION-AES 做了真实推理验证；其余"可运行"行来自同一工具链的实测耗时（\`logs/smoke_resized.jsonl\`），"未在本轮验证"表示没有实际跑过。

## 3. 本机可运行方案的最小依赖

| 方案 | 依赖 | 权重大小 | CPU 单图耗时（长边 384） |
|---|---|---|---|
| TOPIQ-NR | torch CPU + pyiqa | 172.8 MB | 0.99 秒 |
| MUSIQ-AVA | torch CPU + pyiqa | 103.6 MB | 0.71 秒 |
| LAION-AES | torch CPU + pyiqa（内部含 CLIP ViT-L/14） | 3.5 MB（头）+ CLIP 骨干 | 2.23 秒 |

共同前提：输入长边固定为 384。实测表明不固定尺寸时单张 3904×2604 照片需 160–250 秒。

## 4. 不可行方案的具体原因

### 4.1 ShutterMuse
- **授权**：GitHub 仓库 license 字段写的是 "License TODO: Add license information before public release"；HF 模型卡没有 license 字段；数据集 CaptureGuide-Bench 的 license 为 \`other\`，模型卡写明"released for research use"。**商用无授权依据。**
- **算力**：模型卡标注基座为 Qwen3-VL-8B-Instruct、精度 bfloat16、safetensors 分片权重。在 15.69 GB 内存的 CPU 上，8B 级 BF16 权重本身约占 16 GB，叠加激活与图像编码后必然内存溢出。（此为基于参数规模的推断，未实际尝试加载。）
- **依赖**：README 训练/推理脚本基于 conda + CUDA 环境，评测脚本需要多卡与外部 API Key。

### 4.2 PhotoGuider 实时推理
README 原文要求的条件：
- Linux x86-64，Python 3.12.7；
- NVIDIA GPU + CUDA 12.8 驱动（PyTorch 轮子固定为 cu128）；
- 磁盘约 45 GB（六个环境）+ 5 GB 首次权重，full 模式再加 18 GB（Venus），解释器再加 6 GB，合计约 75 GB；
- "Every stage runs on a 16 GB GPU at any input size"。

本机：无 GPU、无 CUDA、无 Linux（WSL 仅有 docker-desktop）、可用磁盘 49 GB。**四项条件全部不满足。**

### 4.3 PhotoGuider 的 CPU 路径能做什么
README 明确存在一条纯 CPU 路径：从冻结特征缓存复现 FCDB/FLMS 两张基准表（约 20 秒）。但：
- 它复现的是**论文的基准数字**，不是对用户自己照片的推理；
- 特征缓存只覆盖基准数据集的图片，无法用于我们的真实照片样本；
- 仍需要 Linux 环境与 \`envs/setup_envs.sh\`（依赖 apt）。

因此本轮**没有**对 PhotoGuider 做任何运行验证。

### 4.4 MUSIQ 官方实现为什么跑不起来（实测）

官方推理入口 \`musiq/run_predict_image.py\` 依赖 JAX/Flax。实测报错：

\`\`\`
ImportError: cannot import name 'nn' from 'flax'
\`\`\`

原因：官方代码使用 flax 0.3.x 的函数式 API（\`nn.Dense(x, ...)\`、\`nn.Module.apply\`、
三参数的 \`self.param(name, shape, init)\`、\`nn.is_stochastic()\`、\`nn.make_rng()\`），
这些在现代 flax 中已不存在；官方 \`requirements.txt\` 固定 \`flax==0.3.3\`，而该版本不支持 Python 3.12。

已下载官方 \`ava_ckpt.npz\`（163 MB）并尝试运行，结论是：**这不是配置问题，
而需要把模型移植到 \`flax.linen\` 并保证参数树与权重文件逐节点对应**，
属于开发工作量。在移植完成前，MUSIQ 只能通过 pyiqa（非商业许可）运行。

### 4.5 找到的可商用且可运行的替代：Apache-2.0 NIMA

\`volflow/image-quality-assessment\` 是 NIMA 的 Keras 实现，许可证为 Apache-2.0
（Copyright 2018 idealo internet GmbH，已读 LICENSE 原文），仓库自带：
- \`models/MobileNet/weights_mobilenet_aesthetic_0.07.hdf5\`（AVA 训练，美学分支）
- \`models/MobileNet/weights_mobilenet_technical_0.11.hdf5\`（TID2013 训练，技术分支）
- \`contrib/tf_serving/tfs_models/\` 下的 TF SavedModel

本机实测：模型加载 0.36 秒，224×224 单图推理约 6 秒（见 5.1 内存说明）。
已用它在 TensorFlow 2.22 + Keras 3 环境下跑通，并正在对主实验的同一批 608 个候选打分。

### 5.1 关于本机推理速度的重要说明

系统可用内存仅 1.29 GB（总 15.69 GB，占用 91.8%，Windows 内存压缩占用 3.2 GB），
机器处于持续内存压力下。MobileNet 在 224×224 上单次推理约 6 秒，
远高于该模型在正常内存条件下的水平，原因是内存换页而非模型本身。
这意味着本报告中的所有耗时数字都带有"内存受限"这一环境前提。

## 5. 证据来源（本轮实际打开的页面）

- https://raw.githubusercontent.com/NTUneillee/PhotoGuider/main/README.md
- https://raw.githubusercontent.com/NTUneillee/PhotoGuider/main/THIRD_PARTY_LICENSES.md
- https://raw.githubusercontent.com/NTUneillee/PhotoGuider/main/DATA_TERMS.md
- https://raw.githubusercontent.com/lijayuTnT/ShutterMuse/main/README.md
- https://huggingface.co/ShutterMuse/ShutterMuse/raw/main/README.md
- https://huggingface.co/datasets/ShutterMuse/CaptureGuide-Bench/raw/main/README.md
- https://raw.githubusercontent.com/chaofengc/IQA-PyTorch/main/LICENSE
- https://raw.githubusercontent.com/chaofengc/IQA-PyTorch/main/README.md
- https://raw.githubusercontent.com/google-research/google-research/master/musiq/README.md
- https://raw.githubusercontent.com/google-research/google-research/master/LICENSE
- https://raw.githubusercontent.com/LAION-AI/aesthetic-predictor/main/LICENSE
- https://raw.githubusercontent.com/christophschuhmann/improved-aesthetic-predictor/main/LICENSE
- https://raw.githubusercontent.com/facebookresearch/dinov3/main/LICENSE.md
- https://huggingface.co/Qwen/Qwen3-VL-8B-Instruct/raw/main/README.md
- https://huggingface.co/openai/clip-vit-large-patch14/raw/main/README.md
- 本机实测日志：\`logs/smoke_models.jsonl\`、\`logs/smoke_resized.jsonl\`、\`logs/env_probe.json\`
