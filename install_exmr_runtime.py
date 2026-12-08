"""Install the pinned runtime_exmr environment from installer/runtime-lock.json."""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOCK = ROOT / "installer" / "runtime-lock.json"
PY_SRC = ROOT / ".setup" / "python" / "cpython-3.12.10-windows-x86_64-none"
RUNTIME = ROOT / "runtime_exmr"
WHEELS = ROOT / ".setup" / "downloads" / "exmr"
GROUP = "exmr"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(url: str, destination: Path, expected: str, size: int) -> None:
    if destination.is_file() and destination.stat().st_size == size:
        if sha256(destination) == expected:
            print(f"  cached {destination.name}", flush=True)
            return
        destination.unlink()
    part = destination.with_suffix(destination.suffix + ".part")
    started = time.time()
    for attempt in range(20):
        have = part.stat().st_size if part.is_file() else 0
        if have >= size:
            break
        request = urllib.request.Request(url)
        if have:
            request.add_header("Range", f"bytes={have}-")
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                if have and response.status != 206:
                    part.unlink(missing_ok=True)
                    continue
                with part.open("ab" if have else "wb") as out:
                    while True:
                        chunk = response.read(4 * 1024 * 1024)
                        if not chunk:
                            break
                        out.write(chunk)
                        have += len(chunk)
                        if have % (64 * 1024 * 1024) < 4 * 1024 * 1024:
                            speed = have / max(time.time() - started, 1e-6) / 1048576
                            print(f"    {have/1048576:8.1f} / {size/1048576:.1f} MB  {speed:5.1f} MB/s", flush=True)
        except Exception as error:
            print(f"    interrupted ({error}); resuming", flush=True)
    got = part.stat().st_size if part.is_file() else 0
    if got != size:
        raise ValueError(f"incomplete download for {destination.name}: {got} != {size}")
    digest = sha256(part)
    if digest != expected:
        part.unlink(missing_ok=True)
        raise ValueError(f"checksum mismatch for {destination.name}: {digest} != {expected}")
    part.replace(destination)
    print(f"  ok     {destination.name}", flush=True)


def pypi_artifact(name: str, version: str) -> tuple[str, str, str, int]:
    with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=60) as response:
        data = json.load(response)
    for entry in data["urls"]:
        if entry["filename"].endswith(".whl"):
            return entry["url"], entry["filename"], entry["digests"]["sha256"], entry["size"]
    for entry in data["urls"]:
        if entry["filename"].endswith(".tar.gz"):
            return entry["url"], entry["filename"], entry["digests"]["sha256"], entry["size"]
    raise ValueError(f"no artifact published for {name} {version}")


def unpack_sdist(archive: Path, site: Path) -> None:
    import tarfile
    with tarfile.open(archive) as tar:
        tar.extractall(archive.parent / archive.stem)
    source = archive.parent / archive.stem
    copied = 0
    for entry in sorted(source.iterdir()):
        if not entry.is_dir() or entry.name.startswith((".", "_")) or entry.name in {"tests", "docs", "examples"}:
            continue
        if not (any(entry.glob("*.py")) or (entry / "__init__.py").is_file()):
            continue
        target = site / entry.name
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(entry, target)
        copied += 1
    if not copied:
        raise ValueError(f"no importable package found in {archive.name}")


def main() -> int:
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    group = next(item for item in lock["groups"] if item["key"] == GROUP)
    packages = group["packages"]
    print(f"runtime_exmr: {len(packages)} packages", flush=True)

    if not RUNTIME.is_dir():
        if not PY_SRC.is_dir():
            raise SystemExit(f"missing base interpreter: {PY_SRC}")
        print(f"copying interpreter -> {RUNTIME}", flush=True)
        shutil.copytree(PY_SRC, RUNTIME, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    python = RUNTIME / "python.exe"
    site = RUNTIME / "Lib" / "site-packages"
    site.mkdir(parents=True, exist_ok=True)
    WHEELS.mkdir(parents=True, exist_ok=True)

    wheel_paths: list[str] = []
    missing: list[dict] = []
    total = sum(item.get("bytes") or 0 for item in packages)
    print(f"download total: {total/1048576:.1f} MB", flush=True)
    for index, item in enumerate(packages, 1):
        name, version = item["name"], item["version"]
        filename = item["filename"]
        destination = WHEELS / filename
        print(f"[{index}/{len(packages)}] {name} {version} ({filename})", flush=True)
        url = item.get("url")
        expected = item["sha256"]
        size = item.get("bytes") or 0
        if not url:
            bundled = ROOT / "installer" / item.get("bundled", "")
            if bundled.is_file() and sha256(bundled) == expected:
                shutil.copy2(bundled, destination)
                wheel_paths.append(str(destination))
                continue
            url, filename, expected, size = pypi_artifact(name, version)
            destination = WHEELS / filename
            if not filename.endswith(".whl"):
                fetch(url, destination, expected, size)
                print(f"         extracting sdist", flush=True)
                unpack_sdist(destination, site)
                continue
        fetch(url, destination, expected, size)
        wheel_paths.append(str(destination))

    print("installing into site-packages ...", flush=True)
    command = [str(python), "-m", "pip", "install", "--no-deps", "--no-index",
               "--target", str(site), "--no-warn-script-location", *wheel_paths]
    result = subprocess.run(command, cwd=str(ROOT))
    if result.returncode:
        return result.returncode

    check = ("import sys;"
             "import torch,numpy,scipy,timm;"
             "print('torch',torch.__version__);"
             "print('numpy',numpy.__version__);"
             "print('scipy',scipy.__version__);"
             "print('timm',timm.__version__);"
             "print('cuda',torch.cuda.is_available())")
    return subprocess.run([str(python), "-I", "-X", "utf8", "-c", check], cwd=str(ROOT)).returncode


if __name__ == "__main__":
    sys.exit(main())
