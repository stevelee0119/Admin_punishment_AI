# 징계업무보조 AI — 프로그램과 모델을 이어서 설치
# 1) 예전에 '모든 사용자용'으로 설치한 프로그램이 있으면 AI 모델을 옮겨 두고 제거한다(관리자 확인 한 번). 사건 자료는 지우지 않는다.
# 2) 검색용 모델(models 폴더)과 업데이트 서버 주소(update-server.txt)를 C:\ProgramData\DisciplineAssistant 에 넣는다.
# 3) 설치 파일(DisciplineAssistant-Setup-…exe)을 현재 사용자용으로 실행하고 끝날 때까지 기다린다.
# 4) 같은 폴더(또는 상위 폴더)에 AI 모델 묶음 zip이 있으면 install_model.ps1로 모델을 넣는다. 없으면 건너뛴다.
# 모델을 프로그램보다 먼저 넣는 까닭: 설치 마지막 화면이 프로그램을 바로 켜는데, 검색용 모델은 켤 때 한 번만 찾는다.
# -Data: 자료를 넣을 곳(시험용), -SkipSetup: 1)과 3)을 건너뜀(시험용), -Silent: 설치 화면 없이 설치(시험용)
param(
  [string]$Data = (Join-Path $env:ProgramData 'DisciplineAssistant'),
  [switch]$SkipSetup,
  [switch]$Silent
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$appKey = 'db1ff9cd-b0cb-5b4c-857f-0753667682a7'  # 제거 목록에서 이 프로그램을 가리키는 식별자(electron-builder가 appId로 정함)
$oldKey = "HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$appKey"

function Read-Manifest([string]$dir) {
  $f = Join-Path $dir 'model-manifest.json'
  if (-not (Test-Path -LiteralPath $f -PathType Leaf)) { return $null }
  try { return [System.IO.File]::ReadAllText($f) | ConvertFrom-Json } catch { return $null }
}

# 모델 폴더 하나를 옆 이름으로 복사해 확인값을 검사한 뒤 제자리에 놓는다. 같은 모델이 이미 있으면 건너뛴다.
function Copy-ModelFolder([string]$src, [string]$dest) {
  $m = Read-Manifest $src
  if (-not $m) { throw "모델 목록(model-manifest.json)을 읽을 수 없습니다: $src" }
  $old = Read-Manifest $dest
  $have = Join-Path $dest $m.file
  if ($old -and $old.sha256 -eq $m.sha256 -and (Test-Path -LiteralPath $have) -and (Get-Item -LiteralPath $have).Length -eq $m.size) {
    Write-Host "  이미 있습니다: $(Split-Path -Leaf $dest)"
    return
  }
  $parent = Split-Path -Parent $dest
  New-Item -ItemType Directory -Force -Path $parent | Out-Null
  $free = (New-Object System.IO.DriveInfo ([System.IO.Path]::GetPathRoot([System.IO.Path]::GetFullPath($parent)))).AvailableFreeSpace
  if ($free -lt ($m.size + 1GB)) { throw ("여유 공간이 부족합니다: 필요 약 {0:N1}GB, 남은 공간 {1:N1}GB" -f (($m.size + 1GB) / 1GB), ($free / 1GB)) }
  $tmp = "$dest.copying"
  if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Recurse -Force }
  New-Item -ItemType Directory -Force -Path $tmp | Out-Null
  Write-Host "  복사하는 중: $(Split-Path -Leaf $dest)"
  foreach ($f in @(Get-ChildItem -LiteralPath $src -File)) { Copy-Item -LiteralPath $f.FullName -Destination $tmp }
  $hash = (Get-FileHash -LiteralPath (Join-Path $tmp $m.file) -Algorithm SHA256).Hash
  if ($hash -ne $m.sha256) {
    Remove-Item -LiteralPath $tmp -Recurse -Force
    throw "모델 파일의 확인값이 맞지 않습니다. 설치본 zip을 다시 받아 압축을 풀어 주세요: $($m.file)"
  }
  if (Test-Path -LiteralPath $dest) { Remove-Item -LiteralPath $dest -Recurse -Force }
  Move-Item -LiteralPath $tmp -Destination $dest
}

function Remove-AllUsersInstall {
  if (-not (Test-Path -LiteralPath $oldKey)) { return }
  $cmd = [string](Get-ItemProperty -LiteralPath $oldKey).UninstallString
  if ($cmd -notmatch '^"([^"]+)"') { throw "예전 프로그램의 제거 파일을 찾지 못했습니다. Windows 설정 › 설치된 앱에서 '징계업무보조 AI'를 제거한 뒤 다시 실행해 주세요('사건 데이터 삭제'는 '아니요')." }
  $uninstaller = $Matches[1]
  Write-Host "예전 방식(모든 사용자용)으로 설치한 프로그램이 있어 제거하고 새로 설치합니다. 사건 자료는 그대로 둡니다."
  $oldModel = Join-Path (Split-Path -Parent $uninstaller) 'models\ax4'
  if (Read-Manifest $oldModel) {
    Write-Host "설치 폴더 안의 AI 모델을 먼저 옮깁니다(몇 분 걸릴 수 있습니다)."
    Copy-ModelFolder $oldModel (Join-Path $Data 'models\ax4')
  }
  Write-Host "제거하려면 관리자 확인 창에서 '예'를 눌러 주세요."
  # --updated: '업데이트 중' 표시. 제거 프로그램이 사건 자료와 ProgramData의 AI 모델을 지우지 않는다(build\installer.nsh)
  try { Start-Process -FilePath $uninstaller -ArgumentList '/S', '/allusers', '--updated' -Verb RunAs | Out-Null }
  catch { throw "예전 프로그램을 제거하지 못했습니다(관리자 확인을 취소했거나 권한이 없음). 아무것도 바뀌지 않았습니다. 다시 실행해 주세요." }
  for ($i = 0; $i -lt 120 -and (Test-Path -LiteralPath $oldKey); $i++) { Start-Sleep -Seconds 1 }
  if (Test-Path -LiteralPath $oldKey) { throw "예전 프로그램의 제거가 2분 안에 끝나지 않았습니다. 잠시 뒤 다시 실행해 주세요." }
  Write-Host "예전 프로그램을 제거했습니다."
}

function Install-SearchModels {
  $from = Join-Path $here 'models'
  if (-not (Test-Path -LiteralPath $from)) { Write-Host "  검색용 모델이 이 폴더에 없어 건너뜁니다(낱말 검색만 씁니다)."; return }
  foreach ($d in @(Get-ChildItem -LiteralPath $from -Directory)) { Copy-ModelFolder $d.FullName (Join-Path (Join-Path $Data 'models') $d.Name) }
}

function Set-UpdateServer {
  $f = Join-Path $here 'update-server.txt'
  if (-not (Test-Path -LiteralPath $f)) { return }
  $line = [System.IO.File]::ReadAllLines($f) | ForEach-Object { $_.Trim() } | Where-Object { $_ -and -not $_.StartsWith('#') } | Select-Object -First 1
  if (-not $line) { return }  # 비워 두면 이미 정해 둔 주소를 그대로 둔다
  if ($line -notmatch '^https?://[^\s/]+') { throw "update-server.txt의 주소가 올바르지 않습니다(http:// 또는 https://로 시작해야 함): $line" }
  New-Item -ItemType Directory -Force -Path $Data | Out-Null
  [System.IO.File]::WriteAllText((Join-Path $Data 'update.json'), (@{ server = $line } | ConvertTo-Json -Compress))
  Write-Host "  업데이트 서버 주소를 적었습니다."
}

try {
  if (-not $SkipSetup) {
    $setup = Get-ChildItem -LiteralPath $here -Filter 'DisciplineAssistant-Setup-*.exe' -File | Select-Object -First 1
    if (-not $setup) { throw "설치 파일(DisciplineAssistant-Setup-…exe)이 이 폴더에 없습니다. 설치본 zip의 압축을 먼저 풀어 주세요." }
    if (Get-Process -Name 'DisciplineAssistant', 'DisciplineAssistantBackend' -ErrorAction SilentlyContinue) { throw "징계업무보조 AI가 켜져 있습니다. 프로그램을 끄고 다시 실행해 주세요." }
    Remove-AllUsersInstall
  }
  Write-Host "[1/3] 검색용 모델과 설정"
  Install-SearchModels
  Set-UpdateServer
  if (-not $SkipSetup) {
    Write-Host ""
    Write-Host "[2/3] 프로그램 설치 화면을 엽니다: $($setup.Name)"
    Write-Host "      Windows가 'PC 보호' 경고를 띄우면 '추가 정보' → '실행'을 누릅니다."
    # Start-Process -Wait는 설치 뒤 실행된 프로그램까지 기다리므로 설치 파일 자체만 기다린다
    $setupArgs = @('/currentuser'); if ($Silent) { $setupArgs += '/S' }
    $p = Start-Process -FilePath $setup.FullName -ArgumentList $setupArgs -PassThru
    $p.WaitForExit()
    if ($p.ExitCode -ne 0) { throw "프로그램 설치가 끝나지 않았습니다(취소 또는 오류, 코드 $($p.ExitCode))." }
  }
  Write-Host ""
  Write-Host "[3/3] AI 모델 설치"
  & (Join-Path $here 'install_model.ps1') -Optional -Dest (Join-Path $Data 'models\ax4')
  exit $LASTEXITCODE
} catch {
  Write-Host ""
  Write-Host "설치하지 못했습니다: $($_.Exception.Message)" -ForegroundColor Red
  exit 1
}
