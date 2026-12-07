# 징계업무보조 AI — AI 모델 묶음(A.X 4.0 Light) 설치
# 모델 묶음 zip(DisciplineAssistant-AI-Model-…-1of3.zip 등)을 풀지 않고 직접 읽어 조각을 하나로 합치고,
# 확인값(SHA-256)을 검사한 뒤 C:\ProgramData\DisciplineAssistant\models\ax4 에 넣는다. 관리자 권한은 필요 없다.
# 찾는 곳: 이 스크립트가 있는 폴더와 그 상위 폴더(첫 zip만 풀어 하위 폴더가 생긴 경우). 압축을 푼 조각 파일(.part1 …)도 읽는다.
# -Optional: 모델 묶음이 없으면 오류 없이 넘어간다(install_all.cmd에서 사용). -Force: 이미 설치되어 있어도 다시 설치.
param(
  [string]$Dest = (Join-Path $env:ProgramData 'DisciplineAssistant\models\ax4'),
  [switch]$Optional,
  [switch]$Force
)
$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archives = New-Object System.Collections.ArrayList

function Get-SearchDirs {
  $dirs = @($here)
  $parent = Split-Path -Parent $here
  if ($parent -and (Test-Path $parent)) { $dirs += $parent }
  return $dirs
}

function Find-Source([string]$entry) {
  foreach ($d in (Get-SearchDirs)) {
    $p = Join-Path $d $entry
    if (Test-Path -LiteralPath $p -PathType Leaf) { return @{ Kind = 'file'; Path = $p; Label = $p } }
  }
  foreach ($z in $archives) {
    $e = $z.Archive.GetEntry($entry)
    if ($e) { return @{ Kind = 'zip'; Entry = $e; Label = "$($z.Name) › $entry" } }
  }
  return $null
}

function Open-Source($src) {
  if ($src.Kind -eq 'file') { return [System.IO.File]::OpenRead($src.Path) }
  return $src.Entry.Open()
}

function Read-Json($src) {
  $s = Open-Source $src
  try { $r = New-Object System.IO.StreamReader($s, [System.Text.Encoding]::UTF8); return ($r.ReadToEnd() | ConvertFrom-Json) } finally { $s.Close() }
}

try {
  foreach ($d in (Get-SearchDirs)) {
    foreach ($f in @(Get-ChildItem -LiteralPath $d -Filter 'DisciplineAssistant-AI-Model-*.zip' -File -ErrorAction SilentlyContinue)) {
      try { [void]$archives.Add(@{ Name = $f.Name; Archive = [System.IO.Compression.ZipFile]::OpenRead($f.FullName) }) }
      catch { throw "zip 파일을 열 수 없습니다(받는 중 손상되었을 수 있음): $($f.Name)" }
    }
  }
  $manSrc = Find-Source 'model-manifest.json'
  if (-not $manSrc) {
    if ($Optional) { Write-Host "AI 모델 묶음(DisciplineAssistant-AI-Model-…zip)이 이 폴더에 없어 모델 설치는 건너뜁니다."; Write-Host "이미 모델을 설치했다면 그대로 쓰면 됩니다."; exit 0 }
    throw "AI 모델 묶음 zip(DisciplineAssistant-AI-Model-…-1of3.zip 등)을 이 폴더에 모두 받아 주세요."
  }
  $manifest = Read-Json $manSrc
  $name = $manifest.file
  $target = Join-Path $Dest $name

  # 이미 같은 모델이 있으면 다시 만들지 않는다(크기와 확인값 목록으로 판단)
  $oldMan = Join-Path $Dest 'model-manifest.json'
  if (-not $Force -and (Test-Path $target) -and (Test-Path $oldMan)) {
    $old = Get-Content $oldMan -Raw -Encoding UTF8 | ConvertFrom-Json
    if ($old.sha256 -eq $manifest.sha256 -and (Get-Item $target).Length -eq $manifest.size) {
      Write-Host "같은 AI 모델이 이미 설치되어 있습니다: $Dest"
      exit 0
    }
  }

  # 조각 목록: model-package.json의 조각 수, 없으면(예전 묶음) 압축을 푼 .part1 … 를 차례로
  $pkgSrc = Find-Source 'model-package.json'
  $parts = @()
  if ($pkgSrc) {
    $pkg = Read-Json $pkgSrc
    $missing = @()
    for ($i = 1; $i -le [int]$pkg.parts; $i++) {
      $s = Find-Source "$name.part$i"
      if ($s) { $parts += $s } else { $missing += $pkg.zips[$i - 1] }
    }
    if ($missing.Count -gt 0) { throw ("다음 파일을 같은 폴더에 받아 주세요: " + ($missing -join ', ')) }
  } else {
    for ($i = 1; ; $i++) { $s = Find-Source "$name.part$i"; if (-not $s) { break }; $parts += $s }
    if ($parts.Count -eq 0) {
      $s = Find-Source $name
      if (-not $s) { throw "모델 파일($name)을 찾지 못했습니다." }
      $parts = @($s)
    }
  }

  $drive = (Split-Path -Qualifier $Dest).TrimEnd(':')
  $free = (Get-PSDrive $drive).Free
  if ($free -lt ($manifest.size + 1GB)) { throw ("여유 공간이 부족합니다: 필요 약 {0:N1}GB, 남은 공간 {1:N1}GB" -f (($manifest.size + 1GB) / 1GB), ($free / 1GB)) }
  New-Item -ItemType Directory -Force -Path $Dest | Out-Null
  Write-Host "모델 파일을 만드는 중입니다(약 4.4GB, 몇 분 걸립니다)…"
  $out = [System.IO.File]::Create("$target.tmp")
  try {
    foreach ($p in $parts) {
      Write-Host "  $($p.Label)"
      $in = Open-Source $p
      try { $in.CopyTo($out, 16MB) } finally { $in.Close() }
    }
  } finally { $out.Close() }
  Write-Host "확인값(SHA-256)을 검사하는 중입니다…"
  $hash = (Get-FileHash "$target.tmp" -Algorithm SHA256).Hash.ToLower()
  if ($hash -ne $manifest.sha256.ToLower()) {
    Remove-Item "$target.tmp" -Force
    throw "확인값이 맞지 않습니다. 모델 묶음 파일을 모두 다시 받아 주세요."
  }
  Move-Item "$target.tmp" $target -Force
  foreach ($f in @('model-manifest.json', 'NOTICE', 'SOURCE_LICENSE', 'SOURCE_README.md')) {
    $s = Find-Source $f
    if (-not $s) { throw "$f 파일이 모델 묶음에 없습니다." }
    $in = Open-Source $s
    $o = [System.IO.File]::Create((Join-Path $Dest $f))
    try { $in.CopyTo($o) } finally { $in.Close(); $o.Close() }
  }
  Write-Host ""
  Write-Host "설치를 마쳤습니다: $Dest"
  Write-Host "프로그램이 켜져 있으면 '설정 › AI·PC 사양'을 다시 열어 'AI 모델: 사용 중'인지 확인해 주세요(처음 한 번 확인에 몇 분)."
  Write-Host "계속 '사용 불가'이면 프로그램을 닫았다가 다시 켜 주세요."
  Write-Host "받은 zip 파일은 이제 지워도 됩니다."
} catch {
  Write-Host ""
  Write-Host "설치하지 못했습니다: $($_.Exception.Message)" -ForegroundColor Red
  exit 1
} finally {
  foreach ($z in $archives) { $z.Archive.Dispose() }
}
