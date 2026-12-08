"""Finish installing remaining packages."""
import os, shutil, zipfile, sys
from pathlib import Path

ROOT = Path(r"d:\code\python\huludao\白膜\ExMR\RGBMocap_clone")
SITE = ROOT / "runtime_exmr" / "Lib" / "site-packages"
DL   = ROOT / ".setup" / "downloads" / "exmr"

def extract_wheel(whl_path):
    parts = whl_path.name.split('-')
    di_prefix = f"{parts[0]}-{parts[1]}.dist-info/"
    print(f"  {whl_path.name} ...", flush=True)
    with zipfile.ZipFile(whl_path) as zf:
        entries = zf.namelist()
        # First pass: remove any stale files/dirs that conflict
        for entry in entries:
            target = SITE / entry.replace("/", os.sep)
            if target.exists():
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
        # Second pass: extract everything
        for entry in entries:
            target = SITE / entry.replace("/", os.sep)
            if entry.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(entry) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=4*1024*1024)
    print(f"    done", flush=True)

remaining = [
    "pycolmap-3.11.1-cp312-cp312-win_amd64.whl",
    "pyglet-1.5.31-py3-none-any.whl",
    "pyopengl-3.1.10-py3-none-any.whl",
    "pyparsing-3.3.3-py3-none-any.whl",
    "pytorch_lightning-2.6.6-py3-none-any.whl",
    "accelerate-1.15.0-py3-none-any.whl",
    "einops-0.8.1-py3-none-any.whl",
    "filelock-3.32.3-py3-none-any.whl",
]

for fname in remaining:
    whl = DL / fname
    if not whl.exists():
        print(f"MISSING: {fname}")
        continue
    extract_wheel(whl)

# Also install matplotlib, numpy, scipy (already extracted but verify)
extra = ["matplotlib-3.11.2-cp312-cp312-win_amd64.whl",
         "numpy-2.3.5-cp312-cp312-win_amd64.whl",
         "scipy-1.15.2-cp312-cp312-win_amd64.whl"]
for fname in extra:
    whl = DL / fname
    if whl.exists():
        extract_wheel(whl)

print("\n=== Final validation ===", flush=True)
os.chdir(ROOT)
sys.path.insert(0, str(SITE))
import torch, numpy, scipy, timm, matplotlib
print(f"torch     {torch.__version__}  cuda={torch.cuda.is_available()}")
print(f"numpy     {numpy.__version__}")
print(f"scipy     {scipy.__version__}")
print(f"timm      {timm.__version__}")
print(f"matplotlib {matplotlib.__version__}")
import smplx, einops, filelock
print(f"smplx     ok")
print(f"einops    {einops.__version__}")
print(f"filelock  {filelock.__version__}")
import pycolmap, pyglet, OpenGL, pyparsing
print(f"pycolmap  ok")
print(f"pyglet    {pyglet.version}")
print(f"OpenGL    ok")
print(f"pyparsing {pyparsing.__version__}")
import lightning_fabric
print(f"lightning_fabric ok")
print("ALL OK!")
