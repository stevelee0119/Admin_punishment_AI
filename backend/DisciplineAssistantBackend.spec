# PyInstaller onedir 명세 (PRD §5.1). Windows에서 scripts/windows/build.ps1로 실행한다(미실시).
# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_dynamic_libs

a = Analysis(
    ['app/main.py'],
    pathex=['.'],
    binaries=collect_dynamic_libs('llama_cpp') + collect_dynamic_libs('sqlcipher3'),
    datas=[('migrations', 'migrations')],
    hiddenimports=['sqlcipher3', 'argon2', 'uvicorn.logging', 'uvicorn.loops.auto', 'uvicorn.protocols.http.auto'],
    excludes=['tkinter', 'pytest'],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='DisciplineAssistantBackend', console=False)
coll = COLLECT(exe, a.binaries, a.datas, name='DisciplineAssistantBackend')
