"""Provision user-local dependencies and verify the installed whitebox skill."""
import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
CACHE = Path(os.environ.get('WHITEBOX_CACHE', Path.home()/'.cache/basic-whitebox')).resolve()
OS = platform.system()
ARCH = platform.machine().lower()
ARM = ARCH in ('arm64', 'aarch64')
WINDOWS = OS == 'Windows'
BLENDER = {
    ('Darwin', 'arm64'): ('macos-arm64.dmg','6409e21de80994db5f4c4a34486b6fd43cea21085b912f7491c53e923acb65a3'),
    ('Linux', 'x86_64'): ('linux-x64.tar.xz','a31f524fa99a527d3d52b7f5aaa68c34e1a19d5a1c9473f79c5cc610fd5b10e9'),
    ('Windows', 'amd64'): ('windows-x64.zip','0e631dad7d0cad6d5d18abdd2e2550f6c0213215334eda00ddbd3d22b96ecb2c'),
    ('Windows', 'arm64'): ('windows-arm64.zip','62047464d21ea954b997db94bf5518eac9240b900d98bb324bc02416ad892860')
}


def run(args, **kwargs):
    subprocess.run([str(x) for x in args], check=True, timeout=kwargs.pop('timeout', 900), **kwargs)


def fetch(url, dest):
    print('Downloading', url, flush=True)
    if shutil.which('curl'):
        run(['curl','--fail','--location','--silent','--show-error','--retry','2',
             '--proto','=https','--max-time','1200','-o',dest,url], timeout=1300)
    else:
        with urllib.request.urlopen(url, timeout=90) as source, dest.open('wb') as out:
            shutil.copyfileobj(source, out)


def check_model(blender):
    model = SKILL/'assets/models/limbed.blend'
    run([blender,'-b','--disable-autoexec',model,'--python-exit-code','5','--python-expr',
         "import bpy;assert bpy.data.objects.get('Scene_02_Limbed_Rig') is not None"])


def blender_path():
    candidates = [os.environ.get('WHITEBOX_BLENDER'), shutil.which('blender')]
    rel = {'Darwin':'Blender.app/Contents/MacOS/Blender','Linux':'blender','Windows':'blender.exe'}[OS]
    dest = CACHE/'blender-5.2.1'
    candidates.append(dest/rel)
    if OS == 'Darwin':
        candidates.extend(base/rel for base in [Path('/Applications'),Path.home()/'Applications'])
    elif WINDOWS:
        base = Path(os.environ.get('ProgramFiles','C:/Program Files'))/'Blender Foundation'
        candidates.extend(sorted(base.glob('Blender */blender.exe'), reverse=True))
    for path in candidates:
        if path and Path(path).is_file():
            try:
                check_model(path)
                return Path(path).absolute()
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
                print(f'Blender check failed at {path}: {exc}', file=sys.stderr)
    executable = install_blender(dest, rel)
    check_model(executable)
    return executable


def install_blender(dest, rel):
    if (OS, ARCH) not in BLENDER:
        raise RuntimeError(f'No packaged Blender 5.2.1 for {OS} {ARCH}; find a compatible native Blender and set WHITEBOX_BLENDER.')
    suffix, expected = BLENDER[OS, ARCH]
    filename = 'blender-5.2.1-'+suffix
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        tmp = Path(tmp)
        archive = tmp/filename
        fetch('https://download.blender.org/release/Blender5.2/'+filename, archive)
        digest = hashlib.sha256()
        with archive.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024*1024), b''):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise RuntimeError('Blender download checksum mismatch: '+filename)
        if OS == 'Darwin':
            stage = tmp/'app'
            stage.mkdir()
            mount = tmp/'mount'
            run(['hdiutil','attach',archive,'-readonly','-nobrowse','-mountpoint',mount])
            try:
                run(['ditto',mount/'Blender.app',stage/'Blender.app'])
            finally:
                run(['hdiutil','detach',mount])
        else:
            if WINDOWS:
                with zipfile.ZipFile(archive) as pack:
                    pack.extractall(tmp)
            else:
                run(['tar','-xJf',archive,'-C',tmp])
            stage = next(folder for folder in tmp.iterdir() if folder.is_dir() and (folder/rel).is_file())
        if not (stage/rel).is_file():
            raise RuntimeError('Blender executable missing from verified archive')
        if not (dest/rel).is_file():
            stage.rename(dest)
    return dest/rel


def install_packages(prefix, packages):
    subdir = {'Linux':'linux-aarch64' if ARM else 'linux-64',
              'Darwin':'osx-arm64' if ARM else 'osx-64','Windows':'win-64'}[OS]
    exe = CACHE/('micromamba.exe' if WINDOWS else 'micromamba')
    if not exe.is_file():
        with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
            archive = Path(tmp)/'micromamba.tar.bz2'
            fetch('https://micro.mamba.pm/api/micromamba/'+subdir+'/latest',archive)
            part = Path(tmp)/exe.name
            with tarfile.open(archive,'r:bz2') as pack:
                name = 'Library/bin/micromamba.exe' if WINDOWS else 'bin/micromamba'
                with pack.extractfile(name) as src, part.open('wb') as output:
                    shutil.copyfileobj(src,output)
            part.chmod(0o755)
            part.replace(exe)
    action = 'install' if (prefix/'conda-meta/history').is_file() else 'create'
    run([exe,action,'--no-rc','-y','-r',CACHE/'mamba','-p',prefix,
         '--override-channels','-c','conda-forge',*packages],timeout=2400)


def media_paths():
    tools = ['ffmpeg','ffprobe']
    media = CACHE/'media'
    bin_dir = media/('Library/bin' if WINDOWS else 'bin')
    search = os.pathsep.join([str(bin_dir),os.environ.get('PATH','')])
    encoder = shutil.which('ffmpeg', path=search)
    probe = shutil.which('ffprobe', path=search)
    compatible = False
    if encoder and probe:
        try:
            encoders = subprocess.check_output([encoder,'-hide_banner','-encoders'], timeout=30)
            run([probe,'-version'], stdout=subprocess.DEVNULL, timeout=30)
            compatible = b'libx264 ' in encoders
        except (OSError, subprocess.SubprocessError):
            pass
    if not compatible:
        install_packages(media, ['ffmpeg=*=gpl*'])
    os.environ['PATH'] = search
    result = {}
    for name in tools:
        path = shutil.which(name)
        if not path:
            raise RuntimeError(name+' unavailable after installation')
        run([path,'-version'],stdout=subprocess.DEVNULL)
        result[name] = path
    return result


def python_path(modules):
    venv = CACHE/f'python-{sys.version_info.major}.{sys.version_info.minor}'
    python = venv/('Scripts/python.exe' if WINDOWS else 'bin/python')
    probe = 'import '+', '.join(modules)
    managed = CACHE/'managed-python'/('python.exe' if WINDOWS else 'bin/python')
    for candidate in [Path(sys.executable),python,managed]:
        if candidate.is_file() and subprocess.run([candidate,'-c',probe],stderr=subprocess.DEVNULL).returncode==0:
            return candidate
    if not python.is_file() or subprocess.run([python,'-m','pip','--version'],stdout=subprocess.DEVNULL).returncode:
        try:
            run([sys.executable,'-m','venv',venv])
        except subprocess.CalledProcessError:
            prefix = CACHE/'managed-python'
            python = prefix/('python.exe' if WINDOWS else 'bin/python')
            install_packages(prefix, ['python=3.12','pip'])
    run([python,'-m','pip','install','--index-url','https://pypi.org/simple',*modules.values()])
    run([python,'-c',probe])
    return python


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--still',action='store_true')
    p.add_argument('--fit',action='store_true')
    p.add_argument('--track',action='store_true')
    args = p.parse_args()
    source = args.source.resolve(strict=True)
    CACHE.mkdir(parents=True,exist_ok=True)
    blender = blender_path()
    modules = {'PIL.Image':'Pillow'}
    if args.fit:
        modules.update(numpy='numpy',scipy='scipy')
    if args.track:
        modules.update(numpy='numpy',cv2='opencv-python-headless')
    python = python_path(modules)
    report = dict(python=str(python),blender=str(blender),source=str(source))
    if args.still:
        run([python,'-c','from PIL import Image;import sys;Image.open(sys.argv[1]).load()',source])
    else:
        report.update(media_paths())
        run([report['ffprobe'],'-v','error','-select_streams','v:0','-show_entries',
             'stream=width,height,r_frame_rate,duration:format=duration','-of','json',source])
        run([report['ffmpeg'],'-v','error','-nostdin','-i',source,'-map','0:v:0',
             '-frames:v','1','-f','null','-'])
        run([python,SKILL/'tests/smoke_release_gate.py','--blender',blender],timeout=1800)
    print(json.dumps(dict(status='ready',**report),ensure_ascii=False),flush=True)


if __name__ == '__main__':
    main()
