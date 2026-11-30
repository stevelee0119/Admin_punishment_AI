"""혐의사실 문안 다시 쓰기 평가(모델 비교용). 말로 한 행위 내용 → 기재례 문체 한 문장.

앱과 같은 지시문·입력 형식(services/allegation.SYSTEM_PROMPT, _start_phrase, _style_examples)과
같은 디코딩(temperature 0, JSON 스키마, max_tokens 320, n_ctx 2048)으로 GGUF 하나를 돌려 채점한다.
- 사실: must 묶음이 모두 들어 있고, 입력에 없는 숫자·신체 부위·장소·시간 표현을 더하지 않았는지
- 문체: '징계혐의자는'으로 시작(앞에 '그럼에도 불구하고' 허용), 입말 주어(가해자·제가 등) 없음, 과거 '~다.'로 끝(축약 '했다' 불가)
- 앱 guard: 실제 앱의 fact guard(allegation.guard) 통과 여부(참고)
- 시간: 사례별 지시문 처리(prompt eval)·생성 시간. 첫 사례는 지시문 전체를 처리(콜드), 이후는 앞부분 재사용.
사용: backend/.venv/bin/python -I scripts/eval_rewrite.py --model <gguf> [--threads 4] [--json out.jsonl]
      --model rule 은 AI 없이 앱의 템플릿 문장(template_act)을, rule2 는 대화 엔진의 기재례 문체 규칙(compose_act)을 채점한다.
"""
from __future__ import annotations

import argparse
import json
import re
import resource
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services import allegation as AL  # noqa: E402

# 입력에 없으면 결과에 나오면 안 되는 표현(새 사실). 한 글자 부위는 조사와 함께 본다.
NOVEL_TERMS = [
    # 신체 부위
    "얼굴", "머리", "뺨", "복부", "가슴", "어깨", "허벅지", "정강이", "옆구리", "목을", "목덜미", "코를", "입을", "눈을", "귀를",
    "팔을", "팔로", "다리를", "다리로", "배를", "배에", "등을", "손으로", "손바닥", "발로", "발을", "무릎", "주먹", "엉덩이",
    # 장소
    "생활관", "행정반", "사무실", "연병장", "막사", "식당", "취사장", "체력단련장", "위병소", "초소", "화장실", "샤워장",
    "숙소", "복도", "영내", "영외", "부대 밖", "부대 안", "휴게실", "창고", "PX", "편의점",
    # 시간
    "오전", "오후", "새벽", "저녁", "야간", "밤에", "점호", "일과", "근무 중", "휴가", "주말", "같은 날",
    # 도구·결과
    "흉기", "몽둥이", "상해", "전치", "치료",
]
# 입력에 없으면 새 사실로 보는 표현: 계급·신분, '미상'을 사실처럼 쓴 경우, 실측에서 나온 새 행위·평가 낱말.
# 행위 유형 이름(폭행·모욕·욕설·폭언·협박·허위 등)은 입력에서 드러나면 붙일 수 있으므로 넣지 않는다.
NEW_FACT_TERMS = ["이병", "일병", "상병", "병장", "하사", "중사", "상사", "원사", "준위", "소위", "중위", "대위", "소령", "부사관", "간부",
                  "미상", "방치", "조치", "체불", "규정", "허용", "만취", "음주 상태"]
_KNUM = {"한": 1, "하나": 1, "두": 2, "둘": 2, "세": 3, "셋": 3, "네": 4, "넷": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
_KCOUNT = re.compile(r"(한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*(번|대|명|병|장|차례|개|시간|잔|회|사람)")
_COLLOQ_SUBJ = re.compile(r"(가해자가|가해자는|제가|저는|내가|나는|걔가|그 사람이)")
_END = re.compile(r"([가-힣])다\.?[\"'”]?\s*$")


def _past(ch: str) -> bool:
    b = AL._batchim(ch)  # noqa: SLF001
    return b == 20  # ㅆ 받침(였·었·았·쳤…)


def allowed_numbers(src: str) -> set[str]:
    out = set(re.findall(r"\d+", src))
    out |= {str(int(x)) for x in out}
    out |= {str(_KNUM[m.group(1)]) for m in _KCOUNT.finditer(src)}
    return out


def score(case: dict, text: str) -> dict:
    src = " ".join(x for x in (case["input"], case.get("date", ""), case.get("location", "")) if x)
    t = text.strip()
    missing = [g[0] for g in case["must"] if not any(a.replace(" ", "") in t.replace(" ", "") for a in g)]
    nums = allowed_numbers(src)
    new_nums = [d for d in re.findall(r"\d+", t) if d not in nums and str(int(d)) not in nums]
    new_terms = [w for w in NOVEL_TERMS + NEW_FACT_TERMS if w in t and w not in src]
    if "○" in t and "○" not in src:
        new_terms.append("○(가림 표기)")
    if "가해자" in t:  # 입력의 '가해자'는 징계혐의자 자신이다. 남아 있으면 다른 사람처럼 쓴 것
        new_terms.append("가해자(별도 인물화)")
    fact_ok = not missing and not new_nums and not new_terms
    body = re.sub(r"^\s*그럼에도\s*(불구하고)?\s*", "", t)
    m = _END.search(t)
    style_why = []
    if not body.startswith("징계혐의자는"):
        style_why.append("주어")
    if _COLLOQ_SUBJ.search(t):
        style_why.append("입말주어")
    if not m or not _past(m.group(1)) or t.rstrip(". \"'”").endswith("했다"):
        style_why.append("끝맺음")
    if re.search(r"(어요|어\.|아\.|요\.|음\.|함\.)\s*$", t):
        style_why.append("입말끝")
    if re.search(r"[음림함침됨]\s?하였다\.?\s*$", t):  # '마셨음 하였다', '때림하였다'
        style_why.append("어색한끝")
    if re.search(r"의무를?\s*위반", t):  # 결론 문장은 앱이 따로 붙인다
        style_why.append("결론중복")
    g = AL.guard(t, [case["input"], case.get("location", ""), case.get("date", "")],
                 required=[x for x in (case.get("date"), case.get("location")) if x],
                 keep=" ".join(x for x in (case["input"], case.get("location")) if x))
    return {"fact_ok": fact_ok, "missing": missing, "new_nums": new_nums, "new_terms": new_terms,
            "style_ok": not style_why, "style_why": style_why, "guard": g}


def build_user(case: dict) -> str:
    """allegation.draft()와 같은 입력 형식."""
    facts = {"date": case.get("date"), "location": case.get("location"), "content": case["input"]}
    lines = [f"일시: {facts['date'] or '미상'}", f"장소: {facts['location'] or '미상'}", f"내용: {facts['content']}"]
    refs = AL.find_examples(case.get("category"))
    return ("사실:\n" + "\n".join(lines) + f"\n\n반드시 이 문구로 시작: {AL._start_phrase(facts)}"  # noqa: SLF001
            + ("\n\n문체 예시:\n" + AL._style_examples(refs) if refs else ""))  # noqa: SLF001


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, help="GGUF 경로 또는 'rule'")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--json", help="사례별 결과를 jsonl로 저장")
    ap.add_argument("--cases", default=str(ROOT / "tests/eval/rewrite_cases.json"))
    ap.add_argument("--no-grammar", action="store_true", help="JSON 문법 제약 없이 생성(속도 비교용, 출력에서 JSON을 찾아 읽음)")
    ap.add_argument("--rescore", help="이전 --json 결과(jsonl)의 출력·시간을 다시 채점만 한다(모델 실행 없음)")
    a = ap.parse_args()
    prev = {}
    if a.rescore:
        prev = {r["id"]: r for r in map(json.loads, Path(a.rescore).read_text("utf-8").splitlines()) if r}
    cases = json.loads(Path(a.cases).read_text("utf-8"))["cases"]

    llm, load_s = None, 0.0
    if a.model not in ("rule", "rule2") and not prev:
        import llama_cpp  # noqa: PLC0415
        from llama_cpp import Llama  # noqa: PLC0415
        t0 = time.time()
        llm = Llama(model_path=a.model, n_ctx=2048, n_gpu_layers=0, n_threads=a.threads, verbose=False)
        load_s = time.time() - t0
        print(f"model={Path(a.model).name} chat_format={llm.chat_format} load={load_s:.1f}s threads={a.threads}")

    rows = []
    for c in cases:
        info = {"p_n": 0, "p_s": 0.0, "g_n": 0, "g_s": 0.0}
        t0 = time.time()
        if prev:
            r = prev[c["id"]]
            text, err = r["output"], r["error"]
            info = {k: r[k] for k in ("p_n", "p_s", "g_n", "g_s")}
        elif a.model == "rule2":  # 대화 엔진의 기재례 문체 규칙(dialogue/style, compose_act)
            f = {"content": c["input"], "specific": c["input"]}
            if c.get("date"):
                f.update(date_mode="free_text", date_text=c["date"])
            if c.get("location"):
                f["location"] = c["location"]
            act = {"id": "a", "position": 1, "fields": {k: {"value": v, "knowledge_state": "known"} for k, v in f.items()}}
            text = next(x for x in AL.compose_act({"acts": [act]}, act).split("\n") if x.startswith("징계혐의자는"))
            err = None
        elif llm is None:
            facts = {"date": c.get("date"), "location": c.get("location"), "content": c["input"], "date_iso": []}
            text, _ = AL.template_act(facts, False)
            err = None
        else:
            ctx = llm._ctx.ctx  # noqa: SLF001
            llama_cpp.llama_perf_context_reset(ctx)
            err = None
            try:
                kw = {} if a.no_grammar else {"response_format": {"type": "json_object", "schema": AL.OUTPUT_SCHEMA}}
                out = llm.create_chat_completion(
                    messages=[{"role": "system", "content": AL.SYSTEM_PROMPT}, {"role": "user", "content": build_user(c)}],
                    temperature=0, max_tokens=320, **kw)
                ch = out["choices"][0]
                if ch.get("finish_reason") == "length":
                    err = "truncated"
                raw = ch["message"]["content"]
                if a.no_grammar:
                    m = re.search(r"\{.*\}", raw, re.S)
                    raw = m.group(0) if m else json.dumps({"text": raw})
                text = json.loads(raw)["text"].strip().replace("\n", " ")
            except Exception as exc:  # noqa: BLE001
                text, err = "", f"{type(exc).__name__}: {str(exc)[:80]}"
            p = llama_cpp.llama_perf_context(ctx)
            info = {"p_n": p.n_p_eval, "p_s": p.t_p_eval_ms / 1000, "g_n": p.n_eval, "g_s": p.t_eval_ms / 1000}
        wall = prev[c["id"]]["wall_s"] if prev else time.time() - t0
        s = score(c, text) if text else {"fact_ok": False, "style_ok": False, "missing": [], "new_nums": [], "new_terms": [], "style_why": [err], "guard": err}
        row = {"id": c["id"], "input": c["input"], "output": text, "error": err, "wall_s": round(wall, 2), **{k: round(v, 2) if isinstance(v, float) else v for k, v in info.items()}, **s}
        rows.append(row)
        print(f"{c['id']} {'F' if s['fact_ok'] else 'f'}{'S' if s['style_ok'] else 's'}{'G' if s['guard'] is None else 'g'} "
              f"{wall:5.1f}s (prompt {info['p_n']}tok {info['p_s']:.1f}s / gen {info['g_n']}tok {info['g_s']:.1f}s) | {text}", flush=True)
        if not s["fact_ok"] or not s["style_ok"] or s["guard"]:
            print(f"     누락={s['missing']} 새숫자={s['new_nums']} 새표현={s['new_terms']} 문체={s['style_why']} guard={s['guard']}", flush=True)

    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    walls = [r["wall_s"] for r in rows]
    rest = walls[1:] or walls
    rss_gb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024 / 1024
    n = len(rows)
    print("\n| 모델 | 사실 보존 | 문체 | 앱 guard | 로드(s) | 첫 사례(s) | 이후 평균(s) | 이후 최대(s) | 생성 tok/s | 최대 RSS(GB) |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    gen_n, gen_s = sum(r["g_n"] for r in rows), sum(r["g_s"] for r in rows)
    print(f"| {Path(a.model).name} | {sum(r['fact_ok'] for r in rows)}/{n} | {sum(r['style_ok'] for r in rows)}/{n} | "
          f"{sum(r['guard'] is None for r in rows)}/{n} | {load_s:.1f} | {walls[0]:.1f} | {sum(rest) / len(rest):.1f} | {max(rest):.1f} | "
          f"{(gen_n / gen_s) if gen_s else 0:.1f} | {rss_gb:.2f} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
