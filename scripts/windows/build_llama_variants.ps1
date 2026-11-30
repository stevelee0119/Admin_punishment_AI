# llama-cpp-python을 'CPU 변형 엔진 동봉' 방식으로 설치한다(Windows, 빌드 PC에서 실행).
# - 하나의 설치본에 CPU 명령어 수준별 엔진(ggml-cpu-x64·sse42·sandybridge(AVX)·haswell(AVX2)·skylakex(AVX512) 등)을 넣고,
#   실행 PC에서 llama.cpp가 실행 가능한 가장 빠른 엔진을 고른다. AVX2가 없는 PC에서도 Kanana를 쓴다(사용자 결정).
# - pip 설치는 변형 엔진 DLL을 패키지에 넣지 않으므로, 같은 버전 소스를 같은 옵션으로 빌드해 lib 폴더에 복사한다.
param([string]$Venv = "backend\.venv", [string]$Version = "0.3.38")
$ErrorActionPreference = "Stop"
$opts = "-DGGML_NATIVE=OFF -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON -DGGML_OPENMP=ON -DGGML_BLAS=OFF"
$env:CMAKE_ARGS = $opts
& "$Venv\Scripts\pip" install --no-cache-dir --no-binary llama-cpp-python "llama-cpp-python==$Version"
$work = Join-Path $env:TEMP "llama-variants"
Remove-Item -Recurse -Force $work -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path $work | Out-Null
& "$Venv\Scripts\pip" download --no-deps --no-binary :all: "llama-cpp-python==$Version" -d $work
tar -xzf (Get-ChildItem $work\*.tar.gz).FullName -C $work
$src = (Get-ChildItem $work -Directory | Select-Object -First 1).FullName + "\vendor\llama.cpp"
$build = "$work\build"
cmake -S $src -B $build $opts.Split(" ") -DBUILD_SHARED_LIBS=ON -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_SERVER=OFF -DLLAMA_BUILD_TOOLS=OFF -DLLAMA_BUILD_APP=OFF -DLLAMA_BUILD_COMMON=OFF -DLLAMA_CURL=OFF
cmake --build $build --config Release -j 4
$bin = "$build\bin\Release"
$lib = Join-Path (& "$Venv\Scripts\python" -c "import llama_cpp,os;print(os.path.dirname(llama_cpp.__file__))") "lib"
foreach ($n in @("ggml-cpu-x64.dll", "ggml-cpu-sse42.dll", "ggml-cpu-sandybridge.dll", "ggml-cpu-haswell.dll")) {
  if (-not (Test-Path "$bin\$n")) { throw "변형 엔진이 빌드되지 않았습니다: $n" }
}
Copy-Item "$bin\ggml*.dll", "$bin\llama.dll" $lib -Force
Get-ChildItem $lib -Filter *.dll | ForEach-Object { Write-Host $_.Name }
