# -*- coding: utf-8 -*-
"""环境探针：采集本机 CPU/GPU/CUDA/Python/依赖/模型权重/网络等事实，输出 logs/env_probe.json。"""
import json
import os
import platform
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def sh(cmd):
    try:
        p = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=60)
        return {"rc": p.returncode, "out": p.stdout.strip()[:4000], "err": p.stderr.strip()[:1000]}
    except Exception as e:  # noqa: BLE001
        return {"rc": -1, "out": "", "err": str(e)[:300]}


def main():
    import psutil
    out = {}
    out["platform"] = {
        "system": platform.system(), "release": platform.release(),
        "version": platform.version(), "machine": platform.machine(),
    }
    out["python"] = {"executable": sys.executable, "version": sys.version}
    out["cpu"] = {
        "logical": psutil.cpu_count(logical=True),
        "physical": psutil.cpu_count(logical=False),
        "name": sh('powershell -NoProfile -Command "(Get-CimInstance Win32_Processor).Name"')["out"],
    }
    vm = psutil.virtual_memory()
    out["memory"] = {"total_gb": round(vm.total / 1024 ** 3, 2), "used_pct": vm.percent}
    du = shutil.disk_usage(ROOT)
    out["disk"] = {"total_gb": round(du.total / 1024 ** 3, 1), "free_gb": round(du.free / 1024 ** 3, 1)}
    out["gpu"] = sh('powershell -NoProfile -Command "Get-CimInstance Win32_VideoController | '
                    'Select-Object Name,DriverVersion,AdapterRAM | ConvertTo-Json -Compress"')
    out["nvidia_smi"] = sh("nvidia-smi")
    out["nvcc"] = sh("nvcc --version")
    out["wsl"] = sh("wsl.exe -l -v")
    out["git"] = sh("git --version")

    pkgs = {}
    for m in ("torch", "torchvision", "pyiqa", "open_clip", "cv2", "scipy", "numpy",
              "PIL", "psutil", "requests"):
        try:
            mod = __import__(m)
            pkgs[m] = getattr(mod, "__version__", "unknown")
        except Exception as e:  # noqa: BLE001
            pkgs[m] = "MISSING (%s)" % type(e).__name__
    out["packages"] = pkgs

    import torch
    out["torch_cuda"] = {"available": torch.cuda.is_available(),
                         "device_count": torch.cuda.device_count(),
                         "threads": torch.get_num_threads()}

    wdir = os.path.join(ROOT, "models", "torch", "hub", "pyiqa")
    weights = []
    if os.path.isdir(wdir):
        for fn in sorted(os.listdir(wdir)):
            p = os.path.join(wdir, fn)
            if os.path.isfile(p):
                weights.append({"file": fn, "size_mb": round(os.path.getsize(p) / 1024 ** 2, 2)})
    out["downloaded_weights"] = weights

    net = {}
    for name, url in (("pypi", "https://pypi.org/simple/"), ("huggingface", "https://huggingface.co"),
                      ("github", "https://github.com"), ("hf_mirror", "https://hf-mirror.com")):
        r = sh('curl.exe -s -m 15 -o NUL -w "%%{http_code}" %s' % url)
        net[name] = r["out"]
    out["network_http_code"] = net

    path = os.path.join(ROOT, "logs", "env_probe.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
