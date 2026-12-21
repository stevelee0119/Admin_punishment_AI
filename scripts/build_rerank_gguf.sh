#!/usr/bin/env bash
# 근거 재정렬 모델 → GGUF (2026-12-20 사용자 결정, 실측 docs/eval/2026-12-20-재정렬-실측/ · 2026-12-21-재정렬-효율화/).
#   BAAI/bge-reranker-v2-m3 (Apache-2.0) → Q5_K_M (실측: Q8과 정확도 같고 약 35% 빠름, Q4는 정확도가 깎임)
#   12-21: 낱말 표 줄이기(scripts/prune_gguf_vocab.py, 파일 468 → 345MB·메모리 −250MB, 점수 같음 — docs/eval/2026-12-21-낱말표-잘라내기/).
#   12-21: 거르기 모델(mmarco-MiniLM)은 뺐다(정확도 같은 수준, 파일 133MB·메모리 약 440MB 절감).
# - 공식 원본 리비전을 고정해 내려받는다. 커뮤니티 GGUF를 쓰지 않는다.
# - 변환기: llama-cpp-python 0.3.38 소스의 convert_hf_to_gguf.py(prepare_llama_tools.sh가 준비한 models/tools).
# - 결과: models/rerank/{bge-reranker-v2-m3-Q5_K_M.gguf, model-manifest.json, SOURCE_LICENSE, SOURCE_README.md, NOTICE}
# - 모델 폴더가 저장소 밖이면 DA_MODELS_DIR로 알려 준다(기본: 저장소의 models).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MODELS="${DA_MODELS_DIR:-$ROOT/models}"
OUT="$MODELS/rerank"
TOOLS="$MODELS/tools"
CONV="$TOOLS/llama_cpp_python-0.3.38/vendor/llama.cpp/convert_hf_to_gguf.py"
PY="$TOOLS/venv/bin/python"; [ -x "$PY" ] || PY="$TOOLS/venv/Scripts/python.exe"
BPY="${DA_BACKEND_PY:-$ROOT/backend/.venv/bin/python}"; [ -x "$BPY" ] || BPY="$ROOT/backend/.venv/Scripts/python.exe"
[ -f "$CONV" ] || { echo "변환기 없음: scripts/prepare_llama_tools.sh --with-engine을 먼저 실행하세요"; exit 1; }
mkdir -p "$OUT"

# 이름 | 저장소 | 리비전 | 양자화 이름 | llama ftype
MAIN="bge-reranker-v2-m3|BAAI/bge-reranker-v2-m3|953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e|Q5_K_M|17"

for spec in "$MAIN"; do
  IFS='|' read -r NAME REPO REV QN FT <<<"$spec"
  SRC="$OUT/hf-$NAME-$REV"; mkdir -p "$SRC"
  echo "[내려받기] $REPO@$REV"
  for f in config.json tokenizer.json tokenizer_config.json special_tokens_map.json sentencepiece.bpe.model README.md model.safetensors; do
    [ -s "$SRC/$f" ] || curl -fSL --retry 5 --retry-delay 5 -C - -o "$SRC/$f" "https://huggingface.co/$REPO/resolve/$REV/$f"
  done
  echo "[변환] $NAME f16 → $QN"
  "$PY" "$CONV" "$SRC" --outfile "$OUT/$NAME-f16.gguf" --outtype f16
  "$BPY" - "$ROOT/backend" "$OUT/$NAME-f16.gguf" "$OUT/$NAME-$QN-full.gguf" "$FT" <<'PYEOF'
import ctypes, sys
sys.path.insert(0, sys.argv[1])
from app.inference import llm as engine
engine._load_cpu_backends()  # Windows 설치본 엔진은 CPU 변형을 먼저 불러와야 한다(정적 빌드에서는 아무것도 하지 않음)
import llama_cpp
p = llama_cpp.llama_model_quantize_default_params(); p.ftype = int(sys.argv[4])
rc = llama_cpp.llama_model_quantize(sys.argv[2].encode(), sys.argv[3].encode(), ctypes.byref(p))
assert rc == 0, rc
PYEOF
  rm -f "$OUT/$NAME-f16.gguf"
  echo "[낱말 표 줄이기] 쓰지 않는 글자의 낱말 행을 뺀다(남긴 값은 바이트 그대로, scripts/prune_gguf_vocab.py)"
  "$PY" "$ROOT/scripts/prune_gguf_vocab.py" prune "$OUT/$NAME-$QN-full.gguf" "$OUT/$NAME-$QN.gguf" --gguf-py "$(dirname "$CONV")/gguf-py"
  "$BPY" "$ROOT/scripts/prune_gguf_vocab.py" check "$OUT/$NAME-$QN-full.gguf" "$OUT/$NAME-$QN.gguf" "$ROOT/packages/content/dev-package/articles.json"
  rm -f "$OUT/$NAME-$QN-full.gguf" "$OUT/$NAME-$QN.gguf.keep.json"
done

echo "[manifest·고지]"
cp "$ROOT/scripts/licenses/Apache-2.0.txt" "$OUT/SOURCE_LICENSE"  # 원본 저장소에 LICENSE 파일이 없어 모델 카드 표기(apache-2.0)의 전문을 둔다
"$BPY" -I - "$OUT" "$CONV" "$MAIN" <<'PYEOF'
import hashlib, json, pathlib, sys
out, conv = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
def sha(p):
    with open(p, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()
def part(spec, **extra):
    name, repo, rev, qn, _ft = spec.split("|")
    f = out / f"{name}-{qn}.gguf"
    return {"model_id": repo, "source_revision": rev, "license": "Apache-2.0", "file": f.name, "sha256": sha(f), "size": f.stat().st_size,
            "quantization": qn, "vocab": "pruned (scripts/prune_gguf_vocab.py)", "source_weights_sha256": sha(out / f"hf-{name}-{rev}" / "model.safetensors"), **extra}, out / f"hf-{name}-{rev}" / "README.md"
main, r1 = part(sys.argv[3], doc_chars=1000, n_ctx=1024, top_n=5, sure=3.0)
main.update({"converter_commit": f"llama-cpp-python==0.3.38 vendored llama.cpp; convert_hf_to_gguf.py sha256={sha(conv)}",
             "runtime_version": "llama-cpp-python==0.3.38", "license_files": ["SOURCE_LICENSE", "SOURCE_README.md", "NOTICE"],
             "verification": "평가: docs/eval/2026-12-20-재정렬-실측/, docs/eval/2026-12-21-재정렬-효율화/. 낮은 사양 PC 속도·메모리는 미실시."})
(out / "SOURCE_README.md").write_text(f"# {main['model_id']}\n\n{r1.read_text('utf-8')}\n", "utf-8")
(out / "NOTICE").write_text(
    "BAAI/bge-reranker-v2-m3 (https://huggingface.co/BAAI/bge-reranker-v2-m3)\n"
    "License: Apache-2.0 (모델 카드 표기). Copyright (c) the authors (Beijing Academy of Artificial Intelligence).\n\n"
    "이 파일은 원본 가중치를 llama.cpp 변환기로 GGUF로 바꾸고 양자화한 뒤, 다국어 낱말 표에서 한글·영문·숫자·기호·한자 밖의\n"
    "글자가 든 낱말의 행을 뺀 것이다(변경 사항: 형식 변환·양자화·낱말 표 줄이기. 남긴 값은 바꾸지 않음).\n", "utf-8")
(out / "model-manifest.json").write_text(json.dumps(main, ensure_ascii=False, indent=2), "utf-8")
print(json.dumps(main, ensure_ascii=False, indent=2))
PYEOF
