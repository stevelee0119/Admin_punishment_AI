from PyInstaller.utils.hooks import collect_data_files
# PyInstaller onedir 명세 (PRD §5.1). Windows에서 scripts/windows/build.ps1로 실행한다(미실시).
# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_dynamic_libs

a = Analysis(
    ['app/main.py'],
    pathex=['.'],
    binaries=collect_dynamic_libs('llama_cpp') + collect_dynamic_libs('sqlcipher3'),
    # Windows에는 IANA 시간대 DB가 없으므로 tzdata 패키지 자료를 함께 묶는다(Asia/Seoul).
    datas=[('migrations', 'migrations')] + collect_data_files('tzdata'),
    hiddenimports=['sqlcipher3', 'tzdata', 'argon2', 'uvicorn.logging', 'uvicorn.loops.auto', 'uvicorn.protocols.http.auto'],
    excludes=['tkinter', 'pytest'],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='DisciplineAssistantBackend', console=False)
coll = COLLECT(exe, a.binaries, a.datas, name='DisciplineAssistantBackend')
