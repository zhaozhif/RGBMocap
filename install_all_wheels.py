"""Install all wheels (including newly downloaded) via direct extraction."""
import os, shutil, zipfile, sys
from pathlib import Path

ROOT = Path(r"d:\code\python\huludao\白膜\ExMR\RGBMocap_clone")
SITE = ROOT / "runtime_exmr" / "Lib" / "site-packages"
DL   = ROOT / ".setup" / "downloads" / "exmr"

def extract_wheel(whl_path):
    print(f"  {whl_path.name} ...", flush=True)
    with zipfile.ZipFile(whl_path) as zf:
        entries = zf.namelist()
        for entry in entries:
            target = SITE / entry.replace("/", os.sep)
            if target.exists():
                if target.is_dir():
                    shutil.rmtree(target)
                else:
                    target.unlink()
        for entry in entries:
            target = SITE / entry.replace("/", os.sep)
            if entry.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(entry) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst, length=4*1024*1024)
    print(f"    ok", flush=True)

# Install all wheels (skip already-installed ones silently)
count = 0
for whl in sorted(DL.glob("*.whl")):
    extract_wheel(whl)
    count += 1
print(f"\nExtracted {count} wheels total.")

# Validation
print("\n=== Validation ===", flush=True)
os.chdir(ROOT)
sys.path.insert(0, str(SITE))
import torch, numpy, scipy, timm, matplotlib
print(f"torch     {torch.__version__}  cuda={torch.cuda.is_available()}")
print(f"numpy     {numpy.__version__}")
print(f"scipy     {scipy.__version__}")
print(f"timm      {timm.__version__}")
print(f"matplotlib {matplotlib.__version__}")
import smplx, einops, filelock, pycolmap, pyglet, OpenGL, pyparsing
import lightning_fabric, tqdm, trimesh, yacs, typing_extensions
import torchvision
print(f"smplx          ok")
print(f"einops         ok")
print(f"pycolmap       ok")
print(f"pyglet         {pyglet.version}")
print(f"OpenGL         ok")
print(f"pyparsing      {pyparsing.__version__}")
print(f"lightning_fabric ok")
print(f"tqdm           {tqdm.__version__}")
print(f"trimesh        ok")
print(f"yacs           ok")
print(f"typing_extentions {typing_extensions.__version__}")
print(f"torchvision    {torchvision.__version__}")
print("\nALL PACKAGES INSTALLED AND VALIDATED!")
