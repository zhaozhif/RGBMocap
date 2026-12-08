"""Install RGBMoCap runtimes - concurrent wheel downloads + local pip install."""
import json, os, re, shutil, subprocess, sys, time, threading
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / '.setup' / 'bootstrap-git' / 'runtime-lock.json'
PY_PATH = str(ROOT / '.setup' / 'python' / 'cpython-3.10.22-windows-x86_64-none' / 'python.exe')
DL_DIR = ROOT / '.setup' / 'wheels'
DL_DIR.mkdir(parents=True, exist_ok=True)

TARGET_GROUPS = {'shared', 'gui', 'exmr'}

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'
_lock = threading.Lock()
_dl_ok = 0
_dl_fail = 0

def dl_one(url, dest):
    global _dl_ok, _dl_fail
    try:
        req = urllib.request.Request(url, headers={'User-Agent': UA})
        with urllib.request.urlopen(req, timeout=60) as r:
            data = r.read()
            dest.write_bytes(data)
            with _lock:
                _dl_ok += 1
                print(f"  [{_dl_ok}] OK {dest.name}", flush=True)
    except Exception as e:
        with _lock:
            _dl_fail += 1
            print(f"  FAIL {_dl_fail} {dest.name}: {e}", flush=True)

def download_all(pkg_list):
    """Download all wheels concurrently."""
    threads = []
    for p in pkg_list:
        url = p['url']
        fname = Path(urllib.request.urlsplit(url).path).name
        dest = DL_DIR / fname
        if dest.exists():
            continue
        t = threading.Thread(target=dl_one, args=(url, dest))
        threads.append(t)
        t.start()
    for t in threads:
        t.join()

with open(LOCK) as f:
    lock = json.load(f)

done_targets = set()
all_ok = True

for g in lock['groups']:
    if g['key'] not in TARGET_GROUPS:
        print(f"Skipping [{g['key']}]", flush=True)
        continue
    target_key = g['target']
    if target_key in done_targets:
        continue
    done_targets.add(target_key)

    target_dir = str(ROOT / target_key)
    pkgs = [p for p in g['packages'] if p.get('url')]
    bundled = [p for p in g['packages'] if p.get('bundled')]

    print(f"\n{'='*60}", flush=True)
    print(f"[{g['key']}] -> {target_key}/ ({len(pkgs)} download + {len(bundled)} bundled)", flush=True)

    # Download
    _dl_ok = 0
    _dl_fail = 0
    print(f"Downloading {len(pkgs)} wheels...", flush=True)
    download_all(pkgs)
    print(f"Downloads done: {_dl_ok} ok, {_dl_fail} failed", flush=True)

    # Collect wheel paths
    wls = []
    for p in pkgs:
        url = p['url']
        fname = Path(urllib.request.urlsplit(url).path).name
        dest = DL_DIR / fname
        if dest.exists():
            wls.append(str(dest))
        else:
            print(f"  MISSING: {fname}", flush=True)

    # Bundled
    for p in bundled:
        whl = ROOT / '.setup' / 'bootstrap-git' / p['bundled']
        if whl.exists():
            dest = DL_DIR / whl.name
            if not dest.exists():
                shutil.copy2(whl, dest)
            wls.append(str(dest))
            print(f"  BUNDLED: {whl.name}", flush=True)

    if not wls:
        print("No wheels to install.", flush=True)
        continue

    # Install via pip --no-index from downloaded wheels
    env = dict(os.environ)
    env['PYTHONIOENCODING'] = 'utf-8'
    cmd = [
        PY_PATH, '-m', 'pip', 'install',
        '--no-index', '--find-links', str(DL_DIR),
        '--break-system-packages',
        '--target', target_dir,
    ] + wls

    print(f"Installing {len(wls)} wheels via pip...", flush=True)
    t0 = time.time()
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600, env=env)
    elapsed = time.time() - t0
    ok = result.returncode == 0
    ins = [l for l in result.stdout.splitlines() if 'Successfully installed' in l]
    errs = [l for l in result.stderr.splitlines()
            if 'error' in l.lower() and ('not found' in l.lower() or 'fail' in l.lower())]
    print(f"  Exit={result.returncode} elapsed={elapsed:.1f}s", flush=True)
    if ins: print(f"  OK: {ins[-1]}", flush=True)
    if errs: print(f"  ERRS: {errs[:3]}", flush=True)
    if ok:
        print(f"OK [{g['key']}]", flush=True)
    else:
        all_ok = False
        print(f"FAILED [{g['key']}]", flush=True)

print(f"\nDone! targets: {list(done_targets)}", flush=True)
sys.exit(0 if all_ok else 1)
