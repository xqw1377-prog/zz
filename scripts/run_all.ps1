# ZZ-P2-001 一键复现脚本（Windows PowerShell）
# 用法：powershell -ExecutionPolicy Bypass -File scripts\run_all.ps1
# 前提：已创建 .venv 并安装依赖（见 README 或 docs/01_env_report.md）

$ErrorActionPreference = 'Stop'
Set-Location (Split-Path -Parent $PSScriptRoot)
$py = '.\.venv\Scripts\python.exe'

Write-Host '[1/7] 环境探针'
& $py src\env_probe.py | Out-Null

Write-Host '[2/7] 流程自检（8 项）'
& $py -m pytest tests -q

Write-Host '[3/7] 下载真实摄影样本（CC0 / 公有领域，来自 Wikimedia Commons）'
& $py src\fetch_samples.py --group pos --limit 20
& $py src\fetch_samples.py --group neg --limit 20 --max-examine 600
& $py src\make_contact_sheet.py

Write-Host '[4/7] 核心实验：构图候选裁切搜索与排序（正向集 19 张 × 32 候选 × 3 模型 + 规则基线）'
& $py src\run_experiment.py --mode crops --group pos --max-n 32 --threads 6 --tag crops_pos

Write-Host '[5/7] 分辨率混淆对照实验'
& $py src\control_resolution.py

Write-Host '[6/7] 同行评审标签判别实验（全画幅打分）'
& $py src\run_experiment.py --mode full --group pos --tag full_pos --threads 6 --no-visuals
& $py src\run_experiment.py --mode full --group neg --tag full_neg --threads 6 --no-visuals

Write-Host '[7/7] 评估与指标汇总'
& $py src\evaluate.py --records results\crops_pos_records.jsonl --tag crops_pos

Write-Host '完成。结果见 results\，日志见 logs\。'
