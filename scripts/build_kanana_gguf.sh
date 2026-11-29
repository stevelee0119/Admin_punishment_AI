#!/usr/bin/env bash
# Kanana 1.5 2.1B instruct → GGUF(Q4_K_M) 변환 (PRD §9.1).
# - 공식 원본 리비전을 고정해 내려받는다. 커뮤니티 GGUF를 쓰지 않는다.
# - 변환기는 llama-cpp-python 소스 배포본에 포함된 llama.cpp의 convert_hf_to_gguf.py를 사용한다.
# - 결과: models/kanana/{kanana-1.5-2.1b-instruct-2505-Q4_K_M.gguf, model-manifest.json, LICENSE, NOTICE...}
# - 개발용 Linux 빌드다. Windows 배포용 llama-cpp-python 빌드·CPU 명령어 지원 시험은 별도(A단계 실PC 시험).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REV=7df4bc35ccd610e451809d7106e1c3cf82bfd44c
REPO=kakaocorp/kanana-1.5-2.1b-instruct-2505
LCP_VER=0.3.38
OUT="$ROOT/models/kanana"
SRC="$OUT/hf-$REV"
TOOLS="$OUT/tools"
mkdir -p "$SRC" "$TOOLS"

echo "[1/5] 원본 내려받기 ($REPO@$REV)"
for f in config.json generation_config.json special_tokens_map.json tokenizer.json tokenizer_config.json LICENSE README.md model.safetensors; do
  curl -fSL --retry 5 --retry-delay 5 -C - -o "$SRC/$f" "https://huggingface.co/$REPO/resolve/$REV/$f"
done

echo "[2/5] llama-cpp-python $LCP_VER CPU 빌드 → backend/.venv"
CMAKE_ARGS="-DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_BLAS=OFF" \
  "$ROOT/backend/.venv/bin/pip" install --no-cache-dir "llama-cpp-python==$LCP_VER"

echo "[3/5] 변환 도구 준비"
if [ ! -d "$TOOLS/llama_cpp_python-$LCP_VER" ]; then
  "$ROOT/backend/.venv/bin/pip" download --no-deps --no-binary :all: "llama-cpp-python==$LCP_VER" -d "$TOOLS"
  tar -xzf "$TOOLS/llama_cpp_python-$LCP_VER.tar.gz" -C "$TOOLS"
fi
LLAMA="$TOOLS/llama_cpp_python-$LCP_VER/vendor/llama.cpp"
if [ ! -x "$TOOLS/venv/bin/python" ]; then
  python3.11 -m venv "$TOOLS/venv"
  "$TOOLS/venv/bin/pip" install -q torch --index-url https://download.pytorch.org/whl/cpu
  "$TOOLS/venv/bin/pip" install -q "numpy<2.3" sentencepiece "transformers==4.48.3" safetensors protobuf
  "$TOOLS/venv/bin/pip" install -q "$LLAMA/gguf-py"
fi

echo "[4/5] safetensors → GGUF f16"
F16="$OUT/kanana-1.5-2.1b-instruct-2505-f16.gguf"
[ -f "$F16" ] || "$TOOLS/venv/bin/python" "$LLAMA/convert_hf_to_gguf.py" "$SRC" --outtype f16 --outfile "$F16"

echo "[5/5] Q4_K_M 양자화 + manifest"
"$ROOT/backend/.venv/bin/python" -I "$ROOT/scripts/kanana_quantize_manifest.py" \
  --src "$SRC" --f16 "$F16" --out "$OUT" --rev "$REV" --repo "$REPO" --lcp "$LCP_VER" --converter "$LLAMA/convert_hf_to_gguf.py"
echo "done"
