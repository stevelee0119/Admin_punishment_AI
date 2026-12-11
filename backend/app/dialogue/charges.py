"""징계건명 추천(사용자 결정 2026-11-30): 입력된 사실을 보고 후보를 추천한다(2026-12-04: 최대 3개). 결정은 사용자.

기준(2026-12-04 사용자 결정): 건명은 훈령 별표 7(장교·준사관·부사관)·별표 8(병) '비행의 유형'에 명시된 것만 쓴다.
징계혐의자 계급으로 표를 고르고, 사용자가 말한 건명도 그 표에 없으면 넣지 않고 가까운 공식 건명을 안내한다.
"""
from __future__ import annotations

import re

# ── 공식 징계건명(2026-12-04 사용자 결정: 법령·훈령에 명시된 건명만 쓴다) ──────────────────────
# 원문: 국방부 군인·군무원 징계업무처리 훈령 별표 7(장교·준사관·부사관), 별표 8(병)의 '비행의 유형'.
# 건명 = '○○의무위반(세부 항목)'. 세부 항목이 없는 유형은 '○○의무위반'만. 글자는 원문 그대로 두고
# 가운뎃점(ㆍ)은 '·'로, 띄어쓰기는 '○○의무위반' 부분만 붙인다. 다음은 원문을 줄였다(src에 원문 구절):
#  - 별표 7 성실 의무 위반 자·차·카목: 별표가 직접 붙인 약칭('성과상여금·수당·여비 부정수령', '갑질행위', '은폐행위')
#  - 괄호 속 보기·제외 문구: '기타(불륜 등)'·'기타 (강ㆍ절도, 사기 등)' → '기타', '부작위·직무태만(마목에 따른 소극행정은 제외한다) 또는 회계질서 문란' → 괄호 생략
# (주 건명, 세부 항목 또는 None, 원문 구절(세부와 다를 때))
Item = tuple[str, "str | None", "str | None"]
OFFICER: list[Item] = [
    ("성실의무위반", "지휘감독소홀", None),
    ("성실의무위반", "법 제56조의2제1항제2호에 해당하는 비위", None),
    ("성실의무위반", "직권남용으로 인한 타인 권리 침해", None),
    ("성실의무위반", "부작위·직무태만 또는 회계질서 문란", "부작위·직무태만(마목에 따른 소극행정은 제외한다) 또는 회계질서 문란"),
    ("성실의무위반", "소극행정", None),
    ("성실의무위반", "법 제56조의2제1항 각 호의 어느 하나에 해당하는 비위의 신고·고발 의무 불이행", "법 제56조의2제1항 각 호의 어느 하나에 해당하는 비위의 신고 · 고발 의무 불이행"),
    ("성실의무위반", "부정청탁에 따른 직무수행", None),
    ("성실의무위반", "부정청탁", None),
    ("성실의무위반", "성과상여금·수당·여비 부정수령", "‘성과상여금·수당·여비 부정수령’"),
    ("성실의무위반", "갑질행위", "‘갑질행위’"),
    ("성실의무위반", "은폐행위", "‘은폐행위’"),
    ("성실의무위반", "성 관련 비행 피해자 등에게 2차 피해를 입힌 경우", None),
    ("성실의무위반", "기타", "파. 기타"),
    ("복종의무위반", "항명", None),
    ("복종의무위반", "상관상해·폭행·협박", None),
    ("복종의무위반", "상관 모욕·명예훼손", None),
    ("복종의무위반", "음해 또는 유언비어 유포로 군기를 문란하게 한 경우", None),
    ("복종의무위반", "지시사항 불이행으로 업무추진에 중대한 차질을 준 경우", None),
    ("복종의무위반", "기타 지시불이행", None),
    ("근무지이탈금지의무위반", "집단행동을 위한 근무지이탈", None),
    ("근무지이탈금지의무위반", "군무 이탈", None),
    ("근무지이탈금지의무위반", "무단 이탈", None),
    ("공정의무위반", "부정인사", None),
    ("공정의무위반", "공문서(공전자기록) 위·변조, 허위공문서 작성 및 행사", None),
    ("비밀엄수의무위반", "군사비밀의 누설·유출", None),
    ("비밀엄수의무위반", "그 밖의 보안관계 규정 위반", None),
    ("비밀엄수의무위반", "형식적 비밀에 해당하지 않으나 실질적 비밀로 보호할 가치 있는 정보 누설·유출", None),
    ("비밀엄수의무위반", "개인정보 부정이용 및 무단유출", None),
    ("청렴의무위반", "법 제56조의2제1항제1호에 해당하는 비위", None),
    ("청렴의무위반", "기타", "나. 기타 (강ㆍ절도, 사기 등)"),
    ("영리업무 및 겸직금지의무위반", None, "영리업무 및 겸직금지 의무위반"),
    ("정치운동금지위반", None, None),
    ("집단행위금지의무위반", None, None),
    ("품위유지의무위반", "성폭력등", None),
    ("품위유지의무위반", "음주운전", None),
    ("품위유지의무위반", "음주운전차량 동승, 음주운전 교사 또는 방조", None),
    ("품위유지의무위반", "명정추태", None),
    ("품위유지의무위반", "도박", None),
    ("품위유지의무위반", "상습도박", None),
    ("품위유지의무위반", "폭행·협박·상해·명예훼손·모욕", None),
    ("품위유지의무위반", "영내 폭행·가혹행위", None),
    ("품위유지의무위반", "기타", "아. 기타(불륜 등)"),
    ("법령준수의무위반", "직무수행관련 의무위반", None),
    ("법령준수의무위반", "기타", "나. 기타"),
]
ENLISTED: list[Item] = [
    ("성실의무위반", "직무태만", None),
    ("성실의무위반", "그 밖의 비행사실", None),
    ("복종의무위반", "음해 또는 유언비어 유포로 군기 문란", None),
    ("복종의무위반", "그 밖의 비행사실", None),
    ("근무지이탈금지의무위반", None, "근무지 이탈금지의무 위반"),
    ("공정의무위반", None, "공정의무 위반"),
    ("비밀엄수의무위반", None, "비밀엄수의무 위반"),
    ("청렴의무위반", None, "청렴의무 위반"),
    ("집단행위금지의무위반", None, "집단행위금지의무 위반"),
    ("품위유지의무위반", "성폭력", None),
    ("품위유지의무위반", "성희롱", None),
    ("품위유지의무위반", "영내 폭행·가혹행위", None),
    ("품위유지의무위반", "그 밖의 비행사실", None),
    ("법령준수의무위반", None, None),
]


def name_of(item: Item) -> str:
    main, sub, _ = item
    return f"{main}({sub})" if sub else main


def official_names(cls: str | None = None) -> list[str]:
    """cls: 'officer'(별표 7)·'enlisted'(별표 8)·None(둘 다)."""
    items = OFFICER if cls == "officer" else ENLISTED if cls == "enlisted" else OFFICER + ENLISTED
    return list(dict.fromkeys(name_of(i) for i in items))


def rank_class(rank: str | None) -> str | None:
    """병(이병~병장)은 별표 8, 그 밖의 계급은 별표 7. 계급을 모르면 None."""
    r = (rank or "").strip()
    if not r:
        return None
    from ..domain.ranks import is_enlisted  # noqa: PLC0415
    return "enlisted" if is_enlisted(r) else "officer"


def subject_class(case: dict | None) -> str | None:
    s = (case or {}).get("subject") or {}
    cell = (s.get("fields") or s).get("rank") or {}
    return rank_class(cell.get("value") if cell.get("knowledge_state") == "known" else None)


def _key(t: str) -> str:
    """비교용: 띄어쓰기·가운뎃점·따옴표·쉼표 차이는 무시한다."""
    return re.sub(r"[\s·ㆍ•・‘’'\",]", "", t or "")


def match_official(text: str, cls: str | None = None) -> str | None:
    """말 속의 공식 건명(띄어쓰기·가운뎃점 차이 허용). '○○의무위반(…)' 꼴로 말했으면 그 건명 전체가 공식 건명과 같아야 하고,
    세부 항목만 말했으면 그 표에서 하나로 정해질 때 받는다."""
    items = OFFICER if cls == "officer" else ENLISTED if cls == "enlisted" else OFFICER + ENLISTED
    k = _key(text)
    names = official_names(cls)
    full = next((n for n in sorted(names, key=len, reverse=True) if "(" in n and _key(n) in k), None)
    if full:  # 세부까지 있는 공식 건명이 그대로 들어 있음('품위 유지 의무 위반(영내 폭행ㆍ가혹행위)'처럼 띄어 써도)
        return full
    said = said_category(text)
    if said:  # 세부 없는 유형은 말한 건명 전체가 같아야('영리업무 및 겸직금지의무위반'은 앞말까지 맞아야) 받는다
        return next((n for n in names if _key(n) == _key(said) or (_key(n).endswith(_key(said)) and _key(n) in k
                                                                  and "(" not in n and not said.endswith(")"))), None)
    subs = {name_of(i) for i in items if i[1] and len(_key(i[1])) >= 4 and _key(i[1]) in k}
    return subs.pop() if len(subs) == 1 else None


def _bigrams(t: str) -> set[str]:
    t = re.sub(r"의무|위반", "", _key(t))  # 어느 건명에나 있는 낱말은 겹침으로 치지 않는다
    return {t[i:i + 2] for i in range(len(t) - 1)}


def nearest_official(text: str, cls: str | None = None, n: int = 3) -> list[str]:
    """공식 건명이 아닌 말에 가장 가까운 공식 건명 후보(세부 항목 글자 겹침 우선, 같은 의무면 가산)."""
    said = said_category(text) or text
    main, _, rest = said.partition("(")
    sub = rest.rstrip(")") if rest else ""
    items = OFFICER if cls == "officer" else ENLISTED if cls == "enlisted" else OFFICER + ENLISTED
    want_sub, want_main = _bigrams(sub or said), _key(main)

    def score(i: Item):
        s = len(want_sub & _bigrams(i[1] or i[0])) * 2
        if want_main and _key(i[0]) == want_main:
            s += 1
        return s
    same = [i for i in items if want_main and _key(i[0]) == want_main]
    if same and not sub:  # 세부 없이 의무만 말함('공정의무위반') → 그 의무의 세부 항목
        return [name_of(i) for i in same][:n]
    def overlap(i: Item) -> int:
        return len(want_sub & _bigrams(i[0] + (i[1] or "")))
    need = min(2, len(want_sub)) or 1  # 세부 글자가 두 마디 이상 겹치는 것만(우연히 한 마디 겹친 것은 뺌)
    ranked = sorted(items, key=lambda i: (overlap(i), score(i)), reverse=True)
    out = list(dict.fromkeys(name_of(i) for i in ranked if overlap(i) >= need))[:n]
    catch = next((name_of(i) for i in same if i[1] in ("기타", "그 밖의 비행사실")), None)
    if catch and catch not in out:  # 같은 의무의 '기타/그 밖의 비행사실'은 늘 후보에(맞는 세부 항목이 없을 때)
        out = out[:n - 1] + [catch]
    return out


# ── 낱말로 찾기(2026-12-07 사용자 요청) ─────────────────────────────────────────────────────
# 추천에 원하는 건명이 없을 때 사용자가 낱말('직권남용')을 말하면 그 표의 공식 건명 전체에서 가장 맞는 것을 1~3개 고른다.
# 의무 이름뿐 아니라 괄호 속 세부 항목과 별표 원문 구절('기타(불륜 등)')까지 본다. 건명은 넣지 않고 후보로만 보인다.
# 견주는 법(낱말 목록 없음): 말의 낱말마다 앞에서부터 가장 긴 조각(2자 이상)이 건명 글에 들어 있으면 그 길이가 점수다
# ('도박으로' → '도박', '직권남용했대요' → '직권남용'). 세부 항목에 맞은 것이 있으면 그 점수가 가장 높은 것의 절반을 넘는 건명만,
# 의무 이름만 맞았으면 그 의무의 건명을 앞에서부터 보인다.
SEARCH_MAX = 3
_COMMON = re.compile(r"의무|위반")   # 어느 건명에나 있는 낱말
# 낱말 뒤에 붙는 말의 꼴: 조사('도박으로'), '하다' 활용('직권남용했대요', '남용한'), 계사('도박이에요', '도박인데요'). 그 밖의 글자가
# 남으면 다른 낱말이다('비행사실'의 '비행'만 맞은 것은 치지 않는다).
_TAIL_OK = re.compile(r"(?:(?:으로|로|을|를|이|가|은|는|의|에|도|만|과|와|랑|이나|나)(?:요|는|도)?|요|(?:하|했|한|할|해|됐|된|되)[가-힣]*|(?:이|인|입|일|예|라)[가-힣]*)?")


def _hit_len(word: str, hay: str) -> int:
    for n in range(len(word), 1, -1):
        if word[:n] in hay and _TAIL_OK.fullmatch(word[n:]):
            return n
    return 0


def search(text: str, cls: str | None = None, n: int = SEARCH_MAX) -> list[str]:
    """말 속 낱말에 가장 맞는 공식 건명(최대 n개). 맞는 것이 없으면 빈 목록."""
    from . import early as EY  # noqa: PLC0415
    if EY.neg_end(text or ""):  # '해당하는 게 없어요'처럼 없다고 맺은 말은 찾는 낱말이 아니다
        return []
    words = [w for w in (_COMMON.sub("", _key(x)) for x in re.findall(r"[가-힣A-Za-z0-9·ㆍ]+", text or "")) if len(w) >= 2]
    if not words:
        return []
    items = OFFICER if cls == "officer" else ENLISTED if cls == "enlisted" else OFFICER + ENLISTED
    scored = []
    for pos, it in enumerate(items):
        main = _COMMON.sub("", _key(it[0]))
        detail = _key((it[1] or "") + (it[2] or ""))
        scored.append((sum(_hit_len(w, detail) for w in words), sum(_hit_len(w, main) for w in words), pos, it))
    top = max(s[0] for s in scored)
    if top >= 2:
        keep = [s for s in scored if s[0] * 2 > top]
        main_top = max(s[1] for s in keep)
        if main_top >= 2:  # 의무 이름도 함께 말했으면('품위유지 쪽 기타') 그 의무의 건명만
            keep = [s for s in keep if s[1] == main_top]
        keep.sort(key=lambda s: (-s[0], s[2]))
    else:
        keep = sorted((s for s in scored if s[1] >= 2), key=lambda s: (-s[1], s[2]))
    out = list(dict.fromkeys(name_of(s[3]) for s in keep))[:n]
    if len(words) <= 3:  # 짧은 말(낱말을 말한 것)은 추천 규칙의 단서로도 찾아 보탠다('욕설'처럼 건명 글에 없는 낱말)
        for pat, officer, enlisted, _reason, _ex in RULES:
            if re.search(pat, text):
                out += [nm for nm, _ in _names(officer, enlisted, cls) if nm not in out]
    return out[:n]


# ── 추천 규칙: 단서가 맞으면 표(병/간부)에 따른 공식 건명을 후보로 ──────────────────────────
# (단서 정규식, 간부(별표 7) 건명, 병(별표 8) 건명, 이유 문구, 기재례 번호)
# 돈·물건을 받은 일(빌린 돈을 갚지 않은 일은 제외): '정민영으로부터 현금 30만원을 받은 다음'(2026-12-05 사용자 점검).
# 직무와 관련된 대가인지는 사용자가 판단하므로 추천일 뿐이다(제23조·청렴의무위반 후보로만 쓴다).
MONEY_RECEIPT = (r"^(?!.*(?:빌려|빌린|빌리|갚))(?=.*(?:현금|돈|금전|상품권|선물|\d+\s*만\s*원|\d[\d,]*\s*원)\S{0,3}\s*"
                 r"(?:을|를)?\s*(?:받|건네받|건너받|수수|챙겼|챙기))")

RULES: list[tuple[str, str, str, str, str]] = [
    (r"상관.*(?:때렸|때려|폭행|상해|협박)", "복종의무위반(상관상해·폭행·협박)", "복종의무위반(그 밖의 비행사실)", "상관에게 폭행·협박한 일이에요.", "case07"),
    (r"상관.*(?:욕|모욕|명예)", "복종의무위반(상관 모욕·명예훼손)", "복종의무위반(그 밖의 비행사실)", "상관을 모욕한 일이에요.", "case07"),
    (r"욕|새끼|씨발|폭언|모욕|언어폭력|막말|비하|소리(?:를|쳤|질)", "품위유지의무위반(폭행·협박·상해·명예훼손·모욕)", "품위유지의무위반(그 밖의 비행사실)",
     "욕설·모욕하는 말을 한 일이에요.", "case12"),
    (r"협박|위협|겁|각오해|가만 안|죽(?:여|일)|해악", "품위유지의무위반(폭행·협박·상해·명예훼손·모욕)", "품위유지의무위반(그 밖의 비행사실)",
     "겁을 주려는 말이었다면 이쪽일 수 있어요.", "case12"),
    (r"(?:근무|초소|위병|당직|경계).*(?:이탈|비웠|자리를|다녀|나갔)|무단\s*이탈|허가\s*없이.*(?:퇴영|외출|다녀)",
     "근무지이탈금지의무위반(무단 이탈)", "근무지이탈금지의무위반", "근무 중 허가 없이 자리를 비운 일이에요.", "case08"),
    # ↓ 2026-12-05 사용자 제공 「2023 지방공무원 징계업무편람」 제4장 징계사유의 의무별 사례를 참고해 보탠 단서.
    #   건명은 여전히 별표 7·8 원문만 쓰고, 법령 근거는 군 법령 원문(군인사법 제56조의2, 군인복무기본법 제30·31·33조)으로 대조했다.
    (r"(?:감독|관리|지휘)\S{0,3}\s*(?:을|를)?\s*(?:소홀|게을리|태만)|(?:부하|소속\s*병사|분대원).{0,20}(?:관리|감독).{0,10}(?:소홀|못\s*해|안\s*해)",
     "성실의무위반(지휘감독소홀)", "성실의무위반(그 밖의 비행사실)", "부하를 감독할 의무를 게을리한 일이에요.", "case04"),
    (r"탈영|군무\s*이탈", "근무지이탈금지의무위반(군무 이탈)", "근무지이탈금지의무위반",
     "군무를 피하려고 부대를 떠난 일이에요(군형법상 죄가 될 수 있어 수사 여부도 확인해 주세요).", "case08"),
    (r"무단\s*결근|결근|지각|미복귀|복귀하지|복귀\s*(?:시간|일).{0,10}(?:늦|넘|어기|어겼)|늦게\s*복귀",
     "근무지이탈금지의무위반(무단 이탈)", "근무지이탈금지의무위반", "허가 없이 근무하지 않거나 제때 복귀하지 않은 일이에요(편람: 무단결근도 직장이탈).", "case08"),
    (r"항명|명령을?\s*(?:거부|거절)", "복종의무위반(항명)", "복종의무위반(그 밖의 비행사실)",
     "상관의 명령을 거부한 일이에요(군형법상 항명죄가 될 수 있어 수사 여부도 확인해 주세요).", "case07"),
    (r"지시(?:를|사항을?)?\s*(?:거부|무시|어기|어겼|따르지|이행하지|불이행)|명령(?:을)?\s*(?:거부|거절|무시|어기|어겼|따르지)|하지\s*말라(?:고|는).{0,20}(?:했|어기|어겼|무시)",
     "복종의무위반(기타 지시불이행)", "복종의무위반(그 밖의 비행사실)", "상관의 정당한 지시를 따르지 않은 일이에요.", "case07"),
    (r"금품|향응|뇌물|접대|촌지|상품권|사례(?:금|비)|(?:업체|업자|납품|민원인|직무\s*관련).{0,20}(?:돈|현금|선물|술|식사).{0,10}(?:받|요구|건네|줬)|" + MONEY_RECEIPT,
     "청렴의무위반(법 제56조의2제1항제1호에 해당하는 비위)", "청렴의무위반",
     "금품·향응 등 재산상 이익을 받거나 준 일이에요(군인사법 제56조의2제1항제1호, 징계부가금 대상).", ""),
    (r"(?:공금|예산|기금|운영비|부대\s*자금|부식|유류|기름|군수품|보급품|관물|탄약|부대\s*물품|부대\s*장비).{0,20}(?:횡령|유용|착복|빼돌|팔아|팔았|훔|절취|가져갔|가져가)|(?:횡령|유용|착복).{0,20}(?:공금|예산|운영비|부식|유류|군수품|보급품)",
     "성실의무위반(법 제56조의2제1항제2호에 해당하는 비위)", "성실의무위반(그 밖의 비행사실)",
     "예산·군수품 등 나라 재산을 횡령·유용·절취한 일이에요(군인사법 제56조의2제1항제2호, 징계부가금 대상).", ""),
    (r"훔쳤|훔쳐|절도|도둑|절취|편취|사기|강도|횡령|속여\S*\s.{0,20}(?:돈|받|가져)",
     "청렴의무위반(기타)", "청렴의무위반", "남의 물건·돈을 훔치거나 속여 가진 일이에요(별표 7 청렴 의무 위반 ‘기타(강·절도, 사기 등)’).", ""),
    (r"(?:수당|여비|출장비|성과상여금|교통비|급식비).{0,20}(?:부정|허위|거짓|부풀|타냈|받아\s*냈|더\s*받)|(?:허위|거짓).{0,20}(?:수당|여비|출장비)",
     "성실의무위반(성과상여금·수당·여비 부정수령)", "성실의무위반(그 밖의 비행사실)", "수당·여비 등을 부정하게 받은 일이에요.", ""),
    (r"겸직|부업|아르바이트|알바|투잡|영리|쇼핑몰.{0,6}운영|(?:가게|사업|장사)를?\s*(?:했|하고|운영)|배달\s*대행",
     "영리업무 및 겸직금지의무위반", "법령준수의무위반",
     "허가 없이 영리 업무를 하거나 다른 일을 겸한 일이에요(군인복무기본법 제30조; 병은 별표 8에 이 항목이 없어 ‘법령준수의무위반’으로 제안해요).", "case15"),
    (r"정당|선거\s*운동|(?:후보|정치인).{0,10}(?:지지|반대|홍보)|정치(?:적)?\s*(?:글|게시|활동|집회|댓글)|투표.{0,10}권유",
     "정치운동금지위반", "법령준수의무위반",
     "정당·선거 등 정치 활동에 관여한 일이에요(군인복무기본법 제33조; 병은 별표 8에 이 항목이 없어 ‘법령준수의무위반’으로 제안해요).", "case15"),
    (r"집단(?:으로|적으로)?\s*(?:행동|항의|진정|서명|거부|식사\s*거부)|연판장|단체로\s*(?:항의|거부|진정)",
     "집단행위금지의무위반", "집단행위금지의무위반", "여럿이 함께 항의·거부·진정한 일이에요(군인복무기본법 제31조).", ""),
    (r"졸았|잠을\s*잤|근무\s*태만|직무\s*태만|하지\s*않고|소홀", "성실의무위반(부작위·직무태만 또는 회계질서 문란)", "성실의무위반(직무태만)",
     "맡은 근무·직무를 제대로 하지 않은 일이에요.", "case03"),
    (r"시켰|하게\s*했|지시하여|빨래|심부름|직권|부당한\s*지시", "성실의무위반(직권남용으로 인한 타인 권리 침해)", "성실의무위반(그 밖의 비행사실)",
     "지위를 이용해 부당한 일을 시킨 일이에요.", "case02"),
    (r"갑질|(?:후임|부하|하급자|후배)\S*\s.*(?:빌려|빌린|빌리고|받아|받고).*(?:갚지|갚아\s*주지|안\s*갚|돌려\s*주지|돌려주지)",
     "성실의무위반(갑질행위)", "성실의무위반(그 밖의 비행사실)",
     "하급자에게 빌린 것을 갚지 않는 등 지위를 이용한 부당한 행위(갑질)일 수 있어요(별표 7 성실 의무 위반 자목 ‘갑질행위’).", "case02"),
    (r"갑질|(?:후임|부하|하급자|후배)\S*\s.*(?:빌려|빌린|빌리고|받아|받고).*(?:갚지|갚아\s*주지|안\s*갚|돌려\s*주지|돌려주지)",
     "품위유지의무위반(기타)", "품위유지의무위반(그 밖의 비행사실)", "갑질로 보기 어렵고 품위를 손상한 일로 볼 때예요.", "case13"),
    (r"음주\s*운전|술.*운전|혈중알[콜코]올?", "품위유지의무위반(음주운전)", "품위유지의무위반(그 밖의 비행사실)", "술을 마시고 운전한 일이에요.", "case11"),
    (r"누설|유출", "비밀엄수의무위반(군사비밀의 누설·유출)", "비밀엄수의무위반", "비밀을 알리거나 밖으로 내보낸 일이에요.", "case01"),
    (r"비밀|보안|작전\s*문서|촬영.*(?:문서|자료)|군사\s*\d?급", "비밀엄수의무위반(그 밖의 보안관계 규정 위반)", "비밀엄수의무위반",
     "보안 규정을 지키지 않은 일이에요.", "case01"),
    (r"개인정보|인적사항.*(?:유출|누설|보냈)", "비밀엄수의무위반(개인정보 부정이용 및 무단유출)", "비밀엄수의무위반",
     "개인정보를 함부로 쓰거나 알린 일이에요.", "case09"),
    (r"허위.*(?:기록|입력|작성)|위조|변조|공문서|전산.*허위", "공정의무위반(공문서(공전자기록) 위·변조, 허위공문서 작성 및 행사)", "공정의무위반",
     "기록을 거짓으로 만들거나 바꾼 일이에요.", "case10"),
    (r"보고\s*(?:하지|안\s*하|누락|않)", "성실의무위반(부작위·직무태만 또는 회계질서 문란)", "성실의무위반(직무태만)",
     "보고해야 할 일을 보고하지 않은 일이에요.", "case06"),
    (r"도박|베팅|토토|카지노", "품위유지의무위반(도박)", "품위유지의무위반(그 밖의 비행사실)", "도박을 한 일이에요(병은 별표 8에 도박 항목이 없어 ‘그 밖의 비행사실’).", "case13"),
    (r"도박|베팅|토토|카지노", "품위유지의무위반(상습도박)", "품위유지의무위반(그 밖의 비행사실)", "여러 번 되풀이한 도박이면 이쪽이에요.", "case13"),
    (r"(?:사이버|인터넷|온라인|불법)\s*(?:도박|베팅|토토|카지노)|도박\s*사이트", "법령준수의무위반(기타)", "법령준수의무위반",
     "불법 도박 사이트 이용처럼 법령을 어긴 점에 무게를 둘 때예요.", "case13"),
    (r"성희롱", "품위유지의무위반(성폭력등)", "품위유지의무위반(성희롱)", "성적 언동으로 불쾌감을 준 일이에요.", "case13"),
]
# 의무별 참고 위치: 2023 지방공무원 징계업무편람 제4장(사용자 제공, docs/reference/). 지방공무원 기준이라 군인 판단 근거는 아님.
HANDBOOK = "2023 지방공무원 징계업무편람"
HANDBOOK_REF = {
    "성실의무위반": ("성실의 의무", 15), "복종의무위반": ("복종의 의무", 17), "근무지이탈금지의무위반": ("직장이탈 금지", 19),
    "비밀엄수의무위반": ("비밀 엄수의 의무", 22), "청렴의무위반": ("청렴의 의무", 24), "품위유지의무위반": ("품위 유지의 의무", 28),
    "영리업무 및 겸직금지의무위반": ("영리 업무 및 겸직 금지", 30), "정치운동금지위반": ("정치운동의 금지", 31),
    "집단행위금지의무위반": ("집단행위의 금지", 33),
}


def handbook_ref(category: str) -> str | None:
    hit = HANDBOOK_REF.get(category.split("(")[0])
    return f"참고: {HANDBOOK} 제4장 ‘{hit[0]}’ {hit[1]}쪽~ · 지방공무원 기준" if hit else None


_SUPERIOR = r"상관.*(?:때렸|때려|폭행|상해|협박|욕|모욕|명예)"
# 폭행(2026-12-04 사용자 지적: 후임병을 때린 일에 '기타'가 추천됨). 별표 7 품위유지 사목·별표 8 품위유지 다목
# '영내 폭행·가혹행위'(훈령 제10조), 부대 밖·민간인이면 별표 7 바목 '폭행·협박·상해·명예훼손·모욕'(병은 별표 8 라목 '그 밖의 비행사실').
_VIOLENCE = r"때렸|때려|때림|구타|폭행|가혹\s*행위|얼차려|밀쳤|밀쳐|발로\s*찼|걷어찼|던졌|던져|머리를\s*박|박치기|상해"
_IN_BARRACKS = r"영내|생활관|내무반|부대\s*안|막사|행정반|중대|대대|연대|초소|위병소|당직실|훈련장|체력단련장|취사장"
_CIVILIAN = r"민간인|행인|시민|택시\s*기사|종업원|주민|여자\s*친구|남자\s*친구|가족|배우자"
_SOLDIER = r"후임|선임|동기|부하|병사|이병|일병|상병|병장|하사|중사|상사|소위|중위|대위|분대원|전우"
VIOLENCE_BARRACKS = ("품위유지의무위반(영내 폭행·가혹행위)", "품위유지의무위반(영내 폭행·가혹행위)",
                     "부대 안이나 군인 사이에서 폭행·가혹행위를 한 일이에요(훈령 제10조·별표 4 강화된 양정기준).", "case12")
VIOLENCE_GENERAL = ("품위유지의무위반(폭행·협박·상해·명예훼손·모욕)", "품위유지의무위반(그 밖의 비행사실)",
                    "사람을 때리는 등 유형력을 쓴 일이에요.", "case12")
MAX_RECS = 3
FALLBACK = ("품위유지의무위반(기타)", "품위유지의무위반(그 밖의 비행사실)", "다른 유형에 딱 맞지 않을 때 쓰는 유형이에요.", "case13")
_BARRACKS_VIOLENCE = re.compile(r"(?:생활관|영내|내무반|부대\s*안).*(?:때렸|폭행|구타|가혹|얼차려)|(?:때렸|폭행|구타|가혹행위|얼차려).*(?:후임|동기|선임)")


def _v(cell):
    return (cell or {}).get("value") if (cell or {}).get("knowledge_state") == "known" else None


def _names(officer: str, enlisted: str, cls: str | None) -> list[tuple[str, str]]:
    """표에 맞는 건명과 근거 표. 계급을 모르면 두 표의 건명을 모두(같으면 하나)."""
    if cls == "officer":
        return [(officer, "별표 7")]
    if cls == "enlisted":
        return [(enlisted, "별표 8")]
    return [(officer, "별표 7")] if officer == enlisted else [(officer, "별표 7(간부)"), (enlisted, "별표 8(병)")]


def recommend(act: dict, cls: str | None = None, duty_text: str | None = None) -> list[dict]:
    """사실에 맞는 공식 건명 후보를 최대 3개(2026-12-04). cls는 징계혐의자 계급에 따른 표('officer'·'enlisted'·None).
    duty_text(먼저 고른 의무 조항 문장)가 있으면 그 조항과 같은 비위 유형의 건명을 앞에 둔다(2026-12-05 사용자 요청)."""
    out = _recommend(act, cls)
    from . import duty as DU  # noqa: PLC0415
    pats = DU.topics_of(duty_text)
    if not pats:
        return out
    f = act["fields"]
    text = " ".join(x for x in (_v(f.get("specific")), _v(f.get("content")), _v(f.get("title"))) if x)

    def linked(o):
        cat = o["category"]
        probe = f"{cat} {text}" if re.search(r"\((?:그 밖의 비행사실|기타)\)$|^[^(]+$", cat) else cat
        return any(re.search(p, probe) for p in pats)
    first = [o for o in out if linked(o)]
    for o in first:
        o["reason"] += " 고른 의무 조항과 맞는 건명이에요."
    return first + [o for o in out if o not in first]


def _recommend(act: dict, cls: str | None = None) -> list[dict]:
    f = act["fields"]
    text = " ".join(x for x in (_v(f.get("specific")), _v(f.get("content")), _v(f.get("title")), _v(f.get("on_duty")), _v(f.get("location"))) if x)
    out: list[dict] = []

    def add(officer, enlisted, reason, ex):
        for name, table in _names(officer, enlisted, cls):
            if all(o["category"] != name for o in out):
                out.append({"category": name, "reason": reason, "example_id": ex, "basis": f"훈령 제3조 · {table}",
                            **({"ref": r} if (r := handbook_ref(name)) else {})})
    superior = re.search(_SUPERIOR, text)
    if re.search(_VIOLENCE, text) and not superior:
        inside = (re.search(_IN_BARRACKS, text) or re.search(_SOLDIER, text)) and not re.search(_CIVILIAN, text)
        for x in ((VIOLENCE_BARRACKS, VIOLENCE_GENERAL) if inside else (VIOLENCE_GENERAL, VIOLENCE_BARRACKS)):
            add(*x)
    for pat, officer, enlisted, reason, ex in RULES:
        if len(out) >= MAX_RECS:
            break
        if re.search(pat, text):
            add(officer, enlisted, reason, ex)
    if len(out) < 2:  # 후보를 2개 이상 보이도록 '기타·그 밖의 비행사실'을 덧붙인다(2026-12-05 사용자 요청)
        add(*FALLBACK)
    if out[0]["category"] == VIOLENCE_BARRACKS[0] or (_BARRACKS_VIOLENCE.search(text) and not superior):
        out[0]["warning"] = "영내 폭행·가혹행위에 해당할 수 있어요. 훈령 제10조(별표 4 강화된 양정기준, 2주 이상 상해 등은 수사 먼저)를 확인해 주세요."
    assert all(o["category"] in official_names() for o in out)
    return out[:MAX_RECS]


# 사용자가 직접 말한 건명: '품위유지의무위반(영내 폭행·가혹행위)으로 해줘' → 건명만(2026-12-04 사용자 지적: 문장 전체가 건명이 됨)
_SAID = re.compile(r"([가-힣]{1,12}\s?(?:의무|금지)\s*위반)\s*(\(\s*(?:[^()]|\([^()]*\)){1,80}?\s*\))?")


def said_category(text: str) -> str | None:
    """말 속에서 '○○의무위반(세부)' 꼴만 뽑는다(공식 건명인지는 따지지 않음, check_said가 따진다). 없으면 None."""
    m = _SAID.search(text or "")
    if not m:
        return None
    main = re.sub(r"\s+", "", m.group(1))
    sub = (m.group(2) or "")[1:-1].strip()
    return f"{main}({sub})" if sub else main


def check_said(text: str, cls: str | None = None) -> tuple[str | None, list[str]]:
    """사용자가 말한 건명을 공식 건명으로: (공식 건명 또는 None, 공식이 아니면 가까운 공식 건명 후보).
    '복종의무위반(영내폭행)'처럼 별표 7·8에 없는 조합은 넣지 않는다(2026-12-04 사용자 결정)."""
    hit = match_official(text, cls)
    if hit:
        return hit, []
    said = said_category(text)
    if not said:
        return None, []
    return None, nearest_official(said, cls)
