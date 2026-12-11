#!/usr/bin/env bash
# 근거 설명 모델 skt/A.X-4.0-Light(Apache-2.0) → GGUF Q4_K_M (사용자 결정 2026-12-01, 평가: docs/eval/2026-12-01-답변생성비교).
# - 공식 원본 리비전을 고정해 내려받는다. 커뮤니티 GGUF를 쓰지 않는다.
# - 디스크 여유 때문에 f16을 거치지 않고 Q8_0으로 변환한 뒤 Q4_K_M으로 다시 양자화한다(평가에 쓴 것과 같은 방식).
# - 변환기: models/tools(prepare_llama_tools.sh가 준비)의 llama.cpp convert_hf_to_gguf.py.
# - 결과: models/ax4/{A.X-4.0-Light-Q4_K_M.gguf, model-manifest.json, SOURCE_LICENSE, SOURCE_README.md, NOTICE}
# - MANIFEST_ONLY=1 이면 이미 있는 GGUF로 manifest·고지만 다시 쓴다.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REV=ba21c20ea1b31ded1ec3e2fb432335077dc4be98
REPO=skt/A.X-4.0-Light
OUT="$ROOT/models/ax4"
SRC="$OUT/hf-$REV"
TOOLS="$ROOT/models/tools"
CONV="$TOOLS/llama_cpp_python-0.3.38/vendor/llama.cpp/convert_hf_to_gguf.py"
GGUF="$OUT/A.X-4.0-Light-Q4_K_M.gguf"
mkdir -p "$OUT"

if [ "${MANIFEST_ONLY:-0}" != "1" ]; then
  [ -f "$CONV" ] || { echo "변환기 없음: scripts/prepare_llama_tools.sh --with-engine을 먼저 실행하세요"; exit 1; }
  mkdir -p "$SRC"
  echo "[1/3] 원본 내려받기 ($REPO@$REV)"
  files=$(curl -sfL "https://huggingface.co/api/models/$REPO/revision/$REV" | python3 -c "
import sys,json;d=json.load(sys.stdin)
print(' '.join(s['rfilename'] for s in d['siblings'] if '/' not in s['rfilename'] and s['rfilename'].endswith(('.json','.safetensors','.txt','.jinja','.md')) or s['rfilename']=='LICENSE'))")
  for f in $files; do [ -s "$SRC/$f" ] || curl -fSL --retry 5 --retry-delay 5 -C - -o "$SRC/$f" "https://huggingface.co/$REPO/resolve/$REV/$f"; done
  echo "[2/3] GGUF Q8_0 변환 → Q4_K_M 재양자화"
  "$TOOLS/venv/bin/python" "$CONV" "$SRC" --outfile "$OUT/ax4-Q8_0.gguf" --outtype q8_0
  cp "$SRC/README.md" "$OUT/SOURCE_README.md"; [ -f "$SRC/LICENSE" ] && cp "$SRC/LICENSE" "$OUT/SOURCE_LICENSE"
  rm -rf "$SRC"
  "$ROOT/backend/.venv/bin/python" -I - "$OUT" <<'PYEOF'
import ctypes, sys, llama_cpp
out = sys.argv[1]
p = llama_cpp.llama_model_quantize_default_params(); p.ftype = 15; p.allow_requantize = True  # LLAMA_FTYPE_MOSTLY_Q4_K_M
assert llama_cpp.llama_model_quantize(f"{out}/ax4-Q8_0.gguf".encode(), f"{out}/A.X-4.0-Light-Q4_K_M.gguf".encode(), ctypes.byref(p)) == 0
PYEOF
  rm -f "$OUT/ax4-Q8_0.gguf"
fi

echo "[3/3] manifest·고지"
cat > "$OUT/NOTICE" <<'EOF'
skt/A.X-4.0-Light (https://huggingface.co/skt/A.X-4.0-Light), SK Telecom
License: Apache-2.0. 원본 가중치를 llama.cpp 변환기로 GGUF로 바꾸고 Q4_K_M으로 양자화했다(내용 수정 없음).
기반 모델: Qwen 2.5(Alibaba Cloud, Apache-2.0) — 원본 LICENSE 파일의 표기("Built with Qwen 2.5")에 따름.
용도(2026-12-01 통합): 대화 정보 정리, 답 문장 고르기, 근거 조문을 바탕으로 한 'AI 설명'(원문 확인 필요 표시와 원문·강조를 함께 보여 줌).
EOF
"$ROOT/backend/.venv/bin/python" -I - "$GGUF" "$REV" "$CONV" <<'PYEOF'
import hashlib, json, pathlib, sys
g, rev, conv = pathlib.Path(sys.argv[1]), sys.argv[2], pathlib.Path(sys.argv[3])
def sha(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
m = {"model_id": "skt/A.X-4.0-Light", "source_revision": rev, "license": "Apache-2.0", "file": g.name, "sha256": sha(g),
     "size": g.stat().st_size, "quantization": "Q4_K_M (Q8_0에서 재양자화)", "n_ctx": 4096,
     "converter_commit": f"llama-cpp-python==0.3.38 vendored llama.cpp; convert_hf_to_gguf.py sha256={sha(conv) if conv.exists() else 'unknown'}",
     "runtime_version": "llama-cpp-python==0.3.38", "license_files": ["NOTICE", "SOURCE_LICENSE", "SOURCE_README.md"],
     "verification": "개발용 Linux에서 변환·평가(docs/eval/2026-12-01-답변생성비교). Windows 운영 PC 속도·메모리는 미실시."}
(g.parent / "model-manifest.json").write_text(json.dumps(m, ensure_ascii=False, indent=2), "utf-8")
print(json.dumps(m, ensure_ascii=False, indent=2))
PYEOF
