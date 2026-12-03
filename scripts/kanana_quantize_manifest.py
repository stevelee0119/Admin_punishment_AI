"""GGUF f16 → Q4_K_M 양자화와 model-manifest.json 작성 (PRD §9.1).

manifest 항목: model_id, source_revision, tokenizer_digest, chat_template_digest, quantization, converter_commit,
runtime_version, runtime_build_flags, sha256, license_files.
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import shutil
from pathlib import Path


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    for k in ("src", "f16", "out", "rev", "repo", "lcp", "converter"):
        ap.add_argument(f"--{k}", required=True)
    a = ap.parse_args()
    import llama_cpp  # noqa: PLC0415

    src, out = Path(a.src), Path(a.out)
    q4 = out / "kanana-1.5-2.1b-instruct-2505-Q4_K_M.gguf"
    if not q4.exists():
        params = llama_cpp.llama_model_quantize_default_params()
        params.ftype = llama_cpp.LLAMA_FTYPE_MOSTLY_Q4_K_M
        params.nthread = 0
        rc = llama_cpp.llama_model_quantize(str(a.f16).encode(), str(q4).encode(), ctypes.byref(params))
        if rc != 0:
            raise SystemExit(f"quantize failed: {rc}")
    tok_cfg = json.loads((src / "tokenizer_config.json").read_text("utf-8"))
    template = tok_cfg.get("chat_template") or ""
    for f in ("LICENSE", "README.md"):
        shutil.copy2(src / f, out / ("SOURCE_" + f))
    (out / "NOTICE").write_text(
        "kakaocorp/kanana-1.5-2.1b-instruct-2505 (Apache License 2.0)\n"
        f"원본 리비전: {a.rev}\n"
        f"변환: llama-cpp-python {a.lcp}에 포함된 llama.cpp convert_hf_to_gguf.py로 GGUF f16 변환 후 Q4_K_M 양자화.\n"
        "원본 LICENSE는 SOURCE_LICENSE에 그대로 보존한다.\n", "utf-8")
    manifest = {
        "model_id": a.repo,
        "source_revision": a.rev,
        "file": q4.name,
        "sha256": sha256(q4),
        "size": q4.stat().st_size,
        "quantization": "Q4_K_M",
        "source_weights_sha256": sha256(src / "model.safetensors"),
        "tokenizer_digest": sha256(src / "tokenizer.json"),
        "chat_template_digest": hashlib.sha256(template.encode("utf-8")).hexdigest(),
        "converter_commit": f"llama-cpp-python=={a.lcp} vendored llama.cpp; convert_hf_to_gguf.py sha256={sha256(Path(a.converter))}",
        "runtime_version": f"llama-cpp-python=={llama_cpp.__version__}",
        "runtime_build_flags": "CMAKE_ARGS=-DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_BLAS=OFF (Linux 개발 빌드)",
        "n_ctx": 2048,
        "license_files": ["SOURCE_LICENSE", "NOTICE"],
        "verification": "개발용 Linux에서 변환. Windows 운영 PC 호환·성능은 A단계 실PC 시험 대상(미실시).",
    }
    (out / "model-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), "utf-8")
    print(json.dumps({k: manifest[k] for k in ("file", "sha256", "size", "runtime_version")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
