"""이름 읽기: 소속·직책·계급과 성명."""
from __future__ import annotations

import re

from ..domain import ranks as _ranks


RANKS = _ranks.ALL  # 병·부사관·준사관·장교 모두(2026-12-05 점검: 병만 받아 간부 사건의 계급·성명을 놓침)
# 소속 부대 이름(사용자 실사용 의견 2026-12-02): 숫자가 없는 이름(본부근무대·근무지원단·정비대대·○○사령부 본부대)도 받는다.
# 낱말(띄어쓰기 단위)마다 부대 이름 끝말인지 보고, 이어진 낱말을 한 소속으로 묶는다.
_UNIT_STRONG = re.compile(r"(?:대대|중대|소대|여단|사단|연대|군단|사령부|본부|함대|전대|비행단|지원단|근무대|경비대|수송대|정비대|의무대|통신대|본부대|헌병대|군사경찰대)$")
_UNIT_WEAK = re.compile(r"[가-힣○◯OXㅇ\d]{2,}(?:대|단|부)$")  # 세 글자 이상(근무대·지원단·국방부)
_UNIT_STOP = {"상대", "반대", "기대", "세대", "무대", "침대", "시대", "군대", "부대", "판단", "수단", "결단", "진단", "계단", "일부", "전부", "간부",
              "가운데", "그대", "최대", "절대", "확대", "교대", "근무지원부"}
# 참모부서 이름. '결과·효과·사과' 같은 일반 낱말과 섞이지 않게 업무 이름 + 과·처·실·참모부·계만 받는다.
_STAFF = re.compile(r"(?:인사|군수|작전|정보|교육|훈련|교육훈련|통신|정훈|법무|감찰|재정|의무|헌병|군사경찰|공병|화학|민사|기획|보안|전산|"
                    r"수송|시설|보급|정비|탄약|예산|행정|지원|정작|작전교육|인사행정|안전|감사|홍보|운영|관리)(?:과|처|실|참모부|계)")
_UNIT_TAIL = re.compile(r"(?:이었(?:어요|어|습니다|고|으며|는데)?|였(?:어요|어|습니다|고|으며|는데)?|이에요|예요|이요|입니다|이고|이며|이다|소속(?:이고|이며|입니다|이에요)?|의|에서|에|은|는|이|가|요|,|\.)+$")
# 업무 이름이 목록에 없는 부서(2026-12-06 사용자 점검: '정책실 인공지능정책과', '인사참모부 인사제도관리과').
# '…과·처·실·팀·국·계'로 끝나는 세 글자 이상 낱말. 일반 낱말·장소(결과·사무실 등)는 뺀다.
# 이런 낱말만으로 된 묶음은 바로 뒤에 계급·직책이 오거나('정책실 인공지능정책과 병장 …') '소속'이 붙을 때만 소속으로 읽는다.
_ORG = re.compile(r"[가-힣○◯OXㅇ\d]{2,}(?:과|처|실|팀|국|계)$")
_ORG_STOP = {"사무실", "화장실", "회의실", "휴게실", "강의실", "대기실", "진료실", "세탁실", "샤워실", "체력단련실", "미용실", "탈의실",
             "취사실", "식기세척실", "창고실", "독서실", "숙직실", "당직실", "면회실", "상담실", "흡연실", "건조실", "보일러실", "전기실",
             "결과적", "효과적", "통과", "성과", "경과", "초과", "부과", "일과", "교과", "사과", "결과", "효과", "그결과", "이결과",
             "합계", "통계", "관계", "단계", "세계", "설계", "회계", "한계", "경계", "체계", "인계", "기계", "생계", "가계", "업계",
             "우체국", "약국", "결국", "시국", "당국", "전국", "본국", "외국", "천국", "정국", "연구실적"}


def _unit_word_kind(tok: str) -> tuple[str | None, bool]:
    """(부대·부서 이름, 목록 밖 부서 이름인지). 목록 밖 부서(_ORG)는 묶음 조건을 따로 본다(find_unit)."""
    w = _UNIT_TAIL.sub("", tok.strip(" ,.()"))
    if not w or w in _UNIT_STOP or _ranks.is_rank(w):
        return None, False
    if re.fullmatch(r"제?\d+[가-힣]*", w) and _UNIT_STRONG.search(w):
        return w, False
    if _UNIT_STRONG.search(w) and len(w) >= 2:
        return w, False
    if len(w) >= 3 and _UNIT_WEAK.fullmatch(w):
        return w, False
    if _STAFF.fullmatch(w):  # 참모부서: '군수과', '인사과', '작전처'(2026-12-05 사용자 점검: '군수과 보급병 상병 손희진')
        return w, False
    if len(w) >= 3 and _ORG.fullmatch(w) and w not in _ORG_STOP and not any(w.endswith(x) for x in _ORG_STOP if len(x) >= 3):
        return w, True
    return None, False


def _starts_person(rest: str) -> bool:
    """묶음 바로 뒤가 계급·직책·'소속'인지(목록 밖 부서 이름만으로 된 묶음을 소속으로 읽는 조건)."""
    r = rest.lstrip(" ,")
    if not r:
        return False
    if r.startswith("소속") or re.match(r"(?:에서|에)\s*근무", r):
        return True
    tok = r.split()[0]
    if _ranks.find(tok, r"이|였|[\s,.]|$") or _ranks.is_rank(_UNIT_TAIL.sub("", tok)):
        return True
    m = _POSITION.match(r)
    return bool(m and m.start(1) == 0)


def find_unit(text: str, exclude: tuple[str, ...] = ()) -> str | None:
    """소속 원문 구절. 부대 이름 낱말이 이어진 첫 묶음('제3보병대대 1중대', '○○사령부 본부대', '인사참모부 인사제도관리과').
    조사가 붙은 낱말('본부근무대이고')에서 묶음이 끝난다. 성명 등 exclude 낱말은 넣지 않는다.
    목록 밖 부서 이름(…과·…실 등)만으로 된 묶음은 뒤에 계급·직책·'소속'이 올 때만 받는다."""
    first = last_end = None
    strong = False
    toks = list(re.finditer(r"\S+", text))
    i = 0
    while i < len(toks):
        m = toks[i]
        tok = m.group(0)
        w, org = _unit_word_kind(tok)
        if w and not any(e and w.startswith(e) for e in exclude):
            if first is None:
                first = m.start()
            strong = strong or not org
            last_end = m.start() + tok.find(w) + len(w)
            if tok.strip(" ,.()") != w:  # 조사·쉼표가 붙어 있으면 여기서 끝
                break
        elif first is not None:
            break
        i += 1
    if first is None:
        return None
    if not strong and not _starts_person(text[last_end:]) and text[first:last_end].strip() != _UNIT_TAIL.sub("", text.strip(" ,.()")):
        # 목록 밖 부서 이름만 있고 뒤에 계급·직책이 없으면 소속으로 단정하지 않는다(장소·일반 낱말 오탐 방지)
        return None
    return text[first:last_end]


def widen_unit_quote(text: str, quote: str) -> str:
    """AI가 고른 소속 구절이 낱말 중간에서 끝나면 그 낱말 끝까지 넓힌다(조사는 뺀다). 원문 밖 글자는 더하지 않는다.
    예: 원문 '정책실 인공지능정책과 병장 …', AI 구절 '정책실 인공지능정책' → '정책실 인공지능정책과'('과'를 조사로 읽은 오류, 2026-12-06)."""
    i = text.find(quote)
    if i < 0 or not quote:
        return quote
    end = i + len(quote)
    j = end
    while j < len(text) and not text[j].isspace() and text[j] not in ",.()":
        j += 1
    if j == end:
        return quote
    tail = text[end:j]
    word = text[text.rfind(" ", 0, end) + 1: j]
    kept = _UNIT_TAIL.sub("", word)
    if len(kept) <= len(word) - len(tail):  # 뒤에 붙은 것이 조사뿐('제3대대는')이면 그대로
        return quote
    return text[i: j - (len(word) - len(kept))]


# 직책: '운전병', '분대장', '소총수', '행정병', '통신병', '취사병', '조장'. 계급(상병·병장)은 아님.
# 간부 직책: '…장교'(장교진급제도발전장교·인공지능정책장교), '…담당관', '…참모', '과장·실장·중대장' 등(2026-12-06 사용자 점검). 긴 직책 이름도 받는다.
# 직책 이름 속 '/'·'·'로 이은 말('인성/리더십장교', '징계/행정심판과장')은 한 직책이다(2026-12-15 사용자 점검: '리더십장교'만 읽힘)
_POSITION = re.compile(r"(?<![가-힣/·ㆍ])((?:[가-힣]{1,10}[/·ㆍ])*[가-힣]{0,16}?(?:병|분대장|부분대장|조장|사수|부사수|소총수|기관총수|저격수|요원|담당|관리병|계원|"
                       r"장교|부사관|담당관|보좌관|행정관|참모|교관|과장|처장|실장|팀장|계장|국장|소대장|중대장|대대장|연대장|여단장|사단장|부대장|주임원사))"
                       r"(?=이에요|예요|이요|입니다|이고|이며|이다|인데|이었|였|요|으로|로|[\s,.)]|$)")


def find_position(text: str, start: int = 0, skip: tuple[tuple[int, int], ...] = ()) -> re.Match | None:
    """직책 원문 구절. skip(소속·성명 위치)과 겹치는 낱말은 건너뛴다."""
    for m in _POSITION.finditer(text, start):
        if _ranks.is_rank(m.group(1)) or m.group(1).endswith(("이병", "일병", "상병", "등병")):
            continue
        if any(m.start(1) < e and s < m.end(1) for s, e in skip):
            continue
        return m
    return None


# 계급과 성명 사이에 띄어쓰기를 요구한다('상병이고'·'이병입니다'의 조사를 성명으로 읽지 않음).
_RANK_NAME = re.compile(r"(" + _ranks.ALT + r")\s+([가-힣]{2,4}?)(?=입니다|이고|이며|이다|[\s,.(]|은|는|이|가|$)")


# 이름표와 값 사이: '성명은 …'·'성명: …'·'성명 …'. '이'는 뒤를 띄어 썼을 때만 조사다('성명 이가상'의 '이'는 성씨, 2027-01-01)
LABEL_SEP = r"(?:은\s*|는\s*|이\s+|\s*[:：]\s*|\s*)"


def _find_name(text: str) -> str | None:
    """'이름은 김가상', '성명: 김가상'."""
    nm = re.search(r"(?:이름|성명)" + LABEL_SEP + r"([가-힣]{2,4}?)(?=이에요|예요|이요|입니다|이고|이며|요|[\s,.]|$)", text)
    return nm.group(1) if nm and not _ranks.is_rank(nm.group(1)) else None


def _find_own_position(text: str, unit: str | None, name: str | None) -> str | None:
    # '직책을·직책의·직책에'처럼 이름표 뒤에 다른 조사가 붙으면 이름표 꼴이 아니다(조사 '을'을 값으로 읽던 결함, 2026-12-14 세트 8 개발)
    lab = re.search(r"(?:직책|보직)(?![을를의에도만])" + LABEL_SEP + r"([^\s,.]+?)(?:이에요|예요|이요|입니다|이고|이며|요)?(?=[\s,.]|$)", text)
    # 직책은 계급·성명 앞에 올 수도 있다('군수과 보급병 상병 손희진', 2026-12-05). 문장 전체에서 찾되 소속·성명 자리는 뺀다.
    skip = tuple((i, i + len(x)) for x in (unit, name) if x for i in [text.find(x)] if i >= 0)
    pm = None if lab else find_position(text, 0, skip)
    pos = lab.group(1) if lab else (pm.group(1) if pm else None)
    return pos if pos and not _ranks.is_rank(pos) else None
