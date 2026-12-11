"""혐의사실 행위 문장 평가(규칙). 말로 한 행위 내용 → 기재례 문체 한 문장.

- 사실: must 묶음이 모두 들어 있고, 입력에 없는 숫자·신체 부위·장소·시간 표현을 더하지 않았는지
- 문체: '징계혐의자는'으로 시작(앞에 '그럼에도 불구하고' 허용), 입말 주어(가해자·제가 등) 없음, 과거 '~다.'로 끝(축약 '했다' 불가)
- 앱 guard: 원문 대조 검사(allegation.guard) 통과 여부(참고)
사용: backend/.venv/bin/python -I scripts/eval_rewrite.py --model rule2 [--json out.jsonl]
      rule2: 대화 엔진의 기재례 문체 규칙(compose_act) — 사실 15/15 유지 조건(CLAUDE.md).
      rule: 예전 템플릿 문장(template_act).
예전에는 GGUF 모델로 문장을 다시 쓰게 해 비교했다(Kanana 시절, 2026-12-01 모델 비교). 그 경로는 2026-12-11 지웠다 —
지금의 AI 문장 다듬기는 dialogue/polish.py, 평가는 scripts/eval_polish.py.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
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


def rule_text(case: dict, mode: str) -> str:
    if mode == "rule2":  # 대화 엔진의 기재례 문체 규칙(dialogue/style, compose_act)
        f = {"content": case["input"], "specific": case["input"]}
        if case.get("date"):
            f.update(date_mode="free_text", date_text=case["date"])
        if case.get("location"):
            f["location"] = case["location"]
        act = {"id": "a", "position": 1, "fields": {k: {"value": v, "knowledge_state": "known"} for k, v in f.items()}}
        return next(x for x in AL.compose_act({"acts": [act]}, act).split("\n") if x.startswith("징계혐의자는"))
    facts = {"date": case.get("date"), "location": case.get("location"), "content": case["input"], "date_iso": []}
    return AL.template_act(facts, False)[0]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, choices=("rule", "rule2"))
    ap.add_argument("--json", help="사례별 결과를 jsonl로 저장")
    ap.add_argument("--cases", default=str(ROOT / "tests/eval/rewrite_cases.json"))
    a = ap.parse_args()
    cases = json.loads(Path(a.cases).read_text("utf-8"))["cases"]
    rows = []
    for c in cases:
        text = rule_text(c, a.model)
        s = score(c, text)
        rows.append({"id": c["id"], "input": c["input"], "output": text, **s})
        print(f"{c['id']} {'F' if s['fact_ok'] else 'f'}{'S' if s['style_ok'] else 's'}{'G' if s['guard'] is None else 'g'} | {text}", flush=True)
        if not s["fact_ok"] or not s["style_ok"] or s["guard"]:
            print(f"     누락={s['missing']} 새숫자={s['new_nums']} 새표현={s['new_terms']} 문체={s['style_why']} guard={s['guard']}", flush=True)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    n = len(rows)
    print(f"\n| 방식 | 사실 보존 | 문체 | 앱 guard |\n|---|---|---|---|\n| {a.model} | {sum(r['fact_ok'] for r in rows)}/{n} | "
          f"{sum(r['style_ok'] for r in rows)}/{n} | {sum(r['guard'] is None for r in rows)}/{n} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
