from PyInstaller.utils.hooks import collect_data_files
# PyInstaller onedir 명세 (PRD §5.1). Windows에서 scripts/windows/build.ps1로 실행한다(미실시).
# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_dynamic_libs, collect_submodules

import os, sys


def _vcomp():
    if sys.platform != 'win32':
        return []
    # VC++ 재배포 가능 런타임 중 llama.cpp가 쓰는 파일(OpenMP·C++ 표준 라이브러리)
    out = []
    for n in ('vcomp140.dll', 'msvcp140.dll'):
        p = os.path.join(os.environ.get('SystemRoot', 'C:/Windows'), 'System32', n)
        if os.path.exists(p):
            out += [(p, '.'), (p, 'llama_cpp/lib')]
    return out


a = Analysis(
    ['run_backend.py'],
    pathex=['.'],
    # Windows: llama.cpp OpenMP 런타임(vcomp140.dll)을 동봉해 대상 PC의 VC++ 재배포 패키지 설치 여부에 의존하지 않는다.
    binaries=collect_dynamic_libs('llama_cpp') + collect_dynamic_libs('sqlcipher3') + collect_dynamic_libs('kiwipiepy') + _vcomp(),
    # Windows에는 IANA 시간대 DB가 없으므로 tzdata 패키지 자료를 함께 묶는다(Asia/Seoul).
    # 형태소 분석기(kiwipiepy)의 모델 자료(kiwipiepy_model)를 함께 묶는다(2026-12-25). 불러오지 못하면 앱은 형태소 분석 없이 동작한다.
    datas=[('migrations', 'migrations')] + collect_data_files('tzdata') + collect_data_files('kiwipiepy_model') + collect_data_files('kiwipiepy') + [
        # 초기 자료 패키지와 공개 서식 원본(오프라인 설치본에 포함, §13.1)
        ('../packages/content/dev-package', 'content/dev-package'),
        ('../packages/content/dev-package-forms', 'content/dev-package-forms'),
        ('../packages/content/dev-package-yegyu', 'content/dev-package-yegyu'),
        ('../packages/content/dev-package-manual', 'content/dev-package-manual'),
        ('../packages/content/dev-package-stats', 'content/dev-package-stats'),
        # 교재(scripts/build_guide_package.py로 만든 뒤에만 있다)
        *([('../packages/content/dev-package-guide', 'content/dev-package-guide')] if os.path.isdir('../packages/content/dev-package-guide') else []),
        ('../packages/content/form-candidates.json', 'content'),
        ('../packages/content/models.json', 'content'),
        ('../packages/content/app-version.json', 'content'),
        ('../packages/content/bundle.json', 'content'),
        ('../packages/content/trusted_keys.json', 'content'),
        ('../packages/content/form-sets', 'content/form-sets'),
        ('../packages/content/interpretations', 'content/interpretations'),
        ('../packages/content/precedents', 'content/precedents'),
        ('../packages/content/examples/allegation_examples.json', 'content/examples'),
        ('../packages/content/raw/forms', 'content/raw/forms'),
        ('../packages/content/semantic-index', 'content/semantic-index'),
    ],
    # numpy 2.x 내부 모듈(_core)과 llama_cpp는 동적으로 불러오므로 명시적으로 모은다(AI 모델 로딩).
    hiddenimports=collect_submodules('numpy') + collect_submodules('llama_cpp') + collect_submodules('kiwipiepy') + ['kiwipiepy_model'] + ['sqlcipher3', 'tzdata', 'argon2', 'uvicorn.logging', 'uvicorn.loops.auto', 'uvicorn.protocols.http.auto'],
    excludes=['pkg_resources', 'setuptools', 'tkinter', 'pytest'],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='DisciplineAssistantBackend', console=False)
coll = COLLECT(exe, a.binaries, a.datas, name='DisciplineAssistantBackend')
