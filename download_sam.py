"""Download the SAM 3D Body files required by ExMR and register their receipts."""
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from mocap.models import MODELS_LIST, SAM_MANUAL_FILES, SAM_REV, ready
from mocap.paths import MODELS
from mocap.storage import atomic_json, sha256

ORDER = ('flow_sam_config', 'flow_mhr', 'flow_sam')


def human(size):
    value = float(size)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if value < 1024:
            return f'{value:.1f} {unit}'
        value /= 1024
    return f'{value:.1f} TB'


def read_token():
    token = os.environ.get('HF_TOKEN') or os.environ.get('HUGGING_FACE_HUB_TOKEN')
    if token:
        return token.strip()
    candidates = [Path.home() / '.cache' / 'huggingface' / 'token']
    hf_home = os.environ.get('HF_HOME')
    if hf_home:
        candidates.insert(0, Path(hf_home) / 'token')
    for candidate in candidates:
        if candidate.is_file():
            value = candidate.read_text(encoding='utf-8').strip()
            if value:
                return value
    return None


def download(url, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    part = destination.parent / (destination.name + '.part')
    done = part.stat().st_size if part.is_file() else 0
    headers = {'User-Agent': 'Mozilla/5.0'}
    token = read_token()
    if token:
        headers['Authorization'] = f'Bearer {token}'
    request = urllib.request.Request(url, headers=headers)
    if done:
        request.add_header('Range', f'bytes={done}-')
    try:
        response = urllib.request.urlopen(request, timeout=120)
    except urllib.error.HTTPError as error:
        if error.code in (401, 403):
            hint = 'No Hugging Face token found. Set HF_TOKEN environment variable first.'
            if token:
                hint = ('A token was sent but access was denied. Open the repository page, '
                        'click "Agree and access repository", then run this script again.')
            raise SystemExit(f'HTTP {error.code}: {url}\n{hint}') from None
        raise SystemExit(f'HTTP {error.code}: {url}') from None
    if response.getcode() != 206:
        done = 0
    total = done + int(response.headers.get('Content-Length') or 0)
    marker = time.time()
    with part.open('ab' if done else 'wb') as out:
        while True:
            chunk = response.read(1024 * 1024)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            now = time.time()
            if total and now - marker >= 2:
                marker = now
                print(f'\r  {human(done)} / {human(total)} ({done * 100 // total}%)', end='', flush=True)
    response.close()
    print()
    part.replace(destination)


def main():
    print('Model root:', MODELS)
    override = os.environ.get('RGB_MOCAP_DATA')
    if override:
        print('WARNING: RGB_MOCAP_DATA is set ->', override)
    models = sorted((m for m in MODELS_LIST if m.key in ORDER), key=lambda m: m.minimum_bytes)
    for model in models:
        url = f'{model.url}/resolve/{SAM_REV}/{SAM_MANUAL_FILES[model.key]}'
        print(f'\n{model.name}\n  target: {model.relative}')
        if ready(model):
            print('  already ready, skip')
            continue
        if model.path.is_file() and model.path.stat().st_size >= model.minimum_bytes:
            print('  file exists, verifying sha256...')
            if sha256(model.path) != model.expected_sha256:
                raise SystemExit('  sha256 mismatch. Delete the file and run again.')
        else:
            print('  downloading:', url)
            download(url, model.path)
            if sha256(model.path) != model.expected_sha256:
                raise SystemExit('  sha256 mismatch. Delete the file and run again.')
        stat = model.path.stat()
        atomic_json(model.path.with_suffix(model.path.suffix + '.receipt.json'),
                    dict(source=url, bytes=stat.st_size, sha256=model.expected_sha256,
                         stat=[stat.st_size, stat.st_mtime_ns]))
        print('  READY' if ready(model) else '  receipt written but ready() check failed')
    print('\nAll SAM files ready. Reopen Model Manager in the app to refresh.')


if __name__ == '__main__':
    main()
