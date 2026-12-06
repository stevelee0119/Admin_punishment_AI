"""대화 엔진(1~4단계): 단계 시작 안내 → 질문 → 문장 답을 바로 반영 → 유의사항 → 다음 질문 → 단계 마무리.

메시지 종류(payload에 화면용 text 포함): user_text · intro · question · applied · advice · answer · notice · step_done.
- 반영하지 않고 되묻는 경우: 어느 행위인지 모호(which_act), 연도 없음(year), 질문·가정 문장.
- 'AI가 고른 값'(extractor 후보)은 원문 근거 검증을 통과한 것만 쓴다. 규칙으로 정한 값(행위 나누기·연도 합치기·모름 등)은 사용자의 문장에서 직접 나온다.
- 법적 판단(시효·양정·적법성)은 하지 않는다.
"""
from __future__ import annotations

import re
from typing import Callable

from ..domain import fields as F
from ..domain import ranks as _ranks
from ..domain.errors import ApiError
from ..inference import extract as X
from ..inference.base import Candidate
from ..repositories.db import Database
from ..services import cases as case_svc
from . import apply as A
from . import charges as CH
from . import concrete, late, plan, when
from . import edit as ED
from . import intent as I
from . import place as P
from . import interpret as R
from . import copy as C
from . import style as ST
from ..services import allegation as A_

Extractor = Callable[[str, dict, str | None], list[Candidate]]
MAX_TEXT = 8000
# 질문 판정은 문장 끝의 물음 형태로만 한다('어떻게 적혀 있는지요'처럼 확인할 점을 말하는 간접 표현은 질문이 아님).
# '기억이 안 나요'는 질문이 아니다(모름).
_QUESTION = re.compile(r"\?|(?:(?<!안 )(?<!안)나요|까요|인가요|습니까|되나요|뭔가요|맞나요|건가요|을까|ㄹ까|어떻게\s*(?:돼|되|해|하)\S*)\s*[.!]?\s*$")
# '알려 주세요'·'궁금해요'처럼 부탁하는 문장도 질문으로 본다(사실로 저장하지 않음).
_REQUEST = re.compile(r"알려\s*(?:주세요|줘요?|주실래요|주시겠어요)|가르쳐\s*주|궁금(?:해요|합니다|해|하네요)")
_HYPO = re.compile(r"^\s*(만약|가령|예를 들어|예컨대|만일|설령|설사|가사|혹시)")
# 가정 끝맺음(참고: ACASia_LAW korean_nlp/clause_normalizer의 HYPOTHETICAL 표지, 2026-12-05 도입).
# '~하면'은 사실 답에도 흔해 넣지 않는다. 가정 문장은 사건 정보를 바꾸지 않는다(질문으로 답한다).
_HYPO_TAIL = re.compile(r"(?:이라면|라면|다면|한다면|된다면|하더라도|더라도|일지라도)(?=[\s,.?!]|$)")
# '모르다'는 활용형을 모두 본다(모릅니다·몰랐어요·모른다·모를, 2026-12-06). '나중에'는 뒤에 지난 사실 서술이 오면
# ('나중에 받았어요') 모른다는 말이 아니다 — 나중에 알려 주겠다는 말일 때만.
_UNKNOWN = re.compile(r"모르|모릅|모른|모를|몰라|몰랐|모름|나중에(?![^.?!]*(?:았|었|였|했))|기억(?:이|은|도)?\s*안|확인\s*못|아직\s*몰|미정|"
                      r"보고\s*(?:후|하고|한\s*뒤|드리고)\s*정|정해지지\s*않|안\s*정해")
_UNKNOWN_MAX = 30  # '모르'가 긴 사실 문장 속에 섞인 경우는 모름으로 보지 않는다
_NO = re.compile(r"없어|없습니다|없음|없고|없었|아니요|아뇨|해당\s*(?:하는\s*거|사항)?\s*없|안\s*했")
_SNAP_NO = re.compile(r"확정\s*(?:하지|안|은\s*아직|말|못|보류|미루)|안\s*확정|아직\s*(?:확정|아니|안)|보류|나중에|아니(?:요|오)|아뇨")
_NEG = re.compile(r"없|아니|아닙|아뇨|않|안\s*(?:했|받|줬|주|줄|할|하|됐|되|원|해)|못\s*받|싫|거부|말아|마세요|하지\s*마")
_YES = re.compile(r"^\s*(?:네|예|응|맞아|그래|좋아|확정)|있어요|있습니다|할\s*예정|주기로|줄\s*거")
# 항목 이름 뒤에 조사나 쌍점이 있어야 고쳐 말하기로 본다('이름 대신 …'은 아님).
_LABEL = re.compile(r"^\s*(?:아\s*)?(소속|계급|성명|이름|직책|군번|장소|상대방|징계번호)\s*(?:(?:은|는|이|가|을|를|:)\s*|\s+(?=\d))(.+)$")
# 'X 아니고/아니라 Y' — 앞의 값을 뒤의 값으로 고친다.
_FIX = re.compile(r"^\s*(?:아니(?:요)?\s*,?\s+)?(?:(소속|계급|성명|이름|직책|군번|장소|상대방)\s*(?:은|는|이|가|:)?\s+)?"
                  r"(\S+?)\s*(?:이|가)?\s*(?:아니고|아니라|말고)\s*,?\s*(.+)$")
# 말로 취소: '취소해 주세요', '방금 거 취소해 주세요', '되돌려 주세요'(대본 §2.1)
_CANCEL = re.compile(r"^\s*(?:방금\s*(?:거|것|내용)?\s*(?:은|는|을|를)?\s*)?(?:(?:취소|되돌려)\s*(?:해\s*)?(?:주세요|줘요?|줄래요?|주실래요?)|취소할게요|되돌릴게요)\s*[.!~]?\s*$")  # 부탁만('취소됐어요'는 사실 답)
# '지금까지 정리한 내용 보여 줘', '정리해 줘', '요약해 주세요' — 사건 기록으로 답한다(사실로 저장하지 않음)
_FACTS_REQ = re.compile(r"(?:정리|요약)\S*\s*(?:좀\s*)?(?:해\s*)?(?:줘요?|주세요|주실래요|줄래요?)\s*[.!?~]?\s*$|"
                        r"(?:정리|요약|입력|기록)(?:된|한|해\s*둔)?\s*(?:내용|것|거|사항)?\s*(?:을|를)?\s*(?:좀\s*)?(?:보여|알려)\s*(?:줘요?|주세요|주실래요|줄래요?)\s*[.!?~]?\s*$")
_FACTS_MAX = 40  # 긴 사실 문장 속 '정리해 주세요'는 요청으로 보지 않는다
_TIMEWORD = re.compile(r"^(?:어제|오늘|그제|그저께|엊그제|당일|그날|아침|저녁|밤|새벽|낮|오전|오후|당시|그때|평소|\d+\s*(?:시|분|일|월|년)\S*)$")
_NUMBER_FREE_MAX = 20
_OFFICIAL_NO = re.compile(r"(?:\d{2,4}\s*[-–‐]\s*\d{1,6}(?:\s*호)?|제?\s*\d{1,6}\s*호)")
_SURCHARGE_SAY = re.compile(r"징계\s*부가금\S*\s*(?:부과\s*)?(?:대상|해당)?\S*\s*(?:(아니|아님|없|안\s*돼|제외)|(?:이야|이에요|입니다|이다|돼|됨|맞|있))")
_LABEL_PATH = {"소속": "/subject/unit", "계급": "/subject/rank", "성명": "/subject/name", "이름": "/subject/name",
               "직책": "/subject/position", "군번": "/subject/service_number", "장소": "location", "상대방": "target",
               "징계번호": "/case/official_number"}
_ALIAS = re.compile(r"(피해자|목격자|참고인|관련자)\s?([A-Z]|갑|을|병|정)(?![A-Za-z])")
_RANK = re.compile(r"(?<![가-힣])(" + _ranks.ALT + ")")  # 계급 목록 하나(domain/ranks)
_ORD = {"첫": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "1": 1, "2": 2, "3": 3, "4": 4, "5": 5, "①": 1, "②": 2, "③": 3}
_WHICH = re.compile(r"(첫|두|세|네|다섯)\s*번째|행위\s*(\d)|(\d)\s*번(?:째)?\s*(?:일|행위)")
_LEGACY = plan.SLOT_GUIDE  # 칸 → 안내 항목 id 표 하나(plan.SLOT_GUIDE)
# 유의사항만 고르는 칸(AI 추출 틀은 붙이지 않음). 3단계 자료 질문의 조사·조사시간 안내가 한 번도 나오지 않던 오류(2026-12-06 감사)
_ADVICE_ONLY = {"materials": "s03_materials", "acts": "s01_privacy"}  # 행위 질문: 개인정보 안내(2026-12-06)
_CLOSE_REQ = re.compile(r"종결|보관\s*처리|사건\s*(?:을\s*)?(?:닫|끝내|마무리)")
_CLOSE_ASK = re.compile(r"(?:해|하여)\s*(?:주세요|줘|줄래|주실래)|할게요|할까요|하고\s*싶|하려면|해도\s*(?:돼|될)")
_ACCEPT = re.compile(r"^\s*(?:네|예|응|좋아요?|그대로|그렇게|그걸로|제안대로|맞아요?)(?:[\s,.!]|$)")


# ---------- 상태(단계별 대화 상태는 암호화 DB의 임시 입력 저장소에 둔다) ----------
def _state(db: Database, case_id: str, step: int) -> dict:
    d = case_svc.get_drafts(db, case_id, step).get("dialogue")
    return dict(d["content"]) if d else {}


def _save(db: Database, case_id: str, step: int, st: dict) -> None:
    case_svc.save_draft(db, case_id, step, "dialogue", st)


# DB의 메시지 종류 제약(0001_initial)에 없는 종류는 가까운 저장 종류에 kind로 담는다. 읽을 때 kind가 종류가 된다.
_STORE_AS = {"applied": "system_notice", "notice": "system_notice", "advice": "rule_summary", "step_done": "transition_notice",
             "facts": "answer", "answer_highlight": "answer"}


_CITE_TYPES = {"question", "notice", "applied", "advice"}


def _msg(db: Database, case: dict, step: int, role: str, mtype: str, payload: dict, rid) -> dict:
    from ..services.conversation import _add_message  # noqa: PLC0415
    if role == "assistant" and mtype in _CITE_TYPES and "refs" not in payload:
        # 문장 속 조문 표기를 눌러 볼 수 있게 조문 ID를 붙인다(이미 sources로 보여 주는 조문은 빼고, 2026-12-05 사용자 요청)
        from ..retrieval import cite  # noqa: PLC0415
        shown = {s.get("id") for s in payload.get("sources") or [] if isinstance(s, dict)}
        found = [r for r in cite.refs(db, str(payload.get("text") or ""), str(payload.get("why") or "")) if r["id"] not in shown]
        if found:
            payload = {**payload, "refs": found}
    if mtype in _STORE_AS:
        m = _add_message(db, case["id"], step, role, _STORE_AS[mtype], {**payload, "kind": mtype}, rid)
        return {**m, "type": mtype}
    return _add_message(db, case["id"], step, role, mtype, payload, rid)


def _fresh(db: Database, case_id: str) -> dict:
    return case_svc.get_case(db, case_id)


# ---------- 문장 다듬기 ----------
def clean(text: str) -> str:
    t = re.sub(r"\s+", " ", (text or "").strip()).rstrip(".!~ ")
    for a, b in (("이에요", ""), ("예요", ""), ("이요", ""), ("입니다", "")):
        if t.endswith(a):
            return t[: -len(a)].rstrip()
    if t.endswith("요") and len(t) > 1 and t[-2] not in "어아었았했되해워와봐줘져":
        return t[:-1].rstrip()
    return t


# 여러 일을 나눌 때 앞 일 끝에 남는 연결 어미('…갚아주지 않고,', '…하며')를 맺는다(2026-12-05 사용자 점검).
_CONNECTIVE_END = ((re.compile(r"지\s*않(?:고|으며)$"), "지 않았음"), (re.compile(r"(했|였|었|았)(?:고|으며|며)$"), r"\1음"),
                   (re.compile(r"하(?:고|며)$"), "함"), (re.compile(r"되(?:고|며)$"), "됨"),
                   (re.compile(r"(?<=[가-힣])주(?:고|며)$"), "주었음"))


_THEN_END = re.compile(r"(\S+)\s+(?:다음|후|뒤)(?:에)?$")


def _adnominal_past(word: str) -> str | None:
    """관형형 낱말을 과거 '…음' 꼴로: '받은' → '받았음', '발급해준' → '발급해주었음', '한' → '하였음'(모르면 None)."""
    if not word or not ("가" <= word[-1] <= "힣"):
        return None
    last = word[-1]
    code = ord(last) - 0xAC00
    if last == "은" and len(word) >= 2 and "가" <= word[-2] <= "힣":
        stem = word[:-1]
        vowel = ((ord(stem[-1]) - 0xAC00) // 28) % 21
        return stem + ("았음" if vowel in (0, 8) else "었음")
    if code % 28 != 4:  # ㄴ 받침이 아니면 관형형으로 보지 않는다
        return None
    base = chr(code - 4 + 0xAC00)
    head = word[:-1] + base
    if base == "하":
        return head[:-1] + "하였음"
    vowel = (code // 28) % 21
    lead = code // 588
    if vowel in (0, 4, 1, 5, 6):  # ㅏ·ㅓ·ㅐ·ㅔ·ㅕ: 받침 ㅆ만 붙인다(간 → 갔음, 보낸 → 보냈음)
        return word[:-1] + chr(code - 4 + 20 + 0xAC00) + "음"
    if vowel == 20:  # ㅣ → ㅕ + ㅆ(훔친 → 훔쳤음, 마친 → 마쳤음)
        return word[:-1] + chr(lead * 588 + 6 * 28 + 20 + 0xAC00) + "음"
    return head + ("았음" if vowel == 8 else "었음")


def close_connective(t: str) -> str:
    """끝이 이어지는 말로 끝난 조각을 끝맺는다. 날짜로 나눈 앞 조각('…현금 30만원을 받은 다음')도
    한 항으로 매듭짓는다('…받았음', 2026-12-05 사용자 점검)."""
    t = t.strip().rstrip(",. ")
    m = _THEN_END.search(t)
    if m:
        done = _adnominal_past(m.group(1))
        if done:
            return t[: m.start()] + done
    for rx, rep in _CONNECTIVE_END:
        if rx.search(t):
            return rx.sub(rep, t)
    return t


def formal(text: str) -> str:
    """구어 끝맺음을 기록 문체로(‘받았어요’ → ‘받았음’, ‘했대요’ → ‘했다고 함’)."""
    t = close_connective(re.sub(r"\s+", " ", (text or "").strip()).rstrip(".!~ "))
    for a, b in (("아니에요", "아님"), ("아니예요", "아님"), ("아닙니다", "아님"), ("했대요", "했다고 함"), ("였대요", "였다고 함"), ("었대요", "었다고 함"), ("았대요", "았다고 함"), ("대요", "다고 함"),
                 ("했어요", "했음"), ("했습니다", "했음"), ("였어요", "였음"), ("었어요", "었음"), ("았어요", "았음"),
                 ("해요", "함"), ("있어요", "있음"), ("없어요", "없음"), ("이에요", "임"), ("예요", "임")):
        if t.endswith(a):
            return t[: -len(a)] + b
    return clean(t)


# 기록 문체 끝맺음(의결서 '나. 징계등 심의대상자의 진술' 등, 2026-12-05 사용자 점검): 마지막 말의 끝만 바꾼다.
_RECORD_END = (
    (re.compile(r"(?:했|하였)(?:어요|어|습니다|다|음|고요|지요|죠|네요)?$"), "함"),
    (re.compile(r"(?:됐|되었)(?:어요|어|습니다|다|음|고요)?$"), "됨"),
    (re.compile(r"(했|였|었|았)대요?$"), r"\1다고 함"),
    (re.compile(r"(?<![했됐])(였|었|았|웠|갔|왔|봤|줬|렸|켰|쳤|났|겼|셨)(?:어요|어|습니다|다|고요)$"), r"\1음"),
    (re.compile(r"(있|없)(?:어요|어|습니다|다|네요)$"), r"\1음"),
    (re.compile(r"아니(?:에요|예요|야|다|ㅂ니다)$|아닙니다$"), "아님"),
    (re.compile(r"(?:해요|해|합니다|한다)$"), "함"),
    (re.compile(r"(?:이에요|예요|이야|입니다|이다)$"), "임"),
)
# 진술의 주어(징계심의대상자를 가리키는 말)
_SUBJECT_HEAD = re.compile(r"^(?:징계\s*(?:등\s*)?심의\s*대상자|심의\s*대상자|징계\s*혐의자|혐의자|피징계자|대상자|본인|당사자)\s*(?:은|는|이|가|도)\s*")


def record_sentence(text: str, subject: str | None = None, names: tuple[str, ...] = ()) -> str:
    """말한 진술을 기록 문체 한 문장으로 정리한다. 내용 낱말은 바꾸지 않고 끝맺음·주어·마침표만 정리한다.
    - 끝맺음: '인정했어' → '인정함', '부인했대요' → '부인했다고 함', '없었어요' → '없었음'
    - subject를 주면 주어를 그 말로 맞춘다('대상자가 …', '본인은 …', '(계급) 이름은 …' → '징계심의대상자는 …'; 주어가 없으면 앞에 붙임)
    여러 문장이면 문장마다 끝을 정리한다. 이미 정리된 문장은 그대로 둔다(여러 번 불러도 같음)."""
    t = re.sub(r"\s+", " ", (text or "").strip())
    if not t:
        return ""
    sents = [x.strip() for x in re.split(r"(?<=[.!])\s+", t) if x.strip()]
    out = []
    for s in sents:
        s = close_connective(s.rstrip(".!~ "))
        for rx, rep in _RECORD_END:
            if rx.search(s):
                s = rx.sub(rep, s, count=1)
                break
        out.append(s + ".")
    if subject:
        first = out[0]
        heads = [re.escape(n) for n in names if n]
        if heads:
            name_head = re.compile(r"^(?:(?:" + "|".join(heads) + r")\s*)+(?:은|는|이|가|도)\s*")
            first = name_head.sub("", first, count=1) if name_head.match(first) else first
        first = _SUBJECT_HEAD.sub("", first, count=1)
        out[0] = f"{subject}는 {first}"
    return " ".join(out)


def _content_of(clause: str) -> str:
    t = clause.strip().rstrip(",. ")
    t = re.sub(r"(했|였|었|았)(?:고|어요|습니다|다)$", r"\1음", t)
    return close_connective(t)


_GAP_FILLER = re.compile(r"[\s,.]|과|와|및|그리고|또는|이나|에는|에도|에|부터|까지|사이")


def _split_by_dates(text: str) -> list[str]:
    """날짜를 기준으로 여러 일을 나눈다(2026-12-05 사용자 점검: '12. 1. …하지 않고, 12. 3.에는 …했어').
    두 번째 이후 날짜 앞에 실제 내용(한글 4자 이상)이 있을 때만 나눈다. '12월 1일과 12월 3일에 두 번 …'처럼
    날짜만 나열한 경우는 같은 일을 여러 번 한 것으로 보고 나누지 않는다."""
    hits = X.find_dates(text, known_only=False)
    cuts = []
    for prev, h in zip(hits, hits[1:]):
        gap = _GAP_FILLER.sub("", text[prev.end:h.start])
        if len(re.findall(r"[가-힣]", gap)) >= 4:
            cuts.append(h.start)
    if not cuts:
        return [text]
    bounds = [0, *cuts, len(text)]
    return [text[a:b].strip(" ,.") for a, b in zip(bounds, bounds[1:]) if text[a:b].strip(" ,.")]


def _split_acts(text: str) -> list[str]:
    """여러 일을 나눈다. 날짜가 둘 이상이면 날짜로만 나누고, 한 날짜 안의 '…하고 …했다'는 이어진 한 가지 일로 둔다
    (2026-12-05 사용자 점검: '11. 13. 오후에 후임병에게 업무를 하도록 하고 몰래 생활관에 가서 게임을 했고, 11. 15. …'은 두 가지 일).
    날짜로 나뉘지 않으면 이음말(…했고, 그리고)로 나눈다."""
    segs = _split_by_dates(text)
    if len(segs) > 1:
        return [_comma_conj(seg) for seg in segs]
    return _split_conj(text)


_CONJ_END = r"(?<=했고|였고|었고|았고|하고|웠고|졌고|렸고|쳤고|겼고|켰고|냈고|섰고|갔고|봤고|줬고|됐고|찼고)"


def _comma_conj(seg: str) -> str:
    """한 날짜 안에서 이어진 동작('…하도록 하고 몰래 …')은 한 문장으로 두되, 이음 '-고' 뒤에 쉼표를 넣어 읽기 쉽게 한다.
    '…라고 말하고 …'처럼 말과 함께 한 동작은 쉼표를 넣지 않는다."""
    return re.sub(_CONJ_END + r"(?<!라고 말하고)(?<!다고 말하고)\s+(?!,)", ", ", seg)


def _split_conj(text: str) -> list[str]:
    text = re.sub(r"(라고|하고|다고)\s+(말하고|하고)\s+", lambda m: f"{m.group(1)} {m.group(2)}\u2060", text)  # '…라고 말하고 몸을 만졌어요'는 한 가지 일(나누지 않음)
    parts = re.split(r"(?<=했고|였고|었고|았고|하고|웠고|졌고|렸고|쳤고|겼고|켰고|냈고|섰고|갔고|봤고|줬고|됐고|찼고)\s*,?\s+|\s*,\s*(?:그리고|또)\s+|\s+그리고\s+", text.strip())
    return [p.replace("\u2060", " ") for p in (x.strip(" ,.") for x in parts) if len(p) >= 4]


_QUOTED = re.compile(r"[“\"‘'][^”\"’']*[”\"’']")


def _bare(text: str) -> str:
    """따옴표 안(실제로 한 말 인용)을 지운 문장 — 모름·부정·질문 판정용."""
    return _QUOTED.sub(" ", text or "")


def _is_unknown(text: str) -> bool:
    b = _bare(text).strip()
    return len(b) <= _UNKNOWN_MAX and bool(_UNKNOWN.search(b))


def _is_no(text: str) -> bool:
    return bool(_NEG.search(_bare(text)))


def _short_no(text: str) -> bool:
    """'없어요'·'아닙니다'처럼 짧게 부정만 한 답(사실을 함께 말한 문장은 아님)."""
    b = _bare(text).strip(" .,!~")
    return len(b) <= 12 and _is_no(b)


def _loc(text: str) -> str | None:
    """'어제 생활관에서' → '생활관'(때를 나타내는 말은 장소가 아님)."""
    m = re.search(r"(\S+(?:\s\S+)?)에서\s", text)
    if not m:
        return None
    toks = [t for t in m.group(1).split() if not _TIMEWORD.match(t)]
    return " ".join(toks) or None


def _find_value(case: dict, old: str) -> str | None:
    """이미 기록된 값 중 old와 같은 칸(하나일 때만)."""
    hits = []
    for scope, d in (("subject", case["subject"]), ("case", case["case_fields"])):
        hits += [f"/{scope}/{k}" for k, c in d.items() if isinstance(c, dict) and c.get("value") == old]
    for a in case["acts"]:
        hits += [_ap(a["id"], k) for k, c in a["fields"].items() if isinstance(c, dict) and c.get("value") == old]
    return hits[0] if len(hits) == 1 else None


# 'A가 아니라 B였어' — 조사로 달라진 값(2026-12-05 사용자 점검: 10만원이 아니라 20만원 → 혐의사실 문장도 고친다)
_NOT_BUT = re.compile(r"(\S+?)(?:이|가|은|는)?\s*(?:아니라|아니고|말고)\s*,?\s*(\S+)")
_END_WORD = re.compile(r"(?:이었어요|였어요|이었어|였어|이었습니다|였습니다|이었음|였음|이었다|였다|이에요|예요|이야|입니다|이고|이며|야|요)$")


def _replace_in_acts(case: dict, text: str, n: int | None) -> list[dict]:
    """말 속의 'A가 아니라 B'를 찾아 행위 칸 값 안의 A를 B로 바꾼다. A가 한 행위(지정한 행위)에만 있을 때만 바꾼다."""
    out = []
    for m in _NOT_BUT.finditer(text):
        old, new = m.group(1), _END_WORD.sub("", m.group(2).rstrip(".!~,")) or m.group(2)
        if not old or old == new or len(old) < 2:
            continue
        acts = [a for a in case["acts"] if n is None or a["position"] == n]
        hits = [(a, k, c["value"]) for a in acts for k, c in a["fields"].items()
                if isinstance(c, dict) and c.get("knowledge_state") == "known" and isinstance(c.get("value"), str) and old in c["value"]]
        if hits and len({a["id"] for a, _, _ in hits}) == 1:
            out += [_it(_ap(a["id"], k), v.replace(old, new)) for a, k, v in hits]
    return out


_TIME_WORD = re.compile(r"\d{1,2}\s*:\s*\d{2}|(?:오전|오후|새벽|아침|낮|저녁|밤)?\s*(?:\d{1,2}|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|열한|열두)\s*시(?:\s*\d{1,2}\s*분|\s*반)?")
_CTX_STOP = {"시간", "시각", "사용", "시간이", "시간은", "아니라", "아니고", "말고", "였어", "이었어"}


def _time_of(phrase: str) -> str | None:
    t = when.parse("2000년 1월 1일 " + phrase).time_text
    return t if t and re.fullmatch(r"\d{2}:\d{2}", t) else None


def _time_change(case: dict, text: str, n: int | None) -> list[dict]:
    """'새벽 휴대전화 사용 시간이 15:00가 아니라 02:00야' — 행위 시각을 고친다(2026-12-05 사용자 점검).
    옛 시각을 말했으면 그 시각이 기록된 행위, 아니면 말 속 낱말(휴대전화·새벽 등)이 행위 문장에 든 행위 하나를 찾는다.
    새 시각은 마지막에 말한 시각(‘…가 아니라’ 뒤). 맞는 행위가 하나가 아니면 바꾸지 않는다(짐작하지 않음)."""
    times = [(m, _time_of(m.group(0))) for m in _TIME_WORD.finditer(text)]
    times = [(m, t) for m, t in times if t]
    if not times:
        return []
    nb = _NOT_BUT.search(text)
    new_m = next(((m, t) for m, t in times if nb and m.start() >= nb.end() - len(nb.group(2))), times[-1])
    old_t = next((t for m, t in times if nb and m.end() <= nb.start() + len(nb.group(1)) + 1), None) if nb else None
    new_t = new_m[1]
    acts = [a for a in case["acts"] if n is None or a["position"] == n]
    cand = [a for a in acts if old_t and (plan.val(a["fields"], "time_text") or "").startswith(old_t)] if old_t else []
    if len(cand) != 1:
        rest = (text[: times[0][0].start()] + " " + text[new_m[0].end():])
        words = [w for w in re.findall(r"[가-힣A-Za-z]{2,}", rest) if w not in _CTX_STOP]
        words = [re.sub(r"(?:이|가|은|는|을|를|에|의|도|로|으로|에서)$", "", w) for w in words]

        def score(a):
            body = " ".join(x for x in (plan.val(a["fields"], "content"), plan.val(a["fields"], "specific")) if x)
            return sum(1 for w in words if len(w) >= 2 and w in body)
        pool = cand or acts
        best = max((score(a) for a in pool), default=0)
        cand = [a for a in pool if best and score(a) == best]
    if len(cand) != 1 or (plan.val(cand[0]["fields"], "time_text") or "") == new_t:
        return []
    return [_it(_ap(cand[0]["id"], "time_text"), new_t)]


# '…한 장소가 인사기획과 앞 복도였대'(2026-12-06 사용자 점검: 4단계 달라진 점에서 장소가 바뀌지 않던 오류)
_PLACE_SAY = re.compile(r"(?:장소|위치|곳)\s*(?:가|이|는|은)\s*(?:사실은\s*|실제로는\s*)?(?P<v>[^,.]+?)\s*"
                        r"(?:(?:이)?었(?:대|어|다|습니다|어요|답니다|더라)?|였(?:대|어|다|습니다|어요|답니다|더라)?|(?:이)?래|(?:이)?라고|(?:이)?야|"
                        r"(?:이)?에요|예요|입니다|(?:으)?로\s*(?:바뀌|확인|드러|밝혀))")


def _place_change(case: dict, text: str, n: int | None) -> list[dict]:
    """'피해자에게 합의서를 써 달라고 한 장소가 인사기획과 앞 복도였대' — 행위 장소를 고친다.
    번호를 말했으면 그 일, 아니면 말 속 낱말이 행위 문장에 가장 많이 든 일 하나(같으면 바꾸지 않음, 일이 하나면 그 일)."""
    m = _PLACE_SAY.search(text)
    if not m:
        return []
    new = re.sub(r"\s+", " ", m.group("v")).strip()
    new = re.sub(r"(?:에서|에)$", "", new).strip()
    if not new or len(new) > 40:
        return []
    acts = [a for a in case["acts"] if n is None or a["position"] == n]
    if len(acts) > 1:
        words = [re.sub(r"(?:이|가|은|는|을|를|에|의|도|로|으로|에서|에게|한테|고)$", "", w)
                 for w in re.findall(r"[가-힣A-Za-z]{2,}", text[: m.start()]) if w not in _CTX_STOP]

        def score(a):
            body = " ".join(x for x in (plan.val(a["fields"], "content"), plan.val(a["fields"], "specific")) if x)
            return sum(1 for w in words if len(w) >= 2 and w in body)
        best = max((score(a) for a in acts), default=0)
        acts = [a for a in acts if best and score(a) == best]
    if len(acts) != 1 or plan.val(acts[0]["fields"], "location") == new:
        return []
    return [_it(_ap(acts[0]["id"], "location"), new)]


_MONEY = re.compile(r"\d[\d,]*\s*(?:만|천|백)?\s*원")
_AMOUNT_TOPIC = re.compile(r"도박|베팅|토토|금품|현금|돈|빌(?=[려린리])|받(?=[은았])|횡령|유용|사기|절도|훔")


def _amount_change(case: dict, text: str, n: int | None) -> list[dict]:
    """'도박을 한 액수가 50만원이었어' — 옛 값을 말하지 않고 새 금액만 말한 경우(2026-12-05 사용자 점검).
    말 속의 낱말(도박·현금 등)이 들어 있는 행위 하나를 찾아, 그 문장에 금액이 하나 있으면 바꾸고 없으면 그 낱말 앞에
    '50만원 상당의 '를 넣는다. 맞는 행위가 하나가 아니면 바꾸지 않는다(짐작하지 않음)."""
    m = _MONEY.search(text)
    if not m or len(_MONEY.findall(text)) != 1:
        return []
    new = re.sub(r"\s+", "", m.group(0))
    topics = {t.group(0) for t in _AMOUNT_TOPIC.finditer(text[: m.start()] + " " + text[m.end():])}
    if not topics:
        return []
    acts = [a for a in case["acts"] if n is None or a["position"] == n]

    def texts(a):
        return [(k, c["value"]) for k, c in a["fields"].items() if k in ("specific", "content")
                and isinstance(c, dict) and c.get("knowledge_state") == "known" and isinstance(c.get("value"), str)]
    hit = [a for a in acts if any(any(t in v for t in topics) for _, v in texts(a))]
    if len(hit) != 1:
        return []
    a, out = hit[0], []
    for k, v in texts(a):
        olds = _MONEY.findall(v)
        if len(olds) == 1:
            if re.sub(r"\s+", "", olds[0]) != new:
                out.append(_it(_ap(a["id"], k), v.replace(olds[0], new)))
        elif not olds:
            w = re.search(r"\S*(?:" + "|".join(map(re.escape, topics)) + r")\S*", v)
            if w:
                out.append(_it(_ap(a["id"], k), v[: w.start()] + f"{new} 상당의 " + v[w.start():]))
    return out


_REQ_METHOD = re.compile(r"서면|문서|신청서|전화|문자|메시지|메신저|카톡|카카오톡|이메일|전자\s*우편|메일|구두|말로|직접|방문|대면|팩스")


def _victim_request_items(v: dict, text: str) -> list[dict]:
    """피해자의 개최일시 안내 신청 일자·방법(훈령 제27조①, 2026-12-05 사용자 요청). 말에 있는 것만 넣는다."""
    out = []
    # 문장 끝 마침표에서만 나눈다('2026.12.4'·'2026. 12. 4.'의 마침표는 날짜의 일부, 2026-12-06)
    seg = next((c for c in re.split(r"(?<=[가-힣])[.]\s*|(?<=고)\s+", text) if "신청" in c), "") or (text if "신청" in text else "")
    if not seg:
        return out
    w = when.parse(seg)
    if w.dates:
        out.append(_it(f"/parties/{v['id']}/schedule_request_date", w.dates[0]))
    m = _REQ_METHOD.search(seg)
    if m:
        word = {"문서": "서면", "신청서": "서면", "말로": "구두", "카톡": "메신저(카카오톡)", "카카오톡": "메신저(카카오톡)", "메일": "전자우편",
                "이메일": "전자우편", "메시지": "문자"}.get(m.group(0), m.group(0))
        out.append(_it(f"/parties/{v['id']}/schedule_request_method", word))
    if out and not plan.val(v["fields"], "schedule_notice"):
        out.append(_it(f"/parties/{v['id']}/schedule_notice", "yes"))
    return out


def normalize_input(text: str) -> str:
    """해석 전 입력 정규화(참고: ACASia_LAW adversarial_engine/normalize, 2026-12-05 도입).
    복사·붙여넣기로 섞인 폭 0 문자·서식 문자(Unicode Cf)를 지우고 전각 문자를 NFKC로 바꾼다('２０２６' → '2026').
    한글 호환 자모(ㅋ 등)는 NFKC에서 빼서 그대로 둔다."""
    import unicodedata  # noqa: PLC0415
    t = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    return "".join(ch if "ㄱ" <= ch <= "ㆎ" else unicodedata.normalize("NFKC", ch) for ch in t)


# 기록체·과거 서술로 끝나는 말('…괴로웠다면 진심으로 사죄한다고 진술함.')은 문장 중간의 '~다면'이 있어도 가정 질문이 아니다(2026-12-06 점검)
_DECL_END = re.compile(r"(?:함|했음|하였음|였음|었음|았음|했다|하였다|했어요?|했습니다|하였습니다|했대요?)\s*[.]?\s*$")


def _split_question(text: str) -> tuple[str | None, str]:
    if _HYPO.match(text) or (_HYPO_TAIL.search(text) and not _DECL_END.search(text)):
        return text, ""
    parts = re.split(r"(?<=[.?!])\s+|(?<=는데)\s+|(?<=지만)\s+|(?<=고요)\s+", text.strip())
    # 따옴표 안 물음표(실제로 한 말 인용)는 질문이 아니다
    # '…해야 하는 건지 모르겠네'처럼 스스로 묻는 말도 질문이다('모름' 답으로 저장하지 않는다, intent.wonders)
    # 의문사 + 현재형 끝맺음('장소는 어디에 적는 거예요')·격식체 물음('…합니까')도 묻는 말이다(intent.asks_now, 2026-12-06)
    isq = [bool(_QUESTION.search(_bare(p)) or _REQUEST.search(_bare(p)) or I.wonders(_bare(p))
                or I.asks_now(_bare(p)) or I.formal_question(_bare(p))) for p in parts]
    qs = [p for p, q in zip(parts, isq) if q]
    fs = [p for p, q in zip(parts, isq) if not q]
    return (" ".join(qs) or None), " ".join(fs)


def _nth(text: str) -> int | None:
    m = _WHICH.search(text)
    if not m:
        return None
    return _ORD.get(m.group(1) or "") or int(m.group(2) or m.group(3))


def _act(case: dict, act_id: str | None) -> dict | None:
    return next((a for a in case["acts"] if a["id"] == act_id), None)


def _ap(act_id: str, key: str) -> str:
    return f"/acts/{act_id}/{key}"


def _it(path: str, value, state: str = "known") -> dict:
    return {"path": path, "value": value if state == "known" else None, "knowledge_state": state}


def _when_items(act_id: str, w: when.When) -> list[dict]:
    out = []
    if len(w.dates) >= 2:
        out += [_it(_ap(act_id, "date_mode"), "range"), _it(_ap(act_id, "date_start"), w.dates[0]), _it(_ap(act_id, "date_end"), w.dates[-1])]
    elif w.dates:
        out += [_it(_ap(act_id, "date_mode"), "exact"), _it(_ap(act_id, "date_exact"), w.dates[0])]
    if w.time_text:
        out.append(_it(_ap(act_id, "time_text"), w.time_text))
    return out


_DT_PHRASE = re.compile(r"(?:\d{2,4}\s*[년.]\s*)?\d{1,2}\s*[월.]\s*\d{1,2}\s*일?\.?\s*(?:,\s*\d{1,2}\s*일)*\s*(?:에는|에)?|"
                        r"(?:오전|오후|새벽|아침|낮|저녁|밤)?\s*\d{1,2}\s*시\s*(?:\d{1,2}\s*분|반)?\s*(?:쯤|경|께|부터|까지)?\s*(?:에는|에)?|\d{1,2}:\d{2}")
_DUTY = re.compile(r"(\S+)\s*(근무|당직|경계|초병|불침번)\s*(?:중|때)에?")


def _facts_from_sentence(act_id: str, text: str, include_specific: bool) -> list[dict]:
    """한 문장에서 일시·근무·장소·실제 행동을 함께 읽는다(대본 4.7: 한 번에 말하면 더 묻지 않음)."""
    items = []
    w = when.parse(text)
    if w.dates:
        items += _when_items(act_id, w)
    ts = when._times(text)  # noqa: SLF001
    if len(ts) >= 2 and concrete.kind(text) == "absence" and not _LATE.search(text):
        # 근무지 이탈: '새벽 2시에 … 갔다가 2시 30분쯤 돌아왔어요' → 이탈 시작·종료(다시 묻지 않음)
        items += [_it(_ap(act_id, "leave_from"), ts[0]), _it(_ap(act_id, "leave_to"), ts[-1])]
    d = _DUTY.search(text)
    rest = text
    if d:
        items.append(_it(_ap(act_id, "on_duty"), f"{d.group(1)} {d.group(2)} 중"))
        if re.search(r"(?:소|실|초소|탄약고|정문|후문|막사|관|반|장)$", d.group(1)):  # '위병소'는 장소, '위병'은 아님
            items.append(_it(_ap(act_id, "location"), d.group(1)))
        rest = rest.replace(d.group(0), " ")
    else:
        loc = re.search(r"(\S+(?:\s\S+)?)에서\s", text)
        place = _loc(text)
        if place:
            items.append(_it(_ap(act_id, "location"), place))
            rest = rest.replace(loc.group(0), " ")
    if include_specific:
        al = _ALIAS_CTX.search(rest)
        if al:  # '후임 일병 피해자 A의 …' — 상대방도 함께 말했으면 다시 묻지 않는다
            who = re.sub(r"\s+", " ", al.group(1)).strip()
            items.append(_it(_ap(act_id, "target"), f"{who}({al.group(2)})" if who else al.group(2)))
            rest = rest.replace(al.group(0), "피해자" if al.group(2).startswith("피해자") else al.group(2))
        elif ST.person_in(rest):  # '후임병 이서현을 …' — 가명이 아니어도 관계·계급이 있는 사람이면 상대방으로(2026-12-04)
            items.append(_it(_ap(act_id, "target"), ST.person_in(rest)))
        rest = _strip_when(rest)  # 날짜·시각은 혐의사실 앞머리에 따로 쓴다('0.08%' 같은 수치는 지우지 않음)
        if rest and not concrete.category(rest):
            items.append(_it(_ap(act_id, "specific"), formal(rest)))
    return items


# 늦은 출근·복귀(사용자 실사용 의견 2026-12-02): '08시 30분까지 출근해야 하는데, 09시에 출근해서'
_HM = r"(?:(?:오전|아침|새벽|오후|저녁|밤)\s*)?\d{1,2}\s*시(?!간)(?:\s*\d{1,2}\s*분|\s*반)?|\d{1,2}:\d{2}"
_LATE = re.compile(rf"(?P<t1>{_HM})\s*까지\s*(?:부대에\s*|근무지에\s*|사무실에\s*)?(?P<w>출근|복귀)\S*\s*(?:해야|하여야|했어야|하기로|할\s*예정)"
                   rf".*?(?P<t2>{_HM})\s*(?:경|쯤|께)?\s*(?:에야|에|이\s*되어서야|가\s*되어서야)?\s*(?:늦게\s*|뒤늦게\s*)?(?:출근|복귀|도착)")
_MOTIVE = re.compile(r"(?:[가-힣]+(?:을|를)\s+)?[가-힣]+(?:아서|어서|해서|여서|자서|서|느라고?)(?=[\s,]|$)")
_REASON_END = re.compile(r"(?:다는|라는|란)\s*이유로")
_REASON_CLAUSE_MAX = 8  # 동기 마디로 볼 낱말 수(더 길면 예전 규칙)


def _past_connective(pre: str) -> bool:
    """앞 마디가 지난 일을 서술하고 이어지는 끝맺음인가('때렸는데', '밀쳤고', '했으며'): 받침 ㅆ 글자 + 이음 끝."""
    m = re.search(r"([가-힣])(?:는데|고|으며|지만|다가)$", pre.strip())
    return bool(m) and (ord(m.group(1)) - 0xAC00) % 28 == 20


def _reason_clause(clause: str) -> str | None:
    """행위 서술 마디가 끝난 뒤(쉼표) 따로 말한 동기 마디('…때렸는데, 청소를 안 했다는 이유로 그랬대요') → 그 마디 전체."""
    m = _REASON_END.search(clause)
    if not m:
        return None
    head = clause[: m.end()]
    cut = head.rfind(",")
    if cut < 0 or not _past_connective(head[:cut]):
        return None
    seg = head[cut + 1:].strip()
    return seg if seg and len(seg.split()) <= _REASON_CLAUSE_MAX else None


_REASON_IN = re.compile(r"(?:[^\s,.]+\s+){0,3}[^\s,.]*(?:다는|라는|란)\s*이유로")
_ALIAS_CTX = re.compile(r"((?:(?:후임|선임|동기|상관|부하|같은\s*\S+)\s*)?(?:(?:이병|일병|상병|병장|하사|중사|상사|원사|소위|중위|대위|소령|중령|대령)\s*)?)"
                        r"((?:피해자|목격자|참고인|관련자)\s?(?:[A-Z]|갑|을|병|정)(?![A-Za-z]))")


_PERSON_WORD = re.compile(r"후임|선임|동기|상관|부하|간부|병사|민간인|피해자|목격자|중대장|소대장|분대장|대대장|행정보급관|당직")
_REASON_MARK = re.compile(r"아서|어서|해서|여서|워서|라서|느라|때문|이유|그랬|그래서|다고")


def _reason_not_person(text: str) -> bool:
    """상대방 질문에 사람 대신 이유를 답했는지('말을 안들어서 그랬대'). 사람 낱말·계급·가명이 있으면 상대방 답으로 본다."""
    return bool(_REASON_MARK.search(text)) and not (_ALIAS.search(text) or _RANK.search(text) or _PERSON_WORD.search(text))


def _act_part(text: str) -> str | None:
    """대상자 답 속 행위 부분('…운전병인데, 12월 2일에 늦잠을 자서 …'). 날짜나 비위 낱말이 있는 뒤 마디만."""
    parts = re.split(r"(?<=[^\d\s][.!?])\s+|(?<=인데)\s*,?\s+|(?<=이고)\s*,\s*|(?<=예요)\s*,?\s+|(?<=이에요)\s*,?\s+|(?<=입니다)\s*,?\s+", text.strip())
    for i, seg in enumerate(parts[1:], start=1):
        if concrete.kind(seg) or X.find_dates(seg, known_only=False) or _LATE.search(seg):
            return " ".join(parts[i:]).strip()
    return None


_DONE_ADN = re.compile(r"(?:끝난|마친|끝마친|지난|종료된|마치고 난|끝나고 난)\s*$")


def _strip_when(text: str, times: bool = True) -> str:
    """행위 문장에서 날짜(·시각) 구절을 뺀다(혐의사실 앞머리에 일시를 따로 쓰므로 두 번 쓰지 않음)."""
    spans = [(h.start, h.end) for h in X.find_dates(text, known_only=False)]
    if times:
        spans += [m.span() for m in re.finditer(rf"(?:{_HM})\s*(?:쯤|경|께)?\s*(?:부터|까지)?\s*(?:에는|에|)(?![가-힣\d])", text)]
    out = text
    for a, b in sorted(spans, reverse=True):
        tail = re.match(r"\s*(?:경|쯤|께)?\s*(?:에는|에도|에|엔|은|는)?(?![가-힣])\s*,?", out[b:])
        after = out[b + (tail.end() if tail else 0):]
        # '점호가 끝난 밤 10시쯤 사이버도박을' — 시각을 빼면 '끝난 사이버도박'이 되므로 '후'를 넣는다(2026-12-05 사용자 점검)
        glue = " 후 " if _DONE_ADN.search(out[:a]) and not re.match(r"\s*(?:후|뒤|다음|이후)(?![가-힣])", after) else " "
        out = out[:a] + glue + after
    return re.sub(r"\s+", " ", out).strip(" ,")


def _act_items(clause: str) -> tuple[list[dict], str | None]:
    """처음 말한 행위 한 건에서 읽을 수 있는 사실을 모두 읽는다(대본 4.7: 이미 말한 것은 다시 묻지 않음).
    일시·장소·근무·상대방(‘후임 일병 피해자 A’)·늦은 출근의 시작·종료 시각과 동기. (값들, 연도를 물을 날짜 '12월 2일' 또는 None)"""
    items: list[dict] = []
    need_year = None
    w = when.parse(clause)
    yearless = [h for h in X.find_dates(clause, known_only=False) if h.value is None]
    if "year" in w.missing and yearless:
        h = yearless[0]
        mm = re.match(r"\s*(\d{1,2})\D+(\d{1,2})", h.quote)
        if mm:
            need_year = f"{int(mm.group(1))}월 {int(mm.group(2))}일"
            items += [_it(_ap("@", "date_mode"), "free_text"), _it(_ap("@", "date_text"), f"{int(mm.group(1))}. {int(mm.group(2))}.")]
            if w.time_text:
                items.append(_it(_ap("@", "time_text"), w.time_text))
    items += _facts_from_sentence("@", clause, include_specific=False)
    late = _LATE.search(clause)
    body = clause
    if late:
        t1, t2 = when._times(late.group("t1")), when._times(late.group("t2"))  # noqa: SLF001
        if t1 and t2:
            word = late.group("w")
            items += [_it(_ap("@", "leave_from"), t1[0]), _it(_ap("@", "leave_to"), t2[0]), _it(_ap("@", "late_arrival"), word)]
            motive = [m for m in _MOTIVE.finditer(_strip_when(clause[: late.start()])) if not _TIMEWORD.match(m.group(0))]
            if motive:
                items.append(_it(_ap("@", "circumstance"), motive[-1].group(0).strip()))
            items.append(_it(_ap("@", "specific"), f"{t1[0]}까지 {word}하여야 함에도 {t2[0]}경 {word}함"))
    if not any(i["path"].endswith("/circumstance") for i in items):
        mr = _REASON_IN.search(clause)  # '똑바로 하라는 이유로' — 행위 문장에 이미 말한 동기는 다시 묻지 않는다(2026-12-06)
        whole = _reason_clause(clause)
        if whole:  # '…때렸는데, 청소를 안 했다는 이유로': 행위 서술이 끝난 뒤의 마디는 통째로 동기(목적어를 떼지 않는다)
            items.append(_it(_ap("@", "circumstance"), whole))
        elif mr:
            words = mr.group(0).split()
            while len(words) > 2 and re.search(r"(?:에게|한테|을|를|에서|에|경|께|고|며)$", words[0]):
                words.pop(0)
            cut = max((k + 1 for k, w in enumerate(words[:-2]) if re.search(r"(?:에게|한테|을|를|에서|경|께)$", w)), default=0)
            items.append(_it(_ap("@", "circumstance"), " ".join(words[cut:])))
    al = _ALIAS_CTX.search(clause)
    if al:
        who = re.sub(r"\s+", " ", al.group(1)).strip()
        items.append(_it(_ap("@", "target"), f"{who}({al.group(2)})" if who else al.group(2)))
        body = body.replace(al.group(0), "피해자" if al.group(2).startswith("피해자") else al.group(2))
    elif ST.person_in(clause):  # '후임병 이서현을 한대 때렸어' → 상대방 '후임병 이서현'(이미 말했으면 다시 묻지 않음, 2026-12-04)
        items.append(_it(_ap("@", "target"), ST.person_in(clause)))
    body = _strip_when(body)  # 일시를 먼저 뺀다('오후 2시에 생활관에서'의 '오후'가 남지 않게)
    loc = next((i["value"] for i in items if i["path"].endswith("/location")), None)
    if loc:
        m = re.search(r"(\S+(?:\s\S+)?)에서\s", body)
        if m and loc in m.group(0):
            body = body.replace(m.group(0), " ").strip()
    content = _content_of(_strip_when(clause, times=False)) or _content_of(clause)
    items += [_it(_ap("@", "content"), content), _it(_ap("@", "title"), content[:40])]
    if not late and body and not concrete.category(body):
        items.append(_it(_ap("@", "specific"), formal(body)))
    return items, need_year


def _at_act_items(case: dict, text: str) -> list[dict]:
    """비위 당시 소속·직책(2026-12-05 사용자 점검: '인사과 행정병이었어' → 소속 '인사과', 직책 '행정병').
    '같아요'면 지금 값을 그대로 쓴다. 직책만 말하면 소속은 지금과 같다고 본다(질문이 '바뀌었다면 그때 소속·직책'을 묻기 때문)."""
    s = case["subject"]
    now = {k: plan.val(s, k) for k in ("unit", "rank", "position")}
    # '같은 소속·직책이었나요?'에 그렇다고 답한 말: '같아요'·'동일'·'그대로'·'변동 없음', 또는 짧게 '네'·'맞아요'(2026-12-06, '네'가 소속으로 저장되던 오류)
    b = _bare(text).strip()
    unchanged = re.search(r"안\s*바뀌|바뀌지\s*않|바뀐\s*(?:게|건|것|거)?\s*없|다르지\s*않|달라진\s*(?:게|건|것|거)?\s*없|변동\s*없|변함\s*없", text)
    changed = not unchanged and re.search(r"바뀌|바뀐|바꼈|달랐|다르|달라", text)
    same = unchanged or re.search(r"같|동일|그대로", text) or (len(b) <= _AGREE_MAX and _AGREE.match(b))
    if same and not changed:
        # '그때는 일병이었고 소속이랑 직책은 같아요': 따로 말한 값은 그 값으로, 나머지만 지금 값(2026-12-06)
        said = dict(now)
        rk = _ranks.find(text, r"이|였|[\s,.]|$")
        if rk:
            said["rank"] = rk
        un = X.find_unit(text)
        if un:
            said["unit"] = un
        ps = X.find_position(text, 0, tuple((i, i + len(un)) for i in [text.find(un) if un else -1] if i >= 0))
        if ps:
            said["position"] = ps.group(1)
        return [_it(f"/subject/{k}_at_act", v) for k, v in said.items() if v]
    unit = X.find_unit(text)
    skip = tuple((i, i + len(unit)) for i in [text.find(unit) if unit else -1] if i >= 0)
    pm = X.find_position(text, 0, skip)
    rank = _ranks.find(text, r"이|였|[\s,.]|$")
    out = []
    if pm:
        out.append(_it("/subject/position_at_act", pm.group(1)))
    if rank:
        out.append(_it("/subject/rank_at_act", rank))
    if unit:
        out.append(_it("/subject/unit_at_act", unit))
    elif pm and now["unit"]:
        out.append(_it("/subject/unit_at_act", now["unit"]))
    if not out:  # 부대·직책 낱말을 찾지 못하면 말한 그대로(끝맺음만 정리)
        out.append(_it("/subject/unit_at_act", re.sub(r"\s*(?:이었|였)(?:어요|어|습니다|음)?$", "", clean(text)).strip() or clean(text)))
    return out


# ---------- 슬롯별 답 해석 ----------
def _answer(slot: str, q: plan.Question, case: dict, text: str, st: dict, extractor: Extractor):
    """반환: (규칙 값 items, AI 후보 cands, 되물을 질문 text|None, 단계 상태 flags 추가)"""
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    if slot in late.SLOTS:  # 5~10단계(계획 6)
        return late.answer(slot, q, case, text, st)
    if slot in ("acts", "when", "specific", "leave_time", "circumstance"):
        text = when.spoken_to_digits(text)  # '오후 두시에' → '오후 2시에'(시각으로 읽고 행위 문장에서는 뺀다, 2026-12-05)
    act = _act(case, q.act_id)
    aid = act["id"] if act else None
    cf = case["case_fields"]
    if slot in ("subject", "position", "correction"):
        cands = extractor(text, case, "s01_subject")
        if slot != "correction":  # 이미 들은 인적사항은 덮어쓰지 않는다(고칠 때는 '소속은 …'처럼 말함)
            cands = [c for c in cands if not (c.path.startswith("/subject/") and plan.rec(case["subject"], c.path.rsplit("/", 1)[1]))]
        got = {c.path.rsplit("/", 1)[1] for c in cands}
        miss = [k for k in ("unit", "rank", "name") if not plan.rec(case["subject"], k)]
        short = len(_bare(text).strip()) <= 30
        if slot == "subject" and miss == ["unit"] and "unit" not in got and short and not _is_unknown(text):
            items.append(_it("/subject/unit", clean(text)))  # 소속만 남았을 때의 짧은 답은 그대로 소속(예: '본부근무대요')
        if slot == "position" and "position" not in got and short:
            items.append(_it("/subject/position", clean(text)))
        act_part = _act_part(text) if slot == "subject" and not case["acts"] else None
        if act_part:  # 인적사항과 함께 행위까지 말한 경우: 행위도 바로 반영하고 나중에 다시 묻지 않는다
            more, _c, follow, _f = _answer("acts", plan.Question("acts", ""), case, act_part, st, extractor)
            items += more
    elif slot == "service_number":
        m = _SERVICE_NO.search(text)
        if m:
            items.append(_it("/subject/service_number", m.group(0)))
    elif slot == "at_act":
        items += _at_act_items(case, text)
    elif slot == "acts":
        clauses = _split_acts(text) or [text]
        if len(clauses) == 1 and concrete.kind(text) in ("violence", "drunk_driving", "security"):
            cands = extractor(text, case, "s01_act_detail")  # 부위·도구·농도(원문 구절 검증 후 반영)
        victims: dict[str, list[str]] = {}  # 행위 문장에 함께 말한 가명('피해자 A') → 그 행위들(2026-12-06, 상대방 질문 답과 같게 관련자 등록)
        for i, clause in enumerate(clauses, start=1):
            got, need_year = _act_items(clause)
            items += [{**it, "path": it["path"].replace("/acts/@/", f"/acts/+{i}/")} for it in got]
            al = _ALIAS.search(clause)
            if al and any(it["path"].endswith("/target") for it in got):
                victims.setdefault(al.group(0), []).append(f"/acts/+{i}/")
            if need_year and not (st.get("pending") or {}).get("need"):
                # 월·일·시간은 적어 두고 연도만 묻는다(연도를 짐작하지 않음, 사용자 결정 2026-11-30)
                st["pending"] = {"need": "year", "act_pos": i, "text": clause}
                follow = C.YEAR_OF.format(md=need_year, eun=A_.josa(need_year, "은/는")[len(need_year):])
        for n, (alias, act_keys) in enumerate(victims.items(), start=1):
            if any(plan.val(p["fields"], "alias") == alias for p in case["parties"]):
                continue
            rel = "피해자" if alias.startswith("피해자") else "목격자" if alias.startswith("목격자") else "기타"
            items += [_it(f"/parties/+{n}/alias", alias), _it(f"/parties/+{n}/relation", rel), _it(f"/parties/+{n}/linked_act_ids", act_keys)]
            rank = _RANK.search(next((c for c in clauses if alias in c), ""))
            if rank:
                items.append(_it(f"/parties/+{n}/known_context", _ranks.canonical(rank.group(1))))
    elif slot == "specific":
        cat = concrete.category(text)
        if cat:
            follow = concrete.prompt(cat)
        else:
            items += _facts_from_sentence(aid, text, include_specific=True)
            if not any(i["path"].endswith("/specific") for i in items):
                items.append(_it(_ap(aid, "specific"), formal(text)))
    elif slot == "target" and _reason_not_person(text):
        # 상대방을 물었는데 이유를 답한 경우('말을 안들어서 그랬대') — 상대방이 아니라 경위로 적는다(2026-12-04 사용자 지적)
        items.append(_it(_ap(aid, "circumstance"), clean(text)))
    elif slot == "target":
        al = _ALIAS.search(text)
        first = clean(re.split(r"(?<=[.])\s+", text.strip())[0])
        first = _ALIAS.sub("", first).replace("로 할게", "").strip(" ,.")
        target = (first or "상대방") + (f"({al.group(0)})" if al else "")
        items.append(_it(_ap(aid, "target"), target))
        if al and not any(plan.val(p["fields"], "alias") == al.group(0) for p in case["parties"]):
            rank = _RANK.search(text)
            items += [_it("/parties/+1/alias", al.group(0)), _it("/parties/+1/relation", "피해자" if al.group(1) == "피해자" else "목격자" if al.group(1) == "목격자" else "기타"),
                      _it("/parties/+1/linked_act_ids", [aid])]
            if rank:
                items.append(_it("/parties/+1/known_context", _ranks.canonical(rank.group(1))))
    elif slot == "when":
        pend = st.get("pending") or {}
        md = plan.yearless_md(act["fields"]) if act else None
        if md and pend.get("need") != "year":  # 처음 함께 말한 다른 일: 월·일은 기록돼 있고 연도만 묻는 중
            pend = st["pending"] = {"need": "year", "act_id": aid, "text": md, "time": plan.val(act["fields"], "time_text")}
        elif not pend.get("need") and act and plan.needs_time(act["fields"]):  # 날짜는 있고 시각만 묻는 중
            pend = st["pending"] = {"need": "time", "act_id": aid}
        if pend.get("need") == "year":
            y = re.search(r"(?<!\d)(\d{4})(?!\d)|(?<!\d)(\d{2})\s*년", text)  # '10월 아니고 11월, 2025년' → 2025
            if y:
                year = int(y.group(1)) if y.group(1) else 2000 + int(y.group(2))
                said = when.parse(text, prev_year=year)  # 답에 날짜·시간까지 다시 말했으면 그 값을 쓴다('2026. 12. 1. 13:00경')
                w = said if said.dates else when.parse(pend["text"], prev_year=year)
                if not w.time_text:  # 시간은 답 → 처음 말한 문장 → 먼저 들은 시간 순서로
                    w.time_text = said.time_text or when.parse(pend["text"], prev_year=year).time_text or pend.get("time")
                items += _when_items(aid, w)
                st.pop("pending", None)
                if not w.time_text:
                    st["pending"] = {"need": "time", "act_id": aid}
                    follow = C.ASK["time"]
        elif pend.get("need") == "time":
            w = when.parse("2000년 1월 1일 " + text)
            if w.time_text:
                items.append(_it(_ap(aid, "time_text"), w.time_text))
                st.pop("pending", None)
        else:
            prev = plan.val(act["fields"], "date_exact") or plan.val(act["fields"], "date_start") if act else None
            w = when.parse(text, prev_year=int(prev[:4]) if prev else None)
            if "year" in w.missing:
                st["pending"] = {"need": "year", "act_id": aid, "text": text}
                if w.time_text:
                    st["pending"]["time"] = w.time_text
                follow = C.ASK["year"]
            elif w.dates:
                items += _when_items(aid, w)
                if not w.time_text:
                    st["pending"] = {"need": "time", "act_id": aid}
                    follow = C.ASK["time"]
                place = _loc(text)
                if place and not plan.rec(act["fields"], "location"):
                    items.append(_it(_ap(aid, "location"), place))
    elif slot == "location":
        if _short_no(text):  # '없어'를 장소 이름으로 적지 않는다(모르는 것으로, 2026-12-06 점검)
            items.append(_it(_ap(aid, "location"), None, "unknown"))
        else:
            items.append(_it(_ap(aid, "location"), clean(re.sub(r"^\s*장소\s*(?:은|는)\s*", "", text))))
    elif slot == "circumstance":
        items.append(_it(_ap(aid, "circumstance"), clean(text)))
        cnt = re.search(r"(한|두|세|네|다섯|\d+)\s*(?:번|회)", text)
        if cnt:
            items.append(_it(_ap(aid, "count_text"), _count(cnt.group(0))))
            if items[0]["value"]:
                items[0]["value"] = clean(re.split(r"[.]\s*", text)[0])
    elif slot == "count":
        items.append(_it(_ap(aid, "count_text"), _count(text)))
    elif slot == "body_part":
        items.append(_it(_ap(aid, "body_part"), clean(re.sub(r"(?:을|를)\s*(?:때렸|맞았|쳤)\S*", "", text))))
    elif slot == "bac":
        m = re.search(r"(\d+(?:\.\d+)?)\s*%?", text)
        if m:
            items.append(_it(_ap(aid, "bac"), m.group(1)))
    elif slot in ("vehicle", "device", "gamble_kind"):
        items.append(_it(_ap(aid, "means"), clean(text)))
    elif slot == "force":
        items.append(_it(_ap(aid, "means"), re.sub(r"\s*(?:으로|로)(?:요)?$", "", clean(text)).strip() or clean(text)))
    elif slot == "leave_time":
        ts = [t for t in (when.parse(x).time_text for x in re.split(r"부터|에서|~|-", text, maxsplit=1)) if t]
        if len(ts) == 2:
            items += [_it(_ap(aid, "leave_from"), ts[0]), _it(_ap(aid, "leave_to"), ts[1])]
        else:
            follow = C.ASK["leave_time"]
    elif slot == "distance":
        d = clean(re.sub(r"(?:쯤|정도|가량)", "", text)).strip()
        items.append(_it(_ap(aid, "distance"), d if "까지" in d or d.startswith("약") else f"약 {d}"))
    elif slot == "classified":
        parts = [clean(p).strip() for p in re.split(r"\s*,\s*", text) if clean(p).strip()]
        grade = next((p for p in parts if "비밀" in p and re.search(r"\d\s*급|대외비", p)), None)
        rest = [p for p in parts if p != grade]
        items.append(_it(_ap(aid, "classified"), f"{rest[0]}({grade})" if grade and rest else (grade or clean(text))))
    elif slot == "amount":
        m = re.search(r"\d[\d,]*\s*(?:만|천|백)?\s*원", text)
        items.append(_it(_ap(aid, "amount"), re.sub(r"(\d)\s*(만|천|백)?\s*원", lambda x: x.group(1) + (x.group(2) or "") + " 원", m.group(0)) if m else clean(text)))
    elif slot == "document":
        items.append(_it(_ap(aid, "document"), clean(text)))
    elif slot == "doc_author":
        items.append(_it(_ap(aid, "doc_author"), clean(text)))
    elif slot == "doc_permission":
        items.append(_it(_ap(aid, "doc_permission"), "허락 없음" if _NEG.search(text) else clean(text)))
    elif slot in ("before_text", "after_text"):
        v = re.sub(r"\s*(?:으로|로)\s*(?:고쳤|바꿨|바꾸었|수정했|고쳐)\S*$", "", text.strip().rstrip(".!~ "))
        v = re.sub(r"\s*(?:이었|였|이에|예)?(?:어요|어|습니다|요)$", "", v).strip(" ‘’'\"")
        items.append(_it(_ap(aid, slot), v))
    elif slot == "used_for":
        if _is_no(text):
            items.append(_it(_ap(aid, "used_for"), None, "explicitly_none"))
        else:
            items.append(_it(_ap(aid, "used_for"), clean(text)))
    elif slot == "number":  # 공식 징계번호(2026-12-05 사용자 요청: 묻고 '아직 없음'을 고를 수 있게)
        nm = _OFFICIAL_NO.search(text)
        if nm:
            items.append(_it("/case/official_number", re.sub(r"\s+", "", nm.group(0))))
        elif re.search(r"아직|없|모르|미정|안\s*받|나중|미부여", text):
            items.append(_it("/case/official_number", None, "unknown"))
        elif re.search(r"\d", text) and len(clean(text)) <= _NUMBER_FREE_MAX:
            # 번호 꼴이 아니어도 숫자가 든 짧은 말은 그대로 받는다. 긴 문장·숫자 없는 말은 번호가 아니다(다른 칸 내용이 번호로 저장되던 것 방지, 2026-12-06)
            items.append(_it("/case/official_number", clean(text)[:50]))
    elif slot == "notice":
        if _is_no(text):  # '통보는 받은 적 없어요' — 부정이면 후보를 쓰지 않는다
            items.append(_it("/case/investigation_notice", None, "explicitly_none"))
        else:
            cands = extractor(text, case, "s01_notice")
    elif slot == "proceed":
        # 전해 들은 말('진행한대요', '진행 안 한대요')도 읽는다: 부정·중지 꼴이면 진행하지 않음, 그 밖에 '진행·계속'을 말했으면 진행(2026-12-06)
        if re.search(r"진행\S*\s*(?:안|않|못)|진행하지\s*(?:않|말)|안\s*[하한할해]|하지\s*(?:않|말)|중지|중단|멈추|보류", text):
            items.append(_it("/case/proceed_decision", "not_proceed"))
        elif re.search(r"진행|계속", text) and not _is_unknown(text) and not I.likely_question(text):
            items.append(_it("/case/proceed_decision", "proceed"))
        w = when.parse(text)
        if w.dates:
            items.append(_it("/case/stop_decision_date", w.dates[0]))
    elif slot == "stop_reason":
        items.append(_it("/case/stop_reason", clean(text)))
    elif slot == "charge":
        got, follow_c = _charge_items(case, act, text, st)
        items += got
        if follow_c:
            follow = follow_c
            st["charge_near"] = {"act": aid, "names": CH.check_said(text, CH.subject_class(case))[1]}
        elif got:
            st.pop("charge_near", None)
    elif slot == "victim_prefs":
        flags.append("victim_prefs")
        v = next(p for p in case["parties"] if plan.val(p["fields"], "relation") == "피해자")
        neg = re.compile(r"원하지\s*않|안\s*원|싫|거부|필요\s*없")
        both = re.search(r"다\s*원|모두\s*원|둘\s*다", text)
        clauses = [c for c in re.split(r"[.,]\s*|(?<=고)\s+|(?<=는데)\s+", text) if c.strip()]  # 부정은 그 말이 있는 마디에만
        cl = next((c for c in clauses if re.search(r"진술(?!\s*(?:서|조서))", c)), None)  # '진술서'·'진술조서'는 서류 이름(2026-12-06)
        if cl:
            items.append(_it(f"/parties/{v['id']}/statement_intent", "no" if re.search(r"안\s*[하한할해했]|하지\s*않|거부|싫", cl) else "yes"))
        for key, word in (("schedule_notice", "일정|개최일시|개최\\s*안내"), ("result_notice", "결과")):
            cl = next((c for c in clauses if re.search(word, c)), None)
            if cl:
                yes = not neg.search(cl) and not re.search(r"신청\S*\s*(?:안|않|없)|안\s*했|하지\s*않", cl)
                items.append(_it(f"/parties/{v['id']}/{key}", "yes" if yes else "no"))
            elif both:
                items.append(_it(f"/parties/{v['id']}/{key}", "yes"))
        if re.search(r"권리\S*\s*(?:를|은|는)?\s*(?:알렸|알려\s*줬|고지|안내했|설명했)|고지했", text):
            items.append(_it(f"/parties/{v['id']}/rights_notified", "yes"))
        elif re.search(r"(?:권리|고지)\S*\s*(?:안|못|아직)", text):
            items.append(_it(f"/parties/{v['id']}/rights_notified", "no"))
        items += _victim_request_items(v, text)
    elif slot == "victim_request":
        flags.append("victim_request")
        v = next(p for p in case["parties"] if plan.val(p["fields"], "relation") == "피해자")
        items += _victim_request_items(v, text)
    elif slot == "materials":
        flags.append("materials")
        if not _short_no(text):
            for i, (n, d) in enumerate(material_entries(text), start=1):
                items.append(_it(f"/materials/+{i}/name", n))
                if d:
                    items.append(_it(f"/materials/+{i}/made_date", d))
    elif slot == "material_dates":
        if _is_unknown(text) or _short_no(text):
            flags.append("material_dates")
        else:
            got, yearless = _material_date_items(plan.undated_statements(case), text)
            items += got
            if yearless and not got:
                flags.append("material_year")
    elif slot == "change":
        if not when.parse(text).dates and re.search(r"변경\s*없|달라진\s*(?:게|점|건)?\s*없|^\s*없|그대로|같아|같습니다|^\s*(?:아니요|아뇨)", text):
            items.append(_it("/case/allegation_change", "none"))
        else:
            items.append(_it("/case/allegation_change", "changed"))
            tch = _time_change(case, text, _nth(text)) if re.search(r"시간|시각|\d\s*:\s*\d{2}|\d\s*시\b|\d\s*시[에경쯤]", text) else []
            repl = [] if tch else _replace_in_acts(case, text, _nth(text))
            items += tch or repl or _place_change(case, text, _nth(text)) or _amount_change(case, text, _nth(text))
            n = _nth(text) or 1
            target = next((a for a in case["acts"] if a["position"] == n), None)
            if target:
                prev = plan.val(target["fields"], "date_exact") or plan.val(target["fields"], "date_start")
                w = when.parse(text, prev_year=int(prev[:4]) if prev else None)
                if len(w.dates) >= 2:
                    keep_time = plan.val(target["fields"], "time_text")
                    items += [i for i in _when_items(target["id"], w) if not i["path"].endswith("time_text")]
                    cnts = list(re.finditer(r"(한|두|세|네|다섯|\d+)\s*(?:번|회)", text))  # '한 번이 아니라 세 번' → 마지막 것
                    items.append(_it(_ap(target["id"], "count_text"), _count(cnts[-1].group(0)) if cnts else f"총 {len(w.dates)}회"))
                    if keep_time:
                        flags.append("more_times")
                        st["more_times_act"] = target["id"]
    elif slot == "more_times":
        flags.append("more_times_done")
        aid2 = st.get("more_times_act")
        a2 = _act(case, aid2)
        w = when.parse("2000년 1월 1일 " + text)
        if a2 and w.time_text and w.time_text != "시간불상":
            first = (plan.val(a2["fields"], "time_text") or "").split(" ·")[0]
            items.append(_it(_ap(aid2, "time_text"), f"{first} · 그 외 {w.time_text}"))
    elif slot == "duty":
        quotes = re.findall(r"[‘'“\"]([^’'”\"]{6,})[’'”\"]", text)
        todo = [a for a in case["acts"] if not plan.rec(a["fields"], "duty_basis")]
        if len(quotes) >= 2 and len(todo) >= 2:
            flags.append("duty_all")
            for a, qt in zip(todo, quotes):
                items.append(_it(_ap(a["id"], "duty_basis"), qt.strip()))
        elif re.fullmatch(r"\s*\d{1,2}\s*(?:번|번째)?\s*(?:이요|요|으로|로)?\s*[.!]?\s*", text):
            follow = C.DUTY_NO_OPTIONS  # 고를 추천 조항이 없는데 번호만 말하면 '1'을 의무 근거로 적지 않는다(2026-12-06 점검)
        else:
            items.append(_it(_ap(aid, "duty_basis"), (quotes[0] if quotes else clean(text)).strip()))
    elif slot == "decision":
        # 담당자 건의(사용자 결정 2026-12-02): 징계의결요구 / 징계의결불요구 / 징계의결불요구(서면경고).
        # 징계권자의 결정은 묻지 않는다(출력한 보고서의 '징계권자의 조치'란에 징계권자가 직접 적음).
        warn = re.search(r"서면\s*경고|경고장|경고(?:로|만|를|도|\))", text)
        # '요구는 하지 않을게요'·'요구까지는 안 하려고요'처럼 '요구' 뒤에 조사가 끼어도 부정이면 불요구(2026-12-06)
        if re.search(r"필요\s*없|불\s*요구|요구\s*(?:까지)?(?:는|를|도)?\s*(?:하지\s*(?:않|말|못)|안\s*하|않)|안\s*하(?:기로|고|겠)|하지\s*않기로", text) or warn:
            items.append(_it("/case/referral_decision", "not_required"))
            neg_warn = re.search(r"경고\S*\s*(?:없이|는\s*(?:안|없|하지)|안|하지\s*않|말고)", text)
            items.append(_it("/case/warning_planned", "yes" if warn and not neg_warn else "no"))  # 세 가지 중 '불요구'만 고르면 경고 없음
        elif re.search(r"요구|넘기기로|올리기로", text):
            items.append(_it("/case/referral_decision", "request"))
    elif slot == "violation":
        # 한 번 받은 답은 '고쳐 달라'는 말이 없으면 지우지 않는다(2026-12-06 사용자 점검: '성폭력' 뒤 남은 질문에 '없어요' →
        # 비위 유형이 빈 값으로 돌아가던 오류). 뒤 답의 '없다'는 '앞 답 말고는 없다'로 읽고, 새 유형은 앞 답에 더한다.
        fix = bool(_VIOLATION_FIX.search(text))
        had_types = plan.rec(cf, "violation_types") and not fix
        old_types = list(plan.val(cf, "violation_types") or []) if had_types else []
        types = _violation_types(text)
        if not had_types:
            items.append(_it("/case/violation_types", types))
        elif [t for t in types if t not in old_types]:
            items.append(_it("/case/violation_types", old_types + [t for t in types if t not in old_types]))
        had_crim = plan.rec(cf, "criminal_status") and not fix
        old_crim = plan.val(cf, "criminal_status") if had_crim else None
        crim = None
        if re.search(r"형사|변상|벌금|처벌", text):
            crim = "없음" if re.search(r"(?:형사|변상|처벌)\S*\s*(?:도|은|는)?\s*없", text) else formal(text)
        elif _NO.search(text) and not had_crim:
            crim = "없음"
        if crim and not (had_crim and (crim == "없음" or crim == old_crim)):
            items.append(_it("/case/criminal_status", crim if not had_crim or old_crim == "없음" else f"{old_crim} {crim}"))
    elif slot == "execution":
        if _short_no(text) or (_is_no(text) and not re.search(r"\d|휴가|전역|파견|교육|입원|출장|훈련", text)):
            items.append(_it("/case/execution_check", "ok"))
        else:
            items.append(_it("/case/execution_check", "issue"))
            items.append(_it("/case/leave_note" if "휴가" in text and not re.search(r"전역|파견|교육|입원|출장|훈련", text) else "/case/schedule_note", formal(text)))
    elif slot == "confirm_snapshot":
        flags.append("confirm_snapshot")
        # '확정하지 말아 주세요'는 확정 아님. '확정'이라고 말했으면 다른 부정어('다른 내용은 없어요')가 섞여도 확정한다(2026-12-03 사용자 점검)
        if _SNAP_NO.search(text) or (_is_no(text) and "확정" not in text and not _YES.search(text)):
            pass
        elif "확정" in text or _YES.search(text):
            st["do_snapshot"] = True
    elif slot == "not_required_reason":
        items.append(_it("/case/not_required_reason", formal(text)))
    elif slot == "warning":
        items.append(_it("/case/warning_planned", "no" if _is_no(text) else "yes"))
    elif slot == "subject_duty":
        items.append(_it("/case/subject_duty", clean(text)))
    elif slot == "future_attitude":
        items.append(_it("/case/future_attitude", None, "explicitly_none") if _short_no(text) else _it("/case/future_attitude", formal(text)))
    return items, cands, follow, flags


_DOC = r"(?:진술서|자술서|확인서|경위서|진술조서)"
_SUR = "[" + "".join(sorted(plan._SURNAMES)) + "]"
_BARE_NAME = _SUR + r"[가-힣]{2}"  # 직함 없이 이름만('이서현'). 흔한 3글자 이름만 사람으로 본다.
_PERSON_ONLY = re.compile(r"^(?:[가-힣]{2,4}\s?(?:" + plan._TITLE_ALT + r")|(?:" + plan._TITLE_ALT
                          + r")\s?[가-힣]{2,4}|(?:피해자|목격자|참고인|관련자)\s?[A-Z갑을병정]|" + _BARE_NAME + r")$")
_PERSON_TOKEN = (r"(?:(?:" + plan._TITLE_ALT + r")\s?)?" + _SUR + r"[가-힣]{1,3}?(?:\s?(?:" + plan._TITLE_ALT + r"))?")


_COUNT_WORD = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6}
_TRAIL_COUNT = re.compile(r"\s*(총\s*|모두\s*)?(\d+|" + "|".join(_COUNT_WORD) + r")\s*(?:개|건|가지|종)\s*(?:이에요|예요|입니다|이요|요|임)?\s*[.!]?\s*$")


def _josa_ok(syl: str, j: str) -> bool:
    """'과'는 받침 뒤, '와'는 받침 없는 말 뒤에 오는 이음말이다('인사과 이지현'의 '과'는 이음말이 아님)."""
    if j == "하고":
        return True
    has = (ord(syl) - 0xAC00) % 28 != 0
    return (j == "과") == has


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
    # 서류 이름 뒤의 이음말('진술서랑 …', '진술서와 …', '진술서하고 …')은 자료를 나누는 말이다
    body = re.sub(r"(" + _DOC + r")(?:이랑|랑|과|와|하고)\s+", r"\1, ", body)
    body = re.sub(r"(?<=[" + "".join(sorted({t[-1] for t in plan._TITLES})) + r")>〉》])\s*(?:과|와|하고)\s+", ", ", body)
    # '이서현과 이지현의 진술서' — 직함 없는 이름끼리 이은 말도 사람마다 나눈다(2026-12-04 사용자 점검).
    body = re.sub(r"(?<![가-힣])(" + _PERSON_TOKEN + r")(과|와|하고)\s+(?=" + _PERSON_TOKEN + r"(?:\s|의|,|$))",
                  lambda m: m.group(1) + (", " if _josa_ok(m.group(1)[-1], m.group(2)) else m.group(2) + " "), body)
    body = re.sub(r"([가-힣])(과|와|하고)\s+(?=" + _PERSON_TOKEN + r"\s?의?\s?" + _DOC + r")",
                  lambda m: m.group(1) + (", " if _josa_ok(m.group(1), m.group(2)) else m.group(2) + " "), body)
    segs = [x for x in re.split(r",|·|\s그리고\s|\s및\s", body) if x.strip()]
    out: list[tuple[str, str | None]] = []
    for seg in segs:
        date = None
        for h in X.find_dates(seg, known_only=False):
            if h.value:
                date = h.value
            seg = seg[:h.start] + " " * (h.end - h.start) + seg[h.end:]
        seg = re.sub(r"\(\s*\)|작성(?:일)?|에\s*(?:쓴|작성한|받은)", " ", seg)
        name = clean(re.sub(r"\s+", " ", seg))
        # '한정훈 주무관의 진술서' → '한정훈 주무관 진술서'. 직함 없는 이름은 '이서현의 진술서'로(2026-12-04 사용자 예시).
        name = re.sub(r"\s*의\s*(" + _DOC + r")$", r" \1", name)
        name = re.sub(r"^(" + _BARE_NAME + r") (" + _DOC + r")$", r"\1의 \2", name)
        if name:
            out.append((name, date))
    # 마지막 자료의 서류 이름을 앞의 '사람만 적은' 자료에 나눠 붙인다.
    if out:
        m = re.search(r"\s(" + _DOC + r")$", out[-1][0])
        if m:
            doc = m.group(1)
            out = [((n + ("의 " if re.fullmatch(_BARE_NAME, n) else " ") + doc) if _PERSON_ONLY.match(n) else n, d) for n, d in out]
    return out


_ALL_SAME = re.compile(r"모두|둘\s*다|셋\s*다|전부|다\s*같|같은\s*날|동일|각각|(?<![가-힣])다(?=\s|$)")


def _material_date_items(undated: list[dict], text: str) -> tuple[list[dict], bool]:
    """'강한솔 소령은 2026년 11월 5일, 한정훈 주무관은 2026년 11월 6일' → 이름이 앞에 나온 자료에, 없으면 순서대로."""
    hits = X.find_dates(text, known_only=False)
    yearless = any(h.value is None for h in hits)
    items, used, prev = [], set(), 0
    for h in hits:
        if not h.value:
            prev = h.end
            continue
        before = text[prev:h.start]
        prev = h.end
        named = []
        for m in undated:
            who = re.sub(r"(?:의)?\s*" + _DOC + r"$", "", plan.val(m["fields"], "name") or "")
            if m["id"] not in used and who and (who in before or who.split()[0] in before):
                named.append(m)
        if len(hits) == 1 and _ALL_SAME.search(text):
            # '손희진, 정민영 모두 2026. 12. 2.'·'둘 다 같은 날' — 날짜 하나를 말한 모든 자료에(없으면 남은 진술서 모두에)(2026-12-05 사용자 점검)
            named = named if len(named) >= 2 else [m for m in undated if m["id"] not in used]
        elif not named:
            first = next((m for m in undated if m["id"] not in used), None)
            named = [first] if first else []
        elif len(hits) > 1:
            named = named[:1]  # 날짜가 여럿이면 날짜마다 앞에 나온 이름 하나씩
        if not named:
            break
        for target in named:
            used.add(target["id"])
            items.append(_it(f"/materials/{target['id']}/made_date", h.value))
    return items, yearless


def _count(t: str) -> str:
    m = re.search(r"(한|두|세|네|다섯|\d+)\s*(?:번|회)", t)
    if not m:
        return clean(t)
    n = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5}.get(m.group(1)) or int(m.group(1))
    return "1회" if n == 1 else f"총 {n}회"


_VT = {"sexual_violence": r"성폭력", "harassment": r"성희롱|성매매", "drunk_driving": r"음주\s*운전|음주\s*측정",
       "neglect": r"직무\s*태만|부작위", "abuse_of_power": r"갑질|부당한\s*행위", "coverup": r"은폐", "hiring": r"채용",
       "solicitation": r"부정\s*청탁", "secret_misuse": r"비밀|미공개", "property_registration": r"재산\s*등록"}


_VIOLATION_FIX = re.compile(r"바꿔|고쳐|고칠|수정|정정|아니라|아니고|잘못|빼\s*(?:줘|주세요)|지워|삭제|취소")
VT_LABEL = {"sexual_violence": "성폭력", "harassment": "성희롱", "drunk_driving": "음주운전", "neglect": "직무태만",
            "abuse_of_power": "갑질", "coverup": "은폐", "hiring": "채용비리", "solicitation": "부정청탁",
            "secret_misuse": "비밀 이용", "property_registration": "재산등록"}


def _violation_types(text: str) -> list[str]:
    if re.search(r"해당\S*\s*(?:거|게|것)?\s*없|모두\s*아니|없어요", text) and not re.search(r"성폭력|성희롱|음주|태만|갑질|은폐|채용|청탁|비밀|재산", text.split("없")[0]):
        return []
    return [k for k, p in _VT.items() if re.search(p, text) and not re.search(r"(?:" + p + r")\S*\s*(?:은|는)?\s*(?:아니|없)", text)]


_BARE_NUM = re.compile(r"\s*(?:추천\s*)?([①②③]|\d)\s*(?:번)?\s*(?:이요|요|으로|로)?\s*(?:해\s*줘|할게요|해\s*주세요)?[\s.!~]*")


def _charge_items(case: dict, act: dict, text: str, st: dict | None = None) -> tuple[list[dict], str | None]:
    """번호로 고르거나 공식 건명을 말하면 넣는다. 별표 7·8에 없는 건명은 넣지 않고 가까운 공식 건명을 묻는다(2026-12-04)."""
    out = []
    cls = CH.subject_class(case)
    near = (st or {}).get("charge_near") or {}
    m = re.search(r"^\s*([①②③]|\d)\s*번", text) or _BARE_NUM.fullmatch(text)
    if m and act and near.get("act") == act["id"] and 1 <= _ORD[m.group(1)] <= len(near.get("names") or []):
        (st or {}).pop("charge_near", None)  # 방금 안내한 공식 건명 후보에서 고름
        return [_it(_ap(act["id"], "charge_category"), near["names"][_ORD[m.group(1)] - 1])], None
    pairs = re.findall(r"(첫|두|세|네|다섯)\s*번째\S*\s*(?:는|도|은)?\s*([①②③]|\d)\s*번?", text)
    targets = [(next(a for a in case["acts"] if a["position"] == _ORD[o]), _ORD[c]) for o, c in pairs
               if any(a["position"] == _ORD[o] for a in case["acts"])]
    if not targets:
        m = re.search(r"([①②③]|\d)\s*번", text) or _BARE_NUM.fullmatch(text)  # 숫자만 말해도('1') 고른다(2026-12-05 사용자 점검)
        if m:
            targets = [(act, _ORD[m.group(1)])]
    for a, idx in targets:
        recs = CH.recommend(a, cls, plan.val(a["fields"], "duty_basis"))  # 화면에 보인 순서와 같게
        if 1 <= idx <= len(recs):
            out.append(_it(_ap(a["id"], "charge_category"), recs[idx - 1]["category"]))
    if out:
        return out, None
    hit, near = CH.check_said(text, cls)
    if hit:
        return [_it(_ap(act["id"], "charge_category"), hit)], None
    said = CH.said_category(text)
    if said:
        table = {"officer": "별표 7", "enlisted": "별표 8"}.get(cls or "", "별표 7·8")
        lead = C.CHARGE_NOT_OFFICIAL.format(said=said, table=table)
        return [], lead + (C.CHARGE_NEAREST.format(options=" / ".join(f"{i}. {n}" for i, n in enumerate(near, start=1))) if near else C.CHARGE_PICK)
    return [], None


def _unknown_items(q: plan.Question, case: dict) -> tuple[list[dict], list[str]]:
    a = q.act_id
    simple = {"service_number": "/subject/service_number", "position": "/subject/position", "at_act": "/subject/unit_at_act",
              "notice": "/case/investigation_notice", "proceed": "/case/proceed_decision", "stop_reason": "/case/stop_reason",
              "change": "/case/allegation_change", "decision": "/case/referral_decision",
              "not_required_reason": "/case/not_required_reason", "warning": "/case/warning_planned",
              "subject_duty": "/case/subject_duty", "execution": "/case/execution_check", "future_attitude": "/case/future_attitude",
              "referral_date": "/case/referral_date", "directions": "/case/hearing_directions", "notice_special": "/case/notice_special",
              "committee": "/case/committee_name", "number": "/case/official_number"}
    act_keys = {"specific": "specific", "target": "target", "location": "location", "circumstance": "circumstance",
                "count": "count_text", "charge": "charge_category", "duty": "duty_basis",
                "body_part": "body_part", "bac": "bac", "vehicle": "means", "device": "means", "force": "means",
                "gamble_kind": "means", "leave_time": "leave_from", "distance": "distance", "classified": "classified",
                "amount": "amount", "document": "document", "used_for": "used_for", "doc_author": "doc_author",
                "doc_permission": "doc_permission", "before_text": "before_text", "after_text": "after_text"}
    if q.slot in simple:
        return [_it(simple[q.slot], None, "unknown")], []
    if q.slot == "subject":  # 일부만 들은 뒤 '모름' — 남은 항목만 모름으로
        return [_it(f"/subject/{k}", None, "unknown") for k in ("unit", "rank", "name") if not plan.rec(case["subject"], k)], []
    if q.slot == "body_part" and a:  # 사용자 결정(2026-12-01): 신체 부위를 모르면 '신체 불상 부위'(문장 흐름을 고려한 표기)
        return [_it(_ap(a, "body_part"), "신체 불상 부위")], []
    if q.slot in act_keys and a:
        return [_it(_ap(a, act_keys[q.slot]), None, "unknown")], []
    if q.slot == "when" and a:
        return [_it(_ap(a, "date_mode"), "unknown")], []
    if q.slot == "violation":
        return [_it("/case/violation_types", None, "unknown"), _it("/case/criminal_status", None, "unknown")], []
    return [], {"victim_prefs": ["victim_prefs"], "materials": ["materials"], "more_times": ["more_times_done"],
                "confirm_snapshot": ["confirm_snapshot"]}.get(q.slot, [])


# ---------- 메시지 ----------
def _duty_options(db, case, act_id) -> list[dict]:
    from . import duty as DU  # noqa: PLC0415
    a = _act(case, act_id)
    if not a:
        return []
    f = a["fields"]
    return DU.recommend(db, plan.val(f, "charge_category"), plan.val(f, "date_exact") or plan.val(f, "date_start"),
                       plan.val(f, "specific") or plan.val(f, "content"))


_PICK = re.compile(r"^\s*(?:추천\s*)?([①②③④]|\d)\s*(?:번|안)?(?:[\s,.]|으로|로|이요|요|$)")


def _cite_duty_items(db, case, items: list[dict]) -> list[dict]:
    """의무 근거로 조문 번호만 들어가면('법 제25조', '제27조 제1항 제1호') 어느 경로로 저장하든 조문 원문 문장으로 바꾼다(2026-12-06).
    법 이름이 없으면 군인복무기본법 조문으로 읽는다. 문장을 직접 적었거나 다른 법령이면 그대로 둔다."""
    out = []
    for it in items:
        m = re.fullmatch(r"/acts/([^/]+)/duty_basis", it.get("path") or "")
        v = it.get("value")
        if m and isinstance(v, str) and it.get("knowledge_state", "known") == "known":
            sent = _duty_cited(db, case, m.group(1), v) if not m.group(1).startswith("+") else None
            if sent:
                it = {**it, "value": sent}
        out.append(it)
    return out


def _duty_cited(db, case, act_id, text: str) -> str | None:
    from . import duty as DU  # noqa: PLC0415
    a = _act(case, act_id)
    day = (plan.val(a["fields"], "date_exact") or plan.val(a["fields"], "date_start")) if a else None
    return DU.from_citation(db, text, day)


def _duty_choices(db, case, act_id, text: str) -> list[dict] | None:
    from . import duty as DU  # noqa: PLC0415
    a = _act(case, act_id)
    day = (plan.val(a["fields"], "date_exact") or plan.val(a["fields"], "date_start")) if a else None
    return DU.citation_choices(db, text, day)


_ITEM_PICK = re.compile(r"^\s*(?:제\s*)?(\d+)\s*(?:호|번|항)?(?:[\s,.]|으로|로|이요|요|$)")


def _duty_pick(db, case, act_id, text: str) -> str | None:
    """'네/그대로' → 추천 1번, '2번으로 할게요' → 2번. 문장을 직접 말하면 None(그 문장을 그대로 씀)."""
    recs = _duty_options(db, case, act_id) if act_id else []
    if not recs:
        return None
    m = _PICK.match(text)
    if m:
        idx = _ORD.get(m.group(1), 0)
        return recs[idx - 1]["text"] if 1 <= idx <= len(recs) else None
    return recs[0]["text"] if _ACCEPT.match(text) else None


def _question_msg(db, case, step, q: plan.Question, rid, lead: str = "") -> dict:
    payload = {"slot": q.slot, "text": lead + q.text, "why": q.why, "act_id": q.act_id, "example": C.EXAMPLE.get(q.slot, "")}
    if q.slot == "duty" and q.act_id:  # 군인복무기본법 의무 조문 원문으로 만든 후보(번호로 고름, 2026-12-03 사용자 요청)
        recs = _duty_options(db, case, q.act_id)
        if recs:
            listing = " / ".join(f"{i}. {r['label']} — {r['reason']}" for i, r in enumerate(recs, start=1))
            # 여러 일이면 어떤 일의 의무 조항인지 앞머리('첫 번째 일(12. 1. 오후 3시경 행정반에서 발생)에 대해 여쭤볼게요.')를 남긴다
            head = q.text.split("여쭤볼게요. ")[0] + "여쭤볼게요. " if "여쭤볼게요. " in q.text else ""
            payload["text"] = lead + head + C.DUTY_RECOMMEND.format(options=listing, text=recs[0]["text"])
            payload["suggestion"] = recs[0]["text"]
            payload["duty_options"] = recs
            from ..retrieval import knowledge  # noqa: PLC0415
            payload["sources"] = knowledge.get_articles(db, list(dict.fromkeys(i for r in recs for i in r["articles"])))
            from . import duty as DU  # noqa: PLC0415
            a = _act(case, q.act_id)
            day = (plan.val(a["fields"], "date_exact") or plan.val(a["fields"], "date_start")) if a else None
            shown = {s_["id"] for s_ in payload["sources"]}
            arts = [x for x in DU.reference_articles(db, day) if x["id"] not in shown]  # 추천 밖의 의무 규정도 눌러 볼 수 있게(2026-12-06)
            if arts:
                payload["refs"] = arts
                allr = DU.reference_articles(db, day)
                payload["text"] += " " + C.DUTY_MORE.format(first=allr[0]["title"], last=allr[-1]["title"], last_loc=allr[-1]["article_locator"])
        else:  # 맞는 조문을 찾지 못하면 의무 규정 전체(제20조~전쟁법 준수의 의무)를 눌러 볼 수 있게 붙인다(2026-12-05 사용자 요청)
            from . import duty as DU  # noqa: PLC0415
            a = _act(case, q.act_id)
            day = (plan.val(a["fields"], "date_exact") or plan.val(a["fields"], "date_start")) if a else None
            arts = DU.reference_articles(db, day)
            if arts:
                payload["refs"] = arts
                payload["text"] += " " + C.DUTY_REFERENCE.format(first=arts[0]["title"], last=arts[-1]["title"], last_loc=arts[-1]["article_locator"])
    if q.slot == "charge" and q.act_id:
        a = _act(case, q.act_id)
        recs = CH.recommend(a, CH.subject_class(case), plan.val(a["fields"], "duty_basis") if a else None)
        payload["recommendations"] = recs
        payload["text"] += " " + " / ".join(f"{i}. {r['category']} — {r['reason']}" for i, r in enumerate(recs, start=1))
        if recs and recs[0].get("warning"):
            payload["warning"] = recs[0]["warning"]
    return _msg(db, case, step, "assistant", "question", payload, rid)


_WORD = {"unknown": "모름", "exact": "하루", "range": "기간", "free_text": "원문 그대로", "yes": "예", "no": "아니요", "none": "없음",
         "changed": "바뀜", "request": "징계의결요구", "not_required": "징계의결불요구", "not_proceed": "진행하지 않음", "proceed": "진행",
         "exists": "있음", "ok": "이상 없음", "issue": "확인할 사정 있음", "delivered": "교부함", "not_yet": "아직 교부 안 함", "undeliverable": "교부하지 못함"}


_HIDE = ("/title", "/linked_act_ids", "/date_mode", "/late_arrival")


def _with_ro(word: str) -> str:
    return A_.josa(word, "으로/로")


_ORD_WORD = ("첫 번째", "두 번째", "세 번째", "네 번째", "다섯 번째", "여섯 번째", "일곱 번째", "여덟 번째", "아홉 번째", "열 번째")


def _ack(changes: list[dict], fixed: list[dict], st: dict) -> str:
    """값을 담은 자연스러운 맞장구. 고친 경우는 무엇이 무엇으로 바뀌었는지 말한다."""
    if fixed:
        return C.ACK_FIX.format(items=", ".join(f"{c['label']} {_show(c['old'])} → {_show(c['new'])}" for c in fixed))
    vis = [c for c in changes if not c["path"].endswith(_HIDE)]
    grouped, vis = _group_ack(vis)
    acts_said = [c for c in vis if c["path"].endswith(("/content", "/specific")) and c["new"] != "모름"]
    lead = C.ACK_ACT if acts_said else ""
    vis = [c for c in vis if c not in acts_said]
    unknown = [c for c in vis if c["new"] == "모름"]
    known = [c for c in vis if c["new"] != "모름"]
    parts = []
    if known:
        # 여러 일을 한 번에 말했으면 어느 일의 값인지 붙인다('첫 번째 일 날짜 원문은 12. 1., 두 번째 일 날짜 원문은 12. 3.', 2026-12-05)
        keys = list(dict.fromkeys(m.group(1) for c in known for m in [re.match(r"/acts/([^/]+)/", c["path"])] if m))
        nth = {k: f"{_ORD_WORD[i]} 일 " for i, k in enumerate(keys)} if len(keys) > 1 else {}
        bits = [f"{nth.get((re.match(r'/acts/([^/]+)/', c['path']) or [None, None])[1], '')}{A_.josa(c['label'], '은/는')} {_show(_ack_value(c))}"
                for c in known]
        bits[-1] = _with_ro(bits[-1])
        n = st.get("ack_n", 0)
        st["ack_n"] = n + 1
        parts.append(C.ACKS[n % len(C.ACKS)].format(items=", ".join(bits)))
    if unknown:
        lab = "·".join(c["label"] for c in unknown)
        parts.append(C.ACK_UNKNOWN.format(label=lab, eun=A_.josa(lab, "은/는")[len(lab):]))
    if grouped:  # 표결·위원은 사람(의견)별로 묶어 한 문장으로
        parts.insert(0, " ".join(grouped))
    return " ".join(([lead] if lead else []) + parts) or C.APPLIED.format(items="")


def _group_ack(vis: list[dict]) -> tuple[list[str], list[dict]]:
    """6단계 표결·위원 명단: 칸 이름을 나열하지 않고 '근신 10일 3표, 견책 1표'처럼 묶는다. (문장들, 나머지 변경)"""
    ents: dict[str, dict[str, dict]] = {}
    rest = []
    for c in vis:
        m = re.match(r"^/(votes|members)/([^/]+)/(\w+)$", c["path"])
        if m and c["new"] not in (None, "모름"):
            ents.setdefault(f"{m.group(1)}/{m.group(2)}", {})[m.group(3)] = c
        else:
            rest.append(c)
    votes, members = [], []
    attrs: dict[str, dict[str, int]] = {}  # 위원 한 칸만 바뀐 경우(성별·제척 등): '위원 성별은 남 4명, 여 1명으로'
    for key, f in ents.items():
        v = {k: str(c["new"]) for k, c in f.items()}
        if key.startswith("members/") and not ({"role", "position", "rank"} & set(v)):
            for k, c in f.items():
                cnt = attrs.setdefault(c["label"], {})
                cnt[str(c["new"])] = cnt.get(str(c["new"]), 0) + 1
            continue
        if key.startswith("votes/"):
            votes.append(" ".join(x for x in (v.get("disposition"), v.get("period")) if x) + (f" {v['count']}표" if v.get("count") else ""))
        else:
            who = " ".join(x for x in (v.get("role"), v.get("position"), v.get("rank")) if x)
            if v.get("attendance") == "불참":
                who += "(불참)"
            if who:
                members.append(who)
    out = []
    if votes:
        out.append(C.ACK_VOTES.format(items=", ".join(votes)))
    if members:
        out.append(C.ACK_MEMBERS.format(n=len(members), items=", ".join(members)))
    for lab, cnt in attrs.items():
        items = f"모두 {next(iter(cnt))}" if len(cnt) == 1 else ", ".join(f"{v} {n}명" for v, n in cnt.items())
        out.append(C.ACK_MEMBER_ATTR.format(label=A_.josa(lab, "은/는"), items=_with_ro(items)))
    return out, rest


def _preview(case: dict, changes: list[dict]) -> str | None:
    """행위 사실이 바뀌었으면 그 행위의 혐의사실 문장을 미리 보여 준다(기재례 문체)."""
    ids = {c["path"].split("/")[2] for c in changes if c["path"].startswith("/acts/")}
    act = next((a for a in case["acts"] if a["id"] in ids), None)
    if not act:
        return None
    lines = A_.compose_act(case, act).split("\n")
    return next((x for x in lines if x.startswith(("징계혐의자는", "그럼에도"))), None)


def _ack_value(c: dict):
    """반영 알림에 보일 값. 경위·이유는 혐의사실에 쓰는 기재례 문체로 보인다(2026-12-06: '…하려고 했어로' 대신 '…위해서로')."""
    if c["path"].endswith("/circumstance") and isinstance(c["new"], str):
        from . import style as _st  # noqa: PLC0415
        return _st.motive(c["new"]) or c["new"]
    return c["new"]


def _show(v) -> str:
    if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
        return A_.fmt_date(v)  # 반영 확인에는 '2026. 11. 3.'처럼
    if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}", v):
        return f"{A_.fmt_date(v[:10])} {v[11:]}"
    if isinstance(v, list):
        return ", ".join(map(str, v)) or "해당 없음"
    return _WORD.get(str(v), str(v))


def _advice_msgs(db, case, step, slot, st, rid, only_any: bool = False) -> list[dict]:
    from ..retrieval import knowledge  # noqa: PLC0415
    from ..services import advice  # noqa: PLC0415
    gi = _LEGACY.get(slot) or _ADVICE_ONLY.get(slot)
    shown = set(st.get("shown", []))
    out = []
    pool = advice.for_step(case, step)
    if step == 6 and gi in ("s06_members", "s06_gender"):  # 5단계를 건너뛰어 6단계에서 위원을 물을 때도 위원 구성 조언(5단계)을 함께
        pool = pool + advice.for_step(case, 5)
    for a in pool:
        # guide_item '*': 조건이 맞게 되는 첫 순간에 한 번(예: 성폭력 건명을 정한 뒤 피해자 권리 안내, 2026-12-06)
        if (a["guide_item"] == "*" or (a["guide_item"] == gi and not only_any)) and a["id"] not in shown:
            shown.add(a["id"])
            out.append(_msg(db, case, step, "assistant", "advice", {
                "title": a["title"], "text": a["text"], "level": a["level"],
                "sources": knowledge.get_articles(db, a["source_ids"])}, rid))
    st["shown"] = sorted(shown)
    return out


def _step_done(db, case, step, rid) -> dict:
    from ..services import procedure  # noqa: PLC0415
    b = procedure.briefing(case, step)
    todo = [t["text"] for t in b["tasks"] if t["status"] in ("info", "todo")]
    missing = []
    for k, spec in F.FIELDS.items():
        scope, key = k.split("/")
        if spec.step != step:
            continue
        if scope == "subject" and (case["subject"].get(key) or {}).get("knowledge_state") == "unknown":
            missing.append(spec.label)
        elif scope == "case" and (case["case_fields"].get(key) or {}).get("knowledge_state") == "unknown":
            missing.append(spec.label)
        elif scope == "act":
            for a in case["acts"]:
                if (a["fields"].get(key) or {}).get("knowledge_state") == "unknown":
                    missing.append(f"{a['position']}번째 일의 {spec.label}")
    text = C.STEP_DONE.format(step=step)
    return _msg(db, case, step, "assistant", "step_done", {"text": text, "summary": b["purpose"], "todo": todo, "missing": missing}, rid)


_ISO_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_CLOCK = re.compile(r"(\d{1,2}):(\d{2})")


def _dot_date(d: str) -> str:
    y, m, dd = d.split("-")
    return f"{y}. {int(m)}. {int(dd)}."


def _act_day(a: dict) -> str | None:
    """행위의 확인된 일자(YYYY-MM-DD). 기간은 시작일. 일자 모드가 정확한 날·기간이 아니거나 값이 확인되지 않았으면 None."""
    f = a["fields"]
    mode = plan.val(f, "date_mode")
    d = plan.val(f, "date_exact") if mode == "exact" else plan.val(f, "date_start") if mode == "range" else None
    return d[:10] if isinstance(d, str) and _ISO_DAY.match(d) else None


def _act_hm(a: dict) -> str | None:
    m = _CLOCK.search(plan.val(a["fields"], "time_text") or "")
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def sort_acts_by_date(db, case: dict) -> list[dict] | None:
    """1단계 마무리 전: 행위 일자가 모두 확인되면 먼저 일어난 일부터 1, 2, 3항이 되도록 순서(position)를 바꾼다(2026-12-05 사용자 요청).
    하나라도 일자를 모르면 말한 순서를 그대로 둔다(짐작하지 않음). 같은 날은 모두 시각이 있을 때만 시각으로, 아니면 말한 순서.
    순서가 바뀌면 바뀐 순서의 행위 목록을, 아니면 None."""
    acts = case["acts"]
    days = [_act_day(a) for a in acts]
    if len(acts) < 2 or any(d is None for d in days):
        return None
    hms = [_act_hm(a) for a in acts]
    timed = {d for d in set(days) if all(h for x, h in zip(days, hms) if x == d)}
    order = sorted(range(len(acts)), key=lambda i: (days[i], hms[i] if days[i] in timed else ""))
    if order == list(range(len(acts))):
        return None
    slots = [a["position"] for a in acts]  # 지금 쓰는 번호 자리를 그대로 나눠 가진다(보관된 일의 번호는 건드리지 않음)
    with db.tx():
        case_svc.assert_revision(db, case["id"], case["revision"])
        for slot, i in zip(slots, order):
            db.x("UPDATE case_entities SET position = ? WHERE id = ? AND case_id = ?", (slot, acts[i]["id"], case["id"]))
        case_svc.bump_revision(db, case["id"])
        case_svc._mark_documents_review(db, case["id"])  # noqa: SLF001
    return [acts[i] for i in order]


def _finish(db, case, step, rid) -> list[dict]:
    """단계 마무리. 10단계는 종결(보관)을 버튼으로 하도록 안내한다(대본 5~10 §7 마무리, 종결은 말로 실행하지 않음).
    1단계는 마무리 안내 전에 행위를 일자 순으로 다시 번호 매긴다(sort_acts_by_date)."""
    out = []
    if step == 1:
        moved = sort_acts_by_date(db, case)
        if moved:
            case = _fresh(db, case["id"])
            order = ", ".join(f"{n}항 {_dot_date(_act_day(a))}" for n, a in enumerate(moved, 1))
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.ACTS_SORTED.format(order=order)}, rid))
    out.append(_step_done(db, case, step, rid))
    if step == 10 and case.get("lifecycle", "active") == "active":
        out.append(_msg(db, case, step, "assistant", "notice", {"text": C.CLOSE_BY_BUTTON}, rid))
    return out


def _show_disp(d: str, p: str | None) -> str:
    return d + (f" {p}" if p else "")


def _tally_proposal(db, case, step, st, rid) -> list[dict]:
    """표결(의견별 표 수)에서 제14조제3항 방식으로 합의된 의견을 계산해 제안한다(사용자 결정 2026-12-02).
    법무 검토 전 규칙이므로 값을 쓰지 않고 '맞나요?'로 확인받는다(확인하거나 사용자가 말한 값만 의결 결과에 들어감).
    계산할 수 없으면(표 수 빠짐·과반수에 이르지 못함) 제안 없이 의결 결과를 묻는다."""
    from ..retrieval import knowledge  # noqa: PLC0415
    from ..services import committee  # noqa: PLC0415
    st.pop("proposal", None)
    try:
        calc = committee.calculate(db, case["id"])
    except ApiError:
        return []
    r = calc.get("result")
    if not r:
        return [_msg(db, case, step, "assistant", "notice", {"text": C.TALLY_NONE, "warnings": calc.get("warnings", [])}, rid)]
    order = " → ".join(f"{_show_disp(x['disposition'], x['period'])} {x['count']}표(누적 {x['cumulative']}표)" for x in calc["table"])
    warnings = list(calc.get("warnings", []))
    ab = st.pop("abstain", 0)
    if ab:  # 기권은 어느 의견에도 더하지 않고 출석위원 수(과반수 기준)에만 들어간다(2026-12-06 사용자 점검)
        order += f", 기권 {ab}표"
        if sum(x["count"] for x in calc["table"]) + ab == calc["base"]:
            warnings = [w for w in warnings if not w.startswith("표 수 합계(")]
    base = C.TALLY_BASE_PRESENT.format(n=calc["base"]) if not any("출석위원을 입력하지 않아" in w for w in calc["warnings"]) \
        else C.TALLY_BASE_VOTES.format(n=calc["base"])
    st["proposal"] = {"disposition": r["disposition"], "period": r.get("period")}
    return [_msg(db, case, step, "assistant", "notice", {
        "text": C.TALLY_PROPOSE.format(order=order, base=base, majority=calc["majority"], result=_show_disp(r["disposition"], r.get("period"))),
        "warnings": warnings, "sources": knowledge.get_articles(db, committee.SOURCE_IDS)}, rid)]


def _tally_diff(db, case, step, rid) -> list[dict]:
    from ..services import committee  # noqa: PLC0415
    dec, per = plan.val(case["case_fields"], "decision_disposition"), plan.val(case["case_fields"], "decision_period")
    if not dec:
        return []
    try:
        r = committee.calculate(db, case["id"]).get("result")
    except ApiError:
        return []
    if not r or (r["disposition"], r.get("period") or None) == (dec, per or None):
        return []
    show = lambda d, p: d + (f" {p}" if p else "")  # noqa: E731
    return [_msg(db, case, step, "assistant", "notice",
                 {"level": "warning", "text": C.TALLY_DIFF.format(said=show(dec, per), calc=show(r["disposition"], r.get("period")))}, rid)]


# ---------- 공개 함수 ----------
def start_step(db: Database, case: dict, step: int, rid) -> list[dict]:
    from ..services import procedure  # noqa: PLC0415
    st = _state(db, case["id"], step)
    if st.get("started"):
        # 이미 시작한 5단계라도 예전 규칙으로 자동으로 만든 위원회 이름('참모차 징계위원회')은 부대 정보 기준으로 고친다(2026-12-06)
        cf0 = case["case_fields"]
        fixable = step == 5 and plan.rec(cf0, "committee_name") and plan.rec(cf0, "authority_title")
        last = db.q1("SELECT id FROM chat_messages WHERE case_id = ? AND step = ? ORDER BY rowid DESC LIMIT 1", (case["id"], step)) if fixable else None
        fix = _prefill_from_settings(db, case, step, last["id"], rid) if last else None
        return [fix] if fix else []
    st["started"] = True
    b = procedure.briefing(case, step)
    out = [_msg(db, case, step, "assistant", "intro", {
        "text": C.INTRO[step], "tasks_head": C.TASKS_HEAD, "tasks": [t["text"] for t in b["tasks"]], "note": C.DOC_NOTE}, rid)]
    pre = _prefill_from_settings(db, case, step, out[0]["id"], rid)
    if pre:
        out.append(pre)
        case = _fresh(db, case["id"])
    auto, case = _auto_surcharge(db, case, step, rid, out[0]["id"])
    out += auto
    q = plan.next_question(case, step, st)
    if q:
        if q.act_id:
            st["asked_acts"] = sorted(set(st.get("asked_acts", [])) | {q.act_id})
        out += _advice_msgs(db, case, step, q.slot, st, rid)  # 유의사항은 관련 질문과 함께(예: 일시 질문에 징계시효)
        out.append(_question_msg(db, case, step, q, rid))
    else:  # 이미 다 답한 단계를 열면 바로 마무리(10단계 종결 버튼 등이 보이게)
        st["done"] = True
        out += _finish(db, case, step, rid)
    _save(db, case["id"], step, st)
    return out


def _auto_surcharge(db, case: dict, step: int, rid, mid: str | None) -> tuple[list[dict], dict]:
    """징계부가금 대상 여부: 묻지 않고 혐의사실·징계건명의 금품·공금 낱말로 정해 반영을 알린다(2026-12-05 사용자 결정).
    2단계는 모든 행위의 징계건명이 정해진 뒤, 5단계는 아직 정하지 않았으면 바로."""
    if not mid or step not in (2, 5) or not case["acts"] or plan.rec(case["case_fields"], "surcharge_applicable"):
        return [], case
    if step == 2 and not all(plan.rec(a["fields"], "charge_category") for a in case["acts"]):
        return [], case
    value, word = plan.surcharge_guess(case)
    res = A.apply_values(db, case, [_it("/case/surcharge_applicable", value)], mid)
    case = _fresh(db, case["id"])
    text = C.SURCHARGE_YES.format(word=word) if value == "yes" else C.SURCHARGE_NO
    return [_msg(db, case, step, "assistant", "applied", {"text": text, "changes": res.changes}, rid)], case


def _prefill_from_settings(db, case: dict, step: int, mid: str, rid) -> dict | None:
    """5단계: 설정(부대 정보)에 징계권자 직위가 있으면 묻지 않고 바로 적는다(사용자 결정 2026-12-02).
    위원회 이름은 직위에서 만든다(3대대장 → 3대대 징계위원회). 저장된 정보가 없으면 None(대화에서 묻는다)."""
    if step != 5:
        return None
    cf = case["case_fields"]
    if plan.rec(cf, "committee_name") and plan.rec(cf, "authority_title"):
        cur, auth = plan.val(cf, "committee_name"), plan.val(cf, "authority_title")
        from ..documents.service import settings_values  # noqa: PLC0415
        unit = (settings_values(db).get("unit.name") or "").strip() or None
        com = late.committee_of(auth, unit)
        # 예전 규칙으로 자동으로 만든 이름('참모총 징계위원회'·'참모차 징계위원회')은 부대 정보 기준 이름으로 바꾼다(2026-12-06 사용자 요청)
        if com and cur != com and late.auto_committee(cur, auth, unit):
            res = A.apply_values(db, case, [_it("/case/committee_name", com)], mid)
            if res.changes:
                return _msg(db, _fresh(db, case["id"]), step, "assistant", "applied",
                            {"text": f"징계위원회 이름을 부대 정보에 맞춰 '{com}'(으)로 고쳤어요.", "changes": res.changes}, rid)
        return None
    from ..documents.service import settings_values  # noqa: PLC0415
    sv = settings_values(db)
    title = (sv.get("authority.title") or "").strip()
    if not title:
        return None
    items = []
    if not plan.rec(cf, "authority_title"):
        items.append(_it("/case/authority_title", title))
    com = late.committee_of(plan.val(cf, "authority_title") or title, (sv.get("unit.name") or "").strip() or None)
    if not plan.rec(cf, "committee_name") and com:
        items.append(_it("/case/committee_name", com))
    if not items:
        return None
    res = A.apply_values(db, case, items, mid)
    st = {}
    return _msg(db, _fresh(db, case["id"]), step, "assistant", "applied",
                {"text": C.FROM_SETTINGS + " " + _ack(res.changes, [], st), "changes": res.changes}, rid)


def _current(case: dict, step: int, st: dict) -> plan.Question | None:
    pend = st.get("pending") or {}
    if pend.get("need") in ("year", "time"):
        return plan.Question("when", C.ASK[pend["need"]], None, pend.get("act_id"))
    if pend.get("need") in ("dt_year", "dt_time"):  # 5~10단계 날짜·시간 되묻기
        return plan.Question(pend["slot"], C.ASK["time" if pend["need"] == "dt_time" else pend.get("ask") or "year"])
    if pend.get("need") == "recusal_check":  # 6단계: 훈령 제30조 원문을 보여 주고 해당 호를 되묻는 중
        return plan.Question("recusal", C.ASK["recusal_check"])
    if pend.get("need") == "which_act":
        return plan.Question("which_act", C.ASK["which_act"])
    if pend.get("need") == "confirm_place":  # 근거 없이 고른 다른 칸을 넣기 전에 되묻는 중(2026-12-06 P2)
        return plan.Question("confirm_place", P.confirm_text(pend.get("placed") or []))
    if st.get("correcting"):
        return plan.Question("correction", C.ASK["correction"])
    return plan.next_question(case, step, st)


_X_SPECS = X.SPECS
_X_WHOLE = X.WHOLE_TEXT
_FREE_SLOTS = {"acts"}
_FREE_MAX = 40
# 말을 그대로 값으로 받는 칸: 질문·다른 항목·딴말의 흔적이 있을 때만 AI로 확인(매번 부르면 답마다 몇 초씩 늘어남)
_VERBATIM_SLOTS = {"at_act", "specific", "target", "location", "circumstance", "vehicle", "device", "gamble_kind", "force",
                   "classified", "amount", "document", "doc_author", "doc_permission", "used_for", "stop_reason",
                   "before_text", "after_text"}
_SUSPECT = re.compile(r"어떻게|언제|며칠|무엇|무슨|뭐|뭘|왜|어디|누가|누구|어느|얼마|절차|규정|조문|법령|방법|얘기|잠깐|그거|아까|"
                      r"(?:소속|계급|성명|이름|직책|군번)(?:은|는|이|가|을|를|도)\s|해야|되나|하나요|궁금|알려|가능|필요")
_INDIRECT_SLOTS = {"points"}
ROUTE_FIELDS = ["소속", "계급", "성명", "직책", "군번", "장소", "상대방"]  # AI가 '다른 항목 고치기'로 고를 수 있는 항목
_SAY_Q = re.compile(r"^(?:질문|물어|궁금|물은|묻는)")
_SAY_A = re.compile(r"^(?:답|대답|사실|그건\s*답|입력)")


# 항목 값 뒤에 붙는 요청 말끝: '…로 반영', '…으로 적어 줘', '…로 해 주세요', '…로 기재'
_REQ_TAIL = re.compile(r"\s*(?:으로|로)\s*(?:반영|기재|입력|등록|저장|정정|변경|수정|적어|넣어|바꿔|바꾸어|고쳐|해)"
                       r"(?:\s*(?:해|하여|하기|합니다|할게요|해요|됩니다|돼요))?"
                       r"(?:\s*(?:줘요?|주세요|주십시오|주실래요?|줄래요?|둬|두세요|놔|놓아\s*주세요))?\s*[.!~]?\s*$")
_SERVICE_NO = re.compile(r"\d{2,4}-\d{4,9}")


def _label_items(case, cur, ftext, lab_field, lab_value, st) -> tuple[list[dict], str | None, str | None]:
    """'소속은 …'처럼 항목을 밝힌 값(또는 AI가 고른 항목·원문 구절)을 반영할 항목으로 만든다."""
    field = _LABEL_PATH[lab_field]
    unknown = _is_unknown(lab_value)
    value = None if unknown else clean(lab_value)
    state = "unknown" if unknown else "known"
    if value:  # '군번을 06-10129로 반영' → 값은 '06-10129'(요청 말끝은 값이 아니다, 2026-12-06 사용자 점검)
        value = _REQ_TAIL.sub("", value).strip() or value
    if field == "/case/official_number" and value:
        nm = _OFFICIAL_NO.search(value)
        value = re.sub(r"\s+", "", nm.group(0)) if nm else value
    if field == "/subject/service_number" and value:
        nm = _SERVICE_NO.search(value)
        value = nm.group(0) if nm else value
    if field.startswith("/"):
        return [_it(field, value, state)], None, None
    acts = case["acts"]
    target = None
    if len(acts) == 1:
        target = acts[0]
    elif cur.act_id and cur.slot == field:
        target = _act(case, cur.act_id)
    elif _nth(ftext):
        target = next((a for a in acts if a["position"] == _nth(ftext)), None)
    if target:
        return [_it(_ap(target["id"], field), value, state)], None, None
    if acts:
        st["pending"] = {"need": "which_act", "field": field, "value": value, "state": state}
        return [], C.ASK["which_act"], "which_act"
    return [], None, None


def _place_dt(st: dict, pend: dict, ftext: str):
    """AI가 고른 다른 칸의 일시에 연도·시각이 빠져 되물은 뒤의 답: 들은 부분에 새 답을 합친다(겹치면 새 값).
    날짜·시각이 없는 말이면 되묻기를 끝내고 None(원래 질문의 답으로 읽는다)."""
    new = late.dt_parts(ftext)
    if not any(new.values()) or _is_unknown(ftext):
        st.pop("pending", None)
        return None
    old = late.dt_parts(pend.get("text") or "")
    p = {k: new[k] or old[k] for k in old}
    k = pend["field"]
    lab, kind = P.FIELDS[k][0], P.FIELDS[k][1]
    canon = late._canon(p)
    miss = "year" if not p["y"] else "date" if not p["md"] else "time" if kind != "date" and not p["hm"] else None
    if miss:
        pend["text"] = canon
        return [], f"{lab}: ‘{canon}’까지 들었어요. {C.ASK[miss]}", None
    st.pop("pending", None)
    val = f"{p['y']:04d}-{p['md']}" + (f" {p['hm']}" if kind != "date" else "")
    items = [_it(f"/case/{k}", val)]
    if k in P._STATUS:
        items.insert(0, _it(f"/case/{P._STATUS[k]}", "delivered"))
    return items, None, P.note(P.Placement(placed=[(lab, canon)]))


_DATE_ONLY_SLOTS = {"referral_date": "referral_date", "disposition_date": "disposition_date", "action_date": "action_date",
                    "order_date": "order_date", "report_date": "report_date"}
_HOUR = re.compile(r"\d{1,2}\s*시(?!간)|\d{1,2}:\d{2}")


def _place_step(case, step, cur, ftext, items, misfit, follow, qtext, placer, nothing: bool, st: dict | None = None):
    """5~10단계 자리 고르기(place). 반환: (알림 문장, follow, qtext, items).
    - 모양 검사에 걸린 말: 질문 꼴이면 질문으로 답하고, 딴말이면 기다린다고 하고, 아니면 AI가 이 단계 빈 칸 중 자리를 고른다.
    - 규칙이 아무것도 읽지 못한 말, 날짜만 받는 칸에 시각까지 말한 답(다른 칸의 일시일 수 있음)도 AI가 자리를 고른다.
    - 규칙이 지금 칸에 값을 넣었는데 말에 다른 빈 칸의 이름표 낱말이 있으면(다른 칸 정보일 수 있음) AI에게 자리를 확인한다(P2).
    AI가 고른 값은 코드가 원문·날짜 재해석·모양으로 검증한 것만 넣는다. AI가 없거나 못 고르면 저장하지 않는다.
    지금 묻지 않은 칸은 근거(place.grounds)가 있어야 바로 넣고, 없으면 저장하지 않고 되묻는다(st['pending'] = confirm_place)."""
    if misfit and P.is_chatter(ftext):
        return None, C.HOLD + " " + cur.text, qtext, items
    if misfit and P.looks_like_question(ftext):
        return None, None, ftext, items
    own = _DATE_ONLY_SLOTS.get(cur.slot)
    suspect = bool(own and _HOUR.search(ftext) and any(i["path"] == f"/case/{own}" for i in items))
    rule_keys = {i["path"][6:] for i in items if i["path"].startswith("/case/")}
    mine = P.asked(cur.slot) | rule_keys
    cued = bool(placer and rule_keys and not suspect and not misfit and P.other_cue(ftext, cur.text, case, step, mine))
    if not (misfit or nothing or suspect or cued):
        return None, follow, qtext, items
    pl = P.placements(placer, ftext, cur.text, case, step)
    keep, held = P.sift(pl, ftext, step, mine)
    if suspect or cued:
        others = P.without(keep, mine)
        if not others.items:
            return None, follow, qtext, items  # AI가 다른 칸을 (근거 있게) 고르지 않으면 규칙 값을 그대로 쓴다
        have = {i["path"] for i in items}
        more = [_it(f"/case/{k}", v) for k, v in others.items if f"/case/{k}" not in have]
        if pl.named & mine:  # AI도 지금 칸의 답으로 보았다(검증에서 빠진 구절 포함): 규칙 값은 두고 다른 칸 값만 더한다
            return P.note(others), follow, qtext, items + more
        items = [i for i in items if not (i["path"].startswith("/case/") and i["path"][6:] in rule_keys)]
        return P.note(others), None, qtext, items + more
    if held.items and st is not None:  # 값 종류가 겹치는 칸: 근거 없이 넣지 않고 되묻는다
        st["pending"] = P.pending_of(held)
    if keep.items:
        have = {i["path"] for i in items}
        items = items + [_it(f"/case/{k}", v) for k, v in keep.items if f"/case/{k}" not in have]
        return P.note(keep), None, qtext, items
    if held.items and st is not None:
        return None, None, qtext, items
    if pl.need_year:
        lab, q = pl.need_year[0]
        k = next((kk for kk, f in P.FIELDS.items() if f[0] == lab), None)
        if k and st is not None:  # 들은 부분을 남기고 빠진 것만 다음 답으로 채운다(사용자 요청 2026-12-05)
            st["pending"] = {"need": "place_dt", "field": k, "text": late._canon(late.dt_parts(q))}
        return None, P.need_year_note(pl), qtext, items
    if misfit:
        return None, P.misfit_note(misfit) + " " + cur.text, qtext, items
    return None, follow, qtext, items


# ---------- 말 해석기(P3, 2026-12-06) 연결 ----------
# 되묻기의 답은 그 되묻기 규칙으로 받는다(해석기를 부르지 않는다)
_READ_SKIP = {"q_or_a", "confirm_place", "place_dt", "which_act", "year", "time", "dt_year", "dt_time", "recusal_check"}
_READ_SKIP_SLOTS = {"which_act", "correction", "confirm_place", "confirm_snapshot"}
# 고쳐 말하는 표지('A가 아니라 B', '잘못 말했네요', '…로 바꿔 주세요')
_CORRECTS = re.compile(r"아니라|아니고|말고|잘못\s*(?:말|적|입력|알)|정정|바꿔|바꾸어|고쳐|수정해|변경해")
# 스스로 할 일을 말하는 끝맺음('…올게요', '…보낼게요', '…하겠습니다'): 기다려 달라는 말일 수도, 다른 칸의 답일 수도 있다
_INTEND = re.compile(r"(?:([가-힣])게(?:요|여)?|겠(?:습니다|어요|어|음))\s*[.!~…]*\s*$")
_DATE_KEY = re.compile(r"date|time|_at$|when")


def _intends(text: str) -> bool:
    m = _INTEND.search(I.last_sentence(text))
    if not m:
        return False
    ch = m.group(1)
    return ch is None or (ord(ch) - 0xAC00) % 28 == 8  # 'ㄹ게요': 앞 음절 받침이 ㄹ


def _slot_labels(q: plan.Question, case: dict, st: dict) -> list[str]:
    """그 질문이 채우는 칸들의 이름(domain.fields)."""
    try:
        return R.field_labels([i["path"] for i in R.slot_items(q, case, st)[0]])
    except Exception:  # noqa: BLE001
        return []


def _takes_date(q: plan.Question, case: dict, st: dict) -> bool:
    try:
        paths = [i["path"] for i in R.slot_items(q, case, st)[0]]
    except Exception:  # noqa: BLE001
        return True
    return q.slot == "when" or any(_DATE_KEY.search(p.rsplit("/", 1)[-1]) for p in paths)


def _cued(labels: list[str], text: str, own: str) -> bool:
    """말에 그 자리 이름표의 낱말(두 글자 이상)이 있는가. 지금 질문·지금 칸 이름에 나온 낱말은 단서가 아니다."""
    return any(g in text and g not in own for lab in labels for g in P._grams(lab))  # noqa: SLF001


def _read_wanted(case: dict, step: int, st: dict, cur: plan.Question, ftext: str) -> bool:
    """'규칙 먼저' 방식에서 말 해석기(AI)에게 보일 말인가. 문장 목록이 아니라 꼴로 본다:
    딴말·스스로 할 일을 말하는 끝맺음 / 답 속의 고쳐 말하기 / 다른 자리 이름표 낱말 / 날짜를 받지 않는 질문에 날짜.
    (끝맺음이 모호한 말·행위 질문의 짧은 답·단계가 끝난 뒤의 말은 예전 조건 그대로 아래에서 부른다.)"""
    bare = _bare(ftext)
    if len(bare.strip()) > I._MAX_CHARS or _LABEL.match(ftext) or _FIX.match(bare):  # noqa: SLF001
        return False
    if P.is_chatter(bare) or _intends(bare):
        return True
    if _CORRECTS.search(bare):
        return True
    if cur.slot in _FREE_SLOTS or cur.slot == "done":
        return False
    own = cur.text + " " + " ".join(_slot_labels(cur, case, st))
    if step >= 5:
        if P.other_cue(ftext, cur.text, case, step, P.asked(cur.slot)):
            return True
    elif step <= R.LABEL_STEP_MAX and _cued([lab for lab in ROUTE_FIELDS], bare, own):
        return True
    for q in R.upcoming(case, step, st, cur, R.NEXT_MAX):
        if _cued(_slot_labels(q, case, st), bare, own):
            return True
    return bool(P.has_dt(bare) and not _takes_date(cur, case, st))


def _fix_items(case: dict, step: int, st: dict, t: "R.Target", quote: str, extractor: Extractor) -> list[dict]:
    """이미 입력된 값을 고쳐 말한 조각 → 반영할 항목. 말로 고치기(edit)와 같은 길로 읽는다. 일시는 말한 부분만 바꾼다."""
    import copy as _copy  # noqa: PLC0415
    if t.key in P.FIELDS:  # 5~10단계 값 칸
        kind = P.FIELDS[t.key][1]
        if kind in ("date", "datetime", "delivery"):
            old = late.dt_parts(str(plan.val(case["case_fields"], t.key) or ""))
            new = late.dt_parts(quote)
            pp = {k: new[k] or old[k] for k in old}
            if not any(new.values()) or not pp["y"] or not pp["md"] or (kind != "date" and not pp["hm"]):
                return []
            return [_it(f"/case/{t.key}", f"{pp['y']:04d}-{pp['md']}" + (f" {pp['hm']}" if kind != "date" else ""))]
        pl = P.verify({"values": [{"field": t.label, "quote": quote}]}, quote, [t.key])
        return [_it(f"/case/{k}", v) for k, v in pl.items]
    if t.key in _LABEL_PATH:  # 인적사항·장소·상대방
        more, fol, _s = _label_items(case, plan.Question("done", ""), quote, t.key, quote, _copy.deepcopy(st))
        return [] if fol else more
    return []


# 스스로 묻는 끝맺음('…인가', '…할까', '…는지'): 해석기(AI)가 질문으로 표시한 조각을 확인할 때만 쓴다(규칙만으로는 질문으로 보지 않는다)
_ASK_END = re.compile(r"(?:(?:건|인|는|은|던|된|한|하는|되는)가|([가-힣])까|나요|(?:는|은|을|인|건|던|할|될)지)(?:요)?\s*[?.!~…]*$")


def _asks_form(quote: str) -> bool:
    b = _bare(quote)
    if _QUESTION.search(b) or _REQUEST.search(b) or I.wonders(b):
        return True
    if _is_unknown(quote):
        return False
    if I.is_ambiguous(quote):
        return True
    m = _ASK_END.search(I.last_sentence(b))
    return bool(m and (m.group(1) is None or (ord(m.group(1)) - 0xAC00) % 28 == 8))  # '…ㄹ까': 앞 음절 받침이 ㄹ


def _vet(rd: "R.Reading | None", targets: list) -> "R.Reading | None":
    """해석기의 표시를 꼴로 확인한다(말의 종류는 AI가 아니라 코드가 정한다).
    묻는 꼴이 아닌데 '질문'으로, 기다려 달라는 꼴이 아닌데 '딴말'로 표시한 조각은 지금 질문의 답으로 되돌린다(지금 질문이 없으면 버린다)."""
    if rd is None:
        return None
    now = next((t for t in targets if t.kind == "now"), None)
    out = R.Reading(keywords=rd.keywords)
    seen: set[tuple[str, str]] = set()
    for p in rd.parts:
        b = _bare(p.quote)
        if p.to == R.ASK:
            ok = _asks_form(p.quote)
        elif p.to == R.CHAT:
            ok = bool((P.asks_wait(b) or _intends(b) or P.is_chatter(b)) and not _NOT_BUT.search(b) and not P.has_dt(b))
        else:
            ok = True
        q = p if ok else (R.Part(str(now.no), p.quote, now) if now else None)
        if q is not None and (q.to, q.quote) not in seen:
            seen.add((q.to, q.quote))
            out.parts.append(q)
    return out


_LAST_WORD = re.compile(r"(\S+?)[\s.!~…?]*$")


def _rule_reads(case: dict, st: dict, cur: plan.Question, text: str) -> bool:
    """해석기(AI)가 딴말로 표시한 말을 지금 질문의 규칙이 답으로 읽는가(2026-12-06, 'AI 표시보다 규칙이 읽은 답이 먼저').
    '요구로 갈게요'처럼 스스로 할 일을 말하는 끝맺음은 딴말일 수도, 결정을 말한 답일 수도 있다. 규칙이 그 말에서 값을 읽고
    그 값에 말의 끝맺음(마지막 어절)이 들어 있지 않을 때만 답으로 본다 — 말을 그대로 받는 칸은 무엇이든 '읽어' 값에 끝맺음이 남는다.
    미리 읽기에는 AI 추출을 쓰지 않는다(규칙만). 기다려 달라는 꼴·딴말 꼴이 뚜렷한 말은 답으로 보지 않는다."""
    import copy as _copy  # noqa: PLC0415
    b = _bare(text)
    if cur.slot == "done" or cur.slot in _FREE_SLOTS or P.asks_wait(b) or P.is_chatter(b):
        return False
    try:
        its, _c, fol, _fl = _answer(cur.slot, cur, case, text, _copy.deepcopy(st), lambda *_a, **_k: [])
    except Exception:  # noqa: BLE001 — 미리 읽기는 실패해도 대화를 막지 않는다
        return False
    if cur.slot in late.SLOTS:
        its, bad = P.drop_misfits(its, False, text)
        if bad:
            return False
    its = [i for i in its if i.get("knowledge_state", "known") == "known" and i.get("value") not in (None, "")]
    if fol or not its:
        return False
    m = _LAST_WORD.search(b.strip())
    tail = m.group(1) if m else ""
    return bool(tail) and not any(isinstance(i["value"], str) and tail in i["value"] for i in its)


# ---- 답 속의 고쳐 말하기(2026-12-06): '한 번이요. 근데 장소가 2생활관이 아니라 3생활관이에요.' ----
# 한 문장이 'A가 아니라 B' 꼴이고 (1) 그 문장에 이미 입력된 칸의 이름표 낱말(또는 그 칸 종류를 가리키는 말)이 있으며
# (2) A가 그 칸의 지금 값(날짜·시각은 말한 부분)과 맞을 때만 그 칸을 B로 고친다. 둘 중 하나라도 아니면 건드리지 않는다(그 문장은 답으로 남는다).
_NB_SPLIT = re.compile(r"^(?P<pre>.+?)(?:이|가|은|는)?\s*(?:아니라|아니고|말고)\s*,?\s*(?P<post>.+)$")
_LEAD_IN = re.compile(r"^(?:(?:아|어|음|참|근데|그런데|그리고|그리구|참고로|다만|그리고요)[\s,]+)+")
_NEW_END = re.compile(r"\s*(?:(?:으)?로\s*(?:바뀌|변경|정정|수정|고쳐|바꿔)\S*(?:\s+주\S*)?|(?:이)?(?:었|였)(?:네요|군요|어요|습니다|음|다|대요|답니다|더라고요|구요|고요|네|어)"
                      r"|이에요|예요|이야|입니다|이래요|이요|요|임|야)\s*[.!~…]*$")
_DAY_ONLY = re.compile(r"(?<![\d월])\s*(\d{1,2})\s*일(?![\d가-힣]*\s*(?:전|후|뒤|간|동안))")
_KIND_WORDS = {"date": ("날짜", "일자", "일시"), "datetime": ("날짜", "일자", "일시", "시각", "시간"), "delivery": ("날짜", "일자", "일시", "시각", "시간"),
               "place": ("장소", "위치"), "when": ("날짜", "일자", "일시", "시각", "시간"), "location": ("장소", "위치")}
_TEXT_KINDS = ("text", "place", "short", "authority", "committee")


def _sq(x) -> str:
    return re.sub(r"\s+", "", str(x or ""))


def _dt_old_matches(value: str, pre: str) -> bool:
    """고치기 전 값으로 말한 날짜·시각이 지금 값과 맞는가(말한 부분은 모두 같아야 한다)."""
    p = late.dt_parts(pre)
    day = None if p["md"] else next((int(m.group(1)) for m in _DAY_ONLY.finditer(pre)), None)
    said_any = bool(p["md"] or p["hm"] or day)
    return (said_any and (not p["y"] or value[:4] == f"{p['y']:04d}") and (not p["md"] or value[5:10] == p["md"])
            and (not p["hm"] or value[11:16] == p["hm"]) and (day is None or value[8:10] == f"{day:02d}"))


def _dt_merge(value: str, post: str, with_time: bool) -> str | None:
    """새로 말한 부분만 바꾼 날짜(·시각). 새로 말한 것이 없거나 시각이 필요한데 없으면 None."""
    n = late.dt_parts(post)
    day = None if n["md"] else next((int(m.group(1)) for m in _DAY_ONLY.finditer(post)), None)
    if not (n["y"] or n["md"] or n["hm"] or day):
        return None
    y = f"{n['y']:04d}" if n["y"] else value[:4]
    md = n["md"] or (value[5:8] + f"{day:02d}" if day else value[5:10])
    hm = n["hm"] or value[11:16]
    if len(y) != 4 or len(md) != 5 or (with_time and len(hm) != 5):
        return None
    return f"{y}-{md}" + (f" {hm}" if with_time else "")


def _inline_fixes(case: dict, step: int, st: dict, cur: plan.Question, ftext: str) -> tuple[str, list[dict]]:
    """답에 섞인 고쳐 말하기 문장을 떼어 반영할 항목으로 만든다. 반환: (남은 말, 항목)."""
    import copy as _copy  # noqa: PLC0415
    sents = [x for x in re.split(r"(?<=[.!?])\s+|\n", ftext.strip()) if x.strip()]
    acts = case.get("acts") or []
    keep: list[str] = []
    items: list[dict] = []
    for sent in sents:
        m = _NB_SPLIT.match(_LEAD_IN.sub("", _bare(sent).strip()))
        got: list[dict] = []
        if m:
            pre, post = m.group("pre"), m.group("post")
            n = _nth(pre)
            act = (next((a for a in acts if a["position"] == n), None) if n else
                   _act(case, cur.act_id) if cur.act_id else (acts[0] if len(acts) == 1 else None))
            cands: list[tuple[str, str, object, set]] = []  # (종류, 열쇠, 지금 값, 단서 낱말)
            for lab in ("소속", "계급", "성명", "직책", "군번"):
                v = plan.val(case["subject"], _LABEL_PATH[lab].rsplit("/", 1)[1])
                if v not in (None, ""):
                    cands.append(("rank" if lab == "계급" else "subject", lab, v, {lab} | ({"이름"} if lab == "성명" else set())))
            for k, (_lab, kind, s_) in P.FIELDS.items():
                v = plan.val(case["case_fields"], k)
                if s_ == step and isinstance(v, str) and v:
                    cands.append((kind, k, v, P.label_grams(k) | set(_KIND_WORDS.get(kind, ()))))
            if act:
                loc = plan.val(act["fields"], "location")
                if loc:
                    cands.append(("location", act["id"], loc, set(_KIND_WORDS["location"])))
                if plan.val(act["fields"], "date_mode") == "exact" and plan.val(act["fields"], "date_exact"):
                    tt = plan.val(act["fields"], "time_text") or ""
                    cands.append(("when", act["id"], plan.val(act["fields"], "date_exact") + (f" {tt}" if re.fullmatch(r"\d{2}:\d{2}", tt) else ""),
                                  set(_KIND_WORDS["when"])))
            hit = []
            for kind, key, v, cues in cands:
                if not any(c in pre for c in cues):
                    continue
                if kind in ("date", "datetime", "delivery", "when"):
                    old_ok = _dt_old_matches(str(v), pre)
                elif kind == "rank":
                    old_ok = any(_ranks.canonical(t) == v for t in re.findall(r"[가-힣()<>]+", pre))
                else:
                    old_ok = len(_sq(v)) >= 2 and _sq(v) in _sq(pre)
                if old_ok:
                    hit.append((kind, key, v))
            if len(hit) == 1:
                kind, key, v = hit[0]
                new = _NEW_END.sub("", re.split(r"(?<=[.!?])\s+", post.strip())[0]).strip(" .!~,")
                if kind in ("date", "datetime", "delivery"):
                    nv = _dt_merge(str(v), post, kind != "date")
                    got = [_it(f"/case/{key}", nv)] if nv and nv != v else []
                elif kind == "when":
                    nv = _dt_merge(str(v), post, False)
                    nt = late.dt_parts(post)["hm"]
                    got = ([_it(_ap(key, "date_exact"), nv)] if nv and nv != str(v)[:10] else []) + (
                        [_it(_ap(key, "time_text"), nt)] if nt and nt != str(v)[11:16] else [])
                elif not new or len(new) > 40 or _sq(new) == _sq(v):
                    got = []
                elif kind in ("subject", "rank"):
                    more, fol, _s = _label_items(case, plan.Question("done", ""), new, key, new, _copy.deepcopy(st))
                    got = [] if fol else more
                elif kind == "location":
                    a = _act(case, key)
                    got = [_it(_ap(key, k), c["value"].replace(str(v), new)) for k, c in a["fields"].items()
                           if isinstance(c, dict) and c.get("knowledge_state") == "known" and isinstance(c.get("value"), str) and str(v) in c["value"]]
                elif kind in _TEXT_KINDS:
                    pl = P.verify({"values": [{"field": P.FIELDS[key][0], "quote": new}]}, new, [key])
                    got = [_it(f"/case/{k}", x) for k, x in pl.items]
        have = {i["path"] for i in items}
        got = [i for i in got if i["path"] not in have]
        if got:
            items += got
        else:
            keep.append(sent)
    return " ".join(keep), items


# 주제어로 다른 질문을 가리킨 말('처분서는 12월 18일 9시에 줬어요'): 문장 첫머리 '○○은/는'의 ○○이 곧 물을 질문 하나의
# 칸 이름 낱말로만 되어 있고 지금 질문·지금 칸 이름에는 없는 낱말이 있을 때, 그 문장을 그 질문의 답으로 '표시'한다
# (AI 없이, 2026-12-06 P3 빠른 길). 표시일 뿐이다: 넣을지는 _extra_items가 그 질문의 규칙으로 남김없이 읽히는지 보고 정한다.
_TOPIC = re.compile(r"^\s*(?:(?:아|참|음|그리고|근데|그런데)[,\s]+)*(?P<topic>[가-힣A-Za-z0-9·\s]{2,16}?)(?:은|는)\s+(?P<rest>\S.*)$", re.S)
_TOPIC_AHEAD = 8  # 이 단계에서 곧 물을 질문 가운데 살펴볼 수
_WORD2 = re.compile(r"[가-힣]{2,}")


def _same_head(a: str, b: str) -> bool:
    """같은 것을 가리키는 낱말인가: 같거나, 한쪽이 다른 쪽으로 끝난다(우리말 합성어는 뒤 낱말이 중심 — '징계위원회'와 '위원회')."""
    return a == b or a.endswith(b) or b.endswith(a)


def _place_label(paths: list[str]) -> str:
    """알림에 쓸 자리 이름: AI에게 보이는 이름표(place.FIELDS)가 있으면 그것, 없으면 항목 이름(domain.fields)."""
    labs = []
    for path, lab in zip(paths, R.field_labels(paths), strict=False):
        k = path.rsplit("/", 1)[-1]
        labs.append(P.FIELDS[k][0] if path.startswith("/case/") and k in P.FIELDS else lab)
    labs = list(dict.fromkeys(x for x in labs if x))
    return "" if not labs else "·".join(labs) if len("·".join(labs)) <= 30 else labs[0]


def _topic_parts(case: dict, step: int, st: dict, cur: plan.Question, ftext: str) -> "list[tuple[str, R.Part | None]]":
    """문장마다 (문장, 주제어가 가리킨 곧 물을 질문의 조각 | None). 가리킨 문장이 하나도 없으면 빈 목록."""
    if cur.slot in _FREE_SLOTS or cur.slot == "done" or not ftext:
        return []
    sents = [x for x in I._SENT.split(ftext.strip()) if x.strip()]  # noqa: SLF001
    if not any(_TOPIC.match(x) for x in sents):
        return []
    mine = _slot_labels(cur, case, st)
    own = cur.text + " " + " ".join(mine)
    mine_grams = {g for lab in mine for g in P._grams(lab)}  # noqa: SLF001
    ahead = []
    for nq in R.upcoming(case, step, st, cur, _TOPIC_AHEAD):
        try:
            paths = [i["path"] for i in R.slot_items(nq, case, st)[0]]
        except Exception:  # noqa: BLE001
            continue
        words = {w for lab in R.field_labels(paths) for w in _WORD2.findall(lab)}
        if words:
            ahead.append((nq, paths, words))
    if not ahead:
        return []
    out: list = []
    for x in sents:
        m = _TOPIC.match(x)
        named = []
        # 뒤따르는 말에 지금 칸 이름의 낱말이 있으면 지금 질문의 답도 섞인 문장이다: 나누지 않는다
        if m and not any(g in m.group("rest") for g in mine_grams):
            toks = m.group("topic").split()
            named = [(nq, paths) for nq, paths, words in ahead
                     if toks and all(any(_same_head(t, w) for w in words) for t in toks) and any(t not in own for t in toks)]
        if len(named) == 1:  # 가리킨 질문이 하나일 때만(둘 이상이면 짐작하지 않는다)
            nq, paths = named[0]
            out.append((x.strip(), R.Part("0", m.group("rest").strip(),
                                          R.Target(0, "next", _place_label(paths), nq.slot, "", nq.act_id, nq.text))))
        else:
            out.append((x.strip(), None))
    return out if any(p for _x, p in out) else []


def _topic_reading(case: dict, step: int, st: dict, cur: plan.Question, ftext: str) -> "R.Reading | None":
    """주제어 규칙의 표시를 말 해석기의 읽기(Reading)와 같은 모양으로: 가리킨 문장은 '곧 물을 질문', 나머지는 '지금 질문'."""
    pairs = _topic_parts(case, step, st, cur, ftext)
    if not pairs:
        return None
    now = R.Target(0, "now", R.first_sentence(cur.text), cur.slot, "", cur.act_id, cur.text)
    return R.Reading([p or R.Part("0", x, now) for x, p in pairs], [])


def _extra_items(db, case: dict, step: int, st: dict, cur: plan.Question, parts: list, said: str, extractor: Extractor):
    """말 해석기가 지금 질문 밖의 자리로 고른 조각을 반영할 항목으로 만든다. 판정·검증은 코드가 한다.
    - 이 단계의 다른 빈 칸(open): 원문·날짜 재해석·모양 검사(place.verify) + 근거 검사(place.sift)
    - 곧 물을 질문(next): 그 질문의 규칙(_answer)으로 읽는다. 다 읽히지 않으면 넣지 않는다(곧 묻는다)
    - 항목 이름으로 받는 칸(label)·이미 입력된 값(filled): 말에 그 이름표 낱말이 있어야 하고, 고칠 때는 고쳐 말하는 표지도 있어야 한다
    반환: (항목, 알림에 쓸 (자리 이름, 구절), 근거가 없어 되물을 배정 | None, 근거가 없어 버린 조각 수)"""
    import copy as _copy  # noqa: PLC0415
    items: list[dict] = []
    placed: list[tuple[str, str]] = []
    held = None
    loose = 0
    own = cur.text + " " + " ".join(_slot_labels(cur, case, st))
    opens = [p for p in parts if p.target.kind == "open"]
    if opens:
        pl = P.verify({"values": [{"field": p.target.label, "quote": p.quote} for p in opens]}, said, [p.target.key for p in opens])
        keep, held0 = P.sift(pl, said, step, P.asked(cur.slot))
        items += [_it(f"/case/{k}", v) for k, v in keep.items]
        placed += list(keep.placed)
        held = held0 if held0.items else None
        loose += len(opens) - len(keep.placed) - len(held0.placed)  # 검증(날짜 해석·모양)에서 빠진 조각
    for p in parts:
        t = p.target
        its: list[dict] = []
        lab = t.label
        if t.kind == "next":
            st2 = _copy.deepcopy(st)
            q2 = plan.Question(t.key, t.text, None, t.act_id)
            try:
                its, _c, fol, fl = _answer(t.key, q2, case, p.quote, st2, extractor)
            except Exception:  # noqa: BLE001 — 미리 읽기는 실패해도 대화를 막지 않는다
                loose += 1
                continue
            if _c:  # 그 질문이 추출 후보로 읽는 칸(통보 등): 원문 근거가 확인된 후보만
                from ..services.conversation import _valid_candidate  # noqa: PLC0415
                have0 = {i["path"] for i in its}
                its = its + [_it(c.path, c.value) for c in _c if c.path not in have0 and _valid_candidate(p.quote, c)]
            if t.key in late.SLOTS:
                its, bad = P.drop_misfits(its, False, p.quote)
                its = [] if bad else its
            if not its or fol or st2.get("pending") != st.get("pending") or st2.get("after") != st.get("after"):
                loose += 1
                continue
            if not _cued(_slot_labels(q2, case, st), said, own):
                loose += 1
                continue
            st["flags"] = sorted(set(st.get("flags", [])) | set(fl))
            lab = _place_label([i["path"] for i in its]) or lab  # 알림에는 질문 글이 아니라 넣은 칸의 이름을 쓴다
        elif t.kind == "label":
            if not (_cued([t.label], said, own) or (t.label == "군번" and _SERVICE_NO.search(p.quote))
                    or (t.label == "계급" and _ranks.canonical(p.quote.strip()) in _ranks.ALL)):
                loose += 1
                continue
            its, fol, _s = _label_items(case, cur, said, t.label, p.quote, _copy.deepcopy(st))
            if fol:
                continue
        elif t.kind == "filled":
            if not (_CORRECTS.search(said) and _cued([t.label], said, own)):
                loose += 1
                continue
            its = _fix_items(case, step, st, t, p.quote, extractor)
        else:
            continue
        have = {i["path"] for i in items}
        its = [i for i in its if i["path"] not in have]
        if its:
            items += its
            placed.append((lab if len(lab) <= 30 else lab[:30] + "…", p.quote))
    return items, placed, held, loose



# 되묻기('…인가요?')에 대한 짧은 동의. 부정('아니요')은 _short_no로 먼저 가른다.
_AGREE = re.compile(r"^(?:네|넵|넹|예|응|어|ㅇㅇ|ㅇㅋ)(?:$|[\s,.!~]|요$)|^(?:맞아|맞습|맞음|맞는|그래|그렇|좋아|좋습|오케이|넣어)")
_AGREE_MAX = 15


def handle(db: Database, case: dict, step: int, text: str, extractor: Extractor, rid, can_summarize: bool = False,
           router: "I.Router | None" = None, placer: "P.Placer | None" = None,
           reader: "R.Reader | None" = None, read_all: bool = False) -> list[dict]:
    """reader(말 해석기, P3)가 있으면 의도 판별(router)·자리 고르기(placer) 대신 한 번의 해석을 함께 쓴다.
    read_all: 규칙이 확신하는 말도 모두 AI에게 먼저 보인다('AI 먼저' 방식, 비교 측정용)."""
    if not isinstance(text, str) or not text.strip():
        raise ApiError(422, "EMPTY_MESSAGE", "내용을 입력해 주세요.")
    if len(text) > MAX_TEXT:
        raise ApiError(422, "MESSAGE_TOO_LONG", f"한 번에 {MAX_TEXT:,}자까지 입력할 수 있어요. 나누어 입력해 주세요.")
    st = _state(db, case["id"], step)
    u = _msg(db, case, step, "user", "user_text", {"text": text}, rid)
    text = normalize_input(text)  # 화면에는 원문, 해석에는 정규화한 글자
    out = [u]
    if _CANCEL.match(_bare(text)):
        return out + _cancel(db, case, step, rid)
    cmd = ED.parse(_bare(text), step)
    if cmd and cmd.kind == "set" and (cmd.key == "act_sentence" or not cmd.value.strip()):
        cmd = ED.parse(text, step) or cmd  # 따옴표 속 문장이 곧 새 값인 경우(따옴표를 지우고 읽으면 값이 빈다)
    if cmd and cmd.kind == "set" and not cmd.value.strip():
        cmd = None
    if cmd:
        res = _edit(db, case, step, st, cmd, text, extractor, u, rid)
        if res is not None:
            return out + res
    if len(_bare(text).strip()) <= _FACTS_MAX and _FACTS_REQ.search(_bare(text)):
        out.append(_msg(db, case, step, "assistant", "facts", {"text": C.FACTS_HEAD, "sections": facts_sections(case)}, rid))
        nq = _current(case, step, st)
        if nq:
            out.append(_question_msg(db, case, step, nq, rid))
        return out
    if step == 10 and len(_bare(text).strip()) <= 30 and _CLOSE_REQ.search(text) and _CLOSE_ASK.search(text):
        out.append(_msg(db, case, step, "assistant", "notice", {"text": C.CLOSE_BY_BUTTON}, rid))  # 말로 종결하지 않음
        nq = _current(case, step, st)
        if nq:
            out.append(_question_msg(db, case, step, nq, rid))
        return out
    force_answer = force_q = False
    pend0 = st.get("pending") or {}
    confirm: bool | None = None  # '…인가요?' 되묻기의 답: True 넣는다 / False 넣지 않는다 / None 다른 말(새 말로 받는다)
    if pend0.get("need") == "confirm_place":
        st.pop("pending", None)
        b0 = _bare(text).strip(" .,!~")
        if len(b0) <= _AGREE_MAX:
            confirm = False if _short_no(b0) else True if _AGREE.match(b0) else None
    if pend0.get("need") == "q_or_a":  # '질문인가요, 답인가요?' 되물음에 대한 대답
        st.pop("pending", None)
        b0 = _bare(text).strip()
        if _SAY_Q.match(b0):
            text, force_q = pend0["text"], True
        elif _SAY_A.match(b0):
            text, force_answer = pend0["text"], True
    qtext, ftext = (text, "") if force_q else (None, text) if force_answer else _split_question(text)
    cur = _current(case, step, st) or plan.Question("done", C.AFTER_DONE)  # 단계가 끝난 뒤에도 고쳐 말하기는 받는다
    if ftext and not force_answer and confirm is None and P.asks_wait(_bare(ftext)):
        # 기다려 달라는 말('잠깐만요', '자료 찾아보고 올게요')은 어느 질문에서도 저장하지 않는다(AI가 없어도, 2026-12-06)
        if qtext:
            out.append(_answer_msg(db, case, step, qtext, rid, can_summarize))
        if cur.slot == "done":
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.HOLD}, rid))
        else:
            out.append(_msg(db, case, step, "assistant", "question",
                            {"slot": cur.slot, "text": C.HOLD + " " + cur.text, "act_id": cur.act_id}, rid))
        _save(db, case["id"], step, st)
        return out
    # 규칙이 확신하지 못한 말은 AI에게 의도를 묻는다(질문/답/다른 항목 고치기/애매). AI가 없거나 애매하면 되묻는다.
    routed: tuple[str, str] | None = None
    used_router = False
    search_q = ""  # AI가 고른 핵심어(질문으로 판정된 말의 법령·규정 검색어)
    # ---- 말 해석기(P3): 이 턴의 말을 한 번만 읽어 의도 판별·자리 고르기에 함께 쓴다 ----
    read: dict = {}
    # 답에 섞인 고쳐 말하기('…이요. 아 장소는 A가 아니라 B예요'): 이름표 낱말과 지금 값이 모두 맞는 문장만 떼어 고친다(AI 없이 규칙으로).
    fix_extra: list[dict] = []
    if (ftext and confirm is None and not force_answer and not st.get("pending") and cur.slot not in _READ_SKIP_SLOTS
            and cur.slot != "changes" and _NOT_BUT.search(ftext) and not _FIX.match(_bare(ftext))
            # '항목은 값' 한 문장은 항목 고치기 규칙이 읽는다. 문장이 더 있으면 뒤 문장의 고쳐 말하기를 떼어 읽는다
            and (not _LABEL.match(ftext) or len([x for x in I._SENT.split(ftext.strip()) if x.strip()]) > 1)):  # noqa: SLF001
        ftext, fix_extra = _inline_fixes(case, step, st, cur, ftext)
    said = ftext  # 해석기가 읽는 말(질문 문장을 뗀 나머지). 아래에서 ftext를 좁혀도 원문 구절 검사는 이 말로 한다.

    def _read(_t: str = ""):
        if "rd" not in read:
            ts = R.targets_for(case, step, st, cur)
            from ..services.conversation import list_messages  # noqa: PLC0415
            turns = R.turns_of([m for m in list_messages(db, case["id"], step, 6) if m["id"] != u["id"]])
            read["rd"] = _vet(reader(said, ts, turns), ts)
        return read["rd"]

    extra = None         # 지금 질문 밖의 자리(다른 빈 칸·곧 물을 질문·이미 입력된 값)로 간 조각: (항목, 알림, 되물을 것, 버린 수)
    settled = False      # 해석기 결과로 이 말의 처리를 정했다(옛 의도 판별·자리 고르기를 다시 부르지 않는다)
    answered = False     # 해석기가 지금 질문의 답으로 표시한 부분을 읽는 중(묻는 꼴만으로는 빼지 않는다)
    hold = False         # 답도 질문도 아닌 말: 저장하지 않고 기다린다
    lost = False         # 다른 자리 조각만 있었는데 넣을 수 있는 것이 없었다
    structural = (pend0.get("need") in _READ_SKIP or cur.slot in _READ_SKIP_SLOTS or confirm is not None or force_answer
                  or bool(st.get("pending")) or not ftext or len(_bare(ftext).strip()) < R.QUOTE_MIN)
    topical = False      # 주제어 규칙으로 다른 질문의 답을 떼어 냈다(이 말은 AI 해석기에 다시 보이지 않는다)

    def _by_topic() -> bool:
        """주제어로 다른 질문을 가리킨 문장을 그 질문의 규칙으로 읽는다. 남김없이 읽힌 문장만 옮기고 나머지는 지금 질문의 답으로 둔다."""
        nonlocal extra, ftext
        if structural or fix_extra or _LABEL.match(ftext) or _FIX.match(_bare(ftext)):
            return False
        import copy as _copy  # noqa: PLC0415
        got: list[dict] = []
        placed0: list[tuple[str, str]] = []
        keep: list[str] = []
        flags = set(st.get("flags", []))
        for sent, part in _topic_parts(case, step, st, cur, ftext):
            if part is not None:
                st_try = _copy.deepcopy(st)  # 읽지 못한 문장이 단계 상태를 바꾸지 않게 사본으로 읽는다
                its, pl, held0, loose0 = _extra_items(db, case, step, st_try, cur, [part], said, extractor)
                have = {i["path"] for i in got}
                if its and held0 is None and not loose0 and not any(i["path"] in have for i in its):
                    got += its
                    placed0 += pl
                    flags |= set(st_try.get("flags", []))
                    continue
            keep.append(sent)  # 가리킨 질문이 없거나 그 질문의 규칙이 읽지 못한 문장: 예전처럼 지금 질문의 규칙에 맡긴다
        if not got:
            return False
        if flags != set(st.get("flags", [])):
            st["flags"] = sorted(flags)
        extra, ftext = (got, placed0, None, 0), " ".join(keep)
        return True

    if not read_all:  # 'AI 먼저' 방식에서는 AI가 읽지 못했을 때만 쓴다
        topical = _by_topic()
    if reader is not None:
        router = lambda t, question, step_, fields: R.route_of(_read(t), fields)  # noqa: E731
        placer = lambda t, question, keys: R.raw_placement(_read(t))  # noqa: E731
        if not structural and not topical and (read_all or _read_wanted(case, step, st, cur, ftext)):
            rd = _read()
            if read_all and (rd is None or not rd.parts):
                topical = _by_topic()
            if topical:
                pass
            elif rd is not None and rd.parts:
                asks = [p.quote for p in rd.asks]
                if R.only_chat(rd) and _rule_reads(case, st, cur, ftext):
                    pass  # 딴말로 표시됐지만 지금 질문의 규칙이 값을 읽는 답('요구로 갈게요'): 아래에서 그 규칙이 읽는다
                elif R.only_chat(rd):
                    settled, hold, ftext = True, True, ""
                elif R.only_asks(rd):
                    settled, search_q = True, ("" if qtext else " ".join(rd.keywords))
                    qtext, ftext = " ".join(x for x in (qtext, ftext) if x), ""
                elif cur.slot in _FREE_SLOTS and rd.answers and not asks:
                    pass  # 행위 서술은 날짜·장소·상대방을 함께 말하는 답이다: 나누지 않고 그 질문의 규칙이 통째로 읽는다
                elif rd.others or rd.fixes or asks or rd.chats:
                    # 한 말에 여러 내용: 지금 질문의 답이 되는 부분만 지금 칸의 규칙으로 읽고, 나머지는 각자 자리로 보낸다.
                    # 다른 자리 조각은 근거(이름표 낱말·값 모양)가 있어야 넣는다. 근거 없는 조각이 있고 지금 질문의 답으로
                    # 표시된 부분이 없으면 말을 통째로 지금 칸의 규칙에 맡긴다(규칙이 읽으면 그 값, 못 읽으면 되묻는다).
                    settled = True
                    extra = _extra_items(db, case, step, st, cur, rd.others + rd.fixes, said, extractor)
                    if asks:
                        if not qtext:
                            search_q = " ".join(rd.keywords)
                        qtext = " ".join(x for x in (qtext, *asks) if x)
                    mine = R.in_order([p.quote for p in rd.answers], said)
                    if mine or not (extra[2] is not None or extra[3]):
                        ftext, answered = mine, bool(mine)
                    elif asks:
                        ftext = ""
                    else:
                        answered = True  # 묻는 말로 표시된 조각이 없다: 값을 말한 것이므로 묻는 꼴만으로 빼지 않는다
    if fix_extra:  # 떼어 낸 고쳐 말하기는 다른 자리 조각과 같은 길로 반영한다(알림은 '고쳤어요' 반영 메시지가 한다)
        extra = (fix_extra + (extra[0] if extra else []), extra[1] if extra else [], extra[2] if extra else None, extra[3] if extra else 0)
    if settled:
        used_router = True
    elif ftext and confirm is None and not force_answer and not _LABEL.match(ftext) and not _FIX.match(_bare(ftext)):
        # '확인할 점'(points) 답은 원래 '…는지' 꼴이다('교대자가 있었는지, 근무일지에 어떻게 적혀 있는지요').
        # AI가 있으면 끝맺음이 모호한 말을 모두 AI에게, 없으면 묻는 꼴이 뚜렷한 말만 되묻는다.
        uncertain = ((I.is_ambiguous if router else I.likely_question)(ftext)
                     and not _is_unknown(ftext) and cur.slot not in _INDIRECT_SLOTS)
        # 행위(acts) 질문은 어떤 말이든 행위로 받으므로, 짧은 말은 AI에 한 번 확인한다(인적사항·질문이 행위로 저장되는 것 방지).
        free = router is not None and ((cur.slot in _FREE_SLOTS and len(_bare(ftext).strip()) <= _FREE_MAX)
                                       or (cur.slot in _VERBATIM_SLOTS and _SUSPECT.search(ftext)))
        if uncertain or (cur.slot == "done" and router) or free:
            r = router(ftext, "" if cur.slot == "done" else cur.text, step, ROUTE_FIELDS) if router else None
            used_router = router is not None
            # 판정은 코드가 한다: 사건 정보 없음·이미 입력된 정보 → 질문(핵심어 검색), 새 정보 → 입력(I.decide)
            d = I.decide(r, I.known_values(case), ftext, ROUTE_FIELDS)
            if d.kind == "question":
                if not qtext:
                    search_q = d.query
                qtext, ftext = " ".join(x for x in (qtext, ftext) if x), ""
            elif d.kind == "edit":
                routed = (d.field, d.quote)
            elif uncertain and d.kind == "ask":
                st["pending"] = {"need": "q_or_a", "text": ftext}
                if qtext:
                    out.append(_answer_msg(db, case, step, qtext, rid, can_summarize))
                out.append(_msg(db, case, step, "assistant", "question", {"slot": "q_or_a", "text": C.Q_OR_A.format(text=ftext)}, rid))
                _save(db, case["id"], step, st)
                return out
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    slot = cur.slot
    flags_before = set(st.get("flags", []))
    misfit: list[tuple[str, str, str]] = []  # 모양 검사(place.fits)에 걸려 넣지 않은 값
    pre_note = None  # 앞서 연도·시각이 빠졌던 다른 칸 일시를 이번 답으로 채웠다는 알림
    if hold:
        follow = C.HOLD + ("" if cur.slot == "done" else " " + cur.text)
    if ftext:
        bare = _bare(ftext)
        pend = st.get("pending") or {}
        lab_field = lab_value = None
        fix_items: list[dict] = []
        fx = _FIX.match(bare)
        lab = _LABEL.match(ftext)
        if fx and fx.group(1):
            lab_field, lab_value = fx.group(1), fx.group(3)
        elif fx:
            path = _find_value(case, fx.group(2))
            if path:
                fix_items.append(_it(path, clean(fx.group(3))))
        elif lab and not A.is_correction_request(lab.group(2)):
            lab_field, lab_value = lab.group(1), lab.group(2)
        elif routed:
            lab_field, lab_value = routed
        sm = _SURCHARGE_SAY.search(bare)
        if sm and not fix_items and "?" not in bare:  # 자동으로 정한 징계부가금 대상 여부를 말로 고친다(2026-12-05)
            fix_items.append(_it("/case/surcharge_applicable", "no" if sm.group(1) else "yes"))
        handled = False
        if confirm is not None:
            if confirm:  # 되물은 값을 넣는다(알림·되돌리기는 바로 넣을 때와 같다)
                items += [_it(f"/case/{k}", v) for k, v in pend0.get("items") or []]
                pre_note = P.note(P.Placement(placed=[tuple(x) for x in pend0.get("placed") or []]))
            else:
                out.append(_msg(db, case, step, "assistant", "notice", {"text": C.PLACE_DROPPED}, rid))
            handled = True
        elif pend.get("need") == "place_dt" and not (lab_field or fix_items):
            got = _place_dt(st, pend, ftext)
            if got is not None:
                more, follow0, pre_note = got
                items += more
                follow = follow0 or follow
                handled = True
        if handled:
            pass
        elif cur.slot == "which_act":
            act = next((a for a in case["acts"] if a["position"] == _nth(ftext)), None)
            st.pop("pending", None)
            if act:
                items.append(_it(_ap(act["id"], pend["field"]), pend["value"], pend.get("state", "known")))
                handled = True
            elif not (lab_field or fix_items):  # 모르거나 다른 말을 하면 되묻기를 끝낸다
                out.append(_msg(db, case, step, "assistant", "notice", {"text": C.WHICH_DROPPED}, rid))
                handled = True
        if handled:
            pass
        elif A.is_correction_request(ftext) and not (lab_field or fix_items):
            st["correcting"] = True
            _save(db, case["id"], step, st)
            out.append(_msg(db, case, step, "assistant", "question", {"slot": "correction", "text": C.ASK["correction"]}, rid))
            return out
        elif fix_items:
            items += fix_items
            st.pop("correcting", None)
        elif lab_field:
            st.pop("correcting", None)
            more, follow2, slot2 = _label_items(case, cur, ftext, lab_field, lab_value, st)
            items += more
            if follow2:
                follow, slot = follow2, slot2
        elif cur.slot == "correction":
            # 고칠 내용은 '소속은 …'처럼 항목을 밝혀 말한 답만 받는다. 아니면 고치기를 끝내고 원래 질문으로 돌아간다.
            st.pop("correcting", None)
            cands = extractor(ftext, case, "s01_subject")
            if not cands:
                nq = plan.next_question(case, step, st)
                follow = C.NOTHING + " " + (nq.text if nq else "")
                cur = nq or cur
                slot = cur.slot
        elif cur.slot == "done":
            close_req = step == 10 and _CLOSE_REQ.search(bare)  # 종결은 말로 하지 않고 버튼으로(되돌리기 어려운 동작)
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.CLOSE_BY_BUTTON if close_req else C.AFTER_DONE}, rid))
        elif _is_unknown(ftext) and cur.slot != "acts" and (cur.slot != "subject" or any(plan.rec(case["subject"], k) for k in ("unit", "rank", "name"))):
            ua = _act(case, cur.act_id) if cur.act_id else None
            if cur.slot == "when" and cur.act_id and (pend.get("need") == "time" or (ua and plan.needs_time(ua["fields"]))):
                # '시간 모름' — 날짜는 그대로. 행위 문장에 때(오후·새벽 등)를 말했으면 '오후 시간불상'(2026-12-05 사용자 점검)
                dp = re.search(A_.DAYPART, " ".join(x for x in (plan.val(ua["fields"], "content"), plan.val(ua["fields"], "specific")) if x)) if ua else None
                items.append(_it(_ap(cur.act_id, "time_text"), f"{dp.group(0)} 시간불상" if dp else "시간불상"))
                unk, fl = [], []
            elif cur.slot == "when" and pend.get("need") == "year" and cur.act_id and plan.val(
                    (_act(case, cur.act_id) or {"fields": {}})["fields"], "date_mode") == "free_text":
                unk, fl = [], []  # 연도를 모르면 들은 월·일·시간('12. 2.')을 원문대로 둔다(연도를 짐작하지 않음)
            elif cur.slot in late.SLOTS:  # 5~10단계: 모르면 '모름'으로 두고 넘어간다(같은 질문 반복 방지)
                unk, fl = late.unknown(cur.slot, case, st)
            else:
                unk, fl = _unknown_items(cur, case)
            items += unk
            st["flags"] = sorted(set(st.get("flags", [])) | set(fl))
            st.pop("pending", None)
            if not unk and not items and not fl:
                out.append(_msg(db, case, step, "assistant", "notice", {"text": C.SKIPPED}, rid))
        elif cur.slot == "duty" and cur.act_id and (st.get("duty_item") or {}).get("act_id") == cur.act_id and _ITEM_PICK.match(ftext):
            # 조 번호만 말해 항·호를 되물은 뒤의 번호 답(2026-12-05): 고른 항·호의 원문으로 의무 문장을 만든다
            chs = st.pop("duty_item")["choices"]
            idx = int(_ITEM_PICK.match(ftext).group(1))
            sent = _duty_cited(db, case, cur.act_id, chs[idx - 1]["cite"]) if 1 <= idx <= len(chs) else None
            if sent:
                items.append(_it(_ap(cur.act_id, "duty_basis"), sent))
        elif cur.slot == "duty" and cur.act_id and (chs := _duty_choices(db, case, cur.act_id, ftext)):
            # '제27조'처럼 호를 골라야 문장이 되는 조문은 짐작하지 않고 항·호를 번호로 묻는다(2026-12-05 사용자 요청)
            st["duty_item"] = {"act_id": cur.act_id, "choices": [{"cite": c["cite"]} for c in chs]}
            _save(db, case["id"], step, st)
            from . import duty as DU  # noqa: PLC0415
            a0 = DU._article(db, chs[0]["loc"], plan.val(_act(case, cur.act_id)["fields"], "date_exact") or plan.val(_act(case, cur.act_id)["fields"], "date_start"))
            listing = " / ".join(f"{i}. {c['cite']}({c['label']})" for i, c in enumerate(chs, start=1))
            text = C.DUTY_ITEM.format(loc=chs[0]["loc"].split(":")[0], title=f"({a0['title']})" if a0 else "", options=listing)
            payload = {"slot": "duty", "act_id": cur.act_id, "text": text}
            if a0:
                from ..retrieval import knowledge  # noqa: PLC0415
                payload["sources"] = knowledge.get_articles(db, [a0["id"]])
            out.append(_msg(db, case, step, "assistant", "question", payload, rid))
            return out
        elif cur.slot == "duty" and _duty_pick(db, case, cur.act_id, ftext):
            items.append(_it(_ap(cur.act_id, "duty_basis"), _duty_pick(db, case, cur.act_id, ftext)))
        elif cur.slot == "duty" and cur.act_id and _duty_cited(db, case, cur.act_id, ftext):
            # '군인복무기본법 제21조'처럼 조문 번호만 말하면 그 조문 원문으로 의무 문장을 만든다(2026-12-05 사용자 요청)
            items.append(_it(_ap(cur.act_id, "duty_basis"), _duty_cited(db, case, cur.act_id, ftext)))
        else:
            from ..documents.service import settings_values, with_settings  # noqa: PLC0415
            ctx = with_settings(case, settings_values(db)) if cur.slot == "committee" else case  # 위원회 이름은 부대 정보 기준(2026-12-06)
            items, cands, follow, fl = _answer(cur.slot, cur, ctx, ftext, st, extractor)
            st["flags"] = sorted(set(st.get("flags", [])) | set(fl))
            st.pop("correcting", None)
            if cur.slot in late.SLOTS:  # 말을 그대로 받는 칸에 날짜·질문·딴말·다른 칸 내용이 들어가지 않게(2026-12-05)
                items0 = items
                items, misfit = P.drop_misfits(items, answered, ftext)
                if (misfit and reader is not None and not settled and not answered and not structural
                        and all(r == "question" for _k, _v, r in misfit)):
                    # 묻는 꼴이라 뺀 답('…로 오시면 돼요'): 해석기가 지금 질문의 답으로만 표시하면(묻는 조각 없음) 답으로 받는다
                    rd = _read()
                    if rd is not None and rd.answers and not rd.asks and not rd.chats:
                        items, misfit = P.drop_misfits(items0, True, ftext)
    flagged = set(st.get("flags", [])) - flags_before  # 답으로 단계 상태가 바뀌었으면 못 알아들은 것이 아님
    place_note = None
    if extra is not None:  # 해석기가 다른 자리로 고른 조각: 검증(원문·날짜·모양·근거)을 통과한 것만 넣고 알린다
        more, placed, held, _loose = extra
        rule_read = bool(items or cands or follow or flagged)
        have = {i["path"] for i in items}
        more = [i for i in more if i["path"] not in have]
        items += more
        if placed and more:
            pre_note = P.note(P.Placement(placed=placed))
        if held is not None and not rule_read and not st.get("pending"):  # 규칙이 지금 칸의 답으로 읽었으면 되묻지 않는다
            st["pending"] = P.pending_of(held)
            follow, slot = P.confirm_text(st["pending"]["placed"]), "confirm_place"
        lost = not more and not rule_read and not follow and not qtext
    if step >= 5 and ftext and not qtext and confirm is None and cur.slot in late.SLOTS and not (st.get("pending") or {}).get("need") == "confirm_place":
        place_note, follow, qtext, items = _place_step(case, step, cur, ftext, items, misfit, follow, qtext, None if settled else placer,
                                                        nothing=not items and not cands and not follow and not flagged
                                                        and not any(m["type"] == "notice" for m in out), st=st)
        if (st.get("pending") or {}).get("need") == "confirm_place":  # 근거 없이 고른 칸은 넣지 않고 되묻는다(P2)
            follow, slot = P.confirm_text(st["pending"]["placed"]), "confirm_place"
    place_note = place_note or pre_note
    if misfit or place_note or confirm is not None:
        used_router = True  # 자리 고르기로 처리했으면 '못 알아들었어요' 전 AI 재확인은 하지 않는다
    if (router and not used_router and ftext and not items and not cands and not follow and not qtext and not flagged
            and not any(m["type"] == "notice" for m in out) and cur.slot not in ("confirm_snapshot", "done", "which_act")):
        # '못 알아들었어요' 전에 AI로 한 번 더: 질문이면 답하고(저장 안 함), 다른 항목이면 그 항목에, 답이면 AI 추출로 다시 읽는다.
        r = router(ftext, cur.text, step, ROUTE_FIELDS)
        d = I.decide(r, I.known_values(case), ftext, ROUTE_FIELDS)
        if d.kind == "question":
            qtext, search_q = ftext, d.query
        elif d.kind == "edit":
            more, follow2, slot2 = _label_items(case, cur, ftext, d.field, d.quote, st)
            items += more
            if follow2:
                follow, slot = follow2, slot2
        elif d.kind == "answer":
            spec = _LEGACY.get(cur.slot)
            if spec and spec in _X_SPECS and spec not in _X_WHOLE:
                cands = extractor(ftext, case, spec)
    # 반영
    if cands:
        from ..services.conversation import _valid_candidate  # noqa: PLC0415
        have = {i["path"] for i in items}
        items += [_it(c.path, c.value) for c in cands if c.path not in have and _valid_candidate(ftext, c)]
    was_current = bool(case.get("allegation_snapshot") and case["allegation_snapshot"]["is_current"])
    after = st.pop("after", None)  # 5~10단계 반영 뒤 덧붙일 안내(late가 정함)
    if items:
        before_ids = [a["id"] for a in case["acts"]]
        items = _cite_duty_items(db, case, items)
        res = A.apply_values(db, case, items, u["id"])
        fixed = [c for c in res.changes if c["old"] not in (None, "") and c["old"] != c["new"] and not c["path"].endswith(_HIDE + ("/date_text",))]
        case = _fresh(db, case["id"])
        pend = st.get("pending") or {}
        if pend.get("act_pos") and not pend.get("act_id"):  # 새로 만든 행위(+N)의 실제 ID로 연도 되묻기를 잇는다
            new = [a for a in case["acts"] if a["id"] not in before_ids]
            if len(new) >= pend["act_pos"]:
                pend["act_id"] = new[pend["act_pos"] - 1]["id"]
        payload = {"text": _ack(res.changes, fixed, st), "changes": res.changes, "undo_message_id": u["id"]}
        pv = _preview(case, res.changes) if step <= 4 else None
        if pv:
            payload.update(preview=pv, preview_head=C.PREVIEW)
        out.append(_msg(db, case, step, "assistant", "applied", payload, rid))
        if place_note:  # AI가 고른 다른 빈 칸에 넣었음을 알린다(되돌리기: '취소해 주세요')
            out.append(_msg(db, case, step, "assistant", "notice", {"text": place_note}, rid))
        npn = late.notice_period_note(case, {c["path"] for c in res.changes}) if step >= 5 else None
        if npn:  # 출석통지서 도달 기한 안내·경고(군인 징계령 제9조①, 사용자 결정 2026-12-05)
            from ..retrieval import knowledge  # noqa: PLC0415
            out.append(_msg(db, case, step, "assistant", "notice", {**npn, "sources": knowledge.get_articles(db, late.NOTICE_SOURCES)}, rid))
        if was_current and case.get("allegation_snapshot") and not case["allegation_snapshot"]["is_current"]:
            out.append(_msg(db, case, step, "assistant", "notice", {"level": "warning", "text": C.SNAPSHOT_STALE}, rid))
        if after == "tally":  # 6단계 표결 반영 뒤: 군인 징계령 제14조제3항 방식으로 계산해 의결 결과를 '제안'하고 확인받는다
            out += _tally_proposal(db, case, step, st, rid)
        if after == "review_guide":  # 7단계 심사청구: 근거 조문 원문과 할 일 안내(청구서는 앱이 만들지 않음)
            from ..retrieval import knowledge  # noqa: PLC0415
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.REVIEW_GUIDE,
                                                                     "sources": knowledge.get_articles(db, ["LAW_MPA:제59조", "ADM_3084:제53조"])}, rid))
        if after == "deferral_limit":  # 7단계 유예: 대상(장교·준사관·부사관의 근신·견책)이 아니면 조문과 함께 안내(2026-12-06)
            from ..retrieval import knowledge  # noqa: PLC0415
            note = late.deferral_limit_note(case)
            if note:
                out.append(_msg(db, case, step, "assistant", "notice", {"level": "warning", "procedural": True, "text": note,
                                                                         "sources": knowledge.get_articles(db, ["DEC_MDD:제21조"])}, rid))
        if after == "gender_check":  # 성범죄·성희롱 사건: 피해자와 같은 성별 위원 3분의 1 이상(징계령 제5조③, 2026-12-06)
            from ..retrieval import knowledge  # noqa: PLC0415
            gnote = late.gender_composition_note(case)
            if gnote:
                note, bad = gnote
                payload = {"level": "warning" if bad else "info", "text": note, "sources": knowledge.get_articles(db, ["DEC_MDD:제5조"])}
                if bad:
                    payload.update({"procedural": True, "highlight": ["위원회 구성에 위법 소지"]})
                out.append(_msg(db, case, step, "assistant", "notice", payload, rid))
        if after == "recusal_advice":  # 6단계 제척 사유(훈령 제30조①)에 해당하는 위원 → 조문 원문과 함께 제외 안내(2026-12-05)
            from ..retrieval import knowledge  # noqa: PLC0415
            note = st.pop("recusal_note", "")
            out.append(_msg(db, case, step, "assistant", "notice", {"level": "warning", "procedural": True, "text": note,
                                                                     "highlight": late.recusal_highlights(note),
                                                                     "sources": knowledge.get_articles(db, ["ADM_3084:제30조", "LAW_MPA:제58조의3"])}, rid))
        if after == "recusal_check":  # 제척 사유를 정하지 못한 답 → 조문 원문(훈령 제30조·군인사법 제58조의3)을 보여 주고 되묻는다
            from ..retrieval import knowledge  # noqa: PLC0415
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.RECUSAL_CHECK_NOTE,
                                                                     "sources": knowledge.get_articles(db, ["ADM_3084:제30조", "LAW_MPA:제58조의3"])}, rid))
        if step in (5, 6) and any(c["path"].endswith("/recusal") for c in res.changes):
            short = late.recusal_shortfall(case)  # 제척 등을 빼면 제5조 구성 인원에 못 미치는지(2026-12-05 사용자 요청)
            if short:
                from ..retrieval import knowledge  # noqa: PLC0415
                out.append(_msg(db, case, step, "assistant", "notice", {"level": "warning", "procedural": True, "text": short,
                                                                         "highlight": [short.split(". ")[0]] if "못 미쳐요" in short else [],
                                                                         "sources": knowledge.get_articles(db, late.MEMBER_SOURCES)}, rid))
        if after == "tally_cmp":  # 의결 결과는 사용자가 말한 값 그대로. 참고 집계와 다르면 다르다고만 알린다(대본 5~10 §3)
            out += _tally_diff(db, case, step, rid)
        if slot and slot != "done":
            out += _advice_msgs(db, case, step, slot, st, rid)
    elif after == "victim_kept":  # 8단계: 3단계에서 정한 결과 통보 희망을 확인만 함
        out.append(_msg(db, case, step, "assistant", "notice", {"text": C.VICTIM_KEPT}, rid))
    elif (ftext or lost) and not follow and not qtext and not flagged and not any(m["type"] == "notice" for m in out) and cur.slot not in ("confirm_snapshot", "done"):
        follow = C.NOTHING + " " + cur.text
    if st.pop("do_snapshot", False):
        snap = case_svc.create_allegation_snapshot(db, case["id"], case["revision"])
        case = _fresh(db, case["id"])
        out.append(_msg(db, case, step, "assistant", "applied", {"text": C.SNAPSHOT_DONE.format(v=snap.get("version", 1)), "changes": []}, rid))
    # 질문 답변(법적 판단은 보류)
    if qtext:
        out.append(_answer_msg(db, case, step, qtext, rid, can_summarize, search_q))
    # 다음 질문 또는 단계 마무리
    if follow:
        out.append(_msg(db, case, step, "assistant", "question", {"slot": slot or "", "text": follow, "act_id": cur.act_id}, rid))
    else:
        if not st.get("pending"):
            auto, case = _auto_surcharge(db, case, step, rid, u["id"])
            out += auto
        nq = _current(case, step, st)
        if nq:
            if nq.act_id:
                st["asked_acts"] = sorted(set(st.get("asked_acts", [])) | {nq.act_id})
            out += _advice_msgs(db, case, step, nq.slot, st, rid)
            out.append(_question_msg(db, case, step, nq, rid))
        elif not st.get("done"):
            st["done"] = True
            out += _advice_msgs(db, case, step, "", st, rid, only_any=True)
            out += _finish(db, case, step, rid)
    _save(db, case["id"], step, st)
    return out


def _edit_target_act(case: dict, step: int, st: dict, cmd) -> dict | None:
    acts = case["acts"]
    if cmd.nth:
        return next((a for a in acts if a["position"] == cmd.nth), None)
    if len(acts) == 1:
        return acts[0]
    cur = _current(case, step, st)
    return _act(case, cur.act_id) if cur and cur.act_id else None


def _edit(db, case, step, st, cmd, text, extractor, u, rid) -> list[dict] | None:
    """말로 고치기·지우기. 처리하지 못하면 None(보통 답으로 읽는다)."""
    out: list[dict] = []
    path = None
    act = None
    if cmd.scope == "act" or cmd.kind == "drop_act":
        act = _edit_target_act(case, step, st, cmd)
        if not act:
            if not case["acts"]:
                return None
            return [_msg(db, case, step, "assistant", "notice", {"text": C.EDIT_WHICH.format(label=cmd.label)}, rid)]
    if cmd.kind == "drop_act":
        A.archive_act(db, case, act["id"], u["id"])
        case = _fresh(db, case["id"])
        out.append(_msg(db, case, step, "assistant", "applied", {"text": C.DROPPED.format(nth=C.NTH.get(cmd.nth, f"{cmd.nth}번째")),
                                                                  "changes": [], "undo_message_id": u["id"]}, rid))
    elif cmd.kind == "clear":
        paths = ([_ap(act["id"], k) for k in ("date_mode", "date_exact", "date_start", "date_end", "date_text", "time_text")]
                 if cmd.key == "when" else [_ap(act["id"], cmd.key) if act else f"/{cmd.scope}/{cmd.key}"])
        res = A.clear_values(db, case, paths, u["id"])
        if not res.changes:
            return [_msg(db, case, step, "assistant", "notice", {"text": C.EDIT_EMPTY.format(label=cmd.label)}, rid)]
        case = _fresh(db, case["id"])
        out.append(_msg(db, case, step, "assistant", "applied", {"text": C.CLEARED.format(label=A_.josa(cmd.label, "을/를")),
                                                                  "changes": res.changes, "undo_message_id": u["id"]}, rid))
    else:  # set
        if act and cmd.key in ED._ACT_SLOT:
            slot = ED._ACT_SLOT[cmd.key]
            if cmd.key == "when":  # 일시는 통째로 다시 받는다
                st.pop("pending", None)
            items, _c, follow, _f = _answer(slot, plan.Question(slot, "", None, act["id"]), case, cmd.value, st, extractor)
            if follow and not items:
                _save(db, case["id"], step, st)
                return [_msg(db, case, step, "assistant", "question", {"slot": slot, "text": follow, "act_id": act["id"]}, rid)]
        elif cmd.ftype in ("date", "datetime"):
            v, follow, _src = late._resolve_dt("edit", cmd.value, st, need_time=cmd.ftype == "datetime")
            st.pop("pending", None)
            if not v:
                return [_msg(db, case, step, "assistant", "notice", {"text": C.EDIT_DATE}, rid)]
            items = [_it(f"/{cmd.scope}/{cmd.key}", v)]
        else:
            path = _ap(act["id"], cmd.key) if act else f"/{cmd.scope}/{cmd.key}"
            items = [_it(path, cmd.value.strip() if cmd.key == "act_sentence" else clean(cmd.value))]  # 직접 고친 문장은 그대로
        if not items:
            return None
        items = _cite_duty_items(db, case, items)
        res = A.apply_values(db, case, items, u["id"])
        case = _fresh(db, case["id"])
        fixed = [c for c in res.changes if c["old"] not in (None, "") and c["old"] != c["new"]]
        payload = {"text": _ack(res.changes, fixed, st), "changes": res.changes, "undo_message_id": u["id"]}
        pv = _preview(case, res.changes) if step <= 4 else None
        if pv:
            payload.update(preview=pv, preview_head=C.PREVIEW)
        out.append(_msg(db, case, step, "assistant", "applied", payload, rid))
    case = _fresh(db, case["id"])
    nq = _current(case, step, st)
    if nq:
        out.append(_question_msg(db, case, step, nq, rid, lead=C.BACK_TO))
    _save(db, case["id"], step, st)
    return out


def _cancel(db: Database, case: dict, step: int, rid) -> list[dict]:
    mid = A.last_undoable(db, case["id"], step)
    if not mid:
        out = [_msg(db, case, step, "assistant", "notice", {"text": C.NOTHING_TO_UNDO}, rid)]
    else:
        try:
            A.undo(db, case["id"], mid, case["revision"])
        except ApiError as e:
            if e.status != 409:
                raise
            return [_msg(db, case, step, "assistant", "notice", {"level": "warning", "text": e.message}, rid)]
        case = _fresh(db, case["id"])
        out = [_msg(db, case, step, "assistant", "applied", {"text": C.UNDONE, "changes": []}, rid)]
    return out + reask(db, _fresh(db, case["id"]), step, rid)


def reask(db: Database, case: dict, step: int, rid) -> list[dict]:
    """되돌리기 뒤 지금 물을 것을 다시 묻는다(되돌린 칸이 비면 그 질문이 다시 나온다)."""
    st = _state(db, case["id"], step)
    st.pop("pending", None)
    st.pop("correcting", None)
    q = _current(case, step, st)
    out = []
    if q:
        st.pop("done", None)
        out.append(_question_msg(db, case, step, q, rid))
    _save(db, case["id"], step, st)
    return out


_FACTS_SKIP = {"act/title", "related_party/linked_act_ids", "case/writer_override", "case/doc_overrides"}


def facts_sections(case: dict) -> list[dict]:
    """사건 기록값으로 만든 정리(모름은 '모름', 없음은 '없음', 빈 칸은 뺌). AI를 쓰지 않는다."""
    def cell(scope: str, fields: dict) -> list[dict]:
        items = []
        for k, spec in F.FIELDS.items():
            sc, key = k.split("/")
            if sc != scope or k in _FACTS_SKIP or spec.type == "id_list":
                continue
            c = fields.get(key) or {}
            st = c.get("knowledge_state")
            if st == "known" and c.get("value") not in (None, "", []):
                items.append({"label": spec.label, "value": _show(c["value"])})
            elif st in ("unknown", "explicitly_none"):
                items.append({"label": spec.label, "value": "모름" if st == "unknown" else "없음"})
        return items
    out = [{"title": "대상자", "items": cell("subject", case["subject"])}]
    for a in case["acts"]:
        out.append({"title": f"{a['position']}번째 일", "items": cell("act", a["fields"])})
    for p in case["parties"]:
        out.append({"title": f"관련자 {plan.val(p['fields'], 'alias') or ''}".strip(), "items": cell("related_party", p["fields"])})
    out.append({"title": "사건 정보", "items": cell("case", case["case_fields"])})
    return [s for s in out if s["items"]]


def _prev_question(db, case_id: str) -> str | None:
    """바로 앞의 규정 질문(최근 메시지 8개 안). 그사이 다른 답(사실 입력)이 끼어 있어도 질문만 본다."""
    from ..domain.util import loads  # noqa: PLC0415
    for r in db.q("SELECT payload_json FROM chat_messages WHERE case_id = ? ORDER BY rowid DESC LIMIT 8", (case_id,)):
        p = loads(r["payload_json"]) or {}
        if p.get("status") in ("cited", "withheld") and p.get("question"):
            # 사용자가 한 말 그대로 돌려준다(합친 검색어가 아님 → 이어 묻기가 계속 쌓이지 않음, 2026-12-02).
            # 앞 질문이 이어 묻기였으면 그 바탕 질문을 쓴다('징계시효는?' → '병사는요?' → '간부는요?'도 징계시효로 찾음).
            return (p.get("follow_up_of") if p.get("search_question") else None) or p["question"]
    return None


def _act_date(case) -> str | None:
    """규정 질문 근거 조문을 고를 기준일: 사건의 행위일(여러 건이면 가장 이른 날, dialogue/duty와 같음). 없으면 None(오늘)."""
    days = []
    for a in case.get("acts") or []:
        v = plan.val(a["fields"], "date_exact") or plan.val(a["fields"], "date_start")
        if isinstance(v, str) and re.match(r"^\d{4}-\d{2}-\d{2}", v):
            days.append(v[:10])
    return min(days) if days else None


def _answer_msg(db, case, step, qtext, rid, can_summarize: bool = False, search_query: str = "") -> dict:
    from ..services import procedure  # noqa: PLC0415
    from ..services.conversation import _procedure_q, _related_articles  # noqa: PLC0415
    def guided():
        b = procedure.briefing(case, step)
        return _msg(db, case, step, "assistant", "answer", {"status": "guided", "question": qtext, "text": b["purpose"] + " " + C.GUIDED,
                                                            "tasks": b["tasks"]}, rid)
    if _procedure_q(db, qtext):  # 지금 단계에서 할 일만 묻는 말. 주제가 있는 질문은 아래 근거 검색으로 간다(2026-12-06)
        return guided()
    from ..retrieval import answer, semantic, terms  # noqa: PLC0415
    prev = _prev_question(db, case["id"])
    joined = answer.follow_up(prev, qtext)  # 이어 묻기: 짧은 후속 질문은 앞 질문과 합쳐 찾는다
    on_date = _act_date(case)  # 행위일에 시행 중인 조문(없으면 오늘). 화면에 기준일을 함께 보인다.
    # AI가 고른 핵심어(원문 구절)는 문장 앞에 붙여 무게를 더한다. 핵심어만으로 찾으면 문장의 다른 뜻('승인은 누가')을 잃는다(실측).
    query = joined or (f"{search_query} {qtext}" if search_query else qtext)
    sources = answer.find_sources(db, query, on_date=on_date, semantic=semantic.get())  # 의미 검색 모델이 있으면 혼합 검색
    if search_query and not joined:
        joined = search_query
    if sources:  # 사용자가 확인한 해석 메모(조문 원문 아님)를 근거 끝에 붙인다(2026-12-02 사용자 요청)
        from ..retrieval import notes  # noqa: PLC0415
        sources = sources + notes.for_sources(db, sources)
    extra = ({"search_question": joined, "follow_up_of": prev} if joined != search_query else {"search_question": joined, "search_keywords": True}) if joined else {}
    if on_date:
        extra["on_date"] = {"date": on_date, "basis": "행위일"}
    if sources:  # 근거 인용 답변(RAG 검색 단계). 답하는 문장 강조는 별도 요청(/messages/{id}/highlight)으로 만든다.
        from ..retrieval import precedents  # noqa: PLC0415
        # 참고 판례(사용자 제공 정리): 근거(sources)와 따로 두어 AI 강조·설명이 판례 요지를 원문처럼 쓰지 않게 한다.
        precs = precedents.for_question(f"{query} {qtext}", sources)
        if precs:
            extra["precedents"] = {"label": precedents.LABEL, "items": precs}
        return _msg(db, case, step, "assistant", "answer", {"status": "cited", "question": qtext, **extra, "text": C.CITED, "sources": sources,
                                                            "term_hints": terms.hints(qtext),
                                                            "highlight": "pending" if can_summarize else "unavailable"}, rid)
    if procedure.is_procedure_question(qtext):  # 절차를 묻는 꼴인데 근거를 못 찾았으면 보류 대신 단계 할 일을 보여 준다
        return guided()
    return _msg(db, case, step, "assistant", "answer", {"status": "withheld", "question": qtext, **extra, "text": C.WITHHELD,
                                                        "related_articles": _related_articles(db, qtext),
                                                        "term_hints": terms.hints(qtext)}, rid)
