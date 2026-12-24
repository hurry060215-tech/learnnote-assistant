# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
import os
from importlib.metadata import files
from PyInstaller.utils.hooks import collect_submodules, copy_metadata
from PyInstaller.utils.hooks import collect_all
from PyInstaller.building.datastruct import Tree

datas = [
    ('backend/requirements.txt', 'backend'),
    ('backend/requirements.desktop.txt', 'backend'),
    ('backend/requirements.ocr.txt', 'backend'),
    ('backend/requirements.deploy.txt', 'backend'),
    ('backend/requirements.asr.txt', 'backend'),
]
# PyAV is compiled against these same replaceable DLLs by windows_media.py.
media = Path('build/windows-media/sdk/bin').resolve()
if not media.is_dir():
    raise RuntimeError('Build the shared Windows media runtime first (scripts/media-runtime/README.md).')
media_handles = os.add_dll_directory(str(media))
os.environ['PATH'] = str(media) + os.pathsep + os.environ['PATH']
binaries = [(str(item), '.') for item in sorted(media.iterdir()) if item.suffix in ('.dll', '.exe')]
hiddenimports = ['app.main', 'clr', 'pythonnet']
hiddenimports += collect_submodules('app')
# The PDFium hooks collect both version files and the native PDFium DLL.
hiddenimports += ['pypdfium2', 'pypdfium2_raw']
# Isolated hook processes cannot inherit os.add_dll_directory handles. Discover
# every compiled PyAV module from its wheel, including Cython-only imports.
for item in files('av'):
    if item.parts[0] == 'av' and item.suffix == '.pyd':
        hiddenimports.append('.'.join((*item.parts[:-1], item.name.split('.')[0])))
for distribution in ('av', 'onnxruntime', 'Pillow'):
    datas += copy_metadata(distribution)
hiddenimports += collect_submodules('fastapi')
hiddenimports += collect_submodules('starlette')
hiddenimports += collect_submodules('uvicorn')
tmp_ret = collect_all('webview')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
# OpenCV contributes image operations to OCR. Video I/O uses the shared stack.
tmp_ret = collect_all('tzdata')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('rapidocr_onnxruntime')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('faster_whisper')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
for package in ('markdown_it', 'mdurl'):
    package_datas, package_binaries, package_imports = collect_all(package)
    datas += package_datas; binaries += package_binaries; hiddenimports += package_imports


a = Analysis(
    ['desktop\\main.py'],
    pathex=['backend'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['fitz', 'pymupdf', 'imageio_ffmpeg', 'psutil', 'Cython', 'PIL.ImageMath', 'PIL._imagingmath'],
    noarchive=False,
    optimize=0,
)
a.datas += Tree('backend/app', prefix='backend/app', excludes=['__pycache__', '*.pyc'])
a.datas += Tree('web', prefix='web', excludes=['tests', 'tests/*', 'classic.html', 'app.js', 'editorial.js', 'model-setup.js', 'learning.js', 'personal-notes.js', 'courses.js', 'i18n.js', 'task-links.js', 'task-format.js', 'task-display.js', 'task-list.js', 'platform-signals.js', 'visual-window-evidence.js', 'visual-study.js', 'styles.css', 'classic-workbench-overrides.css', 'classic-workbench.css', 'classic-interactions.css', 'classic-study.css', 'workspace.css', 'product.css', 'mature.css', 'editorial.css', 'experience.css'])
a.binaries = [item for item in a.binaries if not Path(item[0]).name.lower().startswith("opencv_videoio_ffmpeg")]
# pip compiles the PyAV authorship file inside its dist-info/licenses folder.
# Ship the original notices and authors, never the build interpreter cache.
a.datas = [item for item in a.datas if "__pycache__" not in Path(item[0]).parts
           and not Path(item[0]).name.lower().startswith("opencv_videoio_ffmpeg")]
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='LearnNote',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    icon='assets\\brand\\learnnote.ico',
    codesign_identity=None,
    entitlements_file=None,
    version='build\\learnnote-version.txt',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='LearnNote',
)
