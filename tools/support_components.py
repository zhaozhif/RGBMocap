"""Fetch pinned upstream support archives and stage them without touching active files."""
from pathlib import Path, PurePosixPath
import hashlib, json, os, shutil, stat, urllib.request, zipfile

ROOT=Path(__file__).resolve().parents[1]

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()

def valid(path,spec):
    return path.is_file() and path.stat().st_size==spec['bytes'] and digest(path)==spec['sha256']

def download(cache,name,spec):
    _skip=os.environ.get('RGBMOCAP_SKIP_SUPPORT')
    # Skip both blender and ffmpeg when RGBMOCAP_SKIP_SUPPORT is explicitly set
    if name.startswith(('blender','ffmpeg')) and _skip and _skip.lower() not in ('0','false'):
        return None
    from tools.pinned_download import download as fetch
    return fetch(cache,name,spec)

def safe_members(archive,root):
    total=0
    for count,item in enumerate(archive.infolist(),1):
        if count>100000:raise ValueError('Support archive has too many files')
        name=item.filename
        path=PurePosixPath(name)
        if '\\' in name or path.is_absolute() or '..' in path.parts or not path.parts or path.parts[0]!=root or ':' in name:
            raise ValueError('Unsafe support archive member: '+name)
        if stat.S_ISLNK(item.external_attr >> 16):raise ValueError('Archive links are not allowed')
        total+=item.file_size
        if total>3*1024**3:raise ValueError('Support archive is too large')
        yield item,path

def extract(archive_path,root,destination,select):
    count=0
    with zipfile.ZipFile(archive_path) as archive:
        for item,path in safe_members(archive,root):
            if item.is_dir() or not select(path.parts[1:]):continue
            relative=Path(*path.parts[1:]); target=destination/relative
            target.parent.mkdir(parents=True,exist_ok=True)
            with archive.open(item) as src,target.open('wb') as out:shutil.copyfileobj(src,out,1024*1024)
            count+=1
    if not count:raise ValueError('Support archive contained no expected files')

def stage(destination,cache,lock):
    cache.mkdir(parents=True,exist_ok=True)
    native=ROOT/lock['correction']['path']
    if not valid(native,lock['correction']):raise ValueError('Prebuilt motion correction module is missing or has the wrong hash')
    blender=download(cache,'blender-4.5.0',lock['blender'])
    ffmpeg_spec=lock['ffmpeg']
    ffmpeg_src=None
    # Allow manual placement of ffmpeg via RGBMOCAP_FFMPEG env (path to ffmpeg.exe)
    _ff_env=os.environ.get('RGBMOCAP_FFMPEG')
    if _ff_env:
        _p=Path(_ff_env).resolve()
        if _p.is_file() and _p.name.lower()=='ffmpeg.exe':
            ffmpeg_src=_p
    elif not os.environ.get('RGBMOCAP_SKIP_SUPPORT'):
        ffmpeg_src=download(cache,'ffmpeg-7.1.1',ffmpeg_spec)
    if blender is not None:
        out=destination/'runtime_character'; extract(blender,lock['blender']['archive_root'],out,lambda parts:bool(parts))
        if not (out/'blender.exe').is_file():raise ValueError('Blender executable missing in archive')
    if ffmpeg_src is not None:
        binout=destination/'tools/bin';binout.mkdir(parents=True,exist_ok=True)
        shutil.copy2(ffmpeg_src, binout/'ffmpeg.exe')
        fp_dir=ffmpeg_src.parent; probe_name='ffprobe.exe'
        probes=list(fp_dir.glob('ffprobe.exe'))+list(fp_dir.glob('ffprobe.EXE'))
        if probes:
            shutil.copy2(probes[0], binout/'ffprobe.exe')
    elif ffmpeg_src is None and not os.environ.get('RGBMOCAP_SKIP_FFMPEG'):
        print('Skipped FFmpeg download (RGBMOCAP_SKIP_FFMPEG set). Video export unavailable.', flush=True)
    target=destination/'third_party/KimodoMotionCorrection/bin';target.mkdir(parents=True)
    shutil.copy2(native,target/native.name)
    print('Upstream support archives verified and staged.',flush=True)
