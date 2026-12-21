#!/usr/bin/env python3
"""검색 모델(GGUF, XLM-R 낱말 표 25만 개)에서 이 프로그램이 읽는 글에 쓰이지 않는 낱말의 행을 뺀다 (2026-12-21 실측).

두 검색 모델(의미 검색 e5, 근거 재정렬 bge-reranker)은 100개 언어용 낱말 표를 싣고 있고, 표가 파일의 45~70%다.
한글·ASCII(영문·숫자·기호)·한자·기호/숫자류 밖의 글자(가나·키릴·아랍·악센트 붙은 라틴 등)가 든 낱말의 행만 뺀다.

- 남긴 행과 나머지 가중치는 **바이트 그대로** 옮긴다(양자화가 행 단위라 가능 — 다시 양자화하지 않음).
- 낱말 나누기는 '점수 합이 가장 높은 나눔'을 고르므로, 원래 나눔에 쓰인 낱말이 모두 남아 있는 글은 나눔이 그대로다
  → 그런 글은 점수·벡터가 원본과 같다(실측: 자료 3,232건·평가 질문 361건·사용자 말 1,528건 나눔 100% 같음, 점수·벡터 차이 0).
- 남기는 기준은 글자 종류뿐이다(낱말 목록·자료 내용에 기대지 않음 → 법령·교재가 바뀌어도 다시 만들 필요 없음).
- 뺀 글자가 든 입력(예: 일본어)은 그 글자만 '모르는 글자'로 읽힌다.

사용:
  prune_gguf_vocab.py prune <원본.gguf> <결과.gguf> [--gguf-py <llama.cpp/gguf-py>]   # gguf·numpy가 있는 파이썬(변환 도구 venv)
  prune_gguf_vocab.py check <원본.gguf> <결과.gguf> <글 파일...>                      # llama_cpp가 있는 파이썬(백엔드 venv)
prune은 '<결과.gguf>.keep.json'(남긴 낱말의 원본 번호)을 함께 쓰고, check는 그것으로 두 파일의 낱말 나눔을 견준다(다르면 종료 코드 1).
"""
from __future__ import annotations

import json
import sys
import unicodedata
from pathlib import Path

NORMAL = 1  # tokenizer.ggml.token_type: 보통 낱말(그 밖의 종류 — 특수 기호 등 — 는 모두 남긴다)


def kept_char(ch: str) -> bool:
    o = ord(ch)
    if o < 0x80:
        return True
    if 0xAC00 <= o <= 0xD7A3 or 0x1100 <= o <= 0x11FF or 0x3130 <= o <= 0x318F:  # 한글 음절·자모·호환 자모
        return True
    if 0x4E00 <= o <= 0x9FFF or 0x3400 <= o <= 0x4DBF or 0xF900 <= o <= 0xFAFF:  # 한자
        return True
    return unicodedata.category(ch)[0] in "PSNZC"  # 문장부호·기호·숫자류·공백류·서식 문자


def keep_ids(tokens: list[str], scores: list[float], types: list[int]) -> list[int]:
    low = min(range(len(scores)), key=scores.__getitem__)  # '모르는 글자' 점수의 기준(가장 낮은 점수)이 바뀌지 않게 남긴다
    return [i for i, t in enumerate(tokens) if types[i] != NORMAL or i == low or all(kept_char(c) for c in t)]


def prune(src: str, dst: str, gguf_py: str | None) -> None:
    if gguf_py:
        sys.path.insert(0, gguf_py)
    import gguf  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415

    r = gguf.GGUFReader(src)
    tokens = r.fields["tokenizer.ggml.tokens"].contents()
    idx = keep_ids(tokens, r.fields["tokenizer.ggml.scores"].contents(), r.fields["tokenizer.ggml.token_type"].contents())
    new = {old: n for n, old in enumerate(idx)}
    w = gguf.GGUFWriter(dst, r.fields[gguf.Keys.General.ARCHITECTURE].contents())
    for f in r.fields.values():
        if f.name == gguf.Keys.General.ARCHITECTURE or f.name.startswith("GGUF."):
            continue
        vt = f.types[0]
        st = f.types[-1] if vt == gguf.GGUFValueType.ARRAY else None
        v = f.contents()
        if f.name in ("tokenizer.ggml.tokens", "tokenizer.ggml.scores", "tokenizer.ggml.token_type"):
            v = [v[i] for i in idx]
        elif f.name.startswith("tokenizer.ggml.") and f.name.endswith("_token_id"):
            v = new[v]  # 특수 기호 번호(가림 기호 등)는 새 번호로
        w.add_key_value(f.name, v, vt, sub_type=st)
    data = {}
    for t in r.tensors:
        d = t.data
        if t.name == "token_embd.weight":
            assert d.shape[0] == len(tokens), f"낱말 표가 행 단위가 아니다: {d.shape}"
            d = np.ascontiguousarray(d[idx])
        else:
            assert len(tokens) not in t.shape, f"낱말 수에 묶인 다른 가중치: {t.name} {t.shape}"
        data[t.name] = d
        w.add_tensor_info(t.name, d.shape, d.dtype, d.nbytes, t.tensor_type)
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_ti_data_to_file()
    for t in r.tensors:
        w.write_tensor_data(data[t.name], tensor_endianess=r.endianess)
    w.close()

    # 쓴 파일을 다시 읽어 확인: 남긴 행과 나머지 가중치가 바이트 그대로인가
    o = gguf.GGUFReader(dst)
    assert o.fields["tokenizer.ggml.tokens"].contents() == [tokens[i] for i in idx]
    for a, b in zip(r.tensors, o.tensors, strict=True):
        want = a.data[idx] if a.name == "token_embd.weight" else a.data
        assert a.name == b.name and a.tensor_type == b.tensor_type and np.array_equal(want, b.data), f"가중치가 달라졌다: {a.name}"
    Path(dst + ".keep.json").write_text(json.dumps(idx), "utf-8")
    print(f"낱말 {len(tokens):,} → {len(idx):,}개, 파일 {Path(src).stat().st_size:,} → {Path(dst).stat().st_size:,}바이트")


def check(src: str, dst: str, files: list[str]) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
    from app.inference import llm as engine  # noqa: PLC0415
    engine._load_cpu_backends()  # noqa: SLF001 — Windows 설치본 엔진은 CPU 변형을 먼저 불러와야 한다
    import llama_cpp  # noqa: PLC0415

    idx = json.loads(Path(dst + ".keep.json").read_text("utf-8"))
    a = llama_cpp.Llama(model_path=src, vocab_only=True, verbose=False)
    b = llama_cpp.Llama(model_path=dst, vocab_only=True, verbose=False)
    lines = ["query: 휴가 중 음주운전을 하면 징계는 어떻게 되나요?", "passage: 군인 징계령 제9조 출석통지", "질문</s></s>문서 CCTV 0.08% 150만원 ①"]
    for f in files:
        lines += [x for x in Path(f).read_text("utf-8").splitlines() if x.strip()]
    diff = 0
    for line in lines:
        text = line[:2000].encode("utf-8")
        if a.tokenize(text, add_bos=True, special=True) != [idx[x] for x in b.tokenize(text, add_bos=True, special=True)]:
            diff += 1
    print(f"낱말 나눔 비교: {len(lines):,}줄 중 다름 {diff}")
    return 1 if diff else 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    a = sys.argv[1:]
    if len(a) >= 3 and a[0] == "prune":
        prune(a[1], a[2], a[a.index("--gguf-py") + 1] if "--gguf-py" in a else None)
        return 0
    if len(a) >= 3 and a[0] == "check":
        return check(a[1], a[2], a[3:])
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
