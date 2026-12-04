"""징계건명 추천(사용자 결정 2026-11-30): 입력된 사실을 보고 기재례 유형 중 후보를 추천한다(2026-12-04: 최대 3개). 결정은 사용자.

기준: 징계업무처리 훈령 제3조(징계사유), 별표 8(병에 대한 징계양정기준의 '비행의 유형'), 세부 명칭은 별표 7과 기재례.
훈령에는 의무별 정의 조문이 없어(의무 내용은 군인복무기본법, 앱 자료 미수록) '후보'로만 제시한다.
"""
from __future__ import annotations

import re

# (유형, 별표 8 유형명, 판단 단서 정규식, 이유 문구, 기재례 번호)
RULES: list[tuple[str, str, str, str, str]] = [
    ("품위유지의무위반(언어폭력)", "품위유지의무 위반", r"욕|새끼|씨발|폭언|모욕|언어폭력|막말|비하|소리(?:를|쳤|질)", "욕설·모욕하는 말을 한 일이에요.", "case12"),
    ("품위유지의무위반(협박)", "품위유지의무 위반", r"협박|위협|겁|각오해|가만 안|죽(?:여|일)|해악", "겁을 주려는 말이었다면 이쪽일 수 있어요.", "case12"),
    ("복종의무위반(근무지이탈금지의무 위반)", "근무지 이탈금지의무 위반", r"(?:근무|초소|위병|당직|경계).*(?:이탈|비웠|자리를|다녀|나갔)|무단\s*이탈|허가\s*없이.*(?:퇴영|외출|다녀)",
     "근무 중 허가 없이 자리를 비운 일이에요.", "case08"),
    ("성실의무위반(직무태만)", "성실의무 위반(직무태만)", r"졸았|잠을\s*잤|근무\s*태만|직무\s*태만|하지\s*않고|소홀", "맡은 근무·직무를 제대로 하지 않은 일이에요.", "case03"),
    ("성실의무위반(직권남용)", "성실의무 위반", r"시켰|하게\s*했|지시하여|빨래|심부름|직권|갑질|부당한\s*지시", "지위를 이용해 부당한 일을 시킨 일이에요.", "case02"),
    ("품위유지의무위반(음주운전)", "품위유지의무 위반", r"음주\s*운전|술.*운전|혈중알콜", "술을 마시고 운전한 일이에요.", "case11"),
    ("비밀엄수의무위반(보안위규)", "비밀엄수의무 위반", r"비밀|보안|작전\s*문서|촬영.*(?:문서|자료)|군사\s*\d?급", "보안 규정을 지키지 않은 일이에요.", "case01"),
    ("비밀엄수의무위반(개인정보 부정이용 및 무단유출)", "비밀엄수의무 위반", r"개인정보|인적사항.*(?:유출|누설|보냈)", "개인정보를 함부로 쓰거나 알린 일이에요.", "case09"),
    ("공정의무위반(공문서 위·변조)", "공정의무 위반", r"허위.*(?:기록|입력|작성)|위조|변조|공문서|전산.*허위", "기록을 거짓으로 만들거나 바꾼 일이에요.", "case10"),
    ("성실의무위반(보고의무위반)", "성실의무 위반", r"보고\s*(?:하지|안\s*하|누락|않)", "보고해야 할 일을 보고하지 않은 일이에요.", "case06"),
    ("복종의무위반(상관상해 등)", "복종의무 위반", r"상관.*(?:때렸|때려|폭행|상해|욕)", "상관에게 폭행·폭언한 일이에요.", "case07"),
]
# 폭행(2026-12-04 사용자 지적: 후임병을 때린 일에 '기타'가 추천됨). 별표 8(병) 8.다 / 별표 7(간부) 품위유지의무위반 사.가
# '영내 폭행·가혹행위', 별표 7 바.가 '폭행·협박·상해·명예훼손·모욕'(병은 별표 8에 따로 없어 8.라 '그 밖의 비행사실')이다.
_VIOLENCE = r"때렸|때려|때림|구타|폭행|가혹\s*행위|얼차려|밀쳤|밀쳐|발로\s*찼|걷어찼|던졌|던져|머리를\s*박|박치기|상해"
_IN_BARRACKS = r"영내|생활관|내무반|부대\s*안|막사|행정반|중대|대대|연대|초소|위병소|당직실|훈련장|체력단련장|취사장"
_CIVILIAN = r"민간인|행인|시민|택시\s*기사|종업원|주민|여자\s*친구|남자\s*친구|가족|배우자"
_SOLDIER = r"후임|선임|동기|부하|병사|이병|일병|상병|병장|하사|중사|상사|소위|중위|대위|분대원|전우"
VIOLENCE_BARRACKS = ("품위유지의무위반(영내폭행·가혹행위)", "품위유지의무 위반(영내 폭행·가혹행위)",
                     "부대 안이나 군인 사이에서 폭행·가혹행위를 한 일이에요(훈령 제10조·별표 4 강화된 양정기준).", "case12")
VIOLENCE_GENERAL = ("품위유지의무위반(폭행)", "품위유지의무 위반(간부: 별표 7 폭행·협박·상해 등 / 병: 별표 8 그 밖의 비행사실)",
                    "사람을 때리는 등 유형력을 쓴 일이에요.", "case12")
MAX_RECS = 3
FALLBACK = ("품위유지의무위반(기타)", "품위유지의무 위반", "다른 유형에 딱 맞지 않을 때 쓰는 유형이에요.", "case13")
_BARRACKS_VIOLENCE = re.compile(r"(?:생활관|영내|내무반|부대\s*안).*(?:때렸|폭행|구타|가혹|얼차려)|(?:때렸|폭행|구타|가혹행위|얼차려).*(?:후임|동기|선임)")


def _v(cell):
    return (cell or {}).get("value") if (cell or {}).get("knowledge_state") == "known" else None


def _rec(cat, basis, reason, ex):
    return {"category": cat, "reason": reason, "example_id": ex, "basis": f"훈령 제3조 · 별표 7·8 {basis}"}


def recommend(act: dict) -> list[dict]:
    """사실에 맞는 후보를 최대 3개(2026-12-04 사용자 요청). 폭행이면 영내 폭행·가혹행위와 폭행을 함께 보여 준다."""
    f = act["fields"]
    text = " ".join(x for x in (_v(f.get("specific")), _v(f.get("content")), _v(f.get("title")), _v(f.get("on_duty")), _v(f.get("location"))) if x)
    out: list[dict] = []
    superior = re.search(RULES[-1][2], text)
    if re.search(_VIOLENCE, text) and not superior:
        inside = (re.search(_IN_BARRACKS, text) or re.search(_SOLDIER, text)) and not re.search(_CIVILIAN, text)
        pair = (VIOLENCE_BARRACKS, VIOLENCE_GENERAL) if inside else (VIOLENCE_GENERAL, VIOLENCE_BARRACKS)
        out += [_rec(*x) for x in pair]
    for cat, basis, pat, reason, ex in RULES:
        if len(out) >= MAX_RECS:
            break
        if re.search(pat, text) and all(o["category"] != cat for o in out):
            out.append(_rec(cat, basis, reason, ex))
    if not out:
        out.append(_rec(*FALLBACK))
    if out[0]["category"] == VIOLENCE_BARRACKS[0] or (_BARRACKS_VIOLENCE.search(text) and not superior):
        out[0]["warning"] = "영내 폭행·가혹행위에 해당할 수 있어요. 훈령 제10조(별표 4 강화된 양정기준, 2주 이상 상해 등은 수사 먼저)를 확인해 주세요."
    return out[:MAX_RECS]


ALL_CATEGORIES = [r[0] for r in RULES] + [VIOLENCE_BARRACKS[0], VIOLENCE_GENERAL[0], FALLBACK[0]]
# 사용자가 직접 말한 건명: '복종의무위반(영내폭행)으로 해줘' → '복종의무위반(영내폭행)'(2026-12-04 사용자 지적: 문장 전체가 건명이 됨)
_SAID = re.compile(r"([가-힣]{1,12}\s?의무\s*위반)\s*(\(\s*[^()]{1,40}?\s*\))?")


def said_category(text: str) -> str | None:
    """말 속에서 '○○의무위반(세부)' 꼴만 뽑는다. 괄호 앞뒤 띄어쓰기는 정리한다. 없으면 None."""
    m = _SAID.search(text or "")
    if not m:
        return None
    main = re.sub(r"\s+", "", m.group(1))
    sub = re.sub(r"\s*\(\s*|\s*\)\s*", "", m.group(2) or "")
    return f"{main}({sub})" if sub else main
