#!/usr/bin/env bash
# 의미 검색 모델 intfloat/multilingual-e5-base(MIT) → GGUF Q8_0 (RAG 개선안 C, 2026-12-01).
# - 공식 원본 리비전을 고정해 내려받는다. 커뮤니티 GGUF를 쓰지 않는다.
# - 변환기: llama-cpp-python 0.3.38 소스의 convert_hf_to_gguf.py(prepare_llama_tools.sh가 준비한 models/tools).
# - 결과: models/e5/{multilingual-e5-base-Q8_0.gguf, model-manifest.json, SOURCE_README.md, NOTICE}
# - 개발용 Linux 변환이다. Windows 운영 PC 속도·메모리는 실PC 시험 대상(미실시).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REV=d128750597153bb5987e10b1c3493a34e5a4502a
REPO=intfloat/multilingual-e5-base
OUT="$ROOT/models/e5"
SRC="$OUT/hf-$REV"
TOOLS="$ROOT/models/tools"
CONV="$TOOLS/llama_cpp_python-0.3.38/vendor/llama.cpp/convert_hf_to_gguf.py"
PY="$TOOLS/venv/bin/python"
mkdir -p "$SRC"
[ -f "$CONV" ] || { echo "변환기 없음: scripts/prepare_llama_tools.sh --with-engine을 먼저 실행하세요"; exit 1; }

echo "[1/4] 원본 내려받기 ($REPO@$REV)"
for f in config.json tokenizer.json tokenizer_config.json special_tokens_map.json sentencepiece.bpe.model README.md model.safetensors; do
  [ -s "$SRC/$f" ] || curl -fSL --retry 5 --retry-delay 5 -C - -o "$SRC/$f" "https://huggingface.co/$REPO/resolve/$REV/$f"
done

echo "[2/4] GGUF f16 변환"
"$PY" "$CONV" "$SRC" --outfile "$OUT/multilingual-e5-base-f16.gguf" --outtype f16

echo "[3/4] Q8_0 양자화"
"$ROOT/backend/.venv/bin/python" -I - "$OUT" <<'PYEOF'
import ctypes, sys, llama_cpp
out = sys.argv[1]
p = llama_cpp.llama_model_quantize_default_params(); p.ftype = 7  # LLAMA_FTYPE_MOSTLY_Q8_0
rc = llama_cpp.llama_model_quantize(f"{out}/multilingual-e5-base-f16.gguf".encode(), f"{out}/multilingual-e5-base-Q8_0-full.gguf".encode(), ctypes.byref(p))
assert rc == 0, rc
PYEOF
# 낱말 표 줄이기(2026-12-21, docs/eval/2026-12-21-낱말표-잘라내기/): 쓰지 않는 글자의 낱말 행을 뺀다. 남긴 값은 바이트 그대로라
# 벡터가 원본과 같다(색인을 다시 만들지 않아도 된다). 파일 303 → 183MB, 메모리 −180MB.
"$PY" "$ROOT/scripts/prune_gguf_vocab.py" prune "$OUT/multilingual-e5-base-Q8_0-full.gguf" "$OUT/multilingual-e5-base-Q8_0.gguf" --gguf-py "$(dirname "$CONV")/gguf-py"
"$ROOT/backend/.venv/bin/python" "$ROOT/scripts/prune_gguf_vocab.py" check "$OUT/multilingual-e5-base-Q8_0-full.gguf" "$OUT/multilingual-e5-base-Q8_0.gguf" "$ROOT/packages/content/dev-package/articles.json"
rm -f "$OUT/multilingual-e5-base-Q8_0-full.gguf" "$OUT/multilingual-e5-base-Q8_0.gguf.keep.json"

echo "[4/4] manifest·고지"
cp "$SRC/README.md" "$OUT/SOURCE_README.md"
cp "$ROOT/scripts/licenses/e5_SOURCE_LICENSE.txt" "$OUT/SOURCE_LICENSE"  # 원본 저장소에 LICENSE 파일이 없어 모델 카드 표기(MIT)를 전문으로 둔다
cat > "$OUT/NOTICE" <<'EOF'
intfloat/multilingual-e5-base (https://huggingface.co/intfloat/multilingual-e5-base)
License: MIT (모델 카드 표기). Copyright (c) the authors (Liang Wang et al., Microsoft).
이 파일은 원본 가중치를 llama.cpp 변환기로 GGUF로 바꾸고 Q8_0으로 양자화한 뒤, 다국어 낱말 표에서 한글·영문·숫자·기호·한자 밖의
글자가 든 낱말의 행을 뺀 것이다(변경 사항: 형식 변환·양자화·낱말 표 줄이기. 남긴 값은 바꾸지 않음).
EOF
"$ROOT/backend/.venv/bin/python" -I - "$OUT" "$REV" "$CONV" <<'PYEOF'
import hashlib, json, pathlib, sys
out, rev, conv = pathlib.Path(sys.argv[1]), sys.argv[2], pathlib.Path(sys.argv[3])
f = out / "multilingual-e5-base-Q8_0.gguf"
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
m = {"model_id": "intfloat/multilingual-e5-base", "source_revision": rev, "license": "MIT", "file": f.name, "sha256": sha(f),
     "size": f.stat().st_size, "quantization": "Q8_0", "vocab": "pruned (scripts/prune_gguf_vocab.py)", "pooling": "mean", "query_prefix": "query: ", "passage_prefix": "passage: ",
     "source_weights_sha256": sha(out / f"hf-{rev}" / "model.safetensors"),
     "converter_commit": f"llama-cpp-python==0.3.38 vendored llama.cpp; convert_hf_to_gguf.py sha256={sha(conv)}",
     "runtime_version": "llama-cpp-python==0.3.38", "license_files": ["SOURCE_LICENSE", "SOURCE_README.md", "NOTICE"],
     "verification": "개발용 Linux에서 변환. 평가: docs/eval/2026-12-01-의미검색.md. Windows 운영 PC 속도·메모리는 미실시."}
(out / "model-manifest.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), "utf-8")
print(json.dumps(m, ensure_ascii=False, indent=2))
PYEOF
rm -f "$OUT/multilingual-e5-base-f16.gguf"
