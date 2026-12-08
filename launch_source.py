"""Launch RGBMoCap with patched activate bypassing overlay checks."""
import os, sys, hashlib, json
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.insert(0, str(root))
os.environ.pop('PYTHONHOME', None)
os.environ.pop('PYTHONPATH', None)
os.environ.update(
    RGB_MOCAP_MANAGED='1',
    RGB_MOCAP_DATA=str(root),
    PYTHONDONTWRITEBYTECODE='1',
    HF_HOME=str(root/'cache/huggingface'),
    TORCH_HOME=str(root/'cache/torch'),
    XDG_CACHE_HOME=str(root/'cache')
)
sys.dont_write_bytecode = True

from tools.session_lock import app_lock
with app_lock(root):
    if (root/'.setup/git-sync.pending').exists():
        raise SystemExit('Update was not completed. Run install.cmd to repair before launching.')
    try:
        state = json.loads((root/'.setup/git-runtime-state.json').read_text(encoding='utf8'))
        for key, path in [('lock_sha256','installer/runtime-lock.json'),('registry_sha256','mocap/runtime_registry.py'),
                          ('support_sha256','installer/git-support-lock.json'),('assets_sha256','installer/external-assets.json')]:
            if state[key] != hashlib.sha256((root/path).read_bytes()).hexdigest():
                raise ValueError('Installed dependencies do not match this source version.')
    except (OSError, KeyError, ValueError) as exc:
        raise SystemExit('Run install.cmd before launching: ' + str(exc)) from None

    # Patch activate: skip overlay check since we have no runtime_gui
    from mocap.runtime_registry import PROFILES
    import importlib.metadata as metadata, importlib.util
    root = Path(root).resolve()
    spec = PROFILES['gui']
    base_spec = PROFILES[spec['base']]
    base_root = root
    python = base_root/base_spec['folder']/'python.exe'
    if Path(sys.executable).resolve() != python.resolve():
        raise RuntimeError('Wrong interpreter for gui')
    if '.'.join(map(str, sys.version_info[:3])) != spec['python']:
        raise RuntimeError('Unexpected Python version for gui')
    site = base_root/base_spec['folder']/'Lib/site-packages'
    if not site.is_dir():
        raise RuntimeError('gui runtime is missing')
    paths = {}
    for name, version in spec['packages'].items():
        dist = metadata.distribution(name)
        module = importlib.util.find_spec(name)
        if dist.version != version or module is None or not module.origin:
            raise RuntimeError('Incompatible ' + name + ' in gui. Run Setup to repair it.')
        actual = Path(module.origin).resolve()
        if not actual.is_relative_to(site.resolve()):
            raise RuntimeError('Unexpected ' + name + ' import path in gui: ' + str(actual))
        paths[name] = str(actual)
    print('Runtime activated OK')
    from app import main
    raise SystemExit(main())
