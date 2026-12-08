"""Dedicated character I/O runtime; never changes an AI environment."""
import os,shutil
from pathlib import Path
from mocap.paths import ROOT

def blender():
    candidates=[Path(os.environ.get('RGBMOCAP_BLENDER',''))/'blender.exe',ROOT/'runtime_character/blender.exe']
    explicit=os.environ.get('RGBMOCAP_BLENDER')
    if explicit:candidates.insert(0,Path(explicit))
    found=shutil.which('blender')
    if found:candidates.append(Path(found))
    # Development discovery: accept any Blender 4.x or 5.x installation.
    if not getattr(__import__('sys'),'frozen',False):
        candidates+=sorted(Path('C:/BlenderLauncher/Blender/stable').glob('blender-*/blender.exe'))
        candidates+=sorted(Path('C:/Program Files/Blender Foundation').glob('Blender */blender.exe'))
        candidates+=sorted(Path('D:/').glob('blender/blender.exe'))
        candidates+=sorted(Path('D:/').glob('Blender */blender.exe'))
        candidates+=sorted(Path('D:/Blender Foundation').glob('Blender */blender.exe'))
    for p in candidates:
        if p.is_file():return p.resolve()
    raise RuntimeError('Character runtime is missing. Install Blender (4.x or 5.x) or set RGBMOCAP_BLENDER to blender.exe.')
