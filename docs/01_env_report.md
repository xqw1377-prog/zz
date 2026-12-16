# ZZ-P2-001 环境检测报告

采集时间：2026-12-16（UTC 05:40 左右）
采集方式：\`src/env_probe.py\` 实测，原始数据见 \`logs/env_probe.json\`。

## 1. 硬件

| 项目 | 实测值 |
|---|---|
| 操作系统 | Windows 11（版本 10.0.26300，x64） |
| CPU | 12th Gen Intel(R) Core(TM) i5-12400T，6 物理核 / 12 逻辑核 |
| 内存 | 15.69 GB（运行实验时系统占用 90%–96%） |
| 磁盘 | C 盘总 475.5 GB，剩余 49.3 GB |
| 独立 GPU | **无** |
| 核显 | Intel(R) UHD Graphics 730，驱动 31.0.101.5445，AdapterRAM 128 MB |

## 2. CUDA / 深度学习加速

| 项目 | 实测值 |
|---|---|
| \`nvidia-smi\` | 不存在（命令未找到） |
| \`nvcc\` | 不存在（命令未找到） |
| \`torch.cuda.is_available()\` | False，device_count = 0 |

结论：**本机只能做 CPU 推理**。所有需要 CUDA 的方案在本机不具备运行条件。

## 3. Python 与依赖

| 项目 | 实测值 |
|---|---|
| Python | 3.12.10（项目虚拟环境 \`.venv\`） |
| 另装 Python | 3.14.3（\`C:\Python314\`，本项目未使用） |
| torch | 2.15.0+cpu |
| torchvision | 0.29.2+cpu |
| pyiqa | 0.1.17 |
| open_clip | 4.3.0 |
| opencv-python-headless | cv2 5.1.0 |
| scipy | 1.18.1 |
| numpy | 2.5.4 |
| Pillow | 13.0.0 |
| psutil | 7.2.2 |
| pytest | 已安装，8 项流程自检全部通过 |
| TensorFlow 环境（\`.venv-tf\`，独立虚拟环境） | tensorflow-cpu 2.22.0、Keras 3.16.0、jax 0.12.1、flax 0.12.12 |

### 3.1 内存压力（影响所有耗时数字）

实测系统内存占用 91.8%，可用仅 1.29 GB，Windows 内存压缩进程占用 3.2 GB，
占用大户为 Cursor、浏览器等与本项目无关的常驻程序。
这直接导致推理耗时异常偏高（例如 MobileNet 在 224×224 上单次约 6 秒）。
**本报告与实验报告中的所有耗时数字都带有"内存受限"这一环境前提**，不能直接外推到内存充足的机器。

## 4. 其他工具

| 项目 | 实测值 |
|---|---|
| git | 2.56.1.windows.2 |
| WSL | 仅有一个 \`docker-desktop\` 发行版且处于 Stopped 状态，**没有可用的 Linux 环境** |

WSL 这一项很关键：PhotoGuider 的实时推理要求 Linux x86-64，本机无法满足。

## 5. 网络连通性

| 目标 | HTTP 状态码 |
|---|---|
| pypi.org | 200 |
| huggingface.co | 200 |
| github.com | 200 |
| hf-mirror.com | 200 |

## 6. 已下载的模型权重（位于 \`models/torch/hub/pyiqa/\`）

| 文件 | 大小 | 对应模型 |
|---|---|---|
| cfanet_nr_koniq_res50-9a73138b.pth | 172.80 MB | TOPIQ-NR |
| musiq_ava_ckpt-e8d3f067.pth | 103.59 MB | MUSIQ-AVA |
| sac%2Blogos%2Bava1-l14-linearMSE.pth | 3.54 MB | LAION aesthetic 线性头 |
| musiq_koniq_ckpt-e95806b9.pth | 103.58 MB | 冒烟测试时下载 |
| musiq_spaq_ckpt-358bb6af.pth | 103.58 MB | 冒烟测试时下载 |
| NIMA_InceptionV2_ava-b0c77c00.pth | 207.93 MB | 冒烟测试时下载 |
| NIMA_koniq-250367ae.pth | 207.86 MB | 冒烟测试时下载 |
| HyperIQA-resnet50-koniq10k-c96c41b1.pth | 104.75 MB | 冒烟测试时下载 |
| ckpt_koniq10k.pt | 518.17 MB | 冒烟测试时下载 |

说明：只有前三个权重被本轮正式实验使用；其余是筛选阶段冒烟测试留下的，本轮未使用。

## 7. 对本轮工作的直接约束

1. **无 GPU、无 CUDA、无 Linux**：PhotoGuider 的实时推理（要求 NVIDIA GPU + CUDA 12.8 + 约 75 GB 磁盘）在本机不可行；ShutterMuse 的 9B 级 BF16 模型也无法在 16 GB 内存的 CPU 上运行。
2. **内存紧张**：运行三模型并行评分时系统内存占用达到 90%–96%，是本轮耗时波动的主要来源之一。
3. **CPU 推理必须控制输入尺寸**：pyiqa 默认按原图分辨率推理，一张 3904×2604 的照片单次推理需要 160–250 秒；把输入长边固定为 384 后降到 0.5–2.7 秒。相关实测见 \`logs/smoke_models.jsonl\` 与 \`logs/smoke_resized.jsonl\`。
