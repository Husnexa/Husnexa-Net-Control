# -*- mode: python ; coding: utf-8 -*-
import re

from PyInstaller.utils.hooks import collect_all
from PyInstaller.utils.win32 import versioninfo as vi

with open('updater.py', encoding='utf-8') as f:
    version = re.search(r'APP_VERSION = "([\d.]+)"', f.read()).group(1)
numbers = tuple(int(n) for n in (version + '.0.0.0').split('.')[:4])
version_info = vi.VSVersionInfo(
    ffi=vi.FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[
        vi.StringFileInfo([vi.StringTable('040904B0', [
            vi.StringStruct('CompanyName', 'M.Husnan'),
            vi.StringStruct('FileDescription', 'Husnexa Net Control'),
            vi.StringStruct('FileVersion', version),
            vi.StringStruct('LegalCopyright', 'M.Husnan'),
            vi.StringStruct('OriginalFilename', 'HusnexaNetControl.exe'),
            vi.StringStruct('ProductName', 'Husnexa Net Control'),
            vi.StringStruct('ProductVersion', version),
        ])]),
        vi.VarFileInfo([vi.VarStruct('Translation', [1033, 1200])]),
    ],
)

datas = [('logo.png', '.'), ('app.ico', '.'), ('tray_icon.png', '.'), ('hx_logo.png', '.')]
binaries = []
hiddenimports = ['pystray._win32']
tmp_ret = collect_all('customtkinter')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='HusnexaNetControl',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['app.ico'],
    version=version_info,
)
