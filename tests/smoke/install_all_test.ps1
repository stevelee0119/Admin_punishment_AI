# install_all.ps1의 검색용 모델·서버 주소 부분 시험(가짜 모델). Windows CI(PowerShell 5.1)와 개발 환경(pwsh)에서 함께 쓴다.
# 콘솔 문자 집합에 따라 한글 출력이 깨지므로 출력은 영문 파일 이름으로만 견준다.
# 쓰는 법: powershell -File tests/smoke/install_all_test.ps1 -Work <빈 폴더>
param([Parameter(Mandatory)][string]$Work)
$ErrorActionPreference = 'Stop'
$shell = (Get-Process -Id $PID).Path
$win = Join-Path (Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) 'scripts/windows'
$pkg = Join-Path $Work 'pkg'; $data = Join-Path $Work 'data'
$src = Join-Path $pkg 'models/embed-test'; $dst = Join-Path $data 'models/embed-test'
New-Item -ItemType Directory -Force -Path $src | Out-Null
foreach ($f in 'install_all.ps1', 'install_model.ps1', 'update-server.txt') { Copy-Item (Join-Path $win $f) $pkg }
$bytes = New-Object byte[] 300000; (New-Object Random 7).NextBytes($bytes)
[IO.File]::WriteAllBytes((Join-Path $src 'm.gguf'), $bytes)
$sha = (Get-FileHash (Join-Path $src 'm.gguf') -Algorithm SHA256).Hash.ToLower()
[IO.File]::WriteAllText((Join-Path $src 'model-manifest.json'), (@{ file = 'm.gguf'; sha256 = $sha; size = 300000 } | ConvertTo-Json))
[IO.File]::WriteAllText((Join-Path $src 'NOTICE'), 'n')

function Run { $script:out = & $shell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $pkg 'install_all.ps1') -Data $data -SkipSetup 2>&1 | Out-String; $script:code = $LASTEXITCODE }
function Check([bool]$ok, [string]$what) { if (-not $ok) { Write-Host $out; throw "어긋남: $what (종료 코드 $code)" }; Write-Host "확인: $what" }
function Same { (Get-FileHash (Join-Path $dst 'm.gguf') -Algorithm SHA256).Hash.ToLower() -eq $sha }

Run; Check ($code -eq 0 -and (Same) -and (Test-Path (Join-Path $dst 'NOTICE'))) '새로 설치하면 모델과 고지 파일을 넣는다'
Check (-not (Test-Path (Join-Path $data 'update.json'))) '서버 주소가 비어 있으면 설정을 만들지 않는다'
$before = (Get-Item (Join-Path $dst 'm.gguf')).LastWriteTimeUtc
Run; Check ($code -eq 0 -and (Get-Item (Join-Path $dst 'm.gguf')).LastWriteTimeUtc -eq $before) '다시 실행하면 복사하지 않는다'

[IO.File]::AppendAllText((Join-Path $pkg 'update-server.txt'), "http://server.example/da-update/`r`n")
Run; $u = [IO.File]::ReadAllText((Join-Path $data 'update.json')) | ConvertFrom-Json
Check ($code -eq 0 -and $u.server -eq 'http://server.example/da-update/') '서버 주소를 적는다'
Copy-Item (Join-Path $win 'update-server.txt') $pkg -Force
Run; Check ($code -eq 0 -and (Test-Path (Join-Path $data 'update.json'))) '주소를 비워도 정해 둔 주소는 그대로 둔다'
[IO.File]::WriteAllText((Join-Path $pkg 'update-server.txt'), 'server.example')
Run; Check ($code -ne 0 -and $out -match 'update-server.txt') '주소 꼴이 틀리면 멈추고 알린다'
Copy-Item (Join-Path $win 'update-server.txt') $pkg -Force

# 설치된 모델과 다른 판이 오고, 그 파일이 손상된 경우: 있던 모델을 지우지 않는다
[IO.File]::WriteAllText((Join-Path $src 'model-manifest.json'), (@{ file = 'm.gguf'; sha256 = ('0' * 64); size = 300000 } | ConvertTo-Json))
Run; Check ($code -ne 0 -and $out -match 'm\.gguf' -and (Same) -and -not (Test-Path "$dst.copying")) '확인값이 틀리면 멈추고 있던 모델을 그대로 둔다'
Write-Host 'install_all.ps1 OK'
exit 0
