"""Force-install missing packages by direct wheel extraction."""
import os, shutil, sys, zipfile
from pathlib import Path

ROOT = Path(r"d:\code\python\huludao\白膜\ExMR\RGBMocap_clone")
SITE = ROOT / "runtime_exmr" / "Lib" / "site-packages"
DL   = ROOT / ".setup" / "downloads" / "exmr"

def extract_wheel(whl_path: Path) -> None:
    name = whl_path.stem
    dist_info = f"{name.replace('-','_')}-{whl_path.suffix.split('-')[-1].split('+')[0] if '+' in whl_path.suffix else ''}"
    # correct dist-info: e.g. torch-2.8.0+cu128.dist-info
    parts = whl_path.name.split('-')
    version_tag = parts[1] if len(parts) > 1 else ""
    di_name = f"{parts[0]}-{version_tag}.dist-info"

    print(f"  extracting {whl_path.name} ...", flush=True)
    with zipfile.ZipFile(whl_path) as zf:
        entries = zf.namelist()
        for entry in entries:
            target = SITE / entry.replace("/", os.sep)
            if entry.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(entry) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=4*1024*1024)
        # Handle any existing dist-info (overwrite fully)
        di_src = [e for e in entries if e.startswith(di_name)]
        if di_src:
            # Remove old dist-info first
            di_target = SITE / di_name
            if di_target.exists():
                shutil.rmtree(di_target)
            for e in di_src:
                target = SITE / e.replace("/", os.sep)
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(e) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=4*1024*1024)

    sz = sum(f.stat().st_size for f in SITE.rglob("*") if f.is_file() and str(f).startswith(str(SITE / parts[0])))
    print(f"    done ({sz/1024/1024:.1f} MB)", flush=True)

# Packages to install - find their wheels
to_install = [
    "torch-2.8.0+cu128-cp312-cp312-win_amd64.whl",
    "timm-0.9.12-py3-none-any.whl",
    "scipy-1.15.2-cp312-cp312-win_amd64.whl",
    "smplx-0.1.28-py3-none-any.whl",
    "pyrender-0.1.45-py3-none-any.whl",
    "roma-1.5.6-py3-none-any.whl",
    "safetensors-0.7.0-cp38-abi3-win_amd64.whl",
    "lap-0.5.13-cp312-cp312-win_amd64.whl",
    "psutil-7.2.2-cp37-abi3-win_amd64.whl",
    "pycolmap-3.11.1-cp312-cp312-win_amd64.whl",
    "pyglet-1.5.31-py3-none-any.whl",
    "pyopengl-3.1.10-py3-none-any.whl",
    "pyparsing-3.3.3-py3-none-any.whl",
    "pytorch_lightning-2.6.6-py3-none-any.whl",
    "accelerate-1.15.0-py3-none-any.whl",
    "einops-0.8.1-py3-none-any.whl",
    "filelock-3.32.3-py3-none-any.whl",
    "matplotlib-3.11.2-cp312-cp312-win_amd64.whl",
    "numpy-2.3.5-cp312-cp312-win_amd64.whl",
]

for fname in to_install:
    whl = DL / fname
    if not whl.exists():
        print(f"MISSING: {fname}", flush=True)
        continue
    extract_wheel(whl)

# Final validation
print("\n=== Validation ===", flush=True)
os.chdir(ROOT)
sys.path.insert(0, str(SITE))
import torch
import numpy as np
import scipy
import timm
print(f"torch     {torch.__version__}  cuda={torch.cuda.is_available()}")
print(f"numpy     {np.__version__}")
print(f"scipy     {scipy.__version__}")
print(f"timm      {timm.__version__}")
import matplotlib; print(f"matplotlib {matplotlib.__version__}")
print("\nAll OK!")
