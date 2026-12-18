# Windows x64 오프라인 설치본 빌드 (PRD §13.1). 반드시 Windows에서 실행한다. Linux 결과로 대체하지 않는다.
# 준비: Python 3.14 x64, Node 26(LTS), Visual Studio Build Tools(C++), 인터넷이 허용된 빌드 PC(설치 대상 PC는 오프라인).
# 상태: 작성만 했고 실행하지 않았다(미실시). A단계 실제 PC 시험에서 실행·결과 기록.
$ErrorActionPreference = "Stop"
$Root = Resolve-Path "$PSScriptRoot\..\.."
Set-Location $Root

Write-Host "[1/6] backend venv + 잠금된 의존성"
py -3.14 -m venv backend\.venv-win
# 잠금 파일은 버전과 파일 확인값을 함께 고정한다(종속성을 올리면 scripts/lock_hashes.py로 다시 만든다).
backend\.venv-win\Scripts\pip install -r backend\requirements.lock.txt
# llama-cpp-python: 대상 CPU 명령어(AVX2 등) 지원을 확인한 뒤 빌드 옵션을 고정한다.
backend\.venv-win\Scripts\pip install -r backend\requirements-build.lock.txt
# CPU 변형 엔진 동봉(AVX2가 없는 PC에서도 AI 사용)
powershell -ExecutionPolicy Bypass -File scripts\windows\build_llama_variants.ps1 -Venv backend\.venv-win

Write-Host "[2/6] 백엔드 PyInstaller onedir"
backend\.venv-win\Scripts\pyinstaller --noconfirm backend\DisciplineAssistantBackend.spec --distpath backend\dist --workpath backend\build

Write-Host "[3/6] 웹 번들"
Push-Location apps\web; npm ci; npm run build; Pop-Location

Write-Host "[4b/6] 의미 검색 모델(e5 Q8_0) 확인: models\e5\model-manifest.json (bash scripts/build_e5_gguf.sh로 생성)"

Write-Host "[4c/6] AI 모델(A.X 4.0 Light Q4_K_M, 추출·문장 고르기·AI 설명 통합) 확인: models\ax4\model-manifest.json (bash scripts/build_ax4_gguf.sh로 생성). 설치 파일에는 넣지 않고 별도 묶음으로 배포(NSIS 2GB 한도)"
backend\.venv-win\Scripts\python -I scripts\check_model_pins.py embed=models\e5\model-manifest.json llm=models\ax4\model-manifest.json
if ($LASTEXITCODE -ne 0) { throw "model pin mismatch" }

Write-Host "[5/6] Electron 설치본"
Push-Location apps\desktop; npm ci; npm run dist:win; Pop-Location

Write-Host "[6/6] 산출물: apps\desktop\dist\*.exe — release\시험표의 Windows 항목을 실제 결과로 기록"
