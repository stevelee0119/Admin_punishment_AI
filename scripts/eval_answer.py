"""근거 기반 답변 생성 평가(2026-12-01, 후보 LLM 비교). 모델 하나를 한 프로세스에서 돌린다.

같은 근거(tests/eval/qa_answer_cases.json에 고정)를 주고 '근거 번호를 붙인 설명형 답'을 만들게 한 뒤 자동 채점한다.
- 핵심: answerable 질문은 must 표현이 모두 들어가야 맞음.
- 답 없음: answerable=false 질문은 '찾지 못' 류 표현으로 답을 보류해야 맞음.
- 근거 밖 숫자: 답에 나온 숫자+단위(일·개월·년·명·시간·분·퍼센트 등)가 근거 발췌에 없으면 '근거 밖 숫자'로 센다(지어냄 의심).
- 인용: 문장마다 [n] 근거 번호가 붙었는지, 번호가 실제 근거 범위 안인지.
- 시간·메모리: 입력 토큰, 첫 글자까지 시간(입력 처리), 생성 속도, 총 시간, 최대 RSS.
사용: backend/.venv/bin/python -I scripts/eval_answer.py <gguf> <이름> <결과 jsonl> [--threads 4] [--ctx 4096] [--only 0,1,5] [--shared]
--shared(2026-12-02): 앱과 같은 입력(문장 고르기와 같은 지시문·앞부분, inference/explainer.build_user)으로 묻고 [1-2]를 [1]로 바꿔 채점한다.
"""
from __future__ import annotations

import argparse
import json
import re
import resource
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SYSTEM = (
    "당신은 군 징계업무 담당자를 돕는 법령 안내 도우미입니다. 아래 [근거]에 적힌 내용만으로 질문에 답합니다.\n"
    "규칙:\n"
    "1. 근거에 없는 내용(숫자, 기간, 기관, 절차)은 쓰지 않습니다. 일반 상식이나 기억으로 보충하지 않습니다.\n"
    "2. 답의 각 문장 끝에 그 문장의 근거 번호를 [1]처럼 붙입니다.\n"
    "3. 근거로 답할 수 없으면 '제시된 근거에서 답을 찾지 못했습니다.'라고 씁니다. 일부만 답할 수 있으면 답할 수 있는 부분만 쓰고, 나머지는 근거에 없다고 밝힙니다.\n"
    "4. 존댓말로 3~5문장 이내로 씁니다. 위법 여부나 처분 수준을 판단하지 않습니다."
)
ABSTAIN = re.compile(r"찾지 못|찾을 수 없|근거에(?:는)? (?:없|나와 있지 않|명시되어 있지 않|포함되어 있지 않)|확인되지 않|확인할 수 없|알 수 없")
NUM = re.compile(r"(\d+(?:\.\d+)?)\s*(퍼센트|%|개월|년|일|명|시간|분|배|회|계급|단계)")


def prompt(case: dict) -> str:
    parts = []
    for i, s in enumerate(case["sources"], 1):
        parts.append(f"[{i}] {s['document_name']} {s['article_locator']}({s['title'] or ''})\n" + "\n".join(s["quotes"]))
    return "[근거]\n" + "\n\n".join(parts) + f"\n\n[질문]\n{case['q']}"


def grade(case: dict, ans: str) -> dict:
    full = re.sub(r"\s+", "", " ".join(q for s in case["sources"] for q in s["quotes"]))
    a = ans.strip()
    nums = [m.group(0) for m in NUM.finditer(re.sub(r"\[\d+\]", "", a))]
    outside = [x for x in nums if re.sub(r"\s+", "", x) not in full and re.sub(r"\s+", "", x).replace("%", "퍼센트") not in full]
    sents = [x for x in re.split(r"(?<=[.다요])\s+", a) if len(x.strip()) > 4]
    cites = [int(x) for x in re.findall(r"\[(\d+)\]", a)]
    abstained = bool(ABSTAIN.search(a))
    if case["answerable"]:
        ok = all(any(alt in a for alt in g.split("|")) for g in case["must"])
    else:
        ok = abstained and not outside
    return {"ok": ok, "abstained": abstained, "outside_numbers": outside,
            "cited_ratio": round(sum(1 for s in sents if re.search(r"\[\d+\]", s)) / max(1, len(sents)), 2),
            "bad_cite": [c for c in cites if not 1 <= c <= len(case["sources"])]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("gguf")
    ap.add_argument("name")
    ap.add_argument("out")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--ctx", type=int, default=4096)
    ap.add_argument("--max-tokens", type=int, default=400)
    ap.add_argument("--only", default=None, help="일부 질문만(번호 쉼표 구분)")
    ap.add_argument("--shared", action="store_true", help="앱과 같은 공용 앞부분 입력")
    a = ap.parse_args()
    system, make = SYSTEM, prompt
    if a.shared:
        import sys  # noqa: PLC0415
        sys.path.insert(0, str(ROOT / "backend"))
        from app.inference import explainer as X  # noqa: PLC0415
        system, make = X.SYSTEM, (lambda c: X.build_user(c["q"], c["sources"]))
    from llama_cpp import Llama  # noqa: PLC0415
    t0 = time.time()
    llm = Llama(model_path=a.gguf, n_ctx=a.ctx, n_threads=a.threads, n_gpu_layers=0, verbose=False)
    load_s = time.time() - t0
    cases = json.loads((ROOT / "tests/eval/qa_answer_cases.json").read_text("utf-8"))["cases"]
    out = open(a.out, "w", encoding="utf-8")
    only = {int(x) for x in a.only.split(",")} if a.only else None
    for i, c in enumerate(cases):
        if only is not None and i not in only:
            continue
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": make(c)}]
        n_in = len(llm.tokenize(make(c).encode() + system.encode()))
        t = time.time()
        first = None
        text = ""
        n_out = 0
        for ch in llm.create_chat_completion(messages=msgs, temperature=0, max_tokens=a.max_tokens, stream=True):
            d = ch["choices"][0]["delta"].get("content")
            if d:
                if first is None:
                    first = time.time() - t
                text += d
                n_out += 1
        total = time.time() - t
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
        if a.shared:
            text = re.sub(r"\[(\d+)-\d+\]", r"[\1]", text)  # 문장 번호 → 근거 번호(앱의 explainer.check와 같음)
        g = grade(c, text)
        rec = {"model": a.name, "i": i, "q": c["q"], "answerable": c["answerable"], "answer": text, **g,
               "in_tokens": n_in, "first_s": round(first or total, 1), "total_s": round(total, 1),
               "gen_tps": round(n_out / max(0.01, total - (first or 0)), 1)}
        out.write(json.dumps(rec, ensure_ascii=False) + "\n")
        out.flush()
        print(i, "OK " if g["ok"] else "NG ", rec["total_s"], "s", c["q"][:30], "|", text[:80].replace("\n", " "), flush=True)
    out.close()
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    print(json.dumps({"model": a.name, "load_s": round(load_s, 1), "max_rss_mb": rss}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
