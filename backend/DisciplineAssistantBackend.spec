from PyInstaller.utils.hooks import collect_data_files
# PyInstaller onedir 명세 (PRD §5.1). Windows에서 scripts/windows/build.ps1로 실행한다(미실시).
# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

a = Analysis(
    ['run_backend.py'],
    pathex=['.'],
    binaries=collect_dynamic_libs('llama_cpp') + collect_dynamic_libs('sqlcipher3'),
    # Windows에는 IANA 시간대 DB가 없으므로 tzdata 패키지 자료를 함께 묶는다(Asia/Seoul).
    datas=[('migrations', 'migrations')] + collect_data_files('tzdata') + [
        # 초기 자료 패키지와 공개 서식 원본(오프라인 설치본에 포함, §13.1)
        ('../packages/content/dev-package', 'content/dev-package'),
        ('../packages/content/dev-package-forms', 'content/dev-package-forms'),
        ('../packages/content/dev-package-yegyu', 'content/dev-package-yegyu'),
        ('../packages/content/dev-package-manual', 'content/dev-package-manual'),
        ('../packages/content/dev-package-stats', 'content/dev-package-stats'),
        ('../packages/content/form-candidates.json', 'content'),
        ('../packages/content/raw/forms', 'content/raw/forms'),
    ],
    # numpy 2.x 내부 모듈(_core)과 llama_cpp는 동적으로 불러오므로 명시적으로 모은다(Kanana 로딩).
    hiddenimports=collect_submodules('numpy') + collect_submodules('llama_cpp') + ['sqlcipher3', 'tzdata', 'argon2', 'uvicorn.logging', 'uvicorn.loops.auto', 'uvicorn.protocols.http.auto'],
    excludes=['pkg_resources', 'setuptools', 'tkinter', 'pytest'],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='DisciplineAssistantBackend', console=False)
coll = COLLECT(exe, a.binaries, a.datas, name='DisciplineAssistantBackend')
