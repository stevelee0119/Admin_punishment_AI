# 징계업무보조 AI — 프로그램과 AI 모델을 이어서 설치
# 1) 같은 폴더의 설치 파일(DisciplineAssistant-Setup-…exe)을 실행하고 끝날 때까지 기다린다.
# 2) 같은 폴더(또는 상위 폴더)에 AI 모델 묶음 zip이 있으면 install_model.ps1로 모델을 넣는다. 없으면 건너뛴다.
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
try {
  $setup = Get-ChildItem -LiteralPath $here -Filter 'DisciplineAssistant-Setup-*.exe' -File | Select-Object -First 1
  if (-not $setup) { throw "설치 파일(DisciplineAssistant-Setup-…exe)이 이 폴더에 없습니다. 설치본 zip의 압축을 먼저 풀어 주세요." }
  Write-Host "[1/2] 프로그램 설치 화면을 엽니다: $($setup.Name)"
  Write-Host "      Windows가 'PC 보호' 경고를 띄우면 '추가 정보' → '실행'을 누릅니다."
  # Start-Process -Wait는 설치 뒤 실행된 프로그램까지 기다리므로 설치 파일 자체만 기다린다
  $p = Start-Process -FilePath $setup.FullName -PassThru
  $p.WaitForExit()
  if ($p.ExitCode -ne 0) { throw "프로그램 설치가 끝나지 않았습니다(취소 또는 오류, 코드 $($p.ExitCode))." }
  Write-Host ""
  Write-Host "[2/2] AI 모델 설치"
  & (Join-Path $here 'install_model.ps1') -Optional
  exit $LASTEXITCODE
} catch {
  Write-Host ""
  Write-Host "설치하지 못했습니다: $($_.Exception.Message)" -ForegroundColor Red
  exit 1
}
