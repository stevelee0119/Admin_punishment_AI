#!/usr/bin/env bash
# GGUF 변환 도구 준비(A.X·e5 공용): llama-cpp-python 소스 배포본의 llama.cpp(convert_hf_to_gguf.py)와 변환용 venv.
# - 결과: models/tools/{llama_cpp_python-<판>/, venv/}. build_ax4_gguf.sh·build_e5_gguf.sh가 쓴다.
# - 양자화(llama_model_quantize)는 backend/.venv의 llama-cpp-python으로 한다(Linux 개발 빌드는 --with-engine).
# - CI(.github/workflows/ci.yml)도 이 스크립트를 쓴다. 개발용 Linux 빌드다.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
LCP_VER=0.3.38
TOOLS="$ROOT/models/tools"
mkdir -p "$TOOLS"

if [ "${1:-}" = "--with-engine" ]; then
  echo "llama-cpp-python $LCP_VER CPU 빌드 → backend/.venv"
  CMAKE_ARGS="-DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_BLAS=OFF" \
    "$ROOT/backend/.venv/bin/pip" install --no-cache-dir "llama-cpp-python==$LCP_VER"
fi

if [ ! -d "$TOOLS/llama_cpp_python-$LCP_VER" ]; then
  "$ROOT/backend/.venv/bin/pip" download -q --no-deps --no-binary :all: "llama-cpp-python==$LCP_VER" -d "$TOOLS"
  tar -xzf "$TOOLS/llama_cpp_python-$LCP_VER.tar.gz" -C "$TOOLS"
fi
LLAMA="$TOOLS/llama_cpp_python-$LCP_VER/vendor/llama.cpp"
if [ ! -x "$TOOLS/venv/bin/python" ]; then
  # 변환 도구 venv는 Python 3.11 그대로(모델 묶음 재현성: numpy<2.3·transformers 4.48.3·torch CPU 휠).
  # 백엔드 venv(Python 3.14, 2026-12-11 상향)와 별개다.
  python3.11 -m venv "$TOOLS/venv"
  "$TOOLS/venv/bin/pip" install -q torch --index-url https://download.pytorch.org/whl/cpu
  "$TOOLS/venv/bin/pip" install -q "numpy<2.3" sentencepiece "transformers==4.48.3" safetensors protobuf
  "$TOOLS/venv/bin/pip" install -q "$LLAMA/gguf-py"
fi
echo "변환 도구 준비 완료: $TOOLS"
