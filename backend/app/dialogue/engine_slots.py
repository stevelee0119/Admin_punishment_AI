"""칸별 답 해석(질문 칸마다 말을 값으로 읽기).

대화 엔진(engine.py)을 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음). engine이 이 이름들을 그대로 다시 내보낸다.
"""
from __future__ import annotations

import re
from ..domain.hangul import jong
from ..domain import ranks as _ranks
from . import cells as CL
from . import charges as CH
from . import shape as SH
from . import copy as C
from .engine_base import _ORD
from .engine_text import _PAST_SYL, clean
from .engine_ctx import _DB, _RECOMMENDER, _rec_keep, _rec_shown, _rec_sig
from .read_base import _ap
from .engine_text import _it
from . import recommend as RC
from . import early_material
from . import polarity
from ..inference import extract_dates


# ---------- 1~4단계 답 읽기의 도우미(질문마다의 읽기는 questions/step1…4의 정의에 있다) ----------
# 군말뿐인 말: 감탄·망설임 소리, '글쎄', 문장부호만
_FILLER = re.compile(r"^(?:음+|으음+|어+|아+|흠+|에+|엄+|글쎄\S*|그게|저기\S*|[.…?!~,\s])+[.…?!~\s]*$")


_LEAD_FILLER = re.compile(r"^(?:(?:음+|으음+|어+|아+|흠+|에+|엄+|저기\S*|그러니까|그니까|뭐랄까)[\s,.…~]+)+")


def strip_filler(text: str) -> str:
    t = (text or "").strip()
    rest = _LEAD_FILLER.sub("", t)
    return rest if rest.strip() else t


_DOC = r"(?:진술서|자술서|확인서|경위서|진술조서)"


# 사람을 가리키는 말의 꼴: 호칭(계급 목록 하나 — 군인사법 제3조, 진·임 표기 포함 — 과 군무원 직급)과 성씨
_CIVIL_TITLES = ("주무관", "사무관", "서기관", "군무원")
_TITLES = _ranks.ALL + _CIVIL_TITLES
_TITLE_ALT = _ranks.BARE + "|" + "|".join(_CIVIL_TITLES)
_SURNAMES = set("김이박최정강조윤장임한오서신권황안송전홍유고문양손배백허남심노하곽성차주우구민류나진지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용예경봉")


_STATEMENT = re.compile(_DOC + "$")


def undated_statements(case: dict) -> list[dict]:
    """작성일이 없는 진술서류(이름 끝이 진술서·확인서 등). 증거요지에 작성일을 적기 위해 묻는다."""
    return [m for m in case["materials"] if _STATEMENT.search(CL.val(m["fields"], "name") or "") and not CL.rec(m["fields"], "made_date")]


def unknown_statements(case: dict) -> list[dict]:
    """작성일을 '모름'으로 둔 진술서류."""
    return [m for m in case["materials"] if _STATEMENT.search(CL.val(m["fields"], "name") or "")
            and CL.rec(m["fields"], "made_date") and not CL.val(m["fields"], "made_date")]


_SUR = "[" + "".join(sorted(_SURNAMES)) + "]"


_BARE_NAME = _SUR + r"[가-힣]{2}"  # 직함 없이 이름만('이서현'). 흔한 3글자 이름만 사람으로 본다.


_PERSON_ONLY = re.compile(r"^(?:[가-힣]{2,4}\s?(?:" + _TITLE_ALT + r")|(?:" + _TITLE_ALT
                          + r")\s?[가-힣]{2,4}|(?:피해자|목격자|참고인|관련자)\s?[A-Z갑을병정]|" + _BARE_NAME + r")$")


_PERSON_TOKEN = (r"(?:(?:" + _TITLE_ALT + r")\s?)?" + _SUR + r"[가-힣]{1,3}?(?:\s?(?:" + _TITLE_ALT + r"))?")


_COUNT_WORD = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6}


_TRAIL_COUNT = re.compile(r"\s*(총\s*|모두\s*)?(\d+|" + "|".join(_COUNT_WORD) + r")\s*(?:개|건|가지|종)\s*(?:이에요|예요|입니다|이요|요|임)?\s*[.!]?\s*$")


def _josa_ok(syl: str, j: str) -> bool:
    """'과'는 받침 뒤, '와'는 받침 없는 말 뒤에 오는 이음말이다('인사과 이지현'의 '과'는 이음말이 아님)."""
    if j == "하고":
        return True
    has = jong(syl) != 0
    return (j == "과") == has


_DOC_END = early_material.DOC_END


# 'A와 …한 B'가 한 자료인 것은 꾸미는 서술어가 '와/과' 말을 받는 것일 때뿐이다(서로 견주거나 주고받는 뜻의 서술어 — 국어 문법의
# 대칭 서술어: '출입 기록과 일치하는 CCTV 영상', '군사경찰서와 주고받은 공문'). 그 밖의 서술어('촬영한·받은·출력한')는 뒤 낱말만
# 꾸미므로 A와 B는 두 자료다(2026-12-07 감사 → 3차 점검에서 좁힘: 모든 관형형을 한 자료로 묶어 '진술서와 촬영한 영상'이 한 자료가 됐다)
_COMIT = (r"(?:(?:일치|부합|합치|상응|대응|관련|연관|연계|대조|비교|대비|동일|유사|상반|배치|모순|중복)(?:하는|한|된|되는|하던|되던|해\s*본|시킨)"
          r"|똑?같은|비슷한|주고받[은는던]|맞[는춘]|맞춰\s*본|겹[친치]는?|어긋[난나]는?|엇갈[린리]는?)")


# 서술어 앞의 '서로'와 주어 한 낱말('내용이 겹치는', '시각이 일치하는')까지 본다
_NOT_ADNOMINAL = r"(?!(?:서로\s+)?(?:[가-힣]+(?:이|가)\s+)?(?:서로\s+)?" + _COMIT + r"\s+[가-힣A-Za-z])"


def _join_ok(syl: str, j: str) -> bool:
    """이음 조사가 앞 글자 받침에 맞는가('과'·'이랑'은 받침 뒤, '와'·'랑'은 받침 없는 말 뒤; '하고'는 어디든)."""
    if j == "하고":
        return True
    if not ("가" <= syl <= "힣"):
        return j in ("랑", "와", "이랑", "과")
    has = jong(syl) != 0
    return has if j in ("과", "이랑") else not has


_PRED_END = re.compile(r"(?:[았었였했됐겠]|받았|드렸|왔|났)(?:어요?|어|습니다|다|네요?|죠|지요|대요|래요|고요?|답니다)\s*[.!~]?\s*$"
                       r"|(?:합니다|됩니다|입니다만|이었어요|였어요)\s*[.!~]?\s*$")


def _material_asks(sent: str) -> bool:
    """자료 목록 칸에서 묻는 말인가: 물음 끝맺음, 또는 확인을 구하는 끝맺음 + 조건 뒤 제 주어·가능·허용(2026-12-10 D4)."""
    n = SH.norm(sent).strip()
    return bool(_MATERIAL_ASK.search(n) or (_MATERIAL_SEEK.search(n) and _MATERIAL_SEEK_ABOUT.search(n)))


def _not_material_sentence(sent: str) -> bool:
    """자료 목록 답 속 문장 가운데 자료를 말하지 않은 문장인가: 서류·증거 낱말이 없고(끝이 '…서·…록·…영상' 등인 낱말 없음)
    정리한 뒤에도 서술어(지난 일·사정)로 끝난다('사건번호 2026-52로 부여받았어요'). 자료 이름은 명사구라 서술어로 끝나지 않는다."""
    if _CHANGE_REQ.search(SH.norm(sent)):
        return True  # '피해자 A의 진술서는 진술조서로 바꿔 주세요': 고쳐 달라는 말이다(자료 이름이 아님, 2026-12-07 감사)
    if _material_asks(sent):
        return True  # 확인을 구하거나 묻는 끝맺음('…넣으면 실명이 나가는 건 아니죠', '…넣어야 하나요?'): 자료 이름이 아니다(2026-12-10 D4)
    t = early_material.material_strip(sent) or sent   # 받았다·넣겠다는 서술어만 뗀 글(그 밖의 서술어가 남으면 자료를 말한 문장이 아니다)
    if re.search(_DOC, t) or re.search(r"[가-힣A-Za-z]" + _DOC_END + r"(?:을|를|은|는|이|가|도|만|와|과|랑|이랑|하고|의)?(?![가-힣])", t):
        return False
    # 지난 일·사정의 서술어, 짐작하는 끝맺음('…잘못 고른 것 같아요'), 하겠다는 끝맺음('다시 볼게요': 받침 ㄹ 음절 + 게요·래요)
    return bool(_PRED_END.search(t)) or SH.hedged(t) or _will_end(t)


_MATERIAL_ASK = re.compile(r"(?:[?？]|나요|까요|는지요?|(?:는|은|인|던|된|한|건)가요|니까)[\s.!~…]*$")


# 확인을 구하는 끝맺음은 목록을 내밀며 맞는지 묻는 말('진술서, 계좌 내역 이 정도 넣으면 되겠죠')일 수 있다 — 조건 뒤 마디에 제 주어가 있거나
# ('…넣으면 피해자 실명이 그대로 나가는 건 아니죠') 가능·허용을 물을 때('…쓸 수 있는 거죠')만 자료 목록이 아니다
_MATERIAL_SEEK = re.compile(SH.SEEK + r"[\s.!~…]*$")


_MATERIAL_SEEK_ABOUT = re.compile(r"(?:면|으면)\s+(?:\S+\s+)*?\S+[이가]\s|수\s*있|(?:해|어|아|여)도\s")


_WILL_TAIL = re.compile(r"([가-힣])(?:게요?|께요?|래요?)[\s.!~…]*$")


def _will_end(text: str) -> bool:
    """'…ㄹ게요·…ㄹ래요'로 끝나는가(하겠다는 말). 낱말 목록이 아니라 받침으로 본다."""
    m = _WILL_TAIL.search(text.strip())
    return bool(m) and jong(m.group(1)) == 8


def _adnominal(word: str) -> bool:
    """꾸미는 꼴로 끝난 낱말인가: 끝 글자 받침이 ㄴ('작성한·받은·쓴·보낸·제출된') 또는 '는·던'."""
    c = word[-1]
    return c in "는던" or jong(c) == 4


def _split_materials(body: str) -> list[str]:
    """자료 목록을 자료마다 나눈다(번호 목록·이음말·쉼표)."""
    # 번호 목록('1. 피해자 A 진술서 2. 목격자 진술서'): 1부터 차례로 붙인 번호 표시는 자료를 나누는 말이다(날짜 '2026. 12. 1.'의
    # 점과 가르려고 1, 2, 3 … 차례이고 앞이 글 머리·빈칸일 때만, 2026-12-14 세트 8 개발)
    marks = list(re.finditer(r"(?:^|(?<=\s))(\d{1,2})[.)]\s+(?=[가-힣A-Za-z])", body))
    if len(marks) >= 2 and [int(m.group(1)) for m in marks] == list(range(1, len(marks) + 1)) and marks[0].start() == 0:
        body = ", ".join(body[m.end(): (marks[i + 1].start() if i + 1 < len(marks) else len(body))].strip(" ,")
                         for i, m in enumerate(marks))
    # 서류 이름 뒤의 이음말('진술서랑 …', '진술서와 …', '진술서하고 …')은 자료를 나누는 말이다
    body = re.sub(r"(" + _DOC + r")(?:이랑|랑|과|와|하고)\s+" + _NOT_ADNOMINAL, r"\1, ", body)
    # 그 밖의 서류·증거 이름(끝이 '…서·…록·…본·…일지·…영상·…사진·…자료'인 낱말) 뒤의 이음말도 자료를 나눈다
    # ('수사개시통보서랑 …', '근무일지와 …', '캡처본이랑 …', 2026-12-07). 이음말은 받침에 맞을 때만(과/와, 이랑/랑).
    body = re.sub(r"(?<![가-힣A-Za-z])([가-힣A-Za-z]*" + _DOC_END + r")(이랑|랑|과|와|하고)\s+" + _NOT_ADNOMINAL,
                  lambda m: m.group(1) + (", " if _join_ok(m.group(1)[-1], m.group(2)) else m.group(2) + " "), body)
    body = re.sub(r"(?<=[" + "".join(sorted({t[-1] for t in _TITLES})) + r")>〉》])\s*(?:과|와|하고)\s+" + _NOT_ADNOMINAL, ", ", body)
    # '이서현과 이지현의 진술서' — 직함 없는 이름끼리 이은 말도 사람마다 나눈다(2026-12-04 사용자 점검).
    body = re.sub(r"(?<![가-힣])(" + _PERSON_TOKEN + r")(과|와|하고)\s+" + _NOT_ADNOMINAL + r"(?=" + _PERSON_TOKEN + r"(?:\s|의|,|$))",
                  lambda m: m.group(1) + (", " if _josa_ok(m.group(1)[-1], m.group(2)) else m.group(2) + " "), body)
    body = re.sub(r"([가-힣])(과|와|하고)\s+(?=" + _PERSON_TOKEN + r"\s?의?\s?" + _DOC + r")",
                  lambda m: m.group(1) + (", " if _josa_ok(m.group(1), m.group(2)) else m.group(2) + " "), body)
    return [x for x in re.split(r",|·|\s그리고\s|\s및\s", body) if x.strip()]


def _take_date(seg: str) -> tuple[str, str | None]:
    """자료 하나의 말에서 작성일과 그 둘레 말을 뗀다."""
    date = None
    seg0 = seg
    last_end = None
    for h in extract_dates.find_dates(seg, known_only=False):
        if h.value:
            date = h.value
        seg = seg[:h.start] + " " * (h.end - h.start) + seg[h.end:]
        last_end = h.end
    if last_end is not None:
        # 날짜 바로 뒤에서 서류를 꾸미는 말('2026. 12. 1. 작성한 진술서', '…에 발급받은 …')은 이름이 아니다: 낱말째 뗀다.
        # 꾸미는 꼴(끝 글자 받침 ㄴ·'는·던')이고 뒤에 이름이 이어질 때만, 사람 이름 꼴('이서현')이면 남긴다(2026-12-14).
        mm = re.match(r"(\s*(?:에\s+|에(?=[가-힣]))?)([가-힣]+)(?=\s+\S)", seg[last_end:])
        if mm and _adnominal(mm.group(2)) and not re.fullmatch(_BARE_NAME, mm.group(2)):
            a0 = last_end + mm.start(1)
            seg = seg[:a0] + " " * (mm.end(2) - mm.start(1)) + seg[last_end + mm.end(2):]
    seg = re.sub(r"(?<![가-힣])작성(?:일)?(?![가-힣])|에\s*(?:쓴|작성한|받은)", " ", seg)
    seg = re.sub(r"\(\s*\)", " ", seg)  # 날짜·'작성'을 뗀 뒤 빈 괄호('진술서(2026. 12. 1. 작성)')
    if date is not None or seg != seg0:
        # 날짜를 떼고 남은 조사('진술서는 12월 2일에' → '진술서는  에')는 이름이 아니다
        seg = re.sub(r"(?<=\s)(?:에|자|자로|부로)(?=\s|$)", " ", seg).rstrip()
        if early_material._josa_fits(seg.split()[-1] if seg.split() else ""):  # noqa: SLF001
            seg = seg[:-1]
    return seg, date


def _material_name(seg: str) -> str:
    """날짜를 뗀 말 → 자료 이름."""
    name = clean(re.sub(r"\s+", " ", seg))
    # 쉼표 앞에 남은 이음말('진술서하고요, 그리고 녹취 파일이요'의 '하고')은 이름이 아니다(받침에 맞는 이음 조사일 때만)
    jm = re.search(r"([가-힣A-Za-z]" + _DOC_END + r")(이랑|랑|과|와|하고)(?:요)?$", name)
    if jm and _join_ok(jm.group(1)[-1], jm.group(2)):
        name = name[: jm.end(1)]
    # '한정훈 주무관의 진술서' → '한정훈 주무관 진술서'. 직함 없는 이름은 '이서현의 진술서'로(2026-12-04 사용자 예시).
    name = re.sub(r"\s*의\s*(" + _DOC + r")$", r" \1", name)
    name = re.sub(r"^(" + _BARE_NAME + r") (" + _DOC + r")$", r"\1의 \2", name)
    return name


def _share_doc(out: list[tuple[str, str | None]]) -> list[tuple[str, str | None]]:
    """마지막 자료의 서류 이름을 앞의 '사람만 적은' 자료에 나눠 붙인다."""
    m = re.search(r"\s(" + _DOC + r")$", out[-1][0]) if out else None
    if not m:
        return out
    doc = m.group(1)
    # 서류 이름('경위서' — 성씨 글자로 시작해도)은 사람이 아니다: 뒤 서류 이름을 붙이지 않는다
    return [((n + ("의 " if re.fullmatch(_BARE_NAME, n) else " ") + doc) if _PERSON_ONLY.match(n) and not re.fullmatch(_DOC, n) else n, d)
            for n, d in out]


def material_entries(text: str, _count: bool = True) -> list[tuple[str, str | None]]:
    """확보 자료 답 → [(자료 명칭, 작성일 ISO|None)].
    '강한솔 소령, 한정훈 주무관의 진술서' → 사람마다 '… 진술서'로 나눈다(2026-12-03 사용자 점검).
    작성일은 연도까지 있는 날짜만 받는다(연도를 추정하지 않음)."""
    # 끝에 붙인 합계('A랑 B 두 개요', '… 총 2건입니다')는 자료 이름이 아니다. 합계인지는 나눈 자료 수와 맞는지로 본다
    # ('진술서 3건'처럼 한 자료의 건수를 말한 것은 이름에 그대로 둔다, 2026-12-06).
    tc = _TRAIL_COUNT.search(text.strip()) if _count else None
    if tc:
        n = int(tc.group(2)) if tc.group(2).isdigit() else _COUNT_WORD[tc.group(2)]
        got = material_entries(text.strip()[:tc.start()], _count=False)
        if got and (tc.group(1) or (n >= 2 and len(got) == n)):
            return got
    body = re.sub(r"\s*(?:이|가)?\s*(?:있어요|있습니다|있음|있고요|있어|이요|요)\s*[.!]?\s*$", "", text.strip())
    out: list[tuple[str, str | None]] = []
    for seg in _split_materials(body):
        seg, date = _take_date(seg)
        name = _material_name(seg)
        if name:
            out.append((name, date))
    # 같은 이름을 두 번 말한 것('진술서랑 확인서인데 확인서는 서명이 없어요')은 한 자료다(날짜는 말한 쪽 것)
    seen: dict[str, str | None] = {}
    for n, d in _share_doc(out):
        seen[n] = seen.get(n) or d
    return list(seen.items())


_ALL_SAME = re.compile(r"모두|둘\s*다|셋\s*다|전부|다\s*같|같은\s*날|동일|각각|(?<![가-힣])다(?=\s|$)")


def _materials_named(before: str, undated: list[dict], others: list[dict]) -> list[dict]:
    """날짜 앞의 말에 이름이 나온 자료. 진술서는 사람 이름으로도 찾고, 다른 자료는 이름을 그대로 말했을 때 하나만."""
    docs = undated + [m for m in others if _STATEMENT.search(CL.val(m["fields"], "name") or "")]  # 작성일을 '모름'으로 둔 진술서도 사람 이름으로 찾는다
    whos = [re.sub(r"(?:의)?\s*" + _DOC + r"$", "", CL.val(m["fields"], "name") or "") for m in docs]
    named = []
    for m, who in zip(docs, whos):
        if not who:
            continue
        last = who.split()[-1]  # '목격자 일병 이가상 진술서'를 '이가상'으로 말함: 다른 자료 이름에 없는 끝 낱말이면 그 자료다(계급·한 글자 별칭 제외)
        alone = len(last) >= 2 and not _ranks.is_rank(last) and sum(last in w for w in whos) == 1
        if who in before or who.split()[0] in before or (alone and last in before):
            named.append(m)
    return named or [m for m in others if (CL.val(m["fields"], "name") or "\0") in before][:1]


def _material_date_items(undated: list[dict], text: str, others: list[dict] | None = None) -> tuple[list[dict], bool]:
    """'강한솔 소령은 2026년 11월 5일, 한정훈 주무관은 2026년 11월 6일' → 이름이 앞에 나온 자료에, 없으면 순서대로.
    others: 묻지 않은 자료(진술서가 아닌 자료, 작성일 없음) — 날짜 바로 앞에 그 자료 이름을 그대로 말했을 때만 넣는다
    ('계좌 거래 내역은 2026년 11월 10일에 발급받은 거예요', 2026-12-07)."""
    hits = extract_dates.find_dates(text, known_only=False)
    yearless = any(h.value is None for h in hits)
    items, used, prev = [], set(), 0
    for h in hits:
        if not h.value:
            prev = h.end
            continue
        before = text[prev:h.start]
        prev = h.end
        left = [m for m in undated if m["id"] not in used]
        named = _materials_named(before, left, [m for m in others or [] if m["id"] not in used])
        if len(hits) == 1 and _ALL_SAME.search(text):
            # '손희진, 정민영 모두 2026. 12. 2.'·'둘 다 같은 날' — 날짜 하나를 말한 모든 자료에(없으면 남은 진술서 모두에)(2026-12-05 사용자 점검)
            named = named if len(named) >= 2 else left
        elif not named:
            named = left[:1]
        elif len(hits) > 1:
            named = named[:1]  # 날짜가 여럿이면 날짜마다 앞에 나온 이름 하나씩
        if not named:
            break
        for target in named:
            used.add(target["id"])
            items.append(_it(f"/materials/{target['id']}/made_date", h.value))
    return items, yearless


# 횟수 답의 꼴: 숫자, 수 + 번·회·차례, 여러·수차례·매일·자주·계속·반복 등(낱말 목록이 아니라 '횟수를 말하는 꼴')
# 횟수만으로 된 답('한 번이요'·'세 차례'·'3회요'): 부위·장소·수단 칸에 넣지 않는다(2026-12-14)
_ONLY_COUNT = re.compile(r"(?:총\s*|모두\s*)?(?:\d+|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*(?:번|회|차례|대)(?:\s*(?:이요|요|입니다|이에요|예요|정도요?|쯤이요?))?[.!~]*")


def _tells_act(text: str) -> bool:
    """새 일을 말한 꼴인가: 서술어(지난 일 받침 ㅆ·'…함/음/다/요'로 끝나는 낱말)가 있거나, 낱말이 셋 이상이고 맨 명사 하나가 아님.
    '행정반'·'생활관이요'처럼 이름 하나뿐인 말은 아니다(그런 말은 어떤 일인지 다시 묻는다)."""
    words = re.sub(r"[.!~,?]+", " ", text).split()
    if any(re.search(r"[" + _PAST_SYL + r"]|(?:함|음|했|하였|한다|했다|다)$", w) for w in words):
        return True
    words = [w for w in words if not re.fullmatch(r"(?:이요|요|입니다|이에요|예요)", w)]
    return len(words) >= 3


_COUNTISH = re.compile(r"\d|(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|몇|여러|수)\s*(?:번|회|차례)|여러|수\s*차례|수회|"
                       r"매\s*(?:일|번|주|달|회)|자주|계속|반복|번번|날마다|그때마다|처음|한\s*번|단\s*한")


_VT = {"sexual_violence": r"성폭력", "harassment": r"성희롱|성매매", "drunk_driving": r"음주\s*운전|음주\s*측정",
       "neglect": r"직무\s*태만|부작위", "abuse_of_power": r"갑질|부당한\s*행위", "coverup": r"은폐", "hiring": r"채용",
       "solicitation": r"부정\s*청탁", "secret_misuse": r"비밀|미공개", "property_registration": r"재산\s*등록"}


_VT_WORD = re.compile("|".join(_VT.values()) + r"|해당|유형")  # 확인서 답에서 유형을 말한 앞머리를 가리는 낱말


_OPEN_TYPE = re.compile(r"(?:볼|일|할|될|인|던)지(?![가-힣])|여부")    # 유형을 열린 물음으로 말한 꼴('성폭력으로 볼지', '해당 여부')


_VIOLATION_FIX = re.compile(r"바꿔|고쳐|고칠|수정|정정|아니라|아니고|잘못|빼\s*(?:줘|주세요)|지워|삭제|취소")


VT_LABEL = {"sexual_violence": "성폭력", "harassment": "성희롱", "drunk_driving": "음주운전", "neglect": "직무태만",
            "abuse_of_power": "갑질", "coverup": "은폐", "hiring": "채용비리", "solicitation": "부정청탁",
            "secret_misuse": "비밀 이용", "property_registration": "재산등록"}


def _violation_types(text: str) -> list[str]:
    if re.search(r"해당\S*\s*(?:거|게|것)?\s*없|모두\s*아니|없어요", text) and not re.search(r"성폭력|성희롱|음주|태만|갑질|은폐|채용|청탁|비밀|재산", text.split("없")[0]):
        return []
    return [k for k, p in _VT.items() if re.search(p, text) and not re.search(r"(?:" + p + r")\S*\s*(?:은|는)?\s*(?:아니|없)", text)]


_BARE_NUM = re.compile(r"\s*(?:추천\s*)?([①②③]|\d)\s*(?:번)?\s*(?:이요|요|으로|로)?\s*(?:해\s*줘|할게요|해\s*주세요)?[\s.!~]*")


def _charges_by_number(case: dict, act: dict, text: str) -> list[dict]:
    """추천 목록의 번호로 고른 건명('1번', '첫 번째는 2번이고 두 번째는 1번')."""
    by_pos = {a["position"]: a for a in reversed(case["acts"])}
    pairs = re.findall(r"(첫|두|세|네|다섯)\s*번째\S*\s*(?:는|도|은)?\s*([①②③]|\d)\s*번?", text)
    targets = [(by_pos[_ORD[o]], _ORD[c]) for o, c in pairs if _ORD[o] in by_pos]
    if not targets:
        m = re.search(r"([①②③]|\d)\s*번", text) or _BARE_NUM.fullmatch(text)  # 숫자만 말해도('1') 고른다(2026-12-05 사용자 점검)
        if m:
            # 'A 말고 B'·'A가 아니라 B'의 A는 뺀 번호다: 빼지 않은 첫 번호(2026-12-07)
            targets = [(act, _first_pick(text) or (_ORD[m.group(1)] if _BARE_NUM.fullmatch(text) else 0))]
    out = []
    for a, idx in targets:
        recs = _charge_options(_DB.get(), case, a)  # 화면에 보인 순서와 같게(보인 목록을 그대로)
        if 1 <= idx <= len(recs):
            out.append(_it(_ap(a["id"], "charge_category"), recs[idx - 1]["category"]))
    return out


def _charge_items(case: dict, act: dict, text: str, st: dict | None = None) -> tuple[list[dict], str | None]:
    """번호로 고르거나 공식 건명을 말하면 넣는다. 별표 7·8에 없는 건명은 넣지 않고 가까운 공식 건명을 묻는다(2026-12-04)."""
    cls = CH.subject_class(case)
    near = (st or {}).get("charge_near") or {}
    m = re.search(r"^\s*([①②③]|\d)\s*번", text) or _BARE_NUM.fullmatch(text)
    # 숫자만 말해도('3') 방금 안내한 목록에서 고른다(2026-12-07 사용자 점검: '1번'은 되고 '1'은 다시 묻거나 추천 목록의 건명이 들어감)
    bare = _BARE_NUM.fullmatch(text)
    first = _first_pick(text) or (_ORD.get(bare.group(1)) if bare else None)
    if m and first and act and near.get("act") == act["id"] and 1 <= first <= len(near.get("names") or []):
        (st or {}).pop("charge_near", None)  # 방금 안내한 공식 건명 후보에서 고름
        return [_it(_ap(act["id"], "charge_category"), near["names"][first - 1])], None
    picked = _charges_by_number(case, act, text)
    if picked:
        return picked, None
    hit, near = CH.check_said(text, cls)
    if hit:
        return [_it(_ap(act["id"], "charge_category"), hit)], None
    said = CH.said_category(text)
    table = {"officer": "별표 7", "enlisted": "별표 8"}.get(cls or "", "별표 7·8")

    def offer(names: list[str]) -> str:
        if st is not None and act:
            st["charge_near"] = {"act": act["id"], "names": names}
        return " / ".join(f"{i}. {n}" for i, n in enumerate(names, start=1))
    if said:
        lead = C.CHARGE_NOT_OFFICIAL.format(said=said, table=table)
        return [], lead + (C.CHARGE_NEAREST.format(options=offer(near)) if near else C.CHARGE_PICK)
    found = CH.search(text, cls)  # 건명 꼴이 아닌 낱말('직권남용') → 괄호 속 세부까지 보고 맞는 공식 건명 후보(2026-12-07)
    if found:
        return [], C.CHARGE_SEARCH.format(table=table, options=offer(found))
    return [], None


_AUTH_WAIT = re.compile(r"아직|결정\s*(?:전|안|못|중)|미정|모르|보고\s*(?:전|중)")


_AUTH_WARN = re.compile(r"서면\s*경고|경고장|경고(?:로|만|를|\))")


NOT_DEMANDED = r"불\s*요구|요구\s*(?:까지)?(?:는|를|도)?\s*(?:하지\s*(?:않|말|못)|안\s*하|않)"  # 의결요구를 하지 않는다는 말('요구까지는 안 하려고요')
_AUTH_NO = re.compile(NOT_DEMANDED + r"|필요\s*없|안\s*하기로|하지\s*않기로")


_AUTH_REQ = re.compile(r"의결\s*요구|요구(?:하기로|했|한대|하라|하신)|위원회(?:에|로)\s*(?:넘기|회부|올리)|징계위원회\s*(?:개최|열)")


def authority_choice(text: str) -> str | None:
    """징계권자 최종 결정 답 → 'warning' | 'not_required' | 'request' | 'unknown' | None(읽지 못함).
    '서면경고'가 들면 서면경고(부정 '경고 없이'는 불요구), 불요구 꼴 → 불요구, 의결요구 꼴 → 의결요구, '아직'·'결정 전' → 모름."""
    t = re.sub(r"\s+", " ", text or "")
    if _AUTH_WAIT.search(t) and not (_AUTH_WARN.search(t) or _AUTH_NO.search(t) or _AUTH_REQ.search(t)):
        return "unknown"
    neg_warn = re.search(r"경고\S*\s*(?:없이|는\s*(?:안|없|하지)|안\s*하|하지\s*않|말고)", t)
    if _AUTH_WARN.search(t) and not neg_warn:
        return "warning"
    if _AUTH_NO.search(t) or neg_warn:
        return "not_required"
    if _AUTH_REQ.search(t):
        return "request"
    return None


# 문장 속 번호 고르기('…인 1번으로 가야 한대요', '일번으로 하겠습니다'): 'N번째 일'·'이번(this)'은 아니다(2026-12-06)
# 숫자 번호 앞에는 조사가 붙어 띄어 쓰지 않은 말('건명은1번이요')도 있다: 숫자 앞이 조사 글자면 번호로 읽는다(2026-12-07 감사)
_PICK_ANY = re.compile(r"(?:(?<![\d가-힣])|(?<=[은는이가을를도에]))(?:([①②③④]|\d)\s*번(?!\s*째)(?!\s*(?:일|행위)(?![가-힣])))"
                       r"|(?<![\d가-힣])(일|이|삼|사)번(?=\s*(?:으로|이요|요|안|조항|조문|[.!~]|$))")


_KOR_NUM = {"일": 1, "이": 2, "삼": 3, "사": 4}


_rejected_at = polarity.rejected_after  # 번호·조문 뒤의 말이 그것을 빼는 말인가('2번 말고', '1번은 안 맞고')


def _first_pick(text: str) -> int | None:
    """말 속에서 처음 고른 번호. 뺀 번호는 건너뛴다."""
    t = SH.norm(text)
    for m in _PICK_ANY.finditer(t):
        if not _rejected_at(t, m.end()):
            return _ORD.get(m.group(1), 0) if m.group(1) else _KOR_NUM[m.group(2)]
    return None


_COORD = re.compile(r"^(?P<a>(?:\S+\s){0,2}\S+?)\s*(?:이랑|랑|하고|와|과|및)\s+(?P<b>\S+(?:\s\S+){0,2})\s+(?P<h>\S+)$")


def _share_head(entries: list[tuple[str, str | None]]) -> list[tuple[str, str | None]]:
    """이어 말한 두 사람이 서류 이름(끝 낱말) 하나를 함께 쓰는 꼴('이서현 일병이랑 박민수 상병 진술서')은 서류 둘로 나눈다
    (2026-12-14 감사). 앞 묶음에 같은 끝 낱말이 없을 때만 — 낱말 목록이 아니라 '이음 조사 + 공유 끝 낱말' 꼴."""
    out = []
    for n, d in entries:
        m = _COORD.match(n or "")
        # 뒤 묶음이 꾸미는 말(관형형 '…하는·…한·…된')이면 이어 말한 두 이름이 아니다('출입 기록과 일치하는 CCTV 영상')
        if (m and m.group("h") not in m.group("a") and m.group("h") not in m.group("b")
                and not any(re.search(r"(?:는|은|던|한|된|인|운|진|을|를|이|가|에서)$", w) for w in m.group("b").split())):
            b = re.sub(r"의$", "", m.group("b"))  # '목격자 B의 진술서' → '목격자 B 진술서'(앞 묶음과 같은 꼴)
            out += [(f"{m.group('a')} {m.group('h')}", d), (f"{b} {m.group('h')}", d)]
        else:
            out.append((n, d))
    return out


_BARE_NUMBER = re.compile(r"\s*\d{1,2}\s*(?:번|번째)?\s*(?:이요|요|으로|로)?\s*[.!]?\s*")  # 번호만 말한 답('1', '2번이요')


_SERVICE_NO = re.compile(r"\d{2,4}-\d{4,9}")


_CHANGE_REQ = re.compile(r"(?:으로|로)\s*(?:바꿔|바꾸어|변경|수정|고쳐|정정)")


def charge_sig(case: dict, f: dict) -> str:
    """건명 추천의 재료(행위 글·근무 여부·장소·신분·의무 조항) 표시. 이것이 바뀌면 추천을 다시 만든다."""
    return _rec_sig(*(CL.val(f, k) for k in ("content", "specific", "title", "on_duty", "location")), CH.subject_class(case), CL.val(f, "duty_basis"))


def _charge_options(db, case, a: dict | None, ask: bool = False) -> list[dict]:
    """징계건명 후보(최대 3개): 규칙 추천 + AI 추천(dialogue/recommend, 2026-12-11). 저장·재사용은 _duty_options와 같다."""
    if not a:
        return []
    f, cls = a["fields"], CH.subject_class(case)
    duty = CL.val(f, "duty_basis")
    sig = charge_sig(case, f)
    if db is not None:
        shown = _rec_shown(db, case["id"], a["id"], "charge", sig)
        if shown is not None:
            return shown
    recs = RC.charge_options(a, cls, duty, _RECOMMENDER.get() if ask else None)
    if ask and db is not None:
        _rec_keep(db, case["id"], a["id"], "charge", sig, recs)
    return recs
