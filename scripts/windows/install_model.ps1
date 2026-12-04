# 징계업무보조 AI — AI 모델 묶음(A.X 4.0 Light) 설치
# 같은 폴더의 조각 파일(A.X-4.0-Light-Q4_K_M.gguf.part1~)을 하나로 합치고, 확인값(sha256)을 검사한 뒤
# C:\ProgramData\DisciplineAssistant\models\ax4 에 넣는다. 관리자 권한은 필요 없다.
param([string]$Dest = (Join-Path $env:ProgramData 'DisciplineAssistant\models\ax4'))
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
try {
  $manifest = Get-Content (Join-Path $here 'model-manifest.json') -Raw -Encoding UTF8 | ConvertFrom-Json
  $name = $manifest.file
  $parts = @(Get-ChildItem $here -Filter "$name.part*" | Sort-Object { [int]($_.Name -replace '.*\.part', '') })
  $whole = Join-Path $here $name
  if ($parts.Count -eq 0 -and -not (Test-Path $whole)) { throw "모델 조각 파일($name.part1 …)을 이 폴더에 함께 받아 주세요." }
  $free = (Get-PSDrive ($Dest.Substring(0, 1))).Free
  if ($free -lt ($manifest.size + 1GB)) { throw ("여유 공간이 부족합니다: 필요 약 {0:N1}GB, 남은 공간 {1:N1}GB" -f (($manifest.size + 1GB) / 1GB), ($free / 1GB)) }
  New-Item -ItemType Directory -Force -Path $Dest | Out-Null
  $target = Join-Path $Dest $name
  Write-Host "모델 파일을 만드는 중입니다(약 4.4GB, 몇 분 걸립니다)…"
  if ($parts.Count -gt 0) {
    $out = [System.IO.File]::Create("$target.tmp")
    try {
      foreach ($p in $parts) {
        Write-Host "  $($p.Name)"
        $in = [System.IO.File]::OpenRead($p.FullName)
        try { $in.CopyTo($out, 16MB) } finally { $in.Close() }
      }
    } finally { $out.Close() }
  } else {
    Copy-Item $whole "$target.tmp" -Force
  }
  Write-Host "확인값(SHA-256)을 검사하는 중입니다…"
  $hash = (Get-FileHash "$target.tmp" -Algorithm SHA256).Hash.ToLower()
  if ($hash -ne $manifest.sha256.ToLower()) {
    Remove-Item "$target.tmp" -Force
    throw "확인값이 맞지 않습니다. 조각 파일을 모두 다시 받아 주세요."
  }
  Move-Item "$target.tmp" $target -Force
  foreach ($f in @('model-manifest.json', 'NOTICE', 'SOURCE_LICENSE', 'SOURCE_README.md')) {
    Copy-Item (Join-Path $here $f) (Join-Path $Dest $f) -Force
  }
  Write-Host ""
  Write-Host "설치를 마쳤습니다: $Dest"
  Write-Host "프로그램을 다시 시작한 뒤 '설정 › AI·PC 사양'에서 'AI 모델: 사용 중'인지 확인해 주세요."
} catch {
  Write-Host ""
  Write-Host "설치하지 못했습니다: $($_.Exception.Message)" -ForegroundColor Red
  exit 1
}
