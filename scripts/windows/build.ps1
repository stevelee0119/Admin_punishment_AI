# Windows x64 오프라인 설치본 빌드 (PRD §13.1). 반드시 Windows에서 실행한다. Linux 결과로 대체하지 않는다.
# 준비: Python 3.11 x64, Node 22, Visual Studio Build Tools(C++), 인터넷이 허용된 빌드 PC(설치 대상 PC는 오프라인).
# 상태: 작성만 했고 실행하지 않았다(미실시). A단계 실제 PC 시험에서 실행·결과 기록.
$ErrorActionPreference = "Stop"
$Root = Resolve-Path "$PSScriptRoot\..\.."
Set-Location $Root

Write-Host "[1/6] backend venv + 잠금된 의존성"
py -3.11 -m venv backend\.venv-win
# 현재 잠금 파일은 버전 고정만 한다. 해시 잠금(pip-compile --generate-hashes)은 F단계 배포 전 과제.
backend\.venv-win\Scripts\pip install -r backend\requirements.lock.txt
# llama-cpp-python: 대상 CPU 명령어(AVX2 등) 지원을 확인한 뒤 빌드 옵션을 고정한다.
backend\.venv-win\Scripts\pip install pyinstaller==6.11.1
# CPU 변형 엔진 동봉(AVX2가 없는 PC에서도 Kanana 사용)
powershell -ExecutionPolicy Bypass -File scripts\windows\build_llama_variants.ps1 -Venv backend\.venv-win

Write-Host "[2/6] 백엔드 PyInstaller onedir"
backend\.venv-win\Scripts\pyinstaller --noconfirm backend\DisciplineAssistantBackend.spec --distpath backend\dist --workpath backend\build

Write-Host "[3/6] 웹 번들"
Push-Location apps\web; npm ci; npm run build; Pop-Location

Write-Host "[4/6] 모델(Q4_K_M) 확인: models\kanana\model-manifest.json 의 sha256과 대조"
backend\.venv-win\Scripts\python -I -c "import json,hashlib,pathlib;m=json.load(open('models/kanana/model-manifest.json',encoding='utf-8'));p=pathlib.Path('models/kanana')/m['file'];h=hashlib.sha256(p.read_bytes()).hexdigest();assert h==m['sha256'],'model hash mismatch';print('model ok')"

Write-Host "[4b/6] 의미 검색 모델(e5 Q8_0) 확인: models\e5\model-manifest.json (bash scripts/build_e5_gguf.sh로 생성)"
backend\.venv-win\Scripts\python -I -c "import json,hashlib,pathlib;m=json.load(open('models/e5/model-manifest.json',encoding='utf-8'));p=pathlib.Path('models/e5')/m['file'];h=hashlib.sha256(p.read_bytes()).hexdigest();assert h==m['sha256'],'e5 hash mismatch';print('e5 ok')"

Write-Host "[4c/6] AI 설명 모델(A.X 4.0 Light Q4_K_M) 확인: models\ax4\model-manifest.json (bash scripts/build_ax4_gguf.sh로 생성). 설치 파일에는 넣지 않고 별도 묶음으로 배포(NSIS 2GB 한도)"
backend\.venv-win\Scripts\python -I -c "import json,hashlib,pathlib;m=json.load(open('models/ax4/model-manifest.json',encoding='utf-8'));p=pathlib.Path('models/ax4')/m['file'];h=hashlib.sha256();f=open(p,'rb');[h.update(b) for b in iter(lambda:f.read(1<<20),b'')];assert h.hexdigest()==m['sha256'],'ax4 hash mismatch';print('ax4 ok')"

Write-Host "[5/6] Electron 설치본"
Push-Location apps\desktop; npm ci; npm run dist:win; Pop-Location

Write-Host "[6/6] 산출물: apps\desktop\dist\*.exe — release\시험표의 Windows 항목을 실제 결과로 기록"
