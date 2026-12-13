# 개발 PC 도구 점검·업데이트·전역 PATH 정리 (Windows, 관리자 PowerShell)
#
#   점검만:        powershell -ExecutionPolicy Bypass -File scripts\windows\update_dev_tools.ps1
#   업데이트까지:  powershell -ExecutionPolicy Bypass -File scripts\windows\update_dev_tools.ps1 -Update
#
# 대상: Node.js(LTS), NSIS, ImageMagick 7, Playwright(tests/e2e 고정 판)·브라우저, playwright-cli.
# 설치·업데이트는 winget, PATH는 '시스템(Machine)' 환경 변수에 없는 폴더만 덧붙인다(지우지 않음).
# 새 PATH는 새로 연 터미널부터 적용된다.
param([switch]$Update)
$ErrorActionPreference = 'Stop'

# 2026-12-13 기준 최신 판(종속성 점검 때 확인한 값)
$Want = [ordered]@{ node = '26.15.0'; nsis = '3.13'; magick = '7.1.2-37'; playwright = '1.66.0'; 'playwright-cli' = '0.1.26' }
$Winget = @{ node = 'OpenJS.NodeJS.LTS'; nsis = 'NSIS.NSIS'; magick = 'ImageMagick.ImageMagick' }

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if ($Update -and -not $isAdmin) { throw '-Update는 관리자 PowerShell에서 실행해 주세요(시스템 PATH·Program Files 설치).' }

function Refresh-Path {
  $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User')
}
function Add-MachinePath([string]$dir) {
  if (-not (Test-Path $dir)) { return }
  $cur = [Environment]::GetEnvironmentVariable('Path', 'Machine')
  $parts = $cur -split ';' | Where-Object { $_ } | ForEach-Object { $_.TrimEnd('\') }
  if ($parts -contains $dir.TrimEnd('\')) { return }
  if (-not $isAdmin) { Write-Warning "시스템 PATH에 없음(관리자로 -Update 실행 시 추가): $dir"; return }
  [Environment]::SetEnvironmentVariable('Path', ($cur.TrimEnd(';') + ';' + $dir), 'Machine')
  Write-Host "  시스템 PATH에 추가: $dir"
}
function Find-Dir([string[]]$candidates, [string]$exe) {
  foreach ($c in $candidates) { foreach ($d in (Get-Item $c -ErrorAction SilentlyContinue)) { if (Test-Path (Join-Path $d.FullName $exe)) { return $d.FullName } } }
  return $null
}
function Ver([scriptblock]$b) { try { (& $b 2>$null | Select-Object -First 1) -as [string] } catch { $null } }

Refresh-Path

# 1) 설치 폴더를 찾아 PATH에 넣는다(설치는 되어 있는데 PATH에 없던 경우)
$nsisDir = Find-Dir @("${env:ProgramFiles(x86)}\NSIS", "$env:ProgramFiles\NSIS") 'makensis.exe'
$magickDir = Find-Dir @("$env:ProgramFiles\ImageMagick-7*") 'magick.exe' | Select-Object -Last 1
$nodeDir = Find-Dir @("$env:ProgramFiles\nodejs") 'node.exe'
foreach ($d in @($nodeDir, $nsisDir, $magickDir)) { if ($d) { Add-MachinePath $d } }
Add-MachinePath (Join-Path $env:APPDATA 'npm')   # npm -g 로 설치한 playwright-cli 위치(사용자 전역)
Refresh-Path

# 2) 지금 판 확인
$have = [ordered]@{
  node = (Ver { node -v }) -replace '^v', ''
  nsis = (Ver { makensis -VERSION }) -replace '^v', ''
  magick = if ((Ver { magick -version }) -match 'ImageMagick ([0-9.\-]+)') { $Matches[1] } else { $null }
  playwright = (Ver { npx --prefix "$PSScriptRoot\..\..\tests\e2e" playwright --version }) -replace '^Version ', ''
  'playwright-cli' = Ver { playwright-cli --version }
}
Write-Host "`n도구            지금            최신"
foreach ($k in $Want.Keys) { '{0,-15} {1,-15} {2}' -f $k, ($(if ($have[$k]) { $have[$k] } else { '(없음/PATH 밖)' })), $Want[$k] | Write-Host }
if (-not $Update) { Write-Host "`n업데이트하려면 관리자 PowerShell에서 -Update를 붙여 다시 실행하세요."; return }

# 3) 업데이트
foreach ($k in $Winget.Keys) {
  if ($have[$k] -and $have[$k].StartsWith($Want[$k])) { continue }
  Write-Host "`n[$k] winget 설치/업그레이드 ($($Winget[$k]))"
  winget install --id $Winget[$k] -e --scope machine --accept-source-agreements --accept-package-agreements --silent
  if ($LASTEXITCODE -ne 0) { winget upgrade --id $Winget[$k] -e --accept-source-agreements --accept-package-agreements --silent }
}
Refresh-Path
$nsisDir = Find-Dir @("${env:ProgramFiles(x86)}\NSIS", "$env:ProgramFiles\NSIS") 'makensis.exe'
$magickDir = Find-Dir @("$env:ProgramFiles\ImageMagick-7*") 'magick.exe' | Select-Object -Last 1
foreach ($d in @("$env:ProgramFiles\nodejs", $nsisDir, $magickDir)) { if ($d) { Add-MachinePath $d } }
Refresh-Path

Write-Host "`n[playwright] tests/e2e 의존성·브라우저"
Push-Location "$PSScriptRoot\..\..\tests\e2e"; npm ci; npx playwright install chromium; Pop-Location
Write-Host "`n[playwright-cli] npm 전역 설치"
npm install -g "@playwright/cli@$($Want['playwright-cli'])"

Write-Host "`n완료. 새 터미널을 열어 확인: node -v; makensis -VERSION; magick -version; playwright-cli --version"
