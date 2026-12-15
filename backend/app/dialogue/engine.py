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
from ..domain import route
from ..domain.errors import ApiError
from ..inference import extract as X
from ..inference.base import Candidate
from ..repositories.db import Database
from ..services import cases as case_svc
from . import apply as A
from . import charges as CH
from . import concrete, late, plan, when
from . import early as EY
from . import edit as ED
from . import intent as I
from . import place as P
from . import revise as RV
from . import interpret as R
from . import shape as SH
from . import ahead as AH
from . import copy as C
from . import style as ST
from . import structure as SU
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
_ADVICE_ONLY = {"materials": "s03_materials", "acts": "s01_privacy",  # 행위 질문: 개인정보 안내(2026-12-06)
                # 징계의결불요구(서면경고) 경로(2026-12-13): 사전통지·철회 방법·경고장 수여 유의사항
                "prenotice_date": "w05_prenotice", "opinion": "w07_opinion", "subject_duty": "w08_warning"}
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
    if re.search(SH.REMARK + r"요$", t):  # '요'만 떼면 '…거든'이 남는다(Antigravity 91b21f2)
        return t
    if t.endswith("요") and len(t) > 1 and t[-2] not in "어아었았했되해워와봐줘져":
        return t[:-1].rstrip()
    return t


# 여러 일을 나눌 때 앞 일 끝에 남는 연결 어미('…갚아주지 않고,', '…하며')를 맺는다(2026-12-05 사용자 점검).
# 받침 ㅆ인 음절(했·였·었·았·렀·웠·셨·졌 …): 지난 일 서술 + 이음 어미('질렀고')를 꼴로 가린다(2026-12-14: '…소리를 질렀고.'가 남던 결함)
_PAST_SYL = "".join(chr(c) for c in range(0xAC00, 0xD7A4) if (c - 0xAC00) % 28 == 20)
_CONNECTIVE_END = ((re.compile(r"지\s*않(?:고|으며)$"), "지 않았음"), (re.compile(rf"([{_PAST_SYL}])(?:고|으며|며)$"), r"\1음"),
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


# 목적어·부사어 뒤 동사 + 이음 '-고'('고함을 지르고', '물건을 숨기고'). 명사 '보고·창고'로 끝난 말은 앞말이 조사로 끝날 때만 본다.
_OBJ_VERB_GO = re.compile(r"(?:을|를|에게|한테|에서|게)\s+(?:(?:마구|크게|계속|다시|함부로|몰래)\s+)?([가-힣]{1,3})고$")


def _stem_past(stem: str) -> str | None:
    """동사 어간 → 과거 '…었/았' 꼴: '지르' → '질렀', '숨기' → '숨겼', '먹' → '먹었', '잡' → '잡았'(모르면 None)."""
    if not stem or not all("가" <= ch <= "힣" for ch in stem):
        return None
    last = stem[-1]
    code = ord(last) - 0xAC00
    lead, vowel, tail = code // 588, (code // 28) % 21, code % 28
    if stem.endswith("하"):
        return stem[:-1] + "하였"
    if last == "르" and len(stem) >= 2:  # 르 불규칙: 지르 → 질러, 모르 → 몰라
        pc = ord(stem[-2]) - 0xAC00
        if pc % 28:
            return None
        return stem[:-2] + chr(pc + 8 + 0xAC00) + ("랐" if (pc // 28) % 21 in (0, 8) else "렀")
    if tail:  # 받침 있는 어간: 잡 → 잡았, 먹 → 먹었
        return stem + ("았" if vowel in (0, 8) else "었")
    to = {0: 0, 4: 4, 1: 1, 5: 5, 6: 6, 8: 9, 13: 14, 18: 4, 20: 6}.get(vowel)  # ㅏㅓㅐㅔㅕ 그대로, ㅗ→ㅘ, ㅜ→ㅝ, ㅡ→ㅓ, ㅣ→ㅕ
    if to is None:
        return None
    return stem[:-1] + chr(lead * 588 + to * 28 + 20 + 0xAC00)


_TAILS = r"(?:" + SH.REMARK_YO + r")$"
_COLLOQ_TAIL = (
    (re.compile(r"(?:했|하였)" + _TAILS), "했음"),
    (re.compile(r"(?:됐|되었)" + _TAILS), "됨"),
    (re.compile(r"(?<![했됐])(였|었|았|웠|갔|왔|봤|줬|렸|켰|쳤|났|겼|셨|냈|졌)" + _TAILS), r"\1음"),
    (re.compile(r"(있|없)" + _TAILS), r"\1음"),
    (re.compile(r"하" + _TAILS), "함"),
    (re.compile(r"(?:되|돼)" + _TAILS), "됨"),
    (re.compile(r"이" + _TAILS), "임"),
    (re.compile(r"(?<=[가-힣])" + _TAILS), ""),
)


def close_connective(t: str) -> str:
    """끝이 이어지는 말로 끝난 조각을 끝맺는다. 날짜로 나눈 앞 조각('…현금 30만원을 받은 다음')도
    한 항으로 매듭짓는다('…받았음', 2026-12-05 사용자 점검)."""
    t = t.strip().rstrip(",. ")
    # 서술 뒤에 붙은 말끝 '-거든요·-잖아요·-더라고요·-더군요'(까닭·확인·회상을 덧붙이는 말끝)는 서술을 기록 문체로 끝맺는다:
    # '때렸거든요' → '때렸음', '되거든요' → '됨', '하더라고요' → '함'(2026-12-14 감사: '때렸거든요함'·'…있었거든요.'가 서식에 남음;
    # 끝맺음 표는 Antigravity 91b21f2의 _COLLOQ_TAIL을 받아 합침). 서술어 낱말은 바꾸지 않는다.
    for rx, rep in _COLLOQ_TAIL:
        if rx.search(t):
            t = rx.sub(rep, t, count=1).rstrip()
            break
    m = _THEN_END.search(t)
    if m:
        done = _adnominal_past(m.group(1))
        if done:
            return t[: m.start()] + done
    if t.endswith("다가") and len(t) > 2 and "가" <= t[-3] <= "힣" and (ord(t[-3]) - 0xAC00) % 28 == 20:
        return t[:-2] + "음"  # '…갔다가'(지난 일 + 이음 어미) → '…갔음'('갔다가함' 방지, 2026-12-12)
    for rx, rep in _CONNECTIVE_END:
        if rx.search(t):
            return rx.sub(rep, t)
    return ST.bare_predicate(t, "함")  # '…결제하도록 요구' → '…요구함'(2026-12-07)


def formal(text: str) -> str:
    """구어 끝맺음을 기록 문체로(‘받았어요’ → ‘받았음’, ‘했대요’ → ‘했다고 함’)."""
    t = close_connective(re.sub(r"\s+", " ", (text or "").strip()).rstrip(".!~ "))
    for a, b in (("아니에요", "아님"), ("아니예요", "아님"), ("아닙니다", "아님"), ("했대요", "했다고 함"), ("였대요", "였다고 함"), ("었대요", "었다고 함"), ("았대요", "았다고 함"), ("대요", "다고 함"),
                 ("했어요", "했음"), ("했습니다", "했음"), ("였어요", "였음"), ("었어요", "었음"), ("았어요", "았음"),
                 ("해요", "함"), ("있어요", "있음"), ("없어요", "없음"), ("이에요", "임"), ("예요", "임")):
        if t.endswith(a):
            return t[: -len(a)] + b
    # 받침 ㅆ인 지난 일 서술 + '어요/습니다'('끝냈어요'·'마쳤어요'·'알렸습니다'): 낱말 목록 대신 꼴로(2026-12-15 감사 F7a — '었·았'만 보던 결함)
    m = re.search(rf"([{_PAST_SYL}])(?:어요|습니다)$", t)
    if m:
        return t[: m.end(1)] + "음"
    return clean(t)


# 기록 문체 끝맺음(의결서 '나. 징계등 심의대상자의 진술' 등, 2026-12-05 사용자 점검): 마지막 말의 끝만 바꾼다.
_RECORD_END = (
    (re.compile(r"(?:했|하였)(?:어요|어|습니다|다|음|고요|지요|죠|네요|" + SH.REMARK_YO + r")?$"), "함"),
    (re.compile(r"(?:됐|되었)(?:어요|어|습니다|다|음|고요|" + SH.REMARK_YO + r")?$"), "됨"),
    (re.compile(r"(했|였|었|았)대요?$"), r"\1다고 함"),
    (re.compile(r"(?<![했됐])(였|었|았|웠|갔|왔|봤|줬|렸|켰|쳤|났|겼|셨|냈|졌)(?:어요|어|습니다|다|고요|" + SH.REMARK_YO + r")$"), r"\1음"),
    (re.compile(r"(있|없)(?:어요|어|습니다|다|네요|" + SH.REMARK_YO + r")$"), r"\1음"),
    (re.compile(r"아니(?:에요|예요|야|다|ㅂ니다)$|아닙니다$"), "아님"),
    (re.compile(r"(?:해요|해|합니다|한다|하" + SH.REMARK_YO + r")$"), "함"),
    (re.compile(r"(?:이에요|예요|이야|입니다|이다|이" + SH.REMARK_YO + r")$"), "임"),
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


def _close_verb_go(t: str) -> str:
    """행위 마디가 '목적어 + 동사 + -고'로 끝나면 과거로 맺는다: '…고함을 지르고' → '…고함을 질렀음'
    (2026-12-13 사용자 점검: 날짜로 나눈 앞 일이 '지르고'로 끝남). 행위 마디에만 쓴다 — 일반 끝맺음(close_connective)은
    '술을 마시고'를 그대로 두는 2026-12-07 규칙을 지킨다."""
    m = _OBJ_VERB_GO.search(t)
    # 이미 지난 일인 어간('했고'·'하였고' — 받침 ㅆ)은 다른 규칙이 맺는다('했었다'·'하였었다'가 되지 않게)
    if m and (ord(m.group(1)[-1]) - 0xAC00) % 28 != 20:
        done = _stem_past(m.group(1))
        if done:
            return t[: m.start(1)] + done + "음"
    return t


def _content_of(clause: str) -> str:
    t = clause.strip().rstrip(",. ")
    t = re.sub(r"(했|였|었|았)(?:고|어요|습니다|다)$", r"\1음", t)
    return close_connective(_close_verb_go(t))


import contextvars as _cv  # noqa: E402

# 이번 턴에 쓸 구조 해석기(실제 AI 모델이 있을 때만 handle이 넣는다)
_STRUCTURER: "_cv.ContextVar[SU.Asker | None]" = _cv.ContextVar("structurer", default=None)
_POLISHER: "_cv.ContextVar" = _cv.ContextVar("polisher", default=None)  # 혐의사실 문장 다듬기(dialogue/polish)
_KINDER: "_cv.ContextVar" = _cv.ContextVar("kinder", default=None)  # 비위 유형 판정 보조(dialogue/kinds, 감사 6.2-2)
_CHANGER: "_cv.ContextVar" = _cv.ContextVar("changer", default=None)  # 4단계 달라진 점 AI 해석(dialogue/change)
# 다듬기를 별도 요청으로 미루는가(화면: '정리하고 있어요' 알림 → /polish 요청 → 결과·단계 정리, 2026-12-11 사용자 요청)
_POLISH_LATER: "_cv.ContextVar" = _cv.ContextVar("polish_later", default=False)
_RECOMMENDER: "_cv.ContextVar" = _cv.ContextVar("recommender", default=None)  # 의무 조항·건명 AI 추천(dialogue/recommend)
_DB: "_cv.ContextVar" = _cv.ContextVar("db", default=None)  # 이번 턴의 DB(보인 추천 목록을 읽는 곳에서 씀)


# ---------- 보인 추천 목록(2026-12-11): AI 추천은 부를 때마다 다를 수 있어, 화면에 보인 목록을 저장해 번호 고르기에 쓴다 ----------
_REC_WIDGET = "recommend"


def _rec_sig(*parts) -> str:
    import hashlib  # noqa: PLC0415
    return hashlib.sha1("\x1f".join(str(p or "") for p in parts).encode()).hexdigest()


def _rec_shown(db, case_id: str, act_id: str, kind: str, sig: str) -> list[dict] | None:
    d = case_svc.get_drafts(db, case_id, 2).get(_REC_WIDGET)
    got = ((d or {}).get("content") or {}).get(act_id, {}).get(kind) if d else None
    return got["recs"] if got and got.get("sig") == sig else None


def _rec_keep(db, case_id: str, act_id: str, kind: str, sig: str, recs: list[dict]) -> None:
    d = case_svc.get_drafts(db, case_id, 2).get(_REC_WIDGET)
    cont = dict((d or {}).get("content") or {})
    cont[act_id] = {**cont.get(act_id, {}), kind: {"sig": sig, "recs": recs}}
    case_svc.save_draft(db, case_id, 2, _REC_WIDGET, cont)


# ── 2단계 추천 미리 계산·기다림 화면(2026-12-14 사용자 요청) ─────────────────────────────────────────
_RECOMMEND_LATER: "_cv.ContextVar" = _cv.ContextVar("recommend_later", default=False)


def _rec_prompt(db, case, a: dict, kind: str):
    """이 일의 추천 AI 호출 입력(지시문·입력 글·형식·출력 한도). 입력 글이 없으면 None(AI를 부르지 않는 경우)."""
    from . import recommend as RC  # noqa: PLC0415
    f = a["fields"]
    if kind == "duty":
        hint = plan.val(f, "specific") or plan.val(f, "content")
        return RC.duty_prompt(db, hint, plan.val(f, "date_exact") or plan.val(f, "date_start")) if hint else None
    text = RC.charge_text(a)
    return RC.charge_prompt(text, CH.subject_class(case)) if text else None


def recommend_jobs(db, case) -> list[tuple]:
    """2단계에서 앞으로 물을 추천 호출(묻는 순서: 일마다 의무 조항 → 징계건명). 이미 정한 칸·이미 보인 목록은 뺀다."""
    jobs = []
    for a in sorted(case.get("acts", []), key=lambda x: x.get("position") or 0):
        f = a["fields"]
        for kind, field in (("duty", "duty_basis"), ("charge", "charge_category")):
            if plan.val(f, field):
                continue
            pr = _rec_prompt(db, case, a, kind)
            if pr:
                jobs.append(pr)
    return jobs


def plan_ahead(db, case, recommender) -> None:
    """뒤에서 미리 돌릴 추천 호출을 정한다(미리 계산을 지원하는 추천 AI일 때만, 사건 정보는 메모리에만)."""
    if recommender is None or not hasattr(recommender, "plan"):
        return
    try:
        recommender.plan(recommend_jobs(db, case))
    except Exception:  # noqa: BLE001 — 미리 계산은 보조 기능
        pass


def _rec_wait(db, case, q: plan.Question) -> float:
    """이 추천 질문을 보이기까지 걸릴 예상 시간(초). 보인 목록이 있거나 AI를 부르지 않으면 0."""
    ai = _RECOMMENDER.get()
    if ai is None or not hasattr(ai, "estimate") or not q.act_id or q.slot not in ("duty", "charge"):
        return 0.0
    a = _act(case, q.act_id)
    if not a:
        return 0.0
    f = a["fields"]
    if q.slot == "duty":
        sig = _rec_sig(plan.val(f, "charge_category"), plan.val(f, "date_exact") or plan.val(f, "date_start"),
                       plan.val(f, "specific") or plan.val(f, "content"))
    else:
        sig = _rec_sig(*(plan.val(f, k) for k in ("content", "specific", "title", "on_duty", "location")),
                       CH.subject_class(case), plan.val(f, "duty_basis"))
    if _rec_shown(db, case["id"], q.act_id, q.slot, sig) is not None:
        return 0.0
    pr = _rec_prompt(db, case, a, q.slot)
    return ai.estimate(pr[0], pr[1], pr[3]) if pr else 0.0


def _act_label(case, act_id: str) -> str:
    """'첫 번째 일(12. 3. 14:00경 행정반)' — 기다림 화면에 지금 추천하는 일을 밝힌다(일이 하나면 '이 일')."""
    acts = sorted(case.get("acts", []), key=lambda x: x.get("position") or 0)
    a = _act(case, act_id)
    if not a:
        return "이 일"
    f = a["fields"]
    from ..services import allegation as AL_  # noqa: PLC0415
    when, _end = AL_._when_phrase(f)  # noqa: SLF001
    bits = " ".join(x for x in ("" if when.startswith("일시불상") else when, plan.val(f, "location") or "") if x)
    if len(acts) == 1:
        return f"이 일({bits})" if bits else "이 일"
    n = next((i for i, x in enumerate(acts, 1) if x["id"] == act_id), 1)
    ordn = _ORD_KO.get(n, f"{n}번째")
    return f"{ordn} 일({bits})" if bits else f"{ordn} 일"


def _structured(text: str) -> "list[SU.Part] | None":
    """행위 답을 AI가 나누고 끝맺은 조각들. 단순한 말(SU.simple)·AI 없음·검사 실패는 None."""
    ask = _STRUCTURER.get()
    if ask is None or SU.simple(text):
        return None
    raw = ask(text)
    review = SU.hint(text, raw)
    if review:
        # 날짜 역할이 문장 꼴과 맞지 않으면(2026-12-14): ① AI가 낸 행위 수·끝맺음은 두고 행위 시작 날짜만 꼴로 다시 고르고,
        # ② 그래도 안 되면 까닭과 꼴을 알려 한 번 다시 묻고, ③ 그래도 맞지 않으면 규칙 결과(apply가 None)
        fixed = SU.reconcile(text, raw)
        if fixed:
            return SU.apply(text, fixed)
        try:
            raw = ask(text, review)
        except TypeError:  # 검토 글을 받지 않는 구조 해석기(시험용 가짜 등)
            return None
        raw = SU.reconcile(text, raw) or raw if SU.hint(text, raw) else raw
    return SU.apply(text, raw)


def _act_clauses(text: str) -> "list[tuple[str, list | None]]":
    """행위 답을 나눈 조각과 조각마다의 날짜 역할(AI가 정하지 않았으면 None).
    AI는 날짜에서만 자를 수 있다. 날짜로 나뉘지 않는 말을 규칙이 이음말로 나눴는데 AI가 한 조각으로 돌려주면 규칙의 나눔을 살린다
    (2026-12-08 외부 검토: 날짜 하나에 두 행위를 말하면 AI 결과가 규칙 분할을 덮어씀). 끝맺음은 AI가 다듬은 글에서 그대로 따른다.
    뒤 조각에 날짜가 있으면 그 날짜의 역할을 AI가 정한 것이므로 AI가 본 한 조각을 둔다."""
    rule = _split_acts(text) or [text]
    parts = _structured(text)
    if not parts:
        return [(c, None) for c in rule]
    if len(parts) == 1 and len(rule) > 1 and len(_split_by_dates(text)) == 1:
        sub = _split_conj(parts[0].text)
        if len(sub) == len(rule) and not any(X.find_dates(c, known_only=False) for c in sub[1:]):
            return [(sub[0], list(parts[0].roles)), *[(c, None) for c in sub[1:]]]
    return [(p.text, list(p.roles)) for p in parts]


def _says_act(text: str) -> bool | None:
    """행위 질문에서 이 말이 비위사실을 말한 것인가(2026-12-07 'AI 적극 활용').
    겉모양이 뚜렷이 단순한 지난 일 서술은 규칙으로 '그렇다', 그 밖은 구조 해석 AI의 판단. AI가 없거나 읽지 못했으면 None(예전 길)."""
    ask = _STRUCTURER.get()
    if ask is None or not text.strip():
        return None
    if SU.simple(text):
        return None if I.likely_question(text) else True
    return SU.is_act(ask(text))


def _split_by_dates(text: str) -> list[str]:
    """날짜를 기준으로 여러 일을 나눈다(2026-12-05 사용자 점검: '12. 1. …하지 않고, 12. 3.에는 …했어').
    두 번째 이후 날짜 앞에 실제 내용(한글 4자 이상)이 있고 문장 속 일시(when.inner_date)가 아닐 때만 나눈다.
    '12월 1일과 12월 3일에 두 번 …'처럼 날짜만 나열한 경우는 같은 일을 여러 번 한 것으로 보고 나누지 않는다."""
    hits = X.find_dates(text, known_only=False)
    cuts = []
    for prev, h in zip(hits, hits[1:]):
        if when.has_content(text[prev.end:h.start]) and not when.inner_date(text, prev.end, h.start, h.end, prev.quote):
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
        for i in range(len(segs) - 1):
            # '…훔쳤고 이 사실이 | 11. 25. 신고로 드러났다' — 끝난 마디 뒤에 남은 주어는 다음 일의 주어다(2026-12-12)
            m = _TAIL_SUBJECT.search(segs[i])
            d = _DT_PHRASE.match(segs[i + 1])
            if m and d:
                segs[i], tail = segs[i][: m.start(1)].rstrip(" ,"), m.group(1)
                segs[i + 1] = segs[i + 1][: d.end()].rstrip() + " " + tail + " " + segs[i + 1][d.end():].lstrip()
        return [_comma_conj(seg) for seg in segs]
    return _split_conj(text)


_TAIL_SUBJECT = re.compile(r"(?:[았었였했갔왔쳤겼렸졌됐]고|,)\s+((?:[가-힣]+\s+){0,2}[가-힣]*[^에서로\s](?:이|가|은|는))\s*$")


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


# 따옴표 없이 옮긴 말 끝의 물음표('…안 해?라고 소리를 질렀대요', '…안 해? 라고 …'): 질문이 아니라 한 말의 인용이다(2026-12-13 사용자 점검)
_SAID_AFTER = r"(?:이?라고|하고|하며|하면서|라며|라면서|라는|란\s*말)"
_SAID_Q = re.compile(r"[?？](?=\s*[”\"’']?\s*" + _SAID_AFTER + ")")


def _bare(text: str) -> str:
    """따옴표 안(실제로 한 말 인용)을 지운 문장 — 모름·부정·질문 판정용."""
    return _SAID_Q.sub(" ", _QUOTED.sub(" ", text or ""))


def _is_unknown(text: str) -> bool:
    b = _bare(text).strip()
    return len(b) <= _UNKNOWN_MAX and bool(_UNKNOWN.search(b))


_ONE_FIELD = {"duty", "charge", "change", "decision", "execution", "not_required_reason", "materials", "material_dates",
              "victim_request", "victim_prefs", "warning", "subject_duty", "future_attitude"}


def _undecided_all(step: int, slot: str, text: str, reads=None) -> bool:
    """2~4단계의 한 칸 질문: 모든 문장이 '아직 모른다·정하지 못했다'거나 나중에 답하겠다는 꼴이고, 그중 하나는 모른다는 꼴(2026-12-06).
    이어 말한 마디 가운데 그 칸의 값을 말한 마디가 있으면 아니다('진술서는 받았는데 CCTV는 아직 못 받았어요', 2026-12-07 감사).
    값을 말했는지는 그 칸의 규칙(reads)으로 본다: 이미 아는 사실을 받는 마디('신청한 건 맞는데 언제 했는지는 모르겠어요')는
    값이 아니다. 알아보는 동작의 마디('확인해 봤는데 아직 모르겠어요')도 값이 아니다."""
    if not (2 <= step <= 4) or slot not in _ONE_FIELD:
        return False
    ss = SH.sentences(_bare(text))
    if not (ss and any(SH.undecided(x) for x in ss) and all(SH.undecided(x) or SH.defers(x) for x in ss)):
        return False
    cls = [c for x in ss for c in SH.clauses(x)]
    if cls and SH.undecided(cls[-1]) and not SH.own_topic(cls[-1]):
        return True     # 제 주제어 없이 맺은 '(까닭)이라 아직 모르겠다'는 앞 마디의 말까지 모른다는 뜻이다(3차 점검)
    # 알아보는 동작의 마디('확인해 봤는데')는 값이 아니다. 제 주제어가 있는 마디('고지는 마쳤는데')는 그 칸의 규칙으로 본다
    return all(SH.undecided(c) or SH.defers(c) or (SH.inquires(c) and not SH.own_topic(c)) or (reads is not None and not reads(c))
               for c in cls)


def _defers_all(step: int, slot: str, text: str) -> bool:
    """모든 문장이 나중에 답하겠다는 말('좀 더 볼게요'): 저장하지 않고 기다린다."""
    ss = SH.sentences(_bare(text))
    return 2 <= step <= 4 and slot not in _FREE_SLOTS and bool(ss) and all(SH.defers(x) for x in ss)


def _defers_current(case: dict, st: dict, cur: plan.Question, text: str) -> bool:
    """주제어로 지금 질문을 미루는 마디가 있는가('사유는 좀 이따 쓰고 집행 여건 먼저요'): 미룬 주제어의 중심어가 지금 질문의
    칸 이름·질문 글의 낱말이면 지금 칸에 아무것도 넣지 않는다(뒤 말을 지금 칸의 값으로 받지 않음, 2026-12-07)."""
    if cur.slot == "done":
        return False
    words = {w for lab in _slot_labels(cur, case, st) for w in _WORD2.findall(lab)} | _question_words(cur.text)
    for x in SH.sentences(_bare(text)):
        t = SH.deferred_topic(x)
        if t and _HEAD_JOSA.sub("", t.split()[-1]) in words:
            return True
    return False


def _is_no(text: str) -> bool:
    return bool(_NEG.search(_bare(text)))


def _short_no(text: str) -> bool:
    """'없어요'·'아닙니다'처럼 짧게 부정만 한 답(사실을 함께 말한 문장은 아님)."""
    b = _bare(text).strip(" .,!~")
    return len(b) <= 12 and _is_no(b)


_PLACE_STOP = r"(?:을|를|이|가|은|는|에게|한테|께|로|와|과|고|며|서|게|도|만|에|하여|해서|없이)$"
_LOC_DATE = re.compile(r"(?<![\d.])\d{1,2}\s*\.\s*\d{1,2}\s*\.(?!\s*\d+\s*(?:[a-zA-Z가-힣%]))|\d{1,2}\s*월\s*\d{1,2}\s*일")


def _clause_start(before: str) -> bool:
    """앞말이 없거나, 쉼표·마침표로 끝났거나, 지난 일 서술의 이음꼴(받침 ㅆ + 고·으며·는데)로 끝났는가 — 새 마디의 첫머리."""
    b = before.rstrip()
    if not b or b[-1] in ",.!?":
        return True
    w = b.split()[-1]
    mm = re.search(r"([가-힣])(?:고|으며|는데)$", w)
    return bool(mm) and (ord(mm.group(1)) - 0xAC00) % 28 == 20  # 받침 ㅆ('때렸고·했으며' — '창고·하고'는 아님)


def _loc(text: str) -> str | None:
    """'어제 생활관에서' → '생활관'(때를 나타내는 말은 장소가 아님)."""
    dates = list(_LOC_DATE.finditer(text))
    if len(dates) > 1:  # 둘째 날짜 뒤 마디('… 11. 18. 부대 자체 조사에서 적발됨')는 행위 장소가 아니다(2026-12-12)
        text = text[: dates[1].start()]
    m = re.search(r"(\S+(?:\s\S+)?)에서\s", text)
    if not m:
        return None
    toks = [t for t in m.group(1).split() if not _TIMEWORD.match(t) and not re.fullmatch(r"[\d.\-/:~]+", t)]
    words = m.group(1).split()
    if len(words) == 2 and re.search(r"(?:은|는|던)$", words[0]):
        # 꾸미는 말('…않은 상태에서', '…근무하던 초소에서') 뒤의 '…에서'는 앞말과 한 마디라 장소만 떼면 문장이 깨진다 —
        # 꾸밈인지 주제어('피해자는')인지 꼴로 가를 수 없으므로 규칙은 정하지 않는다(위와 같음).
        return None
    while len(toks) > 1 and re.search(r"(?:을|를|이|가|은|는|에게|한테|께|로|으로)$", toks[0]):  # 와·과는 부서 이름 끝(인사기획과)과 겹쳐 보지 않는다
        toks = toks[1:]  # '트럭을 영내에서' → '영내'(조사가 붙은 앞 낱말은 장소를 꾸미는 말이 아님)
    if len(toks) == 2 and len(toks[0]) == 1 and toks == words and _clause_start(text[: m.start()]):
        # 끝난 마디(‘…때렸고’·쉼표·문장 첫머리) 바로 뒤의 한 글자 말은 장소 이름이 아니라 이음말이다
        # ('…때렸고 또 행정반에서' → '또 행정반'으로 적히던 것, 2026-12-15 사용자 요청). '부대 앞 카페'처럼 명사 뒤의 '앞'은 그대로
        toks = toks[1:]
    if len(toks) == 2 and toks == m.group(1).split():
        # '부대 자체 조사에서' — 조사 없이 이어진 앞 이름도 장소 이름의 일부다(두 낱말만 떼면 '부대'가 홀로 남음, 2026-12-12).
        # 앞 이름 바로 앞이 문장 첫머리·날짜·때 낱말·조사가 붙은 말일 때만(이름 묶음의 시작이 뚜렷할 때만) 넓힌다.
        before = text[: m.start()].split()
        edge = lambda w: bool(re.fullmatch(r"[\d.\-/:~]+", w) or _TIMEWORD.match(w) or re.search(_PLACE_STOP, w))  # noqa: E731
        for k in (1, 2):
            if len(before) >= k and all(re.fullmatch(r"[가-힣A-Za-z0-9]+", w) and not edge(w) and not re.match(r"\d+[A-Za-z%]", w) for w in before[-k:]) \
                    and (len(before) == k or edge(before[-k - 1])):
                toks = before[-k:] + toks
                break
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
_CTX_STOP = {"시간", "시각", "사용", "시간이", "시간은", "아니라", "아니고", "말고", "였어", "이었어"}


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
    if not m or len(_MONEY.findall(text)) != 1 or RV._PART_OF.search(text[:m.start()]):  # '받은 돈 중에 20만원은' = 일부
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


# 달라진 것이 없다는 말: 바뀌다·달라지다·변하다(변경·수정)를 부정하거나('안 바뀌었어요', '바뀌지 않았어요'),
# 그 꾸밈꼴 뒤 '것·점·부분 …이 없다'('바뀐 건 없어요', '변한 게 없어요') — 동사 갈래로 읽는다(2026-12-07 감사)
_CHG_STEM = r"(?:바뀌|바뀐|바꾼|바뀔|달라지|달라진|달라질|다른|변하|변한|변경|변경된|변동|수정|수정된|정정)"
_NO_CHANGE = re.compile(r"변경\s*없|^\s*없|그대로|같아|같습니다|^\s*(?:아니요|아뇨)"
                        r"|" + _CHG_STEM + r"\s*(?:게|것|거|건|걸|점|부분|내용|사항|데)?\s*(?:은|는|이|가|도)?\s*(?:하나도|전혀|별로|특별히|딱히)?\s*없"
                        r"|(?<![가-힣])(?:안|못)\s*(?:바뀌|바뀌었|바뀜|달라지|달라졌|변하|변했|변경)"
                        r"|(?:바뀌|달라지|변하|변경되)지\s*(?:않|안)")


def _acts_lines(case: dict) -> str:
    acts = [a for a in case["acts"] if RV.sentence_of(case, a)]
    if len(acts) == 1:
        return RV.sentence_of(case, acts[0])
    return "\n".join(f"{_ORD_KO.get(a['position'], str(a['position']) + ' 번째')} 일: {RV.sentence_of(case, a)}" for a in acts)


_ORD_KO = {1: "첫 번째", 2: "두 번째", 3: "세 번째", 4: "네 번째", 5: "다섯 번째"}


def _listed_date_items(case: dict, own: str, text: str, n: int | None, st: dict, flags: list[str], strict: bool) -> list[dict]:
    """달라진 점에서 한 일의 날짜를 여럿 말한 꼴 → 그 일의 기간(첫 날~끝 날)·횟수. 시각이 적혀 있던 일은 나머지 때의 시각을 묻는다.
    strict: 새 값 쪽(‘…이 아니라’ 뒤)에 날짜를 늘어놓은 말만(‘부터·까지’ 기간 정정은 해석기가 읽는다)."""
    target = next((a for a in case["acts"] if a["position"] == (n or 1)), None)
    if not target:
        return []
    prev_d = plan.val(target["fields"], "date_exact") or plan.val(target["fields"], "date_start")
    src = own
    if strict:
        sp = RV._split_contrast(own)  # noqa: SLF001 — 'A가 아니라 B'·'A라고 했는데 B'·'A에서 B로 정정'의 B쪽만
        src = sp[1] if sp else own
        if re.search(r"부터|까지|~", src):
            return []
    w = when.parse(src, prev_year=int(prev_d[:4]) if prev_d else None)
    if len(w.dates) < 2:
        return []
    out = [i for i in _when_items(target["id"], w) if not i["path"].endswith("time_text")]
    cnts = list(re.finditer(r"(한|두|세|네|다섯|\d+)\s*(?:번|회)", text))  # '한 번이 아니라 세 번' → 마지막 것
    out.append(_it(_ap(target["id"], "count_text"), _count(cnts[-1].group(0)) if cnts else f"총 {len(w.dates)}회"))
    if plan.val(target["fields"], "time_text"):
        flags.append("more_times")
        st["more_times_act"] = target["id"]
    return out


def _change_items(case: dict, text: str, st: dict, flags: list[str]) -> tuple[list[dict], str | None]:
    """4단계 '달라진 점'(2026-12-06 사용자 요청): 달라진 내용을 혐의사실(행위 칸·문장)에서 찾아 고친다(`revise.read`).
    - 읽어서 고칠 것이 있으면 '변경 있음'과 함께 반영한다.
    - 어느 일인지 가릴 수 없으면 번호를 묻고(말은 기억해 두었다가 번호만 답해도 다시 읽는다), 어느 값인지 가릴 수 없거나
      달라졌다고만 하면 지금 혐의사실 문장을 보여 주고 어디가 어떻게 달라졌는지 묻는다(저장하지 않음).
      두 번째에도 읽지 못하면 '변경 있음'만 적고 문장은 그대로 둔다고 알린다(같은 질문을 되풀이하지 않음).
    - 말한 새 값이 이미 혐의사실에 적힌 값이면 고치지 않고 알린다."""
    n = _nth(text)
    from . import change as CG  # noqa: PLC0415
    text = RV.sino_digits(text)  # '칠십만 원' → '70만 원'(규칙이 금액으로 읽게)
    ai_on = _CHANGER.get() is not None
    if not ai_on:  # AI가 없을 때의 대체 경로: 보류·미확인을 꼴로 가른다(AI가 있으면 AI 판단 종류 '보류'·'확인중'으로)
        if SH.intends(text) and _LATER_DO.search(text) and not _CORRECTS.search(text) and not re.search(r"\d", text):
            st.pop("change_text", None)  # '오늘 당직이라 이따 마저 할게요': 나중에 하겠다는 말 — 저장하지 않고 기다린다
            return [], C.HOLD
        if _unconfirmed_change(text):  # 'A였는지 B였는지 확실치 않대요'·'…일지도 몰라요'·'확인 중': 확인되지 않은 것은 고치지 않는다
            st.pop("change_text", None)
            return [], C.CHANGE_UNCONFIRMED.format(said=_short(text))
    rv = RV.read(case, text, n)
    # 다른 칸의 날짜를 말한 문장('…신청일을 12월 3일로 고쳐 주세요')은 행위 날짜 규칙에 쓰지 않는다
    own = " ".join(x for x in SH.sentences(text) if not RV.OTHER_DT.search(x)) or ("" if RV.OTHER_DT.search(text) else text)
    prev = st.get("change_text")
    if not rv.said and n is not None and prev:   # '두 번째 일이에요': 앞서 어느 일인지 물은 말을 그 번호로 다시 읽는다
        rv = RV.read(case, prev, n)
    # 새 값 쪽(‘…이 아니라’ 뒤)에 날짜를 여럿 늘어놓은 말('한 번이 아니라 11월 3일, 7일, 10일 세 번')은 한 값의 정정이 아니라
    # 여러 차례로 바뀐 것: 기간·횟수로 적는다(해석기가 횟수만 바꾸고 끝내지 않게, 2026-12-07)
    listed = _listed_date_items(case, own, text, n, st, flags, strict=True)
    simple = len(text.strip()) <= 15 and not re.search(r"\d", text) and bool(_NO_CHANGE.search(text))  # '없어요'·'그대로예요'
    if ai_on and not simple:
        # AI가 먼저 읽는다(규칙 결과는 대조 후보). 규칙이 말 속 값을 모두 쓴 결과가 있으면 그것이 우선이고,
        # 규칙이 못 읽었거나 일부만 읽은 말은 AI의 검증된 결과·판단 종류로 응답한다.
        cand = listed or _added_phrase(case, text, n) or rv.items or _verb_change(case, text, n)
        covered = bool(cand) and _rule_covers(case, text, cand, n)
        if covered and _ai_disagrees(case, text, n, st, cand):
            covered = False  # 규칙이 읽은 칸과 AI가 가리킨 구절의 칸이 다르다: 규칙 결과를 그대로 쓰지 않고 AI 경로로 그 말에 맞게 응답
        res = _change_ai_first(case, text, n, st, covered, partial=bool(cand) and not covered)
        if res is not None:
            return res
        st["_change_ai_done"] = 1
    if listed:
        st.pop("change_text", None)
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", "changed")] + listed, None
    added = _added_phrase(case, text, n)  # 'A 말고 B도 …'는 바꾸는 말이 아니라 더한 말(칸 읽기보다 먼저, 2026-12-13 실측)
    if added:
        st.pop("change_text", None)
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", "changed")] + added, None
    if rv.items:
        if ai_on and not _rule_covers(case, text, rv.items, n):
            # AI가 읽고도 고칠 곳을 정하지 못했고 규칙은 말 속 값을 다 쓰지 못했다: 일부만 저장하지 않고 읽은 것과 남은 값을 짚어 묻는다
            # (AI가 없으면 예전처럼 규칙 결과 — AI가 있을 때가 없을 때보다 나빠지지 않게)
            st.pop("_change_ai_done", None)
            st["change_text"] = text
            return [], _partial_reply(case, text, rv.items, n)
        st.pop("change_text", None)
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", "changed")] + _with_sentence(case, rv.items), None
    extra = _verb_change(case, text, n)  # 바뀐 행위 동사('때린 게 아니라 밀친 거였대요', 2026-12-13 실측)
    if extra:
        st.pop("change_text", None)
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", "changed")] + extra, None
    if rv.same:
        st.pop("change_text", None)
        st.pop("change_retry", None)
        st["after"], st["change_note"] = "change_note", C.CHANGE_SAME
        return [_it("/case/allegation_change", "none")], None
    if not rv.said and not when.parse(own).dates and _NO_CHANGE.search(text):
        st.pop("change_text", None)
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", "none")], None
    ai_done = bool(st.pop("_change_ai_done", None))
    if rv.ask == "act":
        # 규칙이 어느 일인지 못 정한 말: AI가 고칠 구절을 고르고, 코드가 그 구절이 그 일에만 있는지 확인한 때만 반영
        ai = None if ai_done else _change_by_ai(case, text, n, st)
        if ai is not None and ai[0]:
            return ai
        st["change_text"] = text
        return [], C.CHANGE_WHICH_ACT.format(acts=_acts_lines(case))
    # AI가 있으면 예전 안전망 규칙(장소·금액 짐작)보다 먼저 읽는다: AI가 고치거나(검증 통과) 새 행위·없음으로 본 말은 그대로,
    # AI가 고칠 곳을 확정하지 못한 말만 안전망 규칙이 본다(2026-12-13: '상품권 20만원도 같이'를 금액 규칙이 현금 50만원 → 20만원으로 바꾼 결함)
    ai = _change_by_ai(case, text, n, st) if not rv.ask and not ai_done else None
    if ai is not None and (ai[0] or C.CHANGE_AI_NEW_ACT_NOTE in (ai[1] or "")):
        return ai
    # 해석기가 읽지 못한 꼴: 예전 규칙(‘…한 장소가 ○○였대’, 낱말 앞 금액 넣기, 여러 날짜 → 기간·횟수)
    old: list[dict] = []
    if not rv.ask:
        old = [] if CG._DROP.search(text) else (_place_change(case, text, n) or _amount_change(case, text, n))  # 빼 달라는 말에 값을 넣지 않는다
        old += _listed_date_items(case, own, text, n, st, flags, strict=False)
    if old:
        st.pop("change_text", None)
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", "changed")] + old, None
    if ai is not None:  # 규칙이 못 읽은 말: AI의 그 말에 맞는 응답(2026-12-13 사용자 지시)
        return ai
    if st.get("change_retry"):
        st.pop("change_text", None)
        st.pop("change_retry", None)
        st["after"], st["change_note"] = "change_note", C.CHANGE_KEPT
        return [_it("/case/allegation_change", "changed")], None
    st["change_retry"] = 1
    st.pop("change_text", None)
    return [], _unread_reply(case, text, n)


def _ai_disagrees(case: dict, text: str, n: int | None, st: dict, cand: list[dict]) -> bool:
    """AI가 '고침'으로 읽고 가리킨 구절(검증에 걸려도)이 든 칸과 규칙이 바꾼 칸이 하나도 겹치지 않는다
    ('동기한테 보고하지 마라고 시켰답니다': 규칙은 칸 이름 '동기'로 읽어 동기 칸을, AI는 행위 내용을 가리킴).
    AI가 읽은 결과는 그 말의 처리에 다시 쓴다(같은 말을 두 번 묻지 않음)."""
    from . import change as CG  # noqa: PLC0415
    ask = _CHANGER.get()
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    if not ask or not acts:
        return False
    prev = st.get("change_text")
    said = f"{prev} ({_ORD_KO.get(n, '그')} 일 이야기예요)" if (n is not None and prev and len(text) <= 15) else text
    r = ask(acts, said)
    st["_change_pre"] = r
    if r is None or r.kind != "고침" or r.edits or not r.refused:
        return False
    olds = [w.partition(":")[2] for w in r.refused if ":" in w]
    ai_keys = {k for a in acts for o in olds for k in ("content", "location", "target", "means", "amount", "circumstance", "count_text")
               if o and CG._squash(o) in CG._squash(CG._val(a["fields"], k))}  # noqa: SLF001
    rule_keys = {it["path"].rsplit("/", 1)[-1] for it in cand if it.get("path", "").startswith("/acts/")}
    rule_keys -= {"specific", "title", "act_sentence"}
    return bool(ai_keys) and bool(rule_keys) and not (ai_keys & rule_keys)


def _change_ai_first(case: dict, text: str, n: int | None, st: dict, covered: bool, partial: bool) -> tuple[list[dict], str | None] | None:
    """AI가 먼저 읽은 '달라진 점'의 처리. None이면 규칙 경로로(규칙 결과가 말 속 값을 모두 쓴 경우 포함).
    AI 판단 종류: 고침(검증 통과분 반영) · 없음 · 확인중(고치지 않음) · 보류(기다림) · 모름 · 새행위·불명(그 말에 맞는 물음)."""
    from . import change as CG  # noqa: PLC0415

    ask = _CHANGER.get()
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    prev = st.get("change_text")
    said = f"{prev} ({_ORD_KO.get(n, '그')} 일 이야기예요)" if (n is not None and prev and len(text) <= 15) else text
    r = st.pop("_change_pre", None) or (ask(acts, said) if ask and acts else None)
    if r is None:
        return None
    if r.kind == "질문":  # AI가 규정·절차를 묻는 말로 봤다: 저장하지 않고 그 말을 짚어 질문인지 답인지 확인한다
        st.pop("change_text", None)
        st["pending"] = {"need": "q_or_a", "text": text}
        return [], C.Q_OR_A.format(text=text)
    if r.kind == "경과" and not r.edits:  # 조사·처리 경과나 관계없는 말: 혐의사실도 '변경 없음'도 적지 않는다
        st.pop("change_text", None)
        return [], C.CHANGE_PROGRESS.format(said=_short(text))
    if covered and not r.edits:  # 규칙은 말 속 값을 모두 읽었고 AI는 검증을 통과한 고침이 없다: 규칙 결과로(AI가 확인중으로 보면 저장하지 않음)
        if r.kind == "확인중" or CG.unsure_said(text):  # 확인 전·가능성뿐인 말은 규칙이 값을 읽었어도 사실로 적지 않는다(사실 보호 검사)
            st.pop("change_text", None)
            return [], C.CHANGE_UNCONFIRMED.format(said=_short(text))
        return None
    # AI가 원문과 대조해 검증된 고침을 냈으면 그것을 먼저 쓴다(규칙의 낱말 바꾸기는 문장을 깨뜨릴 수 있어 후보로만)
    if r.kind == "확인중":
        st.pop("change_text", None)
        return [], C.CHANGE_UNCONFIRMED.format(said=_short(text))
    if r.kind == "보류":
        st.pop("change_text", None)
        return [], C.HOLD
    if r.kind == "모름" and not partial:
        st.pop("change_text", None)
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", None, "unknown")], None
    st["_change_reading"] = r
    out = _change_by_ai(case, text, n, st)
    if out is not None and (out[0] or out[1]):
        return out
    return None


def _partial_reply(case: dict, text: str, items: list[dict], n: int | None) -> str:
    """규칙이 말의 일부만 읽은 때: 읽은 것을 보이고, 남은 값을 짚어 그것만 묻는다(저장하지 않음)."""
    read = []
    for it in items:
        aid, _, key = it["path"].removeprefix("/acts/").partition("/")
        name = dict(_VAL_NAMES).get(key)
        if name and it.get("value"):
            read.append(f"{name} ‘{it['value']}’")
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    rec = " ".join(str(plan.val(a["fields"], k) or "") for a in acts for k in a["fields"])
    got = " ".join(str(i.get("value") or "") for i in items)
    left = [t.raw for kind in ("time", "amount", "count") for t in RV.tokens(text, kind)
            if not t.weak and not any(x.canon == t.canon for x in RV.tokens(got + " " + rec, kind))]
    head = f"{', '.join(read)}(으)로 읽었지만 " if read else ""
    return C.CHANGE_PARTIAL.format(said=_short(text), read=head, left="’, ‘".join(left) or "나머지")


def _mentions_record(case: dict, text: str) -> bool:
    """말이 혐의사실의 구체적인 내용(기록의 낱말·값)을 가리키는가: 그런 말은 '달라진 점' 처리기(규칙 + AI)가 본다
    ('아직 모르겠어요'처럼 가리키는 것이 없는 말만 바로 '모름')."""
    if any(RV.tokens(text, k) for k in ("time", "amount", "count")):
        return True
    rec = set()
    for a in case["acts"]:
        for k in ("content", "location", "target", "means", "amount", "circumstance"):
            rec |= {w[:2] for w in re.findall(r"[가-힣]{2,}", str(plan.val(a["fields"], k) or ""))}
    return any(w[:2] in rec for w in re.findall(r"[가-힣]{2,}", text))


def _left_values(case: dict, text: str, items: list[dict], n: int | None) -> list[str]:
    """말 속 값(시각·금액·횟수) 가운데 반영한 값에도, 지금 기록에도 없는 것(오후로 읽은 시각도 같은 값으로 본다)."""
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    blob = " ".join(str(plan.val(a["fields"], k) or "") for a in acts for k in a["fields"]) + " " + " ".join(
        str(i.get("value") or "") for i in items)
    out = []
    for kind in ("time", "amount", "count"):
        have = {x.canon for x in RV.tokens(blob, kind)}
        for t in RV.tokens(text, kind):
            if t.weak or t.canon in have or (kind == "time" and (RV._pm(t.canon) in have or str(t.canon) in blob)):  # noqa: SLF001
                continue
            out.append(t.raw)
    return out


def _rule_covers(case: dict, text: str, items: list[dict], n: int | None) -> bool:
    """규칙이 읽은 결과가 말 속 값(시각·금액·횟수)을 모두 썼는가. 쓰지 않은 값이 지금 기록에도 없으면(옛 값도 아님) False."""
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    rec = " ".join(str(plan.val(a["fields"], k) or "") for a in acts for k in a["fields"])
    got = " ".join(str(i.get("value") or "") for i in items)
    for kind in ("time", "amount", "count"):
        for t in RV.tokens(text, kind):
            if t.weak:
                continue
            seen_in = lambda blob: any(x.canon in (t.canon, RV._pm(t.canon) if kind == "time" else t.canon)  # noqa: E731, SLF001
                                       for x in RV.tokens(blob, kind)) or (kind == "time" and str(t.canon) in blob)
            if not seen_in(got) and not seen_in(rec):
                return False
    return True


_VAL_NAMES = (("location", "장소"), ("target", "상대방"), ("means", "수단"), ("amount", "금액"), ("count_text", "횟수"),
              ("time_text", "시각"), ("leave_from", "이탈 시작"), ("leave_to", "이탈 종료"), ("circumstance", "이유"))


def _unread_reply(case: dict, said: str, n: int | None) -> str:
    """읽지 못한 '달라진 점'에 대한 응답: 그 말을 되짚고 이 사건 기록의 실제 값을 보여 준다(같은 문구 되풀이 대신)."""
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    parts, example = [], ""
    for a in acts:
        vals = []
        for key, name in _VAL_NAMES:
            v = plan.val(a["fields"], key)
            if isinstance(v, str) and v.strip() and len(v) <= 30:
                vals.append(f"{name} ‘{v.strip()}’")
                if not example and key in ("location", "means", "target"):
                    example = f"{name}{_eun(name)} ○○였어요"
        if vals:
            head = f"{_ORD_KO.get(a['position'], str(a['position']) + ' 번째')} 일의 " if len(acts) > 1 else "지금 기록의 "
            parts.append(head + ", ".join(vals[:6]))
    if not parts:
        return C.CHANGE_HOW.format(acts=_acts_lines(case))
    short = said.strip()
    short = short if len(short) <= 40 else short[:38] + "…"
    return (C.CHANGE_UNREAD.format(said=short, eul=_eul(short), acts_vals="; ".join(parts), example=example or "장소는 ○○였어요")
            + "\n" + C.CHANGE_NOW.format(acts=_acts_lines(case)))


def _batchim(word: str) -> bool:
    ch = (word or " ").rstrip(" .,!?~…'\"’”")[-1:] or " "
    return "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 != 0


def _eun(word: str) -> str:
    return "은" if _batchim(word) else "는"


def _eul(word: str) -> str:
    return "을" if _batchim(word) else "를"


def _with_sentence(case: dict, items: list[dict]) -> list[dict]:
    """짧은 칸(상대방·수단·금액)만 바뀌었으면 행위 문장 속 옛 값도 함께 바꾼다(2026-12-13: 피해자를 B로 고쳤는데
    행위 내용에는 '피해자 A(후임 일병)'가 남아 혐의사실 문장이 어긋남). 옛 값 뒤 괄호 풀이는 새 값에 풀이가 있을 때 함께 바꾼다."""
    out = list(items)
    paths = {i["path"] for i in items}
    for it in items:
        aid, _, key = it["path"].removeprefix("/acts/").partition("/")
        if key not in ("target", "means", "amount"):
            continue
        act = next((a for a in case["acts"] if a["id"] == aid), None)
        old = plan.val(act["fields"], key) if act else None
        new = it.get("value")
        if not act or not old or not isinstance(new, str) or old == new:
            continue
        for k in ("content", "specific", "act_sentence"):
            path = _ap(aid, k)
            v = next((x["value"] for x in out if x["path"] == path), None) or plan.val(act["fields"], k) or ""
            i = v.find(old)
            if i < 0 or path in paths and k != "content" and False:
                continue
            end = i + len(old)
            if "(" in new and v[end:end + 1] == "(" and ")" in v[end:]:
                end = v.index(")", end) + 1
            v2 = v[:i] + new + v[end:]
            out = [x for x in out if x["path"] != path] + [_it(path, v2)]
    return out


# 아직 확인되지 않았다는 말: 'A였는지 B였는지 확실치 않대요', '…인지 모르겠대요'(고쳐 말하는 '아니라·말고'가 없을 때만)
_UNCONFIRMED = re.compile(r"(?:인지|였는지|이었는지|었는지|았는지|했는지)\s*\S{0,20}\s*(?:인지|였는지|이었는지|었는지|았는지|했는지)?\s*"
                          r"(?:확실(?:치|하지)\s*않|확실히\s*모|불확실|불분명|애매|헷갈|모르겠|모른대|모른다|몰라)")
_LATER_DO = re.compile(r"이따|나중에|좀\s*있다가|내일|다음에|잠시\s*후|조금\s*뒤")
_CHECKING = re.compile(r"확인해\s*봐야|다시\s*확인|(?:맞|인|였|했)나\s*모르|확인\s*(?:하는|하고\s*있|해\s*보는)?\s*중|알아보(?:는|고\s*있)\s*중?|정확(?:히)?(?:는)?\s*(?:모르|몰라)")
def _unconfirmed_change(text: str) -> bool:
    """'달라진 점' 답이 아직 확인되지 않은 내용인가('A였는지 B였는지 확실치 않대요'·'…일지도 몰라요'·'확인 중'·'정확히는 모르겠어요').
    고쳐 말하는 말('아니라·말고·빼')이 있으면 아니다. 달라진 점 자체를 모른다는 말('아직 모르겠어요')은 여기 들지 않는다(예전처럼 '모름')."""
    return bool((_UNCONFIRMED.search(text) or _CHECKING.search(text) or any(SH.conjecture(c) for c in SH.clauses(text) or [text]))
                and not _CORRECTS.search(text))


_CORRECTS = re.compile(r"아니(?:라|고|구|었)|말고|대신|정정|바뀌|바꿔|빼|지워|삭제")


def _short(text: str) -> str:
    t = (text or "").strip()
    return t if len(t) <= 40 else t[:38] + "…"


def _iga(word: str) -> str:
    return "이" if _batchim(word) else "가"


def _change_by_ai(case: dict, text: str, n: int | None, st: dict) -> tuple[list[dict], str | None] | None:
    """AI가 읽은 '달라진 점'(dialogue/change). AI가 없거나 호출이 실패하거나 질문이면 None(예전 규칙 응답).
    검증한 구절만 고치고, 고치지 못하면 그 말에 맞게 응답한다(같은 문구로 되묻지 않음)."""
    from . import change as CG  # noqa: PLC0415

    ask = _CHANGER.get()
    acts = [a for a in case["acts"] if n is None or a["position"] == n] or case["acts"]
    if not ask or not acts:
        return None
    prev = st.get("change_text")
    said = f"{prev} ({_ORD_KO.get(n, '그')} 일 이야기예요)" if (n is not None and prev and len(text) <= 15) else text
    r = st.pop("_change_reading", None) or ask(acts, said)
    if r is None or r.kind == "질문":
        return None
    if r.kind == "경과" and not r.edits:
        st.pop("change_text", None)
        return [], C.CHANGE_PROGRESS.format(said=_short(text))
    acts_txt = _acts_lines(case)
    if r.kind == "없음" and not r.edits:
        st.pop("change_text", None)
        if not _says_unchanged(text):  # '변경 없음'은 담당자가 없다·그대로다·같다고 말했을 때만 적는다(AI 판단의 검증)
            return [], C.CHANGE_NONE_UNSURE.format(said=_short(text))
        st.pop("change_retry", None)
        return [_it("/case/allegation_change", "none")], None
    got = CG.items(r, _ap) if r.edits else []
    notes = []
    for why in dict.fromkeys(r.refused):
        tag, _, old = why.partition(":")
        if tag == "찾지못함":
            notes.append(C.CHANGE_AI_NOT_FOUND.format(old=old))
        elif tag == "근거없음":
            notes.append(C.CHANGE_AI_UNSURE.format(old=old))
        elif tag == "일시":
            notes.append(C.CHANGE_AI_DATETIME)
        elif tag == "모호":
            notes.append(C.CHANGE_AI_VAGUE.format(old=old, iga=_iga(old)))
        elif tag == "여러일":
            notes.append(C.CHANGE_AI_WHICH.format(old=old))
    if got:
        left = _left_values(case, text, got, n)  # 말 속 값 가운데 반영하지 못한 것: 알리고 그 값만 다시 말해 달라고 한다
        if left:
            notes.append(C.CHANGE_LEFT.format(left="’, ‘".join(left)))
        st.pop("change_text", None)
        st.pop("change_retry", None)
        st["after"], st["change_note"] = "change_note", " ".join([C.CHANGE_AI_DONE] + notes)
        return [_it("/case/allegation_change", "changed")] + got, None
    st["change_text"] = text if n is None else (prev or text)
    if notes:
        return [], " ".join(notes) + "\n" + C.CHANGE_NOW.format(acts=acts_txt)
    if r.kind == "새행위":
        return [], (r.ask or C.CHANGE_AI_NEW_ACT) + "\n" + C.CHANGE_AI_NEW_ACT_NOTE
    if r.ask:
        return [], r.ask + "\n" + C.CHANGE_NOW.format(acts=acts_txt)
    return None


_UNCHANGED_SAID = re.compile(r"그대로|똑같|같(?:아|습|다|네|고|음)|동일|맞(?:아|습|다|네|고|음)|변동|변경|이상\s*없|차이")


def _says_unchanged(text: str) -> bool:
    """담당자 말이 달라진 것이 없다는 꼴이다: 서술어가 부정(없다·아니다·않다)이거나 '그대로·같다·맞다·동일'."""
    from . import early as EA  # noqa: PLC0415
    return EA.neg(text) or bool(_UNCHANGED_SAID.search(text or ""))


_ACT_TEXT_KEYS = ("content", "specific", "act_sentence")
# 'A한 게 아니라 B한 거였대요' / 'A한 게 아니라 B했대요': 행위 동사가 바뀐 말(문법 꼴: 관형형 → 과거형, 2026-12-13 실측 — 전에는 다시 묻기만 함)
_VERB_HEAD = r"([가-힣]+)\s*(?:게|것이|건|것은)\s*아니(?:라|고|었고)\s*,?\s*"
_VERB_ADN = re.compile(_VERB_HEAD + r"([가-힣]+)\s*(?:거|것)(?:였|이었|예|이에|입|이래|래|이다|\s|$)")
_VERB_PAST = re.compile(_VERB_HEAD + r"([가-힣]*(?:었|았|였|했|쳤|렸|켰|겼|졌|웠|왔|췄|셨|혔|섰|냈|봤|줬))(?:대|어|요|다|습|고|는데|$)")
# 'A 말고 B도 (같이) …': 더한 말(보탬 조사 '도', 바꾸지 않고 A 뒤에 'B'를 더한다, revise._ADDS 참고)
_ADD_NB = re.compile(r"^(?P<old>.+?)\s*말고\s+(?P<new>[^,.]+?)도(?:\s|$)(?!\s*아니)")


def _adn_stem(word: str) -> str | None:
    """관형형 → 어간: '때린' → '때리', '밀친' → '밀치', '잡은' → '잡'(모르면 None)."""
    if len(word) >= 2 and word.endswith("은"):
        return word[:-1]
    last = word[-1]
    if "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 == 4:
        return word[:-1] + chr(ord(last) - 4)
    return None


def _past_word(word: str) -> str | None:
    """'밀친' → '밀쳤'(관형형을 과거형으로)."""
    st_ = _adn_stem(word)
    return _stem_past(st_) if st_ else None


def _acts_with(case: dict, needle: str, n: int | None) -> list[dict]:
    acts = [a for a in case["acts"] if n is None or a["position"] == n]
    return [a for a in acts if any(needle in (plan.val(a["fields"], k) or "") for k in _ACT_TEXT_KEYS)]


def _verb_change(case: dict, text: str, n: int | None) -> list[dict]:
    """'때린 게 아니라 밀친 거였대요'·'때린 게 아니라 밀쳤대요': 행위 기록의 '때렸'을 '밀쳤'으로(일이 하나로 가려질 때만)."""
    m = _VERB_ADN.search(text)
    new_p = _past_word(m.group(2)) if m else None
    if not m or not new_p:
        m = _VERB_PAST.search(text)
        new_p = m.group(2) if m else None
    if not m or not new_p:
        return []
    old_st = _adn_stem(m.group(1))
    old_p = _stem_past(old_st) if old_st else None
    if not old_p or old_p == new_p:
        return []
    acts = _acts_with(case, old_p, n)
    if len(acts) != 1:  # 어느 일인지 가릴 수 없으면 바꾸지 않는다
        return []
    a = acts[0]
    return [_it(_ap(a["id"], k), (plan.val(a["fields"], k) or "").replace(old_p, new_p))
            for k in _ACT_TEXT_KEYS if old_p in (plan.val(a["fields"], k) or "")]


def _added_phrase(case: dict, text: str, n: int | None) -> list[dict]:
    """'피해자 A 말고 피해자 B도 같이 맞았대요' → 행위 기록의 '피해자 A(후임 일병)' 뒤에 ' 및 피해자 B'(옛 값이 적힌 일이 하나일 때만)."""
    m = _ADD_NB.search(RV._LEAD.sub("", text.strip()))
    if not m:
        return []
    old, new = m.group("old").strip(" ‘’'\"“”"), m.group("new").strip(" ‘’'\"“”")
    new = re.sub(r"(?:에서|으로|로|에게|한테|을|를|이|가)$", "", new)  # '화장실에서도' → '화장실'(조사는 옛 값 뒤의 것을 그대로 씀)
    if not _acts_with(case, old, n):
        old = re.sub(r"(?:이|가|은|는|을|를)$", "", old)
    if len(old) < 2 or not new or new in old:
        return []
    acts = _acts_with(case, old, n)
    if len(acts) != 1:
        return []
    a = acts[0]
    out = []
    for k in _ACT_TEXT_KEYS + ("target",):
        v = plan.val(a["fields"], k) or ""
        i = v.find(old)
        if i < 0 or new in v:
            continue
        end = i + len(old)
        if v[end:end + 1] == "(" and ")" in v[end:]:  # '피해자 A(후임 일병)'의 괄호까지
            end = v.index(")", end) + 1
        out.append(_it(_ap(a["id"], k), v[:end] + " 및 " + new + v[end:]))
    return out


def _victim_request_items(v: dict, text: str, whole: bool = False) -> list[dict]:
    """피해자의 개최일시 안내 신청 일자·방법(훈령 제27조①, 2026-12-05 사용자 요청). 말에 있는 것만 넣는다.
    whole: 신청 일시·방법만 묻는 질문의 답 — '신청'이라는 낱말이 없어도 답 전체에서 읽는다('전화로요', 2026-12-06)."""
    out = []
    # 문장 끝 마침표에서만 나눈다('2026.12.4'·'2026. 12. 4.'의 마침표는 날짜의 일부, 2026-12-06)
    seg = text if whole else (next((c for c in re.split(r"(?<=[가-힣])[.]\s*|(?<=고)\s+", text) if "신청" in c), "")
                              or (text if "신청" in text else ""))
    if not seg:
        return out
    w = when.parse(seg)
    if w.dates:
        out.append(_it(f"/parties/{v['id']}/schedule_request_date", w.dates[0]))
    word = EY.request_method(seg)  # 매체(서면·전화·문자)가 방식(직접·방문)보다 먼저
    if word:
        out.append(_it(f"/parties/{v['id']}/schedule_request_method", word))
    if out and not plan.val(v["fields"], "schedule_notice"):
        out.append(_it(f"/parties/{v['id']}/schedule_notice", "yes"))
    return out


_V_KEYS = {"statement": "statement_intent", "schedule": "schedule_notice", "result": "result_notice"}
_SHORT_YES = re.compile(r"(?:네|예|응|넵|옙)(?:요)?[\s,.!~]*(?:알렸\S*|했\S*|맞\S*|그렇\S*|그래\S*)?[\s.!~]*")


# 남의 말을 전하는 끝맺음(짧은 답 안에서): '-대(요)', '-답니다·-랍니다', '-다고 …', '-다네요', '-다던데요'
_TOLD_END = re.compile(r"(?:대(?:요|여)?|[답랍]니다|[다라]고\s*\S+|[다라](?:네|던데)(?:요)?)[\s.!~]*$")


def _victim_pref_items(v: dict, text: str) -> list[dict]:
    """피해자 권리 고지·진술 의사·일정 안내·결과 통보(`early.victim_prefs`: 주제 낱말이 나온 조각마다 그 조각의 서술어로 읽는다).
    사용자 결정(2026-12-06): 피해자에 관해 무엇이든 읽었으면, 따로 말하지 않은 의사는 빈칸이 아니라 '모름'으로 남긴다.
    아무것도 읽지 못한 말은 저장하지 않는다(다시 묻는다)."""
    vid = v["id"]
    got = EY.victim_prefs(text)
    out: list[dict] = []
    if got.get("rights") in ("yes", "no"):
        out.append(_it(f"/parties/{vid}/rights_notified", got["rights"]))
    both = re.search(r"다\s*원|모두\s*원|둘\s*다", text)
    for k, key in _V_KEYS.items():
        val = got.get(k) or ("yes" if both and k != "statement" else None)
        if val:
            out.append(_it(f"/parties/{vid}/{key}", val, "unknown" if val == "unknown" else "known"))
    have = {i["path"] for i in out}
    out += [i for i in _victim_request_items(v, text) if i["path"] not in have]
    if not out:
        b = _bare(text).strip(" .,!~")
        if len(b) <= 12 and _SHORT_YES.fullmatch(b):       # 짧은 '네'·'아니요': 권리를 알렸는지에 대한 답
            out.append(_it(f"/parties/{vid}/rights_notified", "yes"))
        elif _short_no(text) and not _TOLD_END.search(b):
            # 전해 들은 말끝의 짧은 부정('필요 없대요', '원하지 않는답니다')은 피해자가 한 말이지 '권리를 알렸나요'의 답이 아니다:
            # 무엇을 바라지 않는지 알 수 없어 적지 않고 다시 묻는다(2026-12-07 2차 점검)
            out.append(_it(f"/parties/{vid}/rights_notified", "no"))
    if out:
        have = {i["path"] for i in out}
        out += [_it(f"/parties/{vid}/{key}", None, "unknown") for key in _V_KEYS.values()
                if f"/parties/{vid}/{key}" not in have and not plan.rec(v["fields"], key)]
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


# 묻는 끝맺음 뒤에 덧붙인 혼잣말('…왜 그러셨을까요 참')은 떼고 본다(2026-12-06)
_TRAIL_INTERJ = re.compile(r"(?:\s+(?:참|거참|허참|진짜|정말|에휴|하|허|흠|ㅠ+|ㅜ+|ㅋ+|ㅎ+))+[\s.!~…]*$")


def _split_question(text: str) -> tuple[str | None, str]:
    if _HYPO.match(text) or (_HYPO_TAIL.search(text) and not _DECL_END.search(text)):
        return text, ""
    # 날짜로 읽힌 구절 속 마침표('2026. 11. 5. 이렇게 하는 게 맞나')는 문장 끝이 아니다(2026-12-12 물음꼴 세트).
    # 날짜가 아닌 숫자 뒤 마침표는 예전처럼 나눈다(봉인 세트에서 모든 숫자 점을 묶었을 때 한 건이 달라짐 — 범위를 날짜로 좁힘)
    t0 = text.strip()
    dates = [(h.start, h.end) for h in X.find_dates(t0, known_only=False)]
    parts, last = [], 0
    # 인용한 말 끝('…안 해? 라고', '…안 해? ”라고')에서는 나누지 않는다(물음표 뒤가 '라고'·닫는 따옴표, 2026-12-13)
    for m in re.finditer(r"(?<=[.?!])\s+(?![”\"’']|" + _SAID_AFTER + r")|(?<=는데)\s+|(?<=지만)\s+|(?<=고요)\s+", t0):
        if any(a < m.start() <= b for a, b in dates):
            continue
        parts.append(t0[last:m.start()])
        last = m.end()
    parts.append(t0[last:])
    # 따옴표 안 물음표(실제로 한 말 인용)는 질문이 아니다
    # '…해야 하는 건지 모르겠네'처럼 스스로 묻는 말도 질문이다('모름' 답으로 저장하지 않는다, intent.wonders)
    # 의문사 + 현재형 끝맺음('장소는 어디에 적는 거예요')·격식체 물음('…합니까')도 묻는 말이다(intent.asks_now, 2026-12-06)
    isq = [bool(_QUESTION.search(_bare(p)) or _REQUEST.search(_bare(p)) or I.wonders(_bare(p))
                or I.asks_now(_bare(p)) or I.formal_question(_bare(p)) or I.tag_question(_bare(p))
                or (_TRAIL_INTERJ.search(_bare(p)) and _QUESTION.search(_TRAIL_INTERJ.sub("", _bare(p))))) for p in parts]
    qs = [p for p, q in zip(parts, isq) if q]
    fs = [p for p, q in zip(parts, isq) if not q]
    return (" ".join(qs) or None), " ".join(fs)


def _nth(text: str) -> int | None:
    """말이 가리킨 일의 번호. 뺐거나('두 번째 일 말고 첫 번째 일') 그대로라고 한 일('첫 번째는 그대로고 두 번째 …')은 건너뛴다(2026-12-07 감사)."""
    for m in _WHICH.finditer(text or ""):
        if EY.rejected_after(text, m.end()) or EY.unchanged_after(text, m.end()):
            continue
        return _ORD.get(m.group(1) or "") or int(m.group(2) or m.group(3))
    return None


def _act(case: dict, act_id: str | None) -> dict | None:
    return next((a for a in case["acts"] if a["id"] == act_id), None)


def _ai_kind_items(got: list[dict], prefix: str) -> list[dict]:
    """규칙이 요소 질문 틀이 있는 유형을 하나도 못 찾은 행위만(말·협박 등 틀 없는 유형만 찾은 경우 포함) AI가 유형을 고른다(dialogue/kinds, 감사 6.2-2, 2026-12-12 사용자 결정).
    고른 유형은 plan이 질문을 고르는 데만 쓴다(값을 자동으로 읽지 않음). 판정한 글(kind_ai_from)이 바뀌면 쓰지 않는다."""
    ask = _KINDER.get()
    content = next((it["value"] for it in got if it["path"].endswith("/content") and isinstance(it.get("value"), str)), None)
    if ask is None or not content:
        return []
    spec = next((it["value"] for it in got if it["path"].endswith("/specific") and isinstance(it.get("value"), str)), "")
    text = " ".join(x for x in (content, spec) if x)
    if not plan.needs_ai_kind(text):  # 규칙이 요소 질문 틀이 있는 유형을 찾았으면 그대로
        return []
    got_kinds = ask(content)
    if not got_kinds:
        return []
    return [_it(prefix + "kind_ai", ",".join(got_kinds)), _it(prefix + "kind_ai_from", content)]


_AI_KIND_NO = re.compile(r"^(?:해당\s*(?:사항\s*)?(?:없|아니|안\s*(?:돼|됨|되|해))|그런\s*(?:거|건|것|일)\s*(?:아니|없))")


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
    ts = when._times(text[: when.head_end(text)])  # noqa: SLF001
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
            if place + "에서" in rest:  # 장소로 읽은 낱말만 뺀다('트럭을 영내에서' → '트럭을'은 남김, 2026-12-12)
                rest = rest.replace(place + "에서", " ", 1)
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


def _keep_other_clauses(act: dict | None, answer: str) -> str:
    """구체화 질문의 답(실제 한 말·행동)을 처음 말에 넣는다: 평가 낱말('욕을'·'폭언'·'비하')이 든 마디만 답으로 바꾸고 앞 마디는 남긴다.
    처음 말이 한 마디뿐이거나 평가 낱말을 찾지 못하면 답 그대로(예전과 같음). 처음 말의 일시는 앞머리에 따로 쓰므로 뺀다."""
    if not act:
        return answer
    f = act.get("fields") or {}
    content = plan.val(f, "content") or ""
    kind = plan.act_kind(act)
    word = concrete.lead_word(content, kind) if kind and content else ""
    if not word:
        return answer
    body = _strip_when(content)
    # 마디 끝: 이음 '-고'(했고·하고 등) 또는 목적어·받는 사람 뒤 동사의 '-고'('휴대폰을 빼앗고')
    cuts = [m.end() for m in re.finditer(_CONJ_END + r"\s*,?\s+", body)]
    cuts += [m.end() for m in re.finditer(r"(?:을|를|에게|한테|으로|로)\s+[가-힣]+고\s*,?\s+", body)]
    pos = body.find(word)
    if pos < 0:
        return answer
    start = max([c for c in cuts if c <= pos], default=0)
    if start == 0:
        return answer  # 평가 낱말이 첫 마디에 있으면 답이 그 일 전체다(예전과 같음)
    return body[:start].rstrip(" ,") + " " + answer.strip()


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
    k = when.head_end(text)  # 문장 속 일시('…에게 12. 2. 아침 출근길에 …')는 행위 내용이라 남긴다(2026-12-07)
    if k < len(text):
        return (_strip_when(text[:k], times) + " " + text[k:].strip()).strip(" ,")
    spans = [(h.start, h.end) for h in X.find_dates(text, known_only=False)]
    if times:  # 인용한 말 속 시각('…밤 12시까지 근무해야 한다고 …')은 행위 시각이 아니므로 남긴다(2026-12-07)
        quoted = when.quoted_spans(text)
        spans += [m.span() for m in re.finditer(rf"(?:{_HM})\s*(?:쯤|경|께)?\s*(?:부터|까지)?\s*(?:에는|에|)(?![가-힣\d])", text)
                  if not any(a <= m.start() < b for a, b in quoted)]
    out = text
    for a, b in sorted(spans, reverse=True):
        # 앞머리 날짜에 붙은 이음 조사('…과', '…부터 …까지', '…에서 …까지')도 함께 뺀다 — 기간·나열은 혐의사실 앞머리에
        # 따로 쓰므로, 남기면 '부터 까지 무단결근'처럼 뜻 없는 조각이 된다(2026-12-12 블라인드 판정, 12-07 기록의 남은 결함)
        tail = re.match(r"\s*(?:경|쯤|께)?\s*(?:부터|까지|에서|과|와|및)?\s*(?:에는|에도|에|엔|은|는)?(?![가-힣])\s*,?", out[b:])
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
        if re.search(re.escape(loc) + r"에서\s", body):  # 장소로 읽은 낱말만 뺀다('트럭을 영내에서' → '트럭을'은 남김, 2026-12-12)
            body = re.sub(re.escape(loc) + r"에서\s", " ", body, count=1).strip()
    content = _content_of(_strip_when(clause, times=False)) or _content_of(clause)
    items += [_it(_ap("@", "content"), content), _it(_ap("@", "title"), content[:40])]
    if not late and body and not concrete.category(body):
        items.append(_it(_ap("@", "specific"), formal(_close_verb_go(body.strip().rstrip(",. ")))))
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
# 군말뿐인 말: 감탄·망설임 소리, '글쎄', 문장부호만
_FILLER = re.compile(r"^(?:음+|으음+|어+|아+|흠+|에+|엄+|글쎄\S*|그게|저기\S*|[.…?!~,\s])+[.…?!~\s]*$")


_LEAD_FILLER = re.compile(r"^(?:(?:음+|으음+|어+|아+|흠+|에+|엄+|저기\S*|그러니까|그니까|뭐랄까)[\s,.…~]+)+")


def strip_filler(text: str) -> str:
    t = (text or "").strip()
    rest = _LEAD_FILLER.sub("", t)
    return rest if rest.strip() else t


def _answer(slot: str, q: plan.Question, case: dict, text: str, st: dict, extractor: Extractor):
    """반환: (규칙 값 items, AI 후보 cands, 되물을 질문 text|None, 단계 상태 flags 추가)"""
    items: list[dict] = []
    cands: list[Candidate] = []
    follow = None
    flags: list[str] = []
    if _FILLER.match((text or "").strip()) and slot not in ("which_act", "confirm_answer", "confirm_place"):
        # 군말만 한 답('음', '어…', '글쎄요')은 어느 칸에도 값으로 적지 않는다(2026-12-13 실측: '음'이 경위·횟수로 저장됨)
        return items, cands, C.NOTHING + " " + (q.text or C.ASK.get(slot, "")), flags
    # 말머리 군말('음 …', '어 그러니까 …')은 값이 아니다: 뒤에 내용이 있으면 떼고 읽는다(2026-12-14 감사: '음 항고 기간이 …'을
    # 딴말로 보아 버림, '어 그러니까 후임한테 …'가 혐의사실 문장에 남음). 군말 낱말은 위 _FILLER와 같은 감탄·망설임 소리만.
    said, text = text, strip_filler(text)
    if text != said:  # AI·규칙 추출 후보의 위치(source_start)는 원래 말 기준으로 검증되므로 추출기에는 원래 말을 준다
        _base_ex = extractor

        def extractor(t, c, spec, _b=_base_ex, _s=said, _t=text):  # noqa: E306
            return _b(_s if t == _t else t, c, spec)
    if slot in late.SLOTS and SH.muses(_bare(text)):
        # 5~10단계: 기억을 더듬는 혼잣말('어디로 보내더라… 지난번엔 어디였지')은 칸 규칙으로 읽지 않는다 — 읽은 것 없음으로 넘겨
        # AI 자리 고르기(딴말이면 저장 없이 기다림)·그 말을 짚는 되묻기가 받는다(2026-12-14 세트 8 개발)
        return items, cands, None, flags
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
        if slot == "position" and not got and short:  # 다른 항목(군번 등)으로 읽은 말은 직책으로 한 번 더 넣지 않는다(한 값은 한 칸, 2026-12-14 감사)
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
        split = _act_clauses(text)  # AI 구조 해석(나누기·끝맺음). 없거나 검사에 걸리면 규칙 결과
        clauses = [c for c, _r in split]
        if len(clauses) == 1 and concrete.kind(text) in ("violence", "drunk_driving", "security"):
            cands = extractor(text, case, "s01_act_detail")  # 부위·도구·농도(원문 구절 검증 후 반영)
        victims: dict[str, list[str]] = {}  # 행위 문장에 함께 말한 가명('피해자 A') → 그 행위들(2026-12-06, 상대방 질문 답과 같게 관련자 등록)
        for i, clause in enumerate(clauses, start=1):
            roles = split[i - 1][1]  # AI가 정한 날짜 역할(내용 속 날짜는 행위 일시로 읽지 않는다)
            tok = when.ROLES.set(roles)
            try:
                got, need_year = _act_items(clause)
            finally:
                when.ROLES.reset(tok)
            items += [{**it, "path": it["path"].replace("/acts/@/", f"/acts/+{i}/")} for it in got]
            items += _ai_kind_items(got, f"/acts/+{i}/")
            al = _ALIAS.search(clause)
            if al and any(it["path"].endswith("/target") for it in got):
                victims.setdefault(al.group(0), []).append(f"/acts/+{i}/")
            if need_year and not (st.get("pending") or {}).get("need"):
                # 월·일·시간은 적어 두고 연도만 묻는다(연도를 짐작하지 않음, 사용자 결정 2026-11-30)
                st["pending"] = {"need": "year", "act_pos": i, "text": clause, **({"roles": roles} if roles else {})}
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
            # 구체화 답은 처음 말의 평가 낱말 마디만 대신한다(2026-12-13 사용자 지적: 기존 내용이 통째로 지워져 다시 설명해야 함).
            # '…휴대폰을 빼앗고 욕을 했어' + '너 같은 놈은 필요 없다고 했어요' → '…휴대폰을 빼앗고 너 같은 놈은 필요 없다고 했어요'
            src = _keep_other_clauses(_act(case, aid), text)
            items += _facts_from_sentence(aid, src, include_specific=True)
            if not any(i["path"].endswith("/specific") for i in items):
                items.append(_it(_ap(aid, "specific"), formal(src)))
    elif slot == "target" and _reason_not_person(text):
        # 상대방을 물었는데 이유를 답한 경우('말을 안들어서 그랬대') — 상대방이 아니라 경위로 적는다(2026-12-04 사용자 지적)
        items.append(_it(_ap(aid, "circumstance"), clean(text)))
    elif slot == "target":
        al = _ALIAS.search(text)
        first = clean(re.split(r"(?<=[.])\s+", text.strip())[0])
        first = _ALIAS.sub("", first).replace("로 할게", "").strip(" ,.")
        # '피해자 A(후임 일병)'처럼 별칭 뒤 괄호로 말한 관계는 별칭을 뗀 뒤 괄호만 남는다 — 괄호를 벗겨 한 번만 적는다
        # (예전: '(후임 일병)(피해자 A)' → 문장 '피해자 A((후임 일병))', 2026-12-14 감사 재현)
        # 받는 말 조사('…에게·한테·께·을·를')는 상대방 이름이 아니다 — 괄호 벗기기 전에 뗀다
        # ('피해자 A(후임 일병)에게' → '(후임 일병)에게(피해자 A)'로 깨지던 것, 2026-12-15 도움말 점검)
        first = re.sub(r"(?<=\S)\s*(?:에게|한테)$|(?<=\))\s*(?:께|을|를)$", "", first)  # 이름 끝 글자('김가을')는 건드리지 않음
        first = re.sub(r"^\(\s*([^()]*?)\s*\)$", r"\1", first)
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
            year = (int(y.group(1)) if y.group(1) else 2000 + int(y.group(2))) if y else when.bare_year(text)  # '26' → 2026
            if year:
                said = when.parse(text, prev_year=year)  # 답에 날짜·시간까지 다시 말했으면 그 값을 쓴다('2026. 12. 1. 13:00경')
                tok = when.ROLES.set(pend.get("roles"))  # 처음 말한 문장은 AI가 정한 날짜 역할대로 다시 읽는다
                try:
                    first = when.parse(pend["text"], prev_year=year)
                finally:
                    when.ROLES.reset(tok)
                w = said if said.dates else first
                if not w.time_text:  # 시간은 답 → 처음 말한 문장 → 먼저 들은 시간 순서로
                    w.time_text = said.time_text or first.time_text or pend.get("time")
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
    elif slot in _NOT_A_COUNT and aid and _ONLY_COUNT.fullmatch(text.strip()):
        items.append(_it(_ap(aid, "count_text"), _count(text)))  # 횟수만 말한 답은 장소가 아니다(아래 body_part 앞의 같은 처리 참고)
        follow = C.ASK.get(slot, "")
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
        if _COUNTISH.search(text):
            items.append(_it(_ap(aid, "count_text"), _count(text)))
        elif re.search(r"없|모르|몰라|모름|글쎄|확인\s*(?:안|못)", text):  # '없어'·'모르겠어요'는 모름(값으로 적지 않음)
            items.append(_it(_ap(aid, "count_text"), None, "unknown"))
        else:  # 횟수의 꼴이 없는 말('음', '네')은 횟수로 적지 않는다(2026-12-13 실측에서 찾음)
            follow = C.NOTHING + " " + C.ASK["count"]
    elif slot in _NOT_A_COUNT and aid and _ONLY_COUNT.fullmatch(text.strip()):
        # 횟수만 말한 답('한 번이요')은 부위·장소·수단이 아니다 — 횟수로 적고 지금 질문을 다시 묻는다(2026-12-14: 횟수 질문을 없앤 뒤
        # 앞서 말하던 횟수가 부위 칸에 '한 번'으로 들어가 '피해자 A의 한 번을'이 됨)
        items.append(_it(_ap(aid, "count_text"), _count(text)))
        follow = C.ASK.get(slot, "")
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
    elif slot == "more_acts":  # 혐의사실에 더 반영할 사실(2026-12-14 사용자 요청)
        bare = re.sub(r"[\s.!~,]+", "", text)
        if (_short_no(text) or re.fullmatch(r"(?:더\s*)?(?:없|없어|없어요|없습니다|없음|아니요|아뇨|아니|끝|그게\s*다|다\s*했)\S*", bare)
                or re.fullmatch(r"모름|모르겠\S*|몰라\S*", bare) or (len(bare) <= 12 and SH.undecided(text))):
            flags.append("more_acts_done")  # 더 없다 · 모르겠다(아는 것은 다 말함) → 징계번호로. 나중에 생기면 말로 더할 수 있다
        elif _SHORT_YES.fullmatch(text.strip()) or re.fullmatch(r"(?:네|예|응)?(?:더)?있(?:어|어요|습니다|음|다)", bare):
            follow = C.ASK["more_acts_which"]  # 있다고만 했으면 어떤 일인지 묻는다(같은 칸에서 다음 말을 새 일로 받음)
        elif not _tells_act(text):
            follow = C.ASK["more_acts_which"]  # '행정반'처럼 한 일이 없는 말은 새 일로 만들지 않고 어떤 일인지 묻는다(2026-12-14)
        else:  # 새 일을 말했으면 행위 질문과 같은 길로 새 항을 만든다(이후 그 일의 확인 질문을 거쳐 이 질문으로 돌아옴)
            more, _c, follow, fl = _answer("acts", plan.Question("acts", ""), case, text, st, extractor)
            items += more
            flags += fl
            if not any("/acts/+" in str(x.get("path", "")) for x in more) and not follow:
                follow = C.ASK["more_acts_which"]  # 새 일로 읽지 못했으면 같은 질문을 되풀이하지 않고 어떤 일인지 묻는다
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
            follow = follow_c  # 안내한 후보(가까운 공식 건명·낱말로 찾은 건명)는 _charge_items가 st["charge_near"]에 적는다
        elif got:
            st.pop("charge_near", None)
    elif slot == "victim_prefs":
        v = next(p for p in case["parties"] if plan.val(p["fields"], "relation") == "피해자")
        got = _victim_pref_items(v, text)
        if got:
            flags.append("victim_prefs")
            items += got
    elif slot == "victim_request":
        v = next(p for p in case["parties"] if plan.val(p["fields"], "relation") == "피해자")
        got = _victim_request_items(v, text, whole=True)
        if got:
            flags.append("victim_request")
            items += got
        elif EY.neg_end(text) or _short_no(text):
            flags.append("victim_request")  # '신청 안 했대요': 신청하지 않았다는 답이면 다시 묻지 않는다(이전 동작, 2026-12-07 감사)
    elif slot == "materials":
        # 짧은 부정이라도 자료를 말했으면 자료다('진술서밖에 없습니다' — 'X 말고는 없다'의 X)
        if _short_no(text) and not EY.material_tidy(text):
            flags.append("materials")
        else:
            # 말머리('증거요지에는')·끝 서술어('넣으려고요', '하나만 올릴 예정입니다')는 자료 이름이 아니다(2026-12-07)
            # 서류 낱말이 없고 서술어로 끝나는 문장('그리고 사건번호 2026-52로 부여받았어요')·고쳐 달라는 문장은 자료 목록이 아니다.
            # 자료를 말한 문장이 하나도 없으면 저장하지 않고 다시 묻는다(못 읽은 말은 저장하지 않는다, 2026-12-07 감사)
            sents = SH.sentences(text)
            kept = sents if st.get("as_answer") else [x for x in sents if not _not_material_sentence(x)]
            if sents and not kept and all(_material_asks(x) for x in sents):
                st["asked_shape"] = True  # 묻는 꼴뿐인 말: 저장하지 않고 답으로 적을지 되묻는다(2026-12-10 D4)
            src = EY.material_tidy(" ".join(kept)) if kept else None
            if src == "":
                flags.append("materials")  # 모든 마디가 '아직 못 받았다·없다': 받은 자료가 아직 없다는 답
            elif src:
                flags.append("materials")
                for i, (n, d) in enumerate(_share_head(material_entries(src)), start=1):
                    items.append(_it(f"/materials/+{i}/name", n))
                    if d:
                        items.append(_it(f"/materials/+{i}/made_date", d))
    elif slot == "material_dates":
        if _is_unknown(text) or _short_no(text):
            flags.append("material_dates")
        else:
            und = plan.undated_statements(case)
            others = [m for m in case["materials"] if m not in und and not plan.rec(m["fields"], "made_date")]
            prev = st.get("material_yearless")
            year = when.bare_year(text) if prev and not X.find_dates(text, known_only=False) else None
            if year:  # 연도를 되물은 뒤 연도만 답함('26'·'2026년이요') → 앞서 말한 월·일에 붙여 읽는다(2026-12-11 사용자 요청)
                text = f"{year}년 {prev}"
            got, yearless = _material_date_items(und, text, others)
            items += got
            if yearless and not got:
                flags.append("material_year")
                st["material_yearless"] = text  # 다음 답이 연도만이면 이 말의 월·일과 합친다
            elif got:
                st.pop("material_yearless", None)
    elif slot == "change":
        items, follow = _change_items(case, text, st, flags)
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
        elif _BARE_NUMBER.fullmatch(text):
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
        # 형사처벌·변상은 그 낱말이 나온 마디의 끝맺음으로 읽는다(2026-12-07): '유형 없고 … 합의금 물어준 건 있어요'를 '없음'으로,
        # '형사처벌·변상 둘 다 아직 확인 전이라 모릅니다'를 답 전체로 저장하던 결함
        status, type_part, type_unknown = EY.crime_status(text, _VT_WORD)
        # 유형을 '…로 볼지', '해당 여부'처럼 열린 물음으로 말하고 모른다고 하면 유형도 모름
        types_unknown = not had_types and ((type_unknown and not types) or (status == "<unknown>" and bool(_OPEN_TYPE.search(type_part))))
        if types_unknown:
            items.append(_it("/case/violation_types", None, "unknown"))
        elif not had_types:
            items.append(_it("/case/violation_types", types))
        elif [t for t in types if t not in old_types]:
            items.append(_it("/case/violation_types", old_types + [t for t in types if t not in old_types]))
        had_crim = plan.rec(cf, "criminal_status") and not fix
        old_crim = plan.val(cf, "criminal_status") if had_crim else None
        crim = None
        if status == "<unknown>":
            if not had_crim:
                items.append(_it("/case/criminal_status", None, "unknown"))
        elif status:
            crim = "없음" if status == "없음" else formal(status)
        elif _NO.search(text) and not had_crim:
            crim = "없음"
        if crim and not (had_crim and (crim == "없음" or crim == old_crim)):
            items.append(_it("/case/criminal_status", crim if not had_crim or old_crim == "없음" else f"{old_crim} {crim}"))
    elif slot == "execution":
        # 이미 끝난 일('교육은 이미 했어요')은 앞으로의 집행에 지장이 될 '예정된' 사정이 아니다: 그 마디는 빼고 읽는다(2026-12-07 감사)
        # 다가올 일을 가리키는 말('전역 신청을 이미 했어요', '…부터', '예정')이 있는 마디는 끝난 일로 보지 않는다
        left = [c for c in SH.clauses(text) if not SH.completed(c) or re.search(r"예정|신청|부터|까지|곧|앞으로|다음\s*(?:주|달)", c)]
        if not left:
            return items, cands, follow, flags
        text = " ".join(left) if len(left) < len(SH.clauses(text)) else text
        # 사정을 말한 마디가 없고 모든 마디가 '없다'로 끝나면 지장 없음('예정된 휴가나 파견 없이 문제없습니다', 2026-12-07)
        if not EY.excepts(text) and (  # '○○ 말고는 없다'는 ○○이 사정이다
                _short_no(text) or (_is_no(text) and not re.search(r"\d|휴가|전역|파견|교육|입원|출장|훈련", text)) or EY.execution_clear(text)):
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
        if not SH.trails_off(text):  # 말끝을 흐린 혼잣말('이유라..')은 사유가 아니다(2026-12-10 D4)
            items.append(_it("/case/not_required_reason", formal(text)))
    elif slot == "warning":
        items.append(_it("/case/warning_planned", "no" if _is_no(text) else "yes"))
    elif slot == "authority_referral":  # 징계권자의 최종 결정(2026-12-13 사용자 결정): 이 값이 있을 때만 단계가 바뀐다
        got = authority_choice(text)
        if got == "unknown":
            items.append(_it("/case/authority_referral", None, "unknown"))
            flags.append("authority_pending")
        elif got:
            items.append(_it("/case/authority_referral", got))
            # '서면경고 후 철회하기로 했어요'처럼 철회까지 말했으면 서면경고 철회도 함께 적는다(2026-12-14 사용자 지적).
            # 결정일은 7단계에서 묻는다(짐작하지 않음).
            if got == "warning" and re.search(r"철회|취소", text):
                items.append(_it("/case/warning_decision", "withdraw"))
        else:
            follow = C.ASK["authority_referral"]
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


_DOC_END = EY.DOC_END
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
    has = (ord(syl) - 0xAC00) % 28 != 0
    return has if j in ("과", "이랑") else not has


# 바꾸거나 고쳐 달라는(하겠다는) 끝맺음: 문장의 마지막 서술어가 바꾸다·고치다·수정하다 …
_CHANGE_REQ = re.compile(r"(?:바꿔|바꾸어|바꿀|고쳐|고칠|수정해|수정할|변경해|변경할|정정해|정정할|교체해|교체할)\s*(?:주|줘|줄|달|드|놓|두|게|께|야|도)\S*[\s.!~…]*$")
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
    t = EY.material_strip(sent) or sent   # 받았다·넣겠다는 서술어만 뗀 글(그 밖의 서술어가 남으면 자료를 말한 문장이 아니다)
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
    return bool(m) and (ord(m.group(1)) - 0xAC00) % 28 == 8


def _adnominal(word: str) -> bool:
    """꾸미는 꼴로 끝난 낱말인가: 끝 글자 받침이 ㄴ('작성한·받은·쓴·보낸·제출된') 또는 '는·던'."""
    c = word[-1]
    return c in "는던" or ("가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 == 4)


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
    body = re.sub(r"(?<=[" + "".join(sorted({t[-1] for t in plan._TITLES})) + r")>〉》])\s*(?:과|와|하고)\s+" + _NOT_ADNOMINAL, ", ", body)
    # '이서현과 이지현의 진술서' — 직함 없는 이름끼리 이은 말도 사람마다 나눈다(2026-12-04 사용자 점검).
    body = re.sub(r"(?<![가-힣])(" + _PERSON_TOKEN + r")(과|와|하고)\s+" + _NOT_ADNOMINAL + r"(?=" + _PERSON_TOKEN + r"(?:\s|의|,|$))",
                  lambda m: m.group(1) + (", " if _josa_ok(m.group(1)[-1], m.group(2)) else m.group(2) + " "), body)
    body = re.sub(r"([가-힣])(과|와|하고)\s+(?=" + _PERSON_TOKEN + r"\s?의?\s?" + _DOC + r")",
                  lambda m: m.group(1) + (", " if _josa_ok(m.group(1), m.group(2)) else m.group(2) + " "), body)
    segs = [x for x in re.split(r",|·|\s그리고\s|\s및\s", body) if x.strip()]
    out: list[tuple[str, str | None]] = []
    for seg in segs:
        date = None
        seg0 = seg
        last_end = None
        for h in X.find_dates(seg, known_only=False):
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
            if EY._josa_fits(seg.split()[-1] if seg.split() else ""):  # noqa: SLF001
                seg = seg[:-1]
        name = clean(re.sub(r"\s+", " ", seg))
        # 쉼표 앞에 남은 이음말('진술서하고요, 그리고 녹취 파일이요'의 '하고')은 이름이 아니다(받침에 맞는 이음 조사일 때만)
        jm = re.search(r"([가-힣A-Za-z]" + _DOC_END + r")(이랑|랑|과|와|하고)(?:요)?$", name)
        if jm and _join_ok(jm.group(1)[-1], jm.group(2)):
            name = name[: jm.end(1)]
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
            # 서류 이름('경위서' — 성씨 글자로 시작해도)은 사람이 아니다: 뒤 서류 이름을 붙이지 않는다
            out = [((n + ("의 " if re.fullmatch(_BARE_NAME, n) else " ") + doc) if _PERSON_ONLY.match(n) and not re.fullmatch(_DOC, n) else n, d)
                   for n, d in out]
    # 같은 이름을 두 번 말한 것('진술서랑 확인서인데 확인서는 서명이 없어요')은 한 자료다(날짜는 말한 쪽 것)
    seen: dict[str, str | None] = {}
    for n, d in out:
        seen[n] = seen.get(n) or d
    return list(seen.items())


_ALL_SAME = re.compile(r"모두|둘\s*다|셋\s*다|전부|다\s*같|같은\s*날|동일|각각|(?<![가-힣])다(?=\s|$)")


def _material_date_items(undated: list[dict], text: str, others: list[dict] | None = None) -> tuple[list[dict], bool]:
    """'강한솔 소령은 2026년 11월 5일, 한정훈 주무관은 2026년 11월 6일' → 이름이 앞에 나온 자료에, 없으면 순서대로.
    others: 묻지 않은 자료(진술서가 아닌 자료, 작성일 없음) — 날짜 바로 앞에 그 자료 이름을 그대로 말했을 때만 넣는다
    ('계좌 거래 내역은 2026년 11월 10일에 발급받은 거예요', 2026-12-07)."""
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
        if not named and others:
            named = [m for m in others if m["id"] not in used and (plan.val(m["fields"], "name") or "\0") in before][:1]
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


_NOT_A_COUNT = ("location", "body_part", "force", "vehicle", "device", "gamble_kind")
_COUNTISH = re.compile(r"\d|(?:한|두|세|네|다섯|여섯|일곱|여덟|아홉|열|몇|여러|수)\s*(?:번|회|차례)|여러|수\s*차례|수회|"
                       r"매\s*(?:일|번|주|달|회)|자주|계속|반복|번번|날마다|그때마다|처음|한\s*번|단\s*한")


def _count(t: str) -> str:
    m = re.search(r"(한|두|세|네|다섯|\d+)\s*(?:번|회)", t)
    if not m:
        return clean(t)
    n = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5}.get(m.group(1)) or int(m.group(1))
    return "1회" if n == 1 else f"총 {n}회"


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


def _charge_items(case: dict, act: dict, text: str, st: dict | None = None) -> tuple[list[dict], str | None]:
    """번호로 고르거나 공식 건명을 말하면 넣는다. 별표 7·8에 없는 건명은 넣지 않고 가까운 공식 건명을 묻는다(2026-12-04)."""
    out = []
    cls = CH.subject_class(case)
    near = (st or {}).get("charge_near") or {}
    m = re.search(r"^\s*([①②③]|\d)\s*번", text) or _BARE_NUM.fullmatch(text)
    # 숫자만 말해도('3') 방금 안내한 목록에서 고른다(2026-12-07 사용자 점검: '1번'은 되고 '1'은 다시 묻거나 추천 목록의 건명이 들어감)
    bare = _BARE_NUM.fullmatch(text)
    first = _first_pick(text) or (_ORD.get(bare.group(1)) if bare else None)
    if m and first and act and near.get("act") == act["id"] and 1 <= first <= len(near.get("names") or []):
        (st or {}).pop("charge_near", None)  # 방금 안내한 공식 건명 후보에서 고름
        return [_it(_ap(act["id"], "charge_category"), near["names"][first - 1])], None
    pairs = re.findall(r"(첫|두|세|네|다섯)\s*번째\S*\s*(?:는|도|은)?\s*([①②③]|\d)\s*번?", text)
    targets = [(next(a for a in case["acts"] if a["position"] == _ORD[o]), _ORD[c]) for o, c in pairs
               if any(a["position"] == _ORD[o] for a in case["acts"])]
    if not targets:
        m = re.search(r"([①②③]|\d)\s*번", text) or _BARE_NUM.fullmatch(text)  # 숫자만 말해도('1') 고른다(2026-12-05 사용자 점검)
        if m:
            # 'A 말고 B'·'A가 아니라 B'의 A는 뺀 번호다: 빼지 않은 첫 번호(2026-12-07)
            targets = [(act, _first_pick(text) or (_ORD[m.group(1)] if _BARE_NUM.fullmatch(text) else 0))]
    for a, idx in targets:
        recs = _charge_options(_DB.get(), case, a)  # 화면에 보인 순서와 같게(보인 목록을 그대로)
        if 1 <= idx <= len(recs):
            out.append(_it(_ap(a["id"], "charge_category"), recs[idx - 1]["category"]))
    if out:
        return out, None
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
_AUTH_NO = re.compile(r"불\s*요구|요구\s*(?:까지)?(?:는|를|도)?\s*(?:하지\s*(?:않|말|못)|안\s*하|않)|필요\s*없|안\s*하기로|하지\s*않기로")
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


def _unknown_items(q: plan.Question, case: dict) -> tuple[list[dict], list[str]]:
    a = q.act_id
    simple = {"service_number": "/subject/service_number", "position": "/subject/position", "at_act": "/subject/unit_at_act",
              "notice": "/case/investigation_notice", "proceed": "/case/proceed_decision", "stop_reason": "/case/stop_reason",
              "change": "/case/allegation_change", "decision": "/case/referral_decision",
              "not_required_reason": "/case/not_required_reason", "warning": "/case/warning_planned",
              "authority_referral": "/case/authority_referral", "subject_duty": "/case/subject_duty", "execution": "/case/execution_check", "future_attitude": "/case/future_attitude",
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
    if q.slot == "more_acts":  # 더 반영할 사실을 모른다 = 아는 것은 다 말함 → 징계번호로(같은 질문 반복 방지, 2026-12-15)
        return [], ["more_acts_done"]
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
    if q.slot == "victim_request":  # 신청은 했는데 언제·어떻게인지 모름(2026-12-06)
        v = next((p for p in case["parties"] if plan.val(p["fields"], "relation") == "피해자"), None)
        if v:
            return [_it(f"/parties/{v['id']}/{k}", None, "unknown") for k in ("schedule_request_date", "schedule_request_method")
                    if not plan.val(v["fields"], k)], ["victim_request"]
    if q.slot == "victim_prefs":    # 사용자 결정(2026-12-06): 피해자의 의사를 모르면 빈칸이 아니라 '모름'으로 남긴다
        v = next((p for p in case["parties"] if plan.val(p["fields"], "relation") == "피해자"), None)
        if v:
            return [_it(f"/parties/{v['id']}/{k}", None, "unknown") for k in _V_KEYS.values() if not plan.rec(v["fields"], k)], ["victim_prefs"]
    return [], {"victim_prefs": ["victim_prefs"], "materials": ["materials"], "more_times": ["more_times_done"],
                "confirm_snapshot": ["confirm_snapshot"]}.get(q.slot, [])


# ---------- 메시지 ----------
def _duty_options(db, case, act_id, ask: bool = False) -> list[dict]:
    """의무 조항 후보(번호 순): 규칙 추천 + AI 추천 + 마지막 후보 제27조 제1항 제4호(dialogue/recommend, 2026-12-11).
    ask: 질문을 보일 때만 AI를 부르고 그 목록을 저장한다. 답을 읽을 때는 보인 목록을 그대로 쓴다(번호가 화면과 같게)."""
    from . import recommend as RC  # noqa: PLC0415
    a = _act(case, act_id)
    if not a:
        return []
    f = a["fields"]
    cat, day, hint = plan.val(f, "charge_category"), plan.val(f, "date_exact") or plan.val(f, "date_start"), plan.val(f, "specific") or plan.val(f, "content")
    sig = _rec_sig(cat, day, hint)
    shown = _rec_shown(db, case["id"], act_id, "duty", sig)
    if shown is not None:
        return shown
    recs = RC.duty_options(db, hint, day, cat, _RECOMMENDER.get() if ask else None)
    if ask:
        _rec_keep(db, case["id"], act_id, "duty", sig, recs)
    return recs


def _charge_options(db, case, a: dict | None, ask: bool = False) -> list[dict]:
    """징계건명 후보(최대 3개): 규칙 추천 + AI 추천(dialogue/recommend, 2026-12-11). 저장·재사용은 _duty_options와 같다."""
    from . import recommend as RC  # noqa: PLC0415
    if not a:
        return []
    f, cls = a["fields"], CH.subject_class(case)
    duty = plan.val(f, "duty_basis")
    sig = _rec_sig(*(plan.val(f, k) for k in ("content", "specific", "title", "on_duty", "location")), cls, duty)
    if db is not None:
        shown = _rec_shown(db, case["id"], a["id"], "charge", sig)
        if shown is not None:
            return shown
    recs = RC.charge_options(a, cls, duty, _RECOMMENDER.get() if ask else None)
    if ask and db is not None:
        _rec_keep(db, case["id"], a["id"], "charge", sig, recs)
    return recs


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


# 문장 속 번호 고르기('…인 1번으로 가야 한대요', '일번으로 하겠습니다'): 'N번째 일'·'이번(this)'은 아니다(2026-12-06)
# 숫자 번호 앞에는 조사가 붙어 띄어 쓰지 않은 말('건명은1번이요')도 있다: 숫자 앞이 조사 글자면 번호로 읽는다(2026-12-07 감사)
_PICK_ANY = re.compile(r"(?:(?<![\d가-힣])|(?<=[은는이가을를도에]))(?:([①②③④]|\d)\s*번(?!\s*째)(?!\s*(?:일|행위)(?![가-힣])))"
                       r"|(?<![\d가-힣])(일|이|삼|사)번(?=\s*(?:으로|이요|요|안|조항|조문|[.!~]|$))")
_KOR_NUM = {"일": 1, "이": 2, "삼": 3, "사": 4}
_rejected_at = EY.rejected_after  # 번호·조문 뒤의 말이 그것을 빼는 말인가('2번 말고', '1번은 안 맞고')


def _picks(text: str) -> set[int]:
    """말 속에서 고른 번호들. 뺀 번호('말고·아니라'가 붙었거나 그 마디가 부정인 번호)는 넣지 않는다."""
    out = set()
    t = SH.norm(text)
    for m in _PICK_ANY.finditer(t):
        if _rejected_at(t, m.end()):
            continue
        out.add(_ORD.get(m.group(1), 0) if m.group(1) else _KOR_NUM[m.group(2)])
    return out


def _first_pick(text: str) -> int | None:
    """말 속에서 처음 고른 번호. 뺀 번호는 건너뛴다."""
    t = SH.norm(text)
    for m in _PICK_ANY.finditer(t):
        if not _rejected_at(t, m.end()):
            return _ORD.get(m.group(1), 0) if m.group(1) else _KOR_NUM[m.group(2)]
    return None


def _duty_pick_any(db, case, act_id, text: str) -> str | None:
    """추천 조항을 문장 속 번호로 고른 답. 번호가 하나로 정해지고 추천 범위 안일 때만."""
    recs = _duty_options(db, case, act_id) if act_id else []
    got = _picks(text)
    if not recs or len(got) != 1:
        return None
    idx = next(iter(got))
    return recs[idx - 1]["text"] if 1 <= idx <= len(recs) else None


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


def _ai_option_pick(db, case, cur, text: str) -> str | None:
    """보인 의무 조항 목록에서 고른 번호를 AI가 읽는다(dialogue/choose). 코드가 번호 범위·원문 구절·빼는 말을 검증한다."""
    from . import choose as CH  # noqa: PLC0415
    adapter = _RECOMMENDER.get()
    recs = _duty_options(db, case, cur.act_id) if cur.act_id else []
    if adapter is None or not hasattr(adapter, "complete_json") or not recs:
        return None
    labels = [r.get("label") or r.get("cite") or r["text"][:60] for r in recs]
    n = CH.check(CH.ask_with(adapter.complete_json, cur.text, labels, text), labels, text, _rejected_at)
    return recs[n - 1]["text"] if n else None


def _cites(text: str) -> list[str]:
    """말 속의 조문 번호들('26조', '제27조 제1항 제4호'). 'A 말고 B'의 A, 건명 괄호 속 조문은 뺀다."""
    from . import duty as DU  # noqa: PLC0415
    t = re.sub(r"\([^()]*\)", " ", text)  # 건명의 괄호('청렴의무위반(법 제56조의2…)')는 의무 조문이 아니다
    out = []
    for m in DU._CITE.finditer(t):  # noqa: SLF001
        if _rejected_at(t, m.end()):
            continue
        c = re.sub(r"\s+", " ", m.group(0).strip())
        c = c if c.startswith("제") else "제" + c
        if c not in out:
            out.append(c)
    return out


def _duty_cite_any(db, case, act_id, text: str) -> str | None:
    """문장 속에 말한 조문 번호로 만든 의무 문장('…26조로 가라고 하시네요. 그걸로 해주세요')."""
    cs = _cites(text)
    return _duty_cited(db, case, act_id, ", ".join(cs)) if cs else None


# 규범 문장의 꼴(의무·금지를 말하는 서술): 끝맺음이 '-다'든 '-함'이든 같다
_DUTY_NORM = re.compile(r"(?:서는|면)\s*(?:아니|안)\s*(?:된다|됨|되며|되고|됩니다)|(?:여야|어야|아야|해야)\s*(?:한다|함|하며|하고|합니다)|수\s*없(?:다|음|으며|습니다)|"
                        r"의무(?:가\s*있다|를\s*진다)|따르면|금지(?:된다|한다|됨|함)")
_BARE_NUMBER = re.compile(r"\s*\d{1,2}\s*(?:번|번째)?\s*(?:이요|요|으로|로)?\s*[.!]?\s*")  # 번호만 말한 답('1', '2번이요')
_DUTY_REF = re.compile(r"의무|법|[가-힣]령|규정|규칙|훈령|예규|지침|제?\s*\d+\s*조|위반")
_PARTICLE_END = re.compile(r"[가-힣0-9](?:으로|로)(?:요|여)[\s.!~…]*$")  # '그걸로요': 서술어 없이 조사로 끝난 고르는 말


def _duty_statement(text: str) -> bool:
    """의무 근거로 그대로 적을 만한 글인가: 규범 문장이거나, 고르는 말·부탁·전해 들은 말·미루는 말의 끝맺음이 아닌 글."""
    t = SH.norm(_bare(text)).strip()
    if _DUTY_NORM.search(t) or _DUTY_NORM.search(SH.norm(text or "")):  # 따옴표로 묶어 말한 규범 문장('‘…아니 된다.’로 해 주세요')도
        return True
    # 규범 문장이 아니면 의무·법령을 말한 글만 받는다(적극 수용 조건, 2026-12-10 칸 계약 D4): 지난 일 서술('…이었습니다'),
    # 말하는 사람이 할 일('발생일부터 고쳐야 돼요'), 맨 명사('직권남용')는 의무 근거가 아니다
    if not _DUTY_REF.search(t):
        return False
    last = (SH.sentences(t) or [t])[-1]
    return not (SH.intends(last) or SH.requests(last) or SH.permits(last) or SH.hearsay(last) or SH.undecided(last)
                or SH.defers(last) or SH.hedged(last) or _PARTICLE_END.search(last))


_ITEM_PICK = re.compile(r"^\s*(?:제\s*)?(\d+)\s*(?:호|번|항)?(?:[\s,.]|으로|로|이요|요|$)")


def _duty_pick(db, case, act_id, text: str) -> str | None:
    """'네/그대로' → 추천 1번, '2번으로 할게요' → 2번. 문장을 직접 말하면 None(그 문장을 그대로 씀)."""
    recs = _duty_options(db, case, act_id) if act_id else []
    if not recs:
        return None
    m = _PICK.match(text)
    if m:
        after = m.end(1) + re.match(r"\s*(?:번|안)?", text[m.end(1):]).end()
        # 첫 번호가 뺀 번호면('2번 말고 1번으로', '1번 말고요, 2번') 빼지 않은 다음 번호를 고른 것이다(2026-12-07 감사)
        idx = (_first_pick(text) or 0) if _rejected_at(text, after) else _ORD.get(m.group(1), 0)
        return recs[idx - 1]["text"] if 1 <= idx <= len(recs) else None
    return recs[0]["text"] if _ACCEPT.match(text) else None


# 뒤 단계에서 다시 묻는 값의 예시는 앞 단계에서 이미 들은 값으로 보인다(2026-12-11 사용자 점검: 6단계 '실제로 언제 열렸나요'의
# 예시는 5단계 출석통지서의 개최 일시). 질문 칸 → (앞서 들은 칸, 예시 꼴). 값이 없으면 고정 예시(C.EXAMPLE).
_PRIOR_EXAMPLE = {
    "held_at": ("hearing_datetime", "{}에 열렸어요"),              # 5단계 개최 예정 일시
    "attend_delivery": ("notice_received_at", "{}에 직접 줬어요"),  # 같은 날 함께 준 요구 고지서 받은 일시
    "final_confirmed": ("decision_disposition", "{}이에요"),        # 6단계 의결 결과
}


def _spoken(value: str) -> str:
    """저장 꼴 일시('2026-12-10 14:00')를 말하는 꼴('2026년 12월 10일 14시')로. 날짜 꼴이 아니면 그대로."""
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?", value.strip())
    if not m:
        return value
    out = f"{int(m.group(1))}년 {int(m.group(2))}월 {int(m.group(3))}일"
    if m.group(4):
        out += f" {int(m.group(4))}시" + (f" {int(m.group(5))}분" if int(m.group(5)) else "")
    return out


def _example(case: dict, slot: str) -> str:
    prior = _PRIOR_EXAMPLE.get(slot)
    if prior:
        val = plan.val(case.get("case_fields", {}), prior[0])
        if val:
            if prior[0] == "decision_disposition":
                per = plan.val(case.get("case_fields", {}), "decision_period")
                val = f"{val} {per}" if per else val
                return f"{val}{A_.josa(val, '이에요/예요')[len(val):]}"
            return prior[1].format(_spoken(str(val)))
    return C.EXAMPLE.get(slot, "")


def _question_msg(db, case, step, q: plan.Question, rid, lead: str = "", extra: dict | None = None) -> dict:
    if (_RECOMMEND_LATER.get() and q.slot in ("duty", "charge") and q.act_id
            and _rec_wait(db, case, q) >= AH.SHOW_WAIT_AT):
        # 추천에 3초 이상 걸릴 것 같으면 질문 대신 알림을 먼저 보내고, 화면이 기다림 화면을 보이며 /recommend 요청으로 질문을 받는다
        return _msg(db, case, step, "assistant", "notice", {
            "text": C.RECOMMENDING[q.slot], "recommend": "pending", "slot": q.slot, "act_id": q.act_id, "act_label": _act_label(case, q.act_id),
            "q_text": q.text, "q_why": q.why, "lead": lead, "expect_seconds": round(_rec_wait(db, case, q))}, rid)
    payload = {"slot": q.slot, "text": lead + q.text, "why": q.why, "act_id": q.act_id, "example": _example(case, q.slot), **(extra or {})}
    if q.slot == "duty" and q.act_id:  # 군인복무기본법 의무 조문 원문으로 만든 후보(번호로 고름, 2026-12-03 사용자 요청)
        recs = _duty_options(db, case, q.act_id, ask=True)
        if recs:
            # 후보마다 'AI 추천 · 확인 필요'를 붙이지 않는다 — 모든 후보가 추천이고 모두 확인이 필요하다(2026-12-12 사용자 지정)
            listing = "\n".join(f"{i}. {r['label']}" for i, r in enumerate(recs, start=1))
            # 여러 일이면 어느 일의 의무 조항인지 한 문장으로('첫 번째 일(12. 1. 오후 3시경 행정반에서 발생)에 대한 의무 조항을 추천해 볼게요.')
            act = q.text.split("에 대해 여쭤볼게요. ")[0] if "에 대해 여쭤볼게요. " in q.text else ""
            payload["text"] = lead + (C.DUTY_RECOMMEND_ACT.format(act=act, options=listing) if act
                                      else C.DUTY_RECOMMEND.format(options=listing))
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
                locs = [x["article_locator"] for x in arts]
                payload["text"] += "\n" + C.DUTY_MORE.format(example="제22조" if "제22조" in locs else locs[0])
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
        recs = _charge_options(db, case, a, ask=True)
        payload["recommendations"] = recs
        # AI가 고른 후보에는 'AI 추천 · 확인 필요'를 붙이지 않는다 — 모든 추천이 확인이 필요한 추천이다(2026-12-14 사용자 지정,
        # 의무 조항 12-12와 같음). 규칙이 밝힌 까닭은 그대로 보인다.
        payload["text"] += " " + " / ".join(f"{i}. {r['category']}" + ("" if r.get("ai") else f" — {r['reason']}")
                                           for i, r in enumerate(recs, start=1))
        warn = next((r["warning"] for r in recs if r.get("warning")), None)  # 규칙 첫째 후보의 경고(AI 후보가 앞에 와도)
        if warn:
            payload["warning"] = warn
    return _msg(db, case, step, "assistant", "question", payload, rid)


_WORD = {"unknown": "모름", "exact": "하루", "range": "기간", "free_text": "원문 그대로", "yes": "예", "no": "아니요", "none": "없음",
         "changed": "바뀜", "request": "징계의결요구", "not_required": "징계의결불요구", "warning": "징계의결불요구(서면경고)",
         "withdraw": "철회", "keep": "유지", "not_proceed": "진행하지 않음", "proceed": "진행",
         "exists": "있음", "ok": "이상 없음", "issue": "확인할 사정 있음", "applicable": "해당", "not_applicable": "해당 없음", "reduced": "감경", "delivered": "교부함", "not_yet": "아직 교부 안 함", "undeliverable": "교부하지 못함"}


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
    gone = [c for c in vis if c.get("archived")]
    vis = [c for c in vis if not c.get("archived")]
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
    if gone:
        out.append(C.ACK_MEMBERS_FEWER.format(k=len(gone), n=gone[0].get("total")))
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
    payload = {"text": text, "summary": b["purpose"], "todo": todo, "missing": missing}
    refs = procedure.done_refs(case, step)
    if refs:  # 정한 결과에 따른 조치의 근거 조문(누르면 원문, 2026-12-14 사용자 요청)
        from ..retrieval import knowledge  # noqa: PLC0415
        payload["sources"] = knowledge.get_articles(db, list(refs))
    return _msg(db, case, step, "assistant", "step_done", payload, rid)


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


def _polish_targets(case) -> list[tuple[int, dict, str]]:
    """다듬을 행위: 규칙 문장이 있고(사용자가 직접 고친 문장 제외) 아직 그 문장으로 다듬지 않은 것."""
    from ..services import allegation as AL  # noqa: PLC0415
    out = []
    for n, a in enumerate(case["acts"], 1):
        rule = AL.rule_sentence(case, a)
        if rule and plan.val(a["fields"], "polished_from") != rule:
            out.append((n, a, rule))
    return out


def _group_needed(case) -> bool:
    from ..services import allegation as AL_  # noqa: PLC0415
    return bool(AL_.shared_charges(case)) and not AL_.grouped(case)


def _group_acts(db, case, step, rid, group_for: str | None = None) -> tuple[list[dict], dict]:
    """같은 징계건명의 사실을 한 항으로 묶는다(사건 정보 allegation_grouped = yes, '취소해 주세요'로 되돌림).
    사실 문장은 바꾸지 않고 문서의 항 배치만 바꾼다(services/allegation.group_rows)."""
    from ..services import allegation as AL_  # noqa: PLC0415
    sh = AL_.shared_charges(case)
    if not sh:
        return [], case
    lines = "\n".join(f"‘{cat}’: " + ", ".join(f"{n}항" for n in nums) + " → 한 항(" + ", ".join(
        "가나다라마바사아자차카타파하"[i] for i in range(len(nums))) + ")" for cat, nums in sh.items())
    note = _msg(db, case, step, "assistant", "applied", {"text": C.GROUPED.format(lines=lines), "changes": [],
                                                          **({"group_for": group_for, "group_result": "grouped"} if group_for else {})}, rid)
    A.apply_values(db, case, [_it("/case/allegation_grouped", "yes")], note["id"])
    return [note], _fresh(db, case["id"])


def group_now(db, case, step: int, notice_id: str, rid) -> list[dict]:
    """'정리하고 있어요' 알림(notice_id) 뒤의 별도 요청: 같은 징계건명의 사실을 묶고 단계 정리 메시지를 붙인다.
    같은 알림에 두 번 부르면 앞 결과를 그대로 쓴다."""
    from ..domain.util import loads  # noqa: PLC0415
    rows = db.q("SELECT * FROM chat_messages WHERE case_id = ? AND step = ? ORDER BY rowid", (case["id"], step))
    note = next((r for r in rows if r["id"] == notice_id), None)
    if note is None or (loads(note["payload_json"]) or {}).get("group") != "pending":
        raise ApiError(422, "NOT_GROUP_NOTICE", "정리를 기다리는 알림이 아니에요.")
    if any((loads(r["payload_json"]) or {}).get("group_for") == notice_id for r in rows):
        return []
    more, case = _group_acts(db, case, step, rid, group_for=notice_id)
    if not more:  # 그사이 건명이 바뀌어 묶을 것이 없어졌으면 그 사실만 알린다
        more = [_msg(db, case, step, "assistant", "notice", {"text": C.GROUP_NONE, "group_for": notice_id, "group_result": "none"}, rid)]
    return more + [_step_done(db, case, step, rid)]


def recommend_now(db, case, step: int, notice_id: str, rid, recommender) -> list[dict]:
    """'추천하고 있어요' 알림(notice_id) 뒤의 별도 요청: 추천 후보를 만들어 질문 메시지를 보낸다(2026-12-14).
    같은 알림에 두 번 부르면 앞 결과를 그대로 쓴다. AI가 없거나 실패하면 규칙 후보로 질문한다."""
    from ..domain.util import loads  # noqa: PLC0415
    rows = db.q("SELECT * FROM chat_messages WHERE case_id = ? AND step = ? ORDER BY rowid", (case["id"], step))
    note = next((r for r in rows if r["id"] == notice_id), None)
    p = (loads(note["payload_json"]) or {}) if note else {}
    if p.get("recommend") != "pending":
        raise ApiError(422, "NOT_RECOMMEND_NOTICE", "추천을 기다리는 알림이 아니에요.")
    if any((loads(r["payload_json"]) or {}).get("recommend_for") == notice_id for r in rows):
        return []
    tok, tok2 = _RECOMMENDER.set(recommender), _RECOMMEND_LATER.set(False)  # 여기서는 기다리지 않고 바로 추천한다
    try:
        q = plan.Question(p["slot"], p.get("q_text") or "", p.get("q_why"), p.get("act_id"))
        msg = _question_msg(db, case, step, q, rid, p.get("lead") or "", extra={"recommend_for": notice_id})
    finally:
        _RECOMMENDER.reset(tok)
        _RECOMMEND_LATER.reset(tok2)
    plan_ahead(db, case, recommender)  # 사용자가 이 질문에 답하는 동안 다음 추천을 미리 돌린다
    return [msg]


def polish_now(db, case, step: int, notice_id: str, rid, polisher) -> list[dict]:
    """'정리하고 있어요' 알림(notice_id) 뒤의 별도 요청: AI가 문장을 정리하고(검사 통과한 글만) 단계 정리 메시지를 붙인다.
    같은 알림에 두 번 부르면 앞의 결과를 그대로 돌려준다. AI가 없거나 고칠 곳이 없어도 단계 정리는 마친다."""
    from ..domain.util import loads  # noqa: PLC0415
    rows = db.q("SELECT * FROM chat_messages WHERE case_id = ? AND step = ? ORDER BY rowid", (case["id"], step))
    note = next((r for r in rows if r["id"] == notice_id), None)
    if note is None or (loads(note["payload_json"]) or {}).get("polish") != "pending":
        raise ApiError(422, "NOT_POLISH_NOTICE", "문장 정리를 기다리는 알림이 아니에요.")
    if any((loads(r["payload_json"]) or {}).get("polish_for") == notice_id for r in rows):
        return []  # 이미 정리함(화면은 메시지 목록을 다시 읽는다)
    tok = _POLISHER.set(polisher)
    reasons: list[str] = []
    try:
        more, case = _polish_acts(db, case, step, rid, polish_for=notice_id, reasons=reasons)
    finally:
        _POLISHER.reset(tok)
    if not more:
        # AI가 모든 문장을 '그대로'라고 답했으면 고칠 곳이 없는 것(화면이 캐릭터로 알림, 2026-12-14 사용자 요청).
        # 검사에 걸리거나 AI가 답하지 못해 처음 문장을 둔 경우와는 다르게 말한다.
        perfect = bool(reasons) and all(r == "그대로" for r in reasons)
        more = [_msg(db, case, step, "assistant", "notice", {"text": C.POLISH_PERFECT if perfect else C.POLISH_NONE, "polish_for": notice_id,
                                                              "polish_result": "perfect" if perfect else "kept"}, rid)]
    return more + [_step_done(db, case, step, rid)]


def _polish_acts(db, case, step, rid, polish_for: str | None = None, reasons: list | None = None,
                 stale_only: bool = False) -> tuple[list[dict], dict]:
    """1단계 마무리: 규칙이 만든 행위 문장을 AI가 다듬고 코드가 원문과 대조해(polish.check) 통과한 글만 넣는다(2026-12-09 사용자 요청).
    걸리면 규칙 문장 그대로. 다듬은 글은 알림으로 보이고 '취소해 주세요'로 되돌린다. 사용자가 직접 고친 문장은 건드리지 않는다."""
    ask = _POLISHER.get()
    if ask is None:
        return [], case
    from ..services import allegation as AL  # noqa: PLC0415
    from . import polish as PL  # noqa: PLC0415
    items, lines = [], []
    for n, a in enumerate(case["acts"], 1):
        rule = AL.rule_sentence(case, a)
        if not rule or plan.val(a["fields"], "polished_from") == rule:
            continue
        if stale_only and not plan.val(a["fields"], "polished_from"):
            continue  # 4단계: 1단계에서 다듬었는데 사실이 바뀐 일만 다시 다듬는다(다듬지 못했던 일은 같은 입력이라 다시 부르지 않음)
        new, why = PL.polish(rule, ask, AL.STYLE_TEXT)
        if reasons is not None:
            reasons.append(why or "다듬음")
        if why is None:
            items += [_it(f"/acts/{a['id']}/polished", new), _it(f"/acts/{a['id']}/polished_from", rule)]
            gone = PL.dropped(rule, new)
            lines.append(f"{n}항: {new}" + (C.POLISH_DROPPED.format(words=" / ".join(gone)) if gone else ""))
    if not items:
        return [], case
    note = _msg(db, case, step, "assistant", "applied", {"text": C.POLISHED.format(lines="\n".join(lines)), "changes": [],
                                                          **({"polish_for": polish_for, "ai_marked": True, "polish_result": "changed"} if polish_for else {})}, rid)
    A.apply_values(db, case, items, note["id"])
    return [note], _fresh(db, case["id"])


def _finish(db, case, step, rid, polish: bool = False) -> list[dict]:
    """단계 마무리. 10단계는 종결(보관)을 버튼으로 하도록 안내한다(대본 5~10 §7 마무리, 종결은 말로 실행하지 않음).
    1단계는 마무리 안내 전에 행위를 일자 순으로 다시 번호 매긴다(sort_acts_by_date)."""
    out = []
    if step == 1:
        moved = sort_acts_by_date(db, case)
        if moved:
            case = _fresh(db, case["id"])
            order = ", ".join(f"{n}항 {_dot_date(_act_day(a))}" for n, a in enumerate(moved, 1))
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.ACTS_SORTED.format(order=order)}, rid))
        if polish and _POLISH_LATER.get() and _POLISHER.get() is not None and _polish_targets(case):
            # 화면이 '정리하고 있어요'를 먼저 보이고 /polish 요청으로 정리 → 결과(우측 노란 표시) → 단계 정리(2026-12-11 사용자 요청)
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.POLISHING, "polish": "pending", "count": len(_polish_targets(case))}, rid))
            return out
        if polish:
            more, case = _polish_acts(db, case, step, rid)
            out += more
    if step == 4 and polish and _POLISHER.get() is not None:
        # 4단계 '달라진 점'으로 사실이 바뀌면 1단계에서 다듬은 문장은 쓰지 않고 규칙 문장으로 돌아간다(allegation.compose_act).
        # 바뀐 일만 AI가 다시 다듬고 같은 검사(polish.check)를 거친다 — 다음 단계로 갈 때 확정되는 혐의사실이 1단계보다
        # 거칠어지지 않게(2026-12-15 외부 감사 P1). 걸리면 규칙 문장 그대로.
        more, case = _polish_acts(db, case, step, rid, stale_only=True)
        out += more
    if step == 2 and polish and _group_needed(case):
        # 같은 징계건명의 사실 묶기(2026-12-14 사용자 요청): 1단계 문장 정리와 같은 두 단계 — 화면이 '정리하고 있어요' 팝업을 보이고
        # /group 요청으로 묶은 뒤 결과 알림 → 단계 정리. API가 두 단계를 켜지 않으면(시험·예전 경로) 한 번에 처리한다.
        if _POLISH_LATER.get():
            sh = A_.shared_charges(case)
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.GROUPING, "group": "pending",
                                                                     "count": sum(len(v) for v in sh.values())}, rid))
            return out
        more, case = _group_acts(db, case, step, rid)
        out += more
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
def start_step(db: Database, case: dict, step: int, rid, recommender=None, recommend_later: bool = False) -> list[dict]:
    _RECOMMENDER.set(recommender)
    _RECOMMEND_LATER.set(recommend_later)
    _DB.set(db)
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
        "text": C.INTRO_WARNING[step] if step in C.INTRO_WARNING and route.warning_path(case) else C.INTRO[step], "tasks_head": C.TASKS_HEAD, "tasks": [t["text"] for t in b["tasks"]], "note": C.DOC_NOTE}, rid)]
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


_SHAPE_OF = {"unit": "소속", "unit_at_act": "소속", "rank": "계급", "rank_at_act": "계급", "service_number": "군번"}


def _route_fits(field: str, quote: str) -> bool:
    """AI가 고른 값이 그 항목의 꼴인가(2026-12-07): 소속은 부대·부서 이름, 계급은 계급, 군번은 번호 꼴. 그 밖의 항목은 꼴을 보지 않는다."""
    q = (quote or "").strip()
    if field == "소속":
        u = X.find_unit(q)
        return bool(u) and u in q
    if field == "계급":
        return bool(_ranks.find(q, r"이|였|[\s,.]|$"))
    if field == "군번":
        return bool(_SERVICE_NO.search(q))
    return True


def _label(text: str):
    """'항목은 값' 꼴인가. 값 자리가 묻는 어미로 끝나면('장소는 실내여야 되나') 항목을 밝힌 값이 아니라 묻는 말이다(2026-12-08)."""
    m = _LABEL.match(text or "")
    if m and P._Q_END.search(m.group(2).strip()):  # noqa: SLF001
        return None
    return m


def _label_items(case, cur, ftext, lab_field, lab_value, st) -> tuple[list[dict], str | None, str | None]:
    """'소속은 …'처럼 항목을 밝힌 값(또는 AI가 고른 항목·원문 구절)을 반영할 항목으로 만든다."""
    field = _LABEL_PATH[lab_field]
    unknown = _is_unknown(lab_value)
    value = None if unknown else clean(lab_value)
    state = "unknown" if unknown else "known"
    if value:  # '군번을 06-10129로 반영' → 값은 '06-10129'(요청 말끝은 값이 아니다, 2026-12-06 사용자 점검)
        value = _REQ_TAIL.sub("", value).strip() or value
        sp = RV._split_contrast(value)  # noqa: SLF001 — '계급이 상병이 아니라 병장이었어요': 새 값은 '아니라' 뒤(2026-12-07 감사)
        if sp:
            value = RV.new_value(sp[1]) or value
    if field == "/subject/rank" and value and _ranks.find(value):
        value = _ranks.find(value)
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


def _shown_changes(changes: list[dict], step: int) -> list[dict]:
    """반영 알림에 보일 바뀐 칸. 6단계 전에는 위원 '출석'을 보이지 않는다 — 위원 수를 정할 때는 출석 여부를 알 수 없고
    (위원회 당일 확정, 2026-12-11 사용자 점검), 저장된 '출석'은 6단계 표결 인원 계산의 기본값일 뿐이다."""
    if step >= 6:
        return changes
    return [c for c in changes if not (c["path"].startswith("/members/") and c["path"].endswith("/attendance") and c["new"] == "출석")]


def _place_dt(st: dict, pend: dict, ftext: str):
    """AI가 고른 다른 칸의 일시에 연도·시각이 빠져 되물은 뒤의 답: 들은 부분에 새 답을 합친다(겹치면 새 값).
    날짜·시각이 없는 말이면 되묻기를 끝내고 None(원래 질문의 답으로 읽는다)."""
    new = late.dt_parts(ftext)
    if not new["y"] and when.bare_year(ftext):  # 연도만 답한 '26'(2026-12-11 사용자 점검)
        new["y"] = when.bare_year(ftext)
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


def _drop_shadowed_date(cur, items: list[dict], placed: list) -> list[dict]:
    """날짜만 받는 칸의 규칙 값과 같은 날짜를 해석기가 시각까지 든 구절로 다른 일시 칸에 넣었으면 일시 칸만 남긴다
    (place._drop_shadowed와 같은 규칙을 해석기 길에도: '12월 15일 9시에 줬어요' → 처분일이 아니라 처분서 전달 일시.
    2026-12-08 회귀 평가 U-26). 지금 질문은 답을 받지 못한 것이라 다시 묻는다."""
    own = _DATE_ONLY_SLOTS.get(cur.slot)
    mine = next((i for i in items if own and i["path"] == f"/case/{own}" and i.get("value")), None)
    if not mine:
        return items
    kinds = {f[0]: f[1] for f in P.FIELDS.values()}
    for lab, q in placed or []:
        if kinds.get(lab) in ("datetime", "delivery") and _HOUR.search(q) and when.parse(q).dates[:1] == [mine["value"]]:
            return [i for i in items if i is not mine]
    return items


def _left_out(said: str, quotes: list[str]) -> bool:
    """AI가 고른 구절들을 말에서 빼고도 내용(한글 6글자 이상)이 남는가. 이음말·문장부호만 남으면 거짓."""
    rest = said
    for q in sorted(quotes, key=len, reverse=True):
        rest = rest.replace(q, " ", 1)
    rest = re.sub(r"(?:^|\s)(?:그리고|그래서|또|및|그다음|다음)(?=\s|$)|[^가-힣]", "", rest)
    return len(rest) >= 6


def _place_step(case, step, cur, ftext, items, misfit, follow, qtext, placer, nothing: bool, st: dict | None = None,
                fallback=None):
    """5~10단계 자리 고르기(place). 반환: (알림 문장, follow, qtext, items).
    - 모양 검사에 걸린 말: 질문 꼴이면 질문으로 답하고, 딴말이면 기다린다고 하고, 아니면 AI가 이 단계 빈 칸 중 자리를 고른다.
    - 규칙이 아무것도 읽지 못한 말, 날짜만 받는 칸에 시각까지 말한 답(다른 칸의 일시일 수 있음)도 AI가 자리를 고른다.
    - 규칙이 지금 칸에 값을 넣었는데 말에 다른 빈 칸의 이름표 낱말이 있으면(다른 칸 정보일 수 있음) AI에게 자리를 확인한다(P2).
    AI가 고른 값은 코드가 원문·날짜 재해석·모양으로 검증한 것만 넣는다. AI가 없거나 못 고르면 저장하지 않는다.
    지금 묻지 않은 칸은 근거(place.grounds)가 있어야 바로 넣고, 없으면 저장하지 않고 되묻는다(st['pending'] = confirm_place).
    fallback(넓게 읽기): 말 해석기의 읽기에서 다른 칸 값을 얻지 못했을 때 예전 자리 고르기를 한 번 더 부른다
    (해석기를 쓸 때가 예전 방식보다 덜 읽지 않게, 2026-12-08 회귀 평가 D141)."""
    if misfit and P.is_chatter(ftext):
        return None, C.HOLD + " " + cur.text, qtext, items
    if misfit and P.looks_like_question(ftext):
        return None, None, ftext, items
    if cur.slot == "record" and (placer or fallback) and not misfit and any(
            i["path"].startswith("/case/") and i["path"][6:] in P.RECORD_KEYS for i in items):
        # 의결서 진술란에 여러 문장을 말하면 AI가 주요 문답·최후 진술·위원회 논의로 나눈다(2026-12-14 감사: 한 칸에 몰림).
        # 코드는 구절이 원문인지 확인하고(verify), 두 칸 이상으로 나뉘었거나 한 칸이라도 주요 문답이 아닌 칸(최후 진술·위원회 논의)을
        # 골랐을 때만 규칙 값(말 전체를 주요 문답에)을 바꾼다('최후 진술로 … 했거든요' 한 문장, 2026-12-14 세트 8 개발).
        # 답인지는 규칙·검사가 정한다: 규칙이 진술란 값으로 받은 말만 나눈다(묻는 말·기다려 달라는 말을 AI가 세 칸에 넣던 회귀,
        # 봉인 세트 H027, 2026-12-14 릴리스 비교에서 찾음).
        rec = P.RECORD_KEYS
        for pick in (placer, fallback):
            if not pick:
                continue
            pl = P.placements(pick, ftext, cur.text, case, step)
            got = [(k, v) for k, v in pl.items if k in rec]
            keys = {k for k, _v in got}
            if _left_out(ftext, [q for _lab, q in pl.placed]):
                continue  # 나눈 구절 밖에 남은 마디가 있으면 받지 않는다 — 규칙 값(말 전체)을 두어 진술이 빠지지 않게(2026-12-15 감사 P8c: 위원회 논의 유실)
            if len(keys) >= 2 or (keys and "main_qa" not in keys):
                items = [i for i in items if not (i["path"].startswith("/case/") and i["path"][6:] in rec)]
                return None, follow, qtext, items + [_it(f"/case/{k}", v) for k, v in got]
        return None, follow, qtext, items
    own = _DATE_ONLY_SLOTS.get(cur.slot)
    suspect = bool(own and _HOUR.search(ftext) and any(i["path"] == f"/case/{own}" for i in items))
    rule_keys = {i["path"][6:] for i in items if i["path"].startswith("/case/")}
    mine = P.asked(cur.slot) | rule_keys
    cued = bool((placer or fallback) and rule_keys and not suspect and not misfit and P.other_cue(ftext, cur.text, case, step, mine))
    if not (misfit or nothing or suspect or cued):
        return None, follow, qtext, items
    pl = P.placements(placer, ftext, cur.text, case, step)
    keep, held = P.sift(pl, ftext, step, mine)
    if fallback and not P.without(keep, mine).items and not held.items:
        pl = P.placements(fallback, ftext, cur.text, case, step)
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
    if nothing and not items and not follow and not qtext and P.asked(cur.slot):
        return None, P.unread_note(ftext, P.asked(cur.slot)) + " " + cur.text, qtext, items
    return None, follow, qtext, items


# ---------- 말 해석기(P3, 2026-12-06) 연결 ----------
# 되묻기의 답은 그 되묻기 규칙으로 받는다(해석기를 부르지 않는다)
_READ_SKIP = {"q_or_a", "confirm_answer", "confirm_place", "place_dt", "which_act", "year", "time", "dt_year", "dt_time", "recusal_check"}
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


# 답하면 새 항목이 생기는 질문(‘모름’으로 채울 칸이 없다): 그 항목 종류의 칸 이름으로 가리킨다(2026-12-07)
_CREATES = {"materials": "material"}


def _unread_ask(cur: plan.Question, case: dict, st: dict, said: str) -> str:
    """읽은 것이 없는 말에 같은 문구로 되묻지 않고, 그 말과 찾지 못한 칸을 짚어 묻는다(2026-12-14 감사)."""
    from ..services import allegation as AL  # noqa: PLC0415
    labs = list(dict.fromkeys(_slot_labels(cur, case, st)))[:3]
    s = re.sub(r"\s+", " ", said or "").strip()
    if not s or not labs:
        return C.NOTHING + " " + cur.text
    s = s if len(s) <= 30 else s[:29] + "…"
    return f"말씀하신 ‘{s}’에서 {AL.josa('·'.join(labs), '을/를')} 찾지 못해 넣지 않았어요. " + cur.text


def _slot_labels(q: plan.Question, case: dict, st: dict) -> list[str]:
    """그 질문이 채우는 칸들의 이름(domain.fields). 새 항목을 만드는 질문은 그 항목 종류의 칸 이름."""
    try:
        labs = R.field_labels([i["path"] for i in R.slot_items(q, case, st)[0]])
    except Exception:  # noqa: BLE001
        labs = []
    if not labs and q.slot in _CREATES:
        labs = [sp.label for sp in F.FIELDS.values() if sp.scope == _CREATES[q.slot]]
    return labs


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
    if len(bare.strip()) > I._MAX_CHARS or _label(ftext) or _FIX.match(bare):  # noqa: SLF001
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
        if getattr(q, "cond", None) is None and _cued(_slot_labels(q, case, st), bare, own):  # 갈림길 너머 질문은 예전처럼 보지 않는다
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


_SEEK_END = re.compile(SH.SEEK + r"[\s.!~…?]*$")  # 확인을 구하는 끝맺음('…는 건 아니죠', '…하잖아요')


def _ai_dissents(raw: "R.Reading | None", text: str = "") -> bool:
    """AI 해석기가 이 말에 지금 질문의 답이 없다고 읽었는가: 조각이 있고 모두 질문·딴말·모름·다른 칸이다(꼴 확인 전의 표시 그대로).
    질문 표시뿐이면 확인을 구하는 끝맺음일 때만 따른다 — 이 모델은 평범한 답('…이렇게 넣어 주세요')도 질문으로 표시한다(개발 세트 실측)."""
    if raw is None or not raw.parts or any(p.target is not None and p.target.kind in ("now", "asked") for p in raw.parts):
        return False
    kinds = {p.target.kind if p.target is not None else p.to for p in raw.parts}
    return kinds != {"Q"} or bool(_SEEK_END.search(_bare(text)))


def _verbatim_items(items: list[dict], text: str) -> bool:
    """규칙이 말을 풀어 읽지 않고 그대로 값으로 받았는가: 글 값이 말 속에 글자 그대로 있고 말의 마지막 서술어까지 들어 있다.
    조문 번호·선택지·날짜처럼 풀어 읽은 값, 말의 일부만 떼어 낸 값(이름·장소)은 아니다."""
    sq = lambda x: re.sub(r"[\s.,!~…?‘’'\"“”]", "", x)  # noqa: E731
    m = _LAST_WORD.search(_bare(text).strip())
    tail = sq(m.group(1)) if m else ""
    stem = tail[: max(2, len(tail) - 2)] if len(tail) >= 3 else ""
    past = re.match(rf"(.*?[{_PAST_SYL}])", tail)
    if past and len(past.group(1)) >= 2 and len(past.group(1)) < len(stem):
        stem = past.group(1)  # '들었습니다' → '들었'(기록 끝맺음 '들었음'으로 바뀐 값도 말 그대로 받은 값, 2026-12-15)
    if not stem:
        return False
    whole = sq(text)
    for i in items:
        v = i.get("value")
        if not (i.get("knowledge_state", "known") == "known" and isinstance(v, str)):
            continue
        core = re.sub(rf"(?<=[{_PAST_SYL}])음$", "", sq(v))  # 기록 끝맺음으로 바꾼 값('…들었습니다' → '…들었음')도 말 그대로 받은 값
        if len(core) >= 4 and core in whole and stem in core:
            return True
    return False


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
    # 말을 그대로 받는 칸은 끝의 '요'를 떼고 적기도 한다('적을게요' → '적을게'): 마지막 어절이 그대로 남았는지만 보면
    # 그대로 받은 값을 '풀어 읽은 값'으로 잘못 본다. 어간까지 견주는 검사(_verbatim_items)도 함께 본다(2026-12-09)
    return bool(tail) and not any(isinstance(i["value"], str) and tail in i["value"] for i in its) and not _verbatim_items(its, text)


# ---- 답 속의 고쳐 말하기(2026-12-06): '한 번이요. 근데 장소가 2생활관이 아니라 3생활관이에요.' ----
# 한 문장이 'A가 아니라 B' 꼴이고 (1) 그 문장에 이미 입력된 칸의 이름표 낱말(또는 그 칸 종류를 가리키는 말)이 있으며
# (2) A가 그 칸의 지금 값(날짜·시각은 말한 부분)과 맞을 때만 그 칸을 B로 고친다. 둘 중 하나라도 아니면 건드리지 않는다(그 문장은 답으로 남는다).
_NB_SPLIT = re.compile(r"^(?P<pre>.+?)(?:이|가|은|는)?\s*(?:아니라|아니고|말고)\s*,?\s*(?P<post>.+)$")
_LEAD_IN = re.compile(r"^(?:(?:아|어|음|참|근데|그런데|그리고|그리구|참고로|다만|그리고요)[\s,]+)+")
_NEW_END = re.compile(r"\s*(?:(?:으)?로\s*(?:바뀌|변경|정정|수정|고쳐|바꿔)\S*(?:\s+주\S*)?|(?:이)?(?:었|였)(?:네요|군요|어요|습니다|음|다|대요|답니다|" + SH.RECALL + r"요|구요|고요|네|어)"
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


# ---- 앞 답을 고쳐 말한 마디(2026-12-07, 제안 3 '고쳐 말하기 한 경로') ----
# 지금 질문의 답과 함께 앞서 답한 칸을 고쳐 말한 꼴('1번으로 하고, 군번을 잘못 불렀어요. 09-123456이 아니라 09-123465입니다').
# 고쳐 말한 마디를 떼어 어느 칸인지 가린다 — 문장 목록이 아니라 다음 근거로만:
#  ① 옛 값: 이미 기록된 값(인적사항·사건·자료·관련자 칸)이 마디에 그대로 있다(날짜는 날짜로 견줌). 새 값은 같은 꼴의 다른 값.
#  ② 혐의사실: 행위 칸의 값을 고친 말(혐의사실 해석기 revise.read). 그 값의 종류를 가리키는 낱말('시각·금액·횟수')이 있을 때만.
#  ③ 칸 이름: 고쳤다고 밝힌 마디('…없다고 했는데', '…정정할게요') 뒤의 말을, 그 칸 이름이 든 앞 질문의 규칙으로 다시 읽는다.
# 가릴 수 없으면 떼지 않는다(예전처럼 '어떤 내용을 어떻게 고칠까요?').
_FIX_CUE = re.compile(r"아니라|아니고|말고|잘못|정정|수정|고쳐|고치|고칠|고친|고쳤|바꿔|바꾸|바꿀|바꾼|바꿨|오타|틀렸|틀린|착오|"
                      r"(?:[다라]고|으로|로)\s*(?:했|말씀드렸|말했|답했|적었|썼|불렀|넣었|알려\s*드렸)\S*?(?:는데|지만)|"
                      # 앞서 모른다고·비워 둔 칸을 채우는 말('아까 모른다고 한 사건번호는 …', '비워 둔 공문 번호가 나왔는데 …')
                      r"모른다고|모르겠다고|비워\s*(?:둔|뒀|놓은|놨)|미정이라고")
_FILL_CUE = re.compile(r"모른다고|모르겠다고|없다고|비워\s*(?:둔|뒀|놓은|놨)|미정이라고")
_FIX_REQ_END = re.compile(r"(?:고쳐|수정|정정|바꿔|변경)\s*(?:을\s*)?(?:해\s*)?(?:주시고|주고|부탁드리고|부탁하고|하시고|드리고|하고)(?:요)?(?=[\s,]|$)")
_ADMIT = re.compile(r"(?:는데요?|지만|정정할게요|정정합니다|고칠게요|수정할게요|바로잡을게요)[.,]?\s+")
_CODE = re.compile(r"(?<![\dA-Za-z-])[\dA-Za-z]+(?:-[\dA-Za-z]+)+(?![\dA-Za-z-])")
_NEW_ANCHOR = re.compile(r"\s*(?:으로|로)\s*(?:수정|정정|고쳐|바꿔|변경|바꾸|이름이|잘못|들어가|넣어)"
                         # 부탁하는 끝맺음은 동사를 가리지 않는다('…로 표기해 주세요', '…로 적어 주십시오', '…로 올려 주시기 바랍니다')
                         r"|(?<=[가-힣A-Za-z0-9])(?:으로|로)\s+\S+(?:\s+\S+)?\s*(?:주세요|줘요?|주십시오|주시고|주시기|주시면|드립니다|부탁\S*|바랍니다|바라요)[\s.!~]*$")
_NEW_EDGE = re.compile(r"[.,!?]|(?:는데요?|지만|했고|하고|라고|이라고)\s")


def _new_text(text: str) -> str:
    """고쳐 달라는 말('…로 바꿔 주시고') 바로 앞의 새 값. 고쳐 달라는 말이 여럿이면 마지막 것."""
    ms = list(_NEW_ANCHOR.finditer(text))
    if not ms:
        return ""
    head = text[:ms[-1].start()]
    cut = max((m.end() for m in _NEW_EDGE.finditer(head)), default=0)
    seg = re.sub(r"^(?:아까|그|이름을|이름은|이름이|자료는|자료\s*이름은)\s+", "", head[cut:].strip())
    return " ".join(seg.split()[-4:]).strip()
_CHANGE_REQ = re.compile(r"(?:으로|로)\s*(?:바꿔|바꾸어|변경|수정|고쳐|정정)")
_REREAD_SLOTS = ("service_number", "position", "at_act", "notice", "decision", "not_required_reason", "warning", "execution",
                 "number", "violation", "duty", "charge")


PREV_MAX = 8  # 지시문에 보일 '앞에서 답한 질문' 수(가까운 것부터)


_CONTRACT_REREAD = ("victim_prefs", "victim_request")  # 칸 계약 모드에서 더 보이는 앞 질문(3단계 피해자 의사·신청: 답한 뒤 바뀌었다고 덧붙이는 말)


def _slot_paths(q: plan.Question, case: dict) -> list[str]:
    """그 질문이 채우는 칸 경로(이미 답한 칸 포함). 피해자 질문은 _unknown_items가 빈 칸만 돌려주므로 칸 전체를 적는다."""
    if q.slot in ("victim_prefs", "victim_request"):
        v = next((p for p in case["parties"] if plan.val(p["fields"], "relation") == "피해자"), None)
        keys = list(_V_KEYS.values()) if q.slot == "victim_prefs" else ["schedule_request_date", "schedule_request_method"]
        return [f"/parties/{v['id']}/{k}" for k in keys] if v else []
    return [i["path"] for i in _unknown_items(q, case)[0]]


def _prev_targets(case: dict, step: int, st: dict, cur: plan.Question, contract: bool = False) -> list[tuple]:
    """말 해석기(AI)에 보일 '앞에서 이미 답한 질문'(이름표, 질문 칸, 현재 값, 일, 질문 글). 고쳐 말한 조각을 그 질문의 규칙으로 다시 읽는다.
    contract(마디 해석기): 이름표를 칸 이름 대신 질문 글로 적고, 피해자 의사·신청 질문도 보인다."""
    acts = case.get("acts") or []
    out: list[tuple] = []
    for slot in reversed(_REREAD_SLOTS + (_CONTRACT_REREAD if contract else ())):
        for act in (acts if slot in ("duty", "charge") else [None]):
            if slot == cur.slot and (act["id"] if act else None) == cur.act_id:
                continue
            q = plan.Question(slot, C.ASK.get(slot, ""), None, act["id"] if act else None)
            try:
                fields = _slot_paths(q, case)
            except Exception:  # noqa: BLE001
                continue
            if not fields or not (any if slot in _CONTRACT_REREAD else all)(
                    _known_path(case, pth) for pth in fields if not pth.endswith("criminal_status")):
                continue
            labs = _slot_labels(q, case, st)
            if not labs:
                continue
            head = R.first_sentence(C.ASK.get(slot, "")) if contract and C.ASK.get(slot) else "·".join(labs[:2])
            lab = head + (f"({C.NTH[act['position']]} 일)" if act and len(acts) > 1 and act["position"] in C.NTH else "")
            v = _path_value(case, fields[0])
            now_v = f"현재 값: {R._show(v)}" if v not in (None, "") else "이미 답함"  # noqa: SLF001
            out.append((lab, slot, (f"칸: {'·'.join(labs[:3])} · " if contract else "") + now_v, q.act_id, q.text))
            if len(out) >= PREV_MAX:
                return out
    return out


def _path_value(case: dict, path: str):
    parts = path.strip("/").split("/")
    try:
        if parts[0] == "subject":
            return plan.val(case["subject"], parts[1])
        if parts[0] == "case":
            return plan.val(case["case_fields"], parts[1])
        if parts[0] == "acts":
            return plan.val(_act(case, parts[1])["fields"], parts[2])
    except Exception:  # noqa: BLE001
        return None
    return None


def _prev_items(db, case: dict, st: dict, t: "R.Target", quote: str) -> list[dict]:
    """앞에서 답한 질문(prev)을 고쳐 말한 조각 → 그 질문의 규칙이 읽은 항목(읽지 못하면 넣지 않는다)."""
    import copy as _copy  # noqa: PLC0415
    q = plan.Question(t.key, t.text, None, t.act_id)
    if t.key == "duty":
        tm = _TOPIC.match(quote)
        v = _duty_read(db, case, t.act_id, tm.group("rest") if tm else quote) if t.act_id else None
        return [_it(_ap(t.act_id, "duty_basis"), v)] if v else []
    try:
        fields = _slot_paths(q, case)
        its, _c, fol, _fl = _answer(t.key, q, case, quote, _copy.deepcopy(st), lambda *_a, **_k: [])
    except Exception:  # noqa: BLE001
        return []
    its = [i for i in its if i["path"] in fields or i["path"].startswith(("/case/", "/subject/"))]
    if fol or not its or not all(_route_fits(_SHAPE_OF.get(i["path"].rsplit("/", 1)[-1], ""), str(i["value"])) for i in its):
        return []
    return its


def _says_unknown(text: str) -> bool:
    """모른다·아직 정하지 못했다는 마디가 있는가(AI의 '모름' 표시를 꼴로 확인)."""
    b = _bare(text)
    return any(SH.undecided(c) or _is_unknown(c) for x in SH.sentences(b) or [b] for c in SH.clauses(x) or [x])


def _decides_later(text: str) -> bool:
    """앞으로 정하겠다·확인하겠다는 마디가 있는가('…는 조사 끝나고 정할게요'): 지금은 값이 없다는 말(AI의 '모름' 표시를 꼴로 확인)."""
    b = _bare(text)
    return any(SH.inquires(c) and SH.intends(c) for x in SH.sentences(b) or [b] for c in SH.clauses(x) or [x])


def _decided_rest(text: str) -> str:
    """모른다·앞으로 정하겠다는 마디를 뺀 나머지 말(그 나머지에서 값이 읽히면 값을 말한 답이다)."""
    b = _bare(text)
    keep = [c for x in SH.sentences(b) or [b] for c in SH.clauses(x) or [x]
            if not (SH.undecided(c) or _is_unknown(c) or (SH.inquires(c) and SH.intends(c)))]
    return " ".join(keep)


def _fix_split(text: str) -> list[str]:
    """문장 → 마디. 고쳐 달라는 말 뒤에 이어진 말('…고쳐 주시고 의무 조항은 …')과 쉼표 뒤는 따로."""
    out: list[str] = []
    for sent in re.split(r"(?<=[.!?])\s+|\n", (text or "").strip()):
        rest = sent.strip()
        while rest:
            m = _FIX_REQ_END.search(rest)
            if not m or not rest[m.end():].strip(" ,."):
                break
            out.append(rest[:m.end()].strip())
            rest = rest[m.end():].lstrip(" ,")
        out += [x.strip() for x in re.split(r"(?<=,)\s+", rest) if x.strip()]
    return out


def _fix_fields(case: dict) -> list[tuple[str, str, int | None]]:
    """옛 값과 견줄 기록(행위 칸 제외): (경로, 값, 자료 순번)."""
    out: list[tuple[str, str, int | None]] = []
    for scope, d in (("subject", case.get("subject") or {}), ("case", case.get("case_fields") or {})):
        for k, c in d.items():
            if isinstance(c, dict) and c.get("knowledge_state") == "known" and isinstance(c.get("value"), str) and c["value"]:
                out.append((f"/{scope}/{k}", c["value"], None))
    for n, m in enumerate(case.get("materials") or [], 1):
        for k in ("name", "made_date"):
            v = plan.val(m["fields"], k)
            if isinstance(v, str) and v:
                out.append((f"/materials/{m['id']}/{k}", v, n))
    for p in case.get("parties") or []:
        for k, c in (p.get("fields") or {}).items():
            if isinstance(c, dict) and c.get("knowledge_state") == "known" and isinstance(c.get("value"), str) and c["value"]:
                out.append((f"/parties/{p['id']}/{k}", c["value"], None))
    return out


_OLD_MARK = re.compile(r"(?:은|는|이|가|을|를|도|만|에|에서|으로|로|께|한테|에게)$")
_SAID_BEFORE = {"아까", "앞서", "방금", "원래", "처음", "분명", "분명히"}  # 앞서 한 말을 가리키는 부사(닫힌 부류) — 옛 값의 일부가 아니다


def _old_part(pre: str, v: str) -> str | None:
    """견주어 말한 옛 값이 적힌 값 v에 낱말째 그대로 있으면 그 구절. 말한 옛 값은 A쪽 끝에서 조사가 붙지 않은 낱말이 이어진
    구절 전체다('장소는 연대 회의실' → '연대 회의실'): 그 구절 전체가 v에 있어야 한다 — 끝 낱말만 같은 것('회의실')은 다른 값을
    말한 것이다(2026-12-07 감사, 2026-12-06 규칙 '고치기 전 값이 지금 값과 맞을 때만'). 마지막 낱말은 말한 꼴과 조사를 뗀 꼴을
    차례로 본다('보급과'의 '과'는 조사가 아니라 부서 이름의 끝일 수 있다). 다른 낱말의 일부('보급'과 '보급담당관')는 옛 값이 아니다."""
    words = pre.split()
    i = len(words) - 1
    while i > 0 and not _OLD_MARK.search(words[i - 1]) and words[i - 1] not in _SAID_BEFORE:
        i -= 1
    tail = words[i:]
    if not tail:
        return None
    for last in dict.fromkeys((tail[-1], RV._strip_josa(tail[-1])[0])):  # noqa: SLF001
        cand = " ".join([*tail[:-1], last])
        if len(_sq(cand)) >= 2 and re.search(r"(?<![가-힣A-Za-z0-9])" + re.escape(cand) + r"(?![가-힣A-Za-z0-9])", v):
            return cand
    return None


def _field_named(case: dict, path: str, clause: str) -> bool:
    """마디에 그 칸을 가리키는 말이 있는가: 칸 이름표의 낱말(프로그램 이름표에서 읽음), 사람 칸은 그 사람을 가리키는 말(관계·별칭)."""
    k = path.rsplit("/", 1)[-1]
    words = {w for lab in R.field_labels([path]) for w in _WORD2.findall(lab)}
    if path.startswith("/case/") and k in P.FIELDS:
        words |= set(P.label_grams(k)) | set(_KIND_WORDS.get(P.FIELDS[k][1], ()))
    if path.startswith("/subject/"):
        words |= {"이름"} if k == "name" else set()
        words |= {w for lab in R.field_labels([re.sub(r"_at_act$", "", path)]) for w in _WORD2.findall(lab)}
    if path.startswith("/parties/"):
        pid = path.split("/")[2]
        p = next((x for x in case.get("parties") or [] if x["id"] == pid), None)
        if p:
            words |= {w for key in ("relation", "alias") for w in _WORD2.findall(str(plan.val(p["fields"], key) or ""))}
    return any(_word_occurs(w, clause) for w in words if len(w) >= 2)


_OWN_WORDS: dict[str, set[str]] | None = None


def _label_owners() -> dict[str, set[str]]:
    """칸 이름표 낱말 → 그 낱말을 쓰는 칸들(프로그램 칸 이름표에서 읽음). 여러 칸에 두루 나오는 낱말('확인·여부·일시')은 한 칸을 가리키지 못한다."""
    global _OWN_WORDS  # noqa: PLW0603
    if _OWN_WORDS is None:
        own: dict[str, set[str]] = {}
        for key, spec in F.FIELDS.items():
            for w in _WORD2.findall(spec.label):
                own.setdefault(w, set()).add(re.sub(r"_at_act$", "", key.split("/", 1)[-1]))
        _OWN_WORDS = own
    return _OWN_WORDS


def _names_other_field(case: dict, path: str, side_a: str, old: str) -> bool:
    """견주어 고친 말의 A 쪽에서 옛 값 앞에 주제어('○○은/는/을/를/이/가')가 있고, 그 ○○이 이 칸이 아닌 다른 칸 하나의 이름인가
    ('집행 여건은 없음에서 휴가 예정으로' — 옛 값 '없음'이 우연히 같은 형사처벌 칸을 고치지 않는다, 2026-12-07 3차 점검).
    주제어가 어느 칸의 이름도 아니면(사람 이름·가리키는 말) 예전처럼 옛 값만 본다."""
    head = side_a[: side_a.rfind(old)] if old in side_a else ""
    m = re.search(r"(\S(?:.*\S)?)(?:은|는|을|를|이|가)\s*$", head.strip())
    if not m or _field_named(case, path, m.group(1)):
        return False
    own = _label_owners()
    return any(len(ks) == 1 and _word_occurs(w, m.group(1)) for w, ks in own.items())


def _fix_by_old_value(case: dict, unit: str) -> list[dict] | None:
    """① 옛 값이 마디에 그대로 있는 칸 하나 → 새 값."""
    nth = _nth(unit)
    bare = _bare(unit)
    sp = RV._split_contrast(bare)  # noqa: SLF001
    # 견주어 말했으면('A가 아니라 B', 'A라고 했는데 B') 옛 값은 A 쪽에 있어야 한다: 새 값 B가 우연히 다른 칸의 값과 같다고
    # 그 칸을 A로 되돌리지 않는다(날짜·번호·계급 공통, 2026-12-07 2차 점검).
    # 'A가 아니라 B'는 지금 답 안의 설명일 수도 있다('대대 본부 회의실이 아니라 그 옆이에요'): 그 칸을 가리키는 말이 있을 때만 고친다.
    # 앞서 한 말을 가리킨 꼴('A라고 했는데 B')은 옛 값이 맞으면 된다(2026-12-06 규칙의 두 근거, 2026-12-07 감사)
    named = (lambda path: _field_named(case, path, bare)) if RV.contrast_kind(bare) == "nb" else (lambda _path: True)
    hits: list[tuple[str, str]] = []
    act_days = {plan.val(a["fields"], k) for a in case.get("acts") or [] for k in ("date_exact", "date_start", "date_end")}
    for path, v, pos in _fix_fields(case):
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
            if v in act_days and not RV.OTHER_DT.search(bare):
                continue
            ds = when.parse(bare, int(v[:4])).dates
            if v in ds and len(set(ds)) == 2 and (not sp or v in when.parse(sp[0], int(v[:4])).dates):
                hits.append((path, next(d for d in ds if d != v)))
            continue
        if re.fullmatch(r"[\dA-Za-z]+(?:-[\dA-Za-z]+)+", v):
            codes = _CODE.findall(bare)
            if v in codes and (not sp or v in _CODE.findall(sp[0])):
                new = [c for c in codes if c != v and c.count("-") == v.count("-")]
                if len(set(new)) == 1:
                    hits.append((path, new[0]))
            continue
        if _ranks.is_rank(v):  # 계급은 줄임말과 정식 명칭이 같은 값이다('상병' = '상등병', 2026-12-07 감사)
            said = [r for r in (_ranks.canonical(m.group(0)) for m in re.finditer(_ranks.ALT, bare)) if r]
            new = {r for r in said if r != _ranks.canonical(v)}
            old_side = not sp or _ranks.canonical(v) in [_ranks.canonical(m.group(0)) for m in re.finditer(_ranks.ALT, sp[0])]
            if _ranks.canonical(v) in said and len(new) == 1 and old_side and named(path):
                hits.append((path, new.pop()))
            continue
        if sp and named(path) and not (pos is not None and nth is not None and pos != nth):
            # 견주어 말한 고침('소속을 보급과라고 했는데 정비과예요', '두 번째 자료는 진술서가 아니라 진술조서예요'):
            # 옛 값 A가 적힌 값의 낱말(전체 또는 일부)이면 그 낱말만 B로 바꾼다(2026-12-07 감사 — 값 전체를 다시 말하지 않아도 됨)
            a = _old_part(sp[0], v)
            if a and _names_other_field(case, path, sp[0], a):
                continue
            if a:
                b = _new_text(sp[1]) or RV.new_value(sp[1])  # '…로 바꿔 주세요'·'…로 잘못 들어갔어요'면 그 앞, 아니면 서술어를 뗀 값
                if b and _sq(b) != _sq(a) and len(b) <= 40 and _sq(b) not in _sq(v):
                    hits.append((path, v.replace(a, b, 1)))
                continue
        if len(_sq(v)) >= 4 and _sq(v) in _sq(bare):
            new = _new_text(bare)
            if new and _sq(new) != _sq(v) and len(new) <= 40:
                hits.append((path, new))
    # 같은 사실을 두 칸에 적은 것(지금 소속과 비위 당시 소속이 같았던 경우)은 함께 고친다
    groups = {re.sub(r"_at_act$", "", p) for p, _n in hits}
    if len(groups) == 1 and len({n for _p, n in hits}) == 1 and len({p for p, _n in hits}) == len(hits):
        return [_it(p, n) for p, n in hits]
    return None


def _duty_read(db, case: dict, act_id: str, text: str) -> str | None:
    """의무 조항 답을 지금 질문일 때와 같은 차례로 읽는다(번호로 고름 → 조문 번호 → 문장 속 번호 → 문장 속 조문)."""
    if db is None or not act_id:
        return None
    return (_duty_pick(db, case, act_id, text) or _duty_cited(db, case, act_id, text)
            or (None if _DUTY_NORM.search(text) else _duty_pick_any(db, case, act_id, text) or _duty_cite_any(db, case, act_id, text)))


def _fix_reread(case: dict, step: int, st: dict, cur: plan.Question, unit: str, db=None) -> list[dict] | None:
    """③ 고쳤다고 밝힌 뒤의 말을, 그 칸 이름이 든 앞 질문 하나의 규칙으로 다시 읽는다."""
    import copy as _copy  # noqa: PLC0415
    parts = _ADMIT.split(unit)
    if len(parts) >= 2 and parts[-1].strip():
        tail, head = parts[-1].strip(), " ".join(parts[:-1])
    else:  # '(앞에서 고른) 의무 조항은 제26조 말고 제27조로 바꿔 주세요': 주제어가 칸 이름, 나머지가 새 값
        m = _TOPIC.match(unit.strip())
        if not m or not (_CHANGE_REQ.search(m.group("rest")) or _FILL_CUE.search(m.group("topic"))):
            return None
        head, tail = m.group("topic"), m.group("rest").strip()
        nb = _NB_SPLIT.match(tail)  # 'A 말고 B로' — 새 값은 B
        moved = None if nb or RV.contrast_kind(tail) != "moved" else RV._split_contrast(tail)  # noqa: SLF001 — 'A에서 B로 바꿔' — 새 값은 B
        tail = nb.group("post") if nb else (moved[1] if moved else tail)
        tail = tail[:_CHANGE_REQ.search(tail).start()].strip() if _CHANGE_REQ.search(tail) else tail
    acts = case.get("acts") or []
    n = _nth(unit)
    act = (next((a for a in acts if a["position"] == n), None) if n else
           _act(case, cur.act_id) if cur.act_id else (acts[0] if len(acts) == 1 else None))
    found = []
    for slot in _REREAD_SLOTS:
        if slot == cur.slot:
            continue
        q = plan.Question(slot, C.ASK.get(slot, ""), None, act["id"] if act and slot in ("duty", "charge") else None)
        if slot in ("duty", "charge") and not q.act_id:
            continue
        try:
            fields = [i["path"] for i in _unknown_items(q, case)[0]]
        except Exception:  # noqa: BLE001
            continue
        if not fields or not all(_known_path(case, pth) for pth in fields if not pth.endswith("criminal_status")):
            continue
        words = {w for lab in _slot_labels(q, case, st) for w in _WORD2.findall(lab)} | _question_words(q.text)
        # 붙여 쓴 이름표 낱말은 띄어 말해도 같은 낱말이다('비위유형' ↔ '비위 유형'). 더 길게 맞은 이름이 더 구체적인 단서다
        got = [w for w in words if len(w) >= 2 and (_word_occurs(w, head) or _compound_head(w, head)
                                                    or (len(w) >= 4 and w in re.sub(r"\s+", "", head)))]
        if got:
            found.append(((len(got), sum(map(len, got))), q, fields))
    # 칸 이름이 든 앞 질문 가운데 그 질문의 규칙이 뒤의 말을 읽어 내는 것만(여럿이면 칸 이름 낱말이 가장 많이 겹친 하나)
    read: list[tuple[int, list[dict]]] = []
    for hits, q, fields in found:
        if q.slot == "duty":  # 의무 조항은 추천 번호·조문 번호로 고른다(문장을 그대로 적지 않음)
            v = _duty_read(db, case, q.act_id, tail)
            if v:
                read.append((hits, [_it(_ap(q.act_id, "duty_basis"), v)]))
            continue
        try:
            its, _cands, fol, _fl = _answer(q.slot, q, case, tail, _copy.deepcopy(st), lambda *_a, **_k: [])
        except Exception:  # noqa: BLE001
            continue
        # 그 질문의 규칙이 함께 정하는 사건 칸(건의 → 서면경고 여부)도 받는다. 행위 칸은 그 질문의 칸만
        its = [i for i in its if i["path"] in fields or i["path"].startswith(("/case/", "/subject/")) or any(
            i["path"].startswith(f.rsplit("/", 1)[0] + "/") and i["path"].endswith(f.rsplit("/", 1)[1]) for f in fields)]
        # 항목 꼴이 아닌 값(소속에 '갑질로 넣어 주세')은 그 칸을 고친 말이 아니다
        if its and not fol and all(_route_fits(_SHAPE_OF.get(i["path"].rsplit("/", 1)[-1], ""), str(i["value"])) for i in its):
            read.append((hits, its))
    if not read:
        return None
    best = max(h for h, _i in read)
    top = [its for h, its in read if h == best]
    return top[0] if len(top) == 1 else None


def _compound_head(w: str, text: str) -> bool:
    """붙여 쓴 합성 명사의 앞 낱말('의무조항'의 '의무', '건명번호'의 '건명'): 낱말 첫머리에 있고 뒤에 두 글자 이상 이어진다
    ('의무대'처럼 한 글자가 붙은 말은 다른 낱말이라 보지 않는다)."""
    for t in _WORD2.findall(text):
        t = _HEAD_JOSA.sub("", _STEM_JOSA.sub("", t))
        if t.startswith(w) and len(t) - len(w) >= 2:
            return True
    return False


def _known_path(case: dict, path: str) -> bool:
    """그 칸에 이미 값이 있는가(앞서 답한 칸만 고친다)."""
    try:
        parts = path.strip("/").split("/")
        if parts[0] == "subject":
            return plan.rec(case["subject"], parts[1])
        if parts[0] == "case":
            return plan.rec(case["case_fields"], parts[1])
        if parts[0] == "acts":
            a = _act(case, parts[1])
            return bool(a) and plan.rec(a["fields"], parts[2])
        if parts[0] in ("parties", "materials") and len(parts) == 3:  # 피해자 의사·자료(칸 계약 모드의 앞 질문)
            e = next((x for x in case.get(parts[0]) or [] if x["id"] == parts[1]), None)
            return bool(e) and plan.rec(e["fields"], parts[2])
    except Exception:  # noqa: BLE001
        return False
    return False


def _fix_resolve(case: dict, step: int, st: dict, cur: plan.Question, unit: str, fields_only: bool = False, db=None) -> list[dict] | None:
    got = _fix_by_old_value(case, unit)
    if fields_only:
        return got
    # ② 행위 칸: 그 값의 종류를 가리키는 낱말이 있거나, 견주어 말한 옛 값이 행위 칸의 값일 때만.
    # ①에서 사람 칸(피해자 계급 등)을 고쳤어도 같은 사실이 혐의사실 글에 적혀 있으면 함께 고친다('피해자가 일병이 아니라 이병')
    if RV._CUE_RX.search(_bare(unit)) or RV.old_in_acts(case, _bare(unit)):  # noqa: SLF001
        rv = RV.read(case, unit, _nth(unit))
        if rv.items and not rv.ask:
            have = {i["path"] for i in got or []}
            return (got or []) + [i for i in rv.items if i["path"] not in have] + (
                [_it("/case/allegation_change", "changed")] if step == 4 and plan.rec(case["case_fields"], "allegation_change") else [])
    return got or _fix_reread(case, step, st, cur, unit, db)


_FIX_VERB = re.compile(r"수정|고치|고칠|고쳐|고친|바꾸|바꿀|바꿔|정정|변경")


def _no_fix(clause: str) -> bool:
    """고칠 것이 없다는 마디('진술서는 수정할 게 없고요', '바꿀 필요 없어요'): 고치는 동사가 있어도 마디의 서술어가 부정이고
    견주어 말한 꼴('A가 아니라 B')이 아니면 앞 답을 고친 말이 아니다(2026-12-07 감사)."""
    b = _bare(clause)
    return bool(_FIX_VERB.search(b)) and EY.neg_end(b) and RV._split_contrast(b) is None  # noqa: SLF001


_ADMIT_ONLY = re.compile(r"잘못|틀렸|틀린|착오|오타|실수")
_HAS_VALUE = re.compile(r"\d|[일이삼사오육칠팔구십]\s*(?:번|회|월|일|시)")
_NOT_SO = re.compile(r"(?:^|\s)(?:아닌|아니|아닙|아니에|아니예|아녜|아녔|아니었)\S*[\s.!~]*$")


def _admits_only(piece: str) -> bool:
    """앞 답이 틀렸다·고쳐야 한다고만 한 말(새 값 없음): '제가 잘못 적었네요', '고쳐야 할 것 같아요', '아닌 것 같아요'.
    꼴: 값(숫자)·'…로 (고쳐)'의 새 값·견준 꼴('A가 아니라 B')이 없고, 서술어가 잘못을 밝힌 말·고치는 동사·'아니다'다."""
    b = _bare(piece).strip()
    if not b or _HAS_VALUE.search(b) or _new_text(b) or RV._split_contrast(b) is not None:  # noqa: SLF001
        return False
    core = SH.unhedge(b)
    return bool(_ADMIT_ONLY.search(core) or _FIX_VERB.search(core) or _NOT_SO.search(core))


def _guessed_fix(clause: str) -> bool:
    """고쳐 넣을 값을 가능성으로만 말한 마디인가('09-123465일 수도 있어요', '22시일지도 몰라요'). 넣지 않고 알린다.
    누그러뜨린 끝맺음('…로 고쳐야 할 것 같아요', '70만원인 것 같습니다')은 단정을 부드럽게 한 말이라 고친다(2026-12-07 3차 점검)."""
    return SH.conjecture(clause)


def _value_fixes(case: dict, step: int, st: dict, cur: plan.Question, ftext: str, fields_only: bool = False,
                 prior: bool = False, db=None) -> tuple[str, list[dict]]:
    """앞 답을 고쳐 말한 마디를 떼어 반영할 항목으로 만든다. 반환: (지금 질문의 답으로 남은 말, 항목).
    fields_only: 옛 값으로만 가린다(달라진 점 질문 — 행위 칸 고치기는 그 질문의 해석기가 한다).
    prior: 이 말의 다른 문장에서 이미 고칠 곳을 찾았다(값 없이 고친다고만 한 마디는 그 고침을 가리킨다)."""
    res = lambda u: _fix_resolve(case, step, st, cur, u, fields_only, db)  # noqa: E731
    clauses = _fix_split(ftext)
    keep: list[str] = []
    items: list[dict] = []
    i = 0
    fixing = lambda c: bool(_FIX_CUE.search(_bare(c))) and not _no_fix(c)  # noqa: E731
    while i < len(clauses):
        if not fixing(clauses[i]):
            keep.append(clauses[i])
            i += 1
            continue
        j = i + 1
        while j < len(clauses) and fixing(clauses[j]):
            j += 1
        if any(_guessed_fix(c) for c in clauses[i:j]):
            # 짐작·가능성으로 말한 고침('09-123465일 수도 있어요', '22시일지도 몰라요')은 넣지 않고, 지금 질문의 답으로도 읽지 않는다.
            # 말없이 버리지 않는다: 넣지 않았다고 알린다(handle이 st["guessed_fix"]를 꺼내 안내)
            st.setdefault("guessed_fix", []).append(" ".join(clauses[i:j]).strip())
            i = j
            continue
        if (keep and keep[-1] == clauses[i - 1] and not any(_HAS_VALUE.search(c) for c in clauses[i:j])
                and _HAS_VALUE.search(clauses[i - 1]) and res(" ".join(clauses[i:j])) is None):
            # 값 없이 고쳐 달라고만 한 말('그거 고쳐 주시고')은 바로 앞 마디를 가리킨다('…21시 30분으로 적었는데 22시 15분이었어요. 그거 고쳐 주시고').
            # 그 마디만으로 고칠 곳을 가릴 수 있으면('두 번째 자료는 진술서가 아니라 진술조서예요') 앞 마디(지금 질문의 답)를 끌어오지 않는다
            back = res(" ".join(clauses[i - 1:j]))
            if back:
                keep.pop()
                have = {x["path"] for x in items}
                items += [x for x in back if x["path"] not in have]
                i = j
                continue
        got = None
        admit = _ADMIT.split(" ".join(clauses[i:j]))[-1]
        if j < len(clauses) and _admits_only(admit) and SH.conjecture(clauses[j]):
            # 고쳐야 한다고만 하고 새 값은 짐작으로 말했다('…고쳐야 할 것 같아요. 12월 22일부터 휴가일 수도 있어요'): 넣지 않는다
            st.setdefault("guessed_fix", []).append(clauses[j].strip())
            i = j + 1
            continue
        if j < len(clauses) and _admits_only(admit):
            # '장소를 2생활관이라고 했는데 제가 잘못 적었네요, 2생활관 앞 복도입니다' — 잘못을 밝힌 말 뒤 마디가 새 값.
            # 잘못을 밝힌 말('제가 잘못 적었네요')은 값이 아니라 빼고 읽는다
            grp = " ".join(clauses[i:j])
            ms = list(_ADMIT.finditer(grp))
            got = res((grp[:ms[-1].end()] if ms else "") + clauses[j]) if ms else res(" ".join(clauses[i:j + 1]))
            j += 1 if got else 0
        got = got or res(" ".join(clauses[i:j]))
        if got is None and j < len(clauses):  # 고친다고만 하고 새 값은 다음 마디에('…없다고 한 거 정정할게요. 어제 … 기소했답니다')
            got = res(" ".join(clauses[i:j + 1]))
            j += 1 if got else 0
        left: list[str] = []
        if got is None and j - i > 1:  # 여러 마디를 한꺼번에 가릴 수 없으면 마디마다
            got = []
            for c in clauses[i:j]:
                g = res(c)
                if g:
                    got += g
                else:
                    left.append(c)
            # 가린 마디가 있으면, 값 없이 고친다고만 한 마디('그거 수정해 주시고', '…잘못 답했네요')는 버린다
            left = [c for c in left if _HAS_VALUE.search(c)] if got or prior or items else clauses[i:j]
            got = got or None
        if got:
            have = {x["path"] for x in items}
            items += [x for x in got if x["path"] not in have]
            keep += left
        elif (prior or items) and not any(_HAS_VALUE.search(c) for c in clauses[i:j]):
            pass  # 앞 문장에서 찾은 고침을 가리키는 말('그거 수정해 주시고', '…잘못 답했네요', '고쳐 주세요')
        else:
            keep += clauses[i:j]
        i = j
    return " ".join(keep), items


# 주제어로 다른 질문을 가리킨 말('처분서는 12월 18일 9시에 줬어요'): 문장 첫머리 '○○은/는'의 ○○이 곧 물을 질문 하나의
# 칸 이름 낱말로만 되어 있고 지금 질문·지금 칸 이름에는 없는 낱말이 있을 때, 그 문장을 그 질문의 답으로 '표시'한다
# (AI 없이, 2026-12-06 P3 빠른 길). 표시일 뿐이다: 넣을지는 _extra_items가 그 질문의 규칙으로 남김없이 읽히는지 보고 정한다.
# 주제어 표지: '은·는·도'와 '○○부터·먼저 말하면(말씀드리면)', '○○도 미리 말씀드리면'(이야기의 차례를 정하는 굳은 꼴, 2026-12-07).
# 첫머리 접속 부사('참고로·추가로·아울러·또')는 닫힌 품사라 목록으로 둔다.
_TOPIC_SAY = r"(?:말하면|말씀드리면|말씀드리자면|말하자면|얘기하면|이야기하면|말씀드릴게요|말할게요)"
_TOPIC = re.compile(r"^\s*(?:(?:아|참|음|그리고|그리고요|근데|그런데|참고로|추가로|덧붙여|아울러|또|또한|다음으로|그다음)[,\s]+)*"
                    r"(?P<topic>[가-힣A-Za-z0-9·\s]{2,24}?)"
                    r"(?:\s*(?:쪽\s*)?(?:부터|먼저)\s*(?:미리\s*)?" + _TOPIC_SAY + r"|도\s*(?:미리|먼저)\s*" + _TOPIC_SAY + r"|은|는|도)"
                    r"[,\s]+(?P<rest>\S.*)$", re.S)
_TOPIC_AHEAD = 8  # 이 단계에서 곧 물을 질문 가운데 살펴볼 수
_WORD2 = re.compile(r"[가-힣]{2,}")
_HEAD_JOSA = re.compile(r"(?<=[가-힣]{2})(?:으로|로|에서|에게|에|한테|께)$")
_STEM_JOSA = re.compile(r"(?<=[가-힣]{2})(?:이나|이랑|은|는|이|가|을|를|의|과|와|도|만|나|랑)$")
# 뜻이 가벼운 중심어: 앞 낱말이 실제로 가리키는 것이다('확인서 항목은', '확인서 쪽 먼저' → '확인서')
_LIGHT_HEAD = {"항목", "쪽", "부분", "내용", "관련", "사항", "건", "것", "거"}


_LIST_START = re.compile(r"(?:^|\s)(?:1\.|①|예:|예\)|예시)")


_Q_OPEN = "‘'(「[·,"   # 낱말이 이 글자 뒤(또는 띄어 쓴 자리)에서 시작해야 낱말 첫머리다
_Q_NOUN_AFTER = "·’)("  # 낱말 바로 뒤에 오면 그 낱말은 명사다(나열·이름표·괄호 풀이)
_Q_PRED_END = re.compile(r"(?:[어아해에예세나까대래게네가지]요|죠|니다|니까)$")  # 서술어의 끝맺음(낱말 목록이 아니라 어미 꼴)
_Q_CONNECT = "고며면서게"  # 용언의 이음 어미로 끝난 낱말('적고·하며·하면·해서·하게')은 뒤 명사를 꾸미는 명사가 아니다


def _question_words(text: str) -> set[str]:
    """질문 글에서 보기 목록·예시 앞까지의 명사(조사 뗌, 두 글자 이상). 주제어가 칸 이름표에 없는 말로 질문을 가리켰는지 볼 때 쓴다.
    명사는 꼴로 가린다: 조사가 붙어 있던 낱말('군번을'), 가운뎃점·작은따옴표·괄호로 묶인 낱말('휴가·파견', '‘건의’', '(경고장)'),
    그런 명사 바로 앞에 조사 없이 띄어 쓴 낱말('핵심 자료를'의 '핵심').
    용언('알려·주세요·있나요·출력한')과 앞말에 붙은 조사·어미('…”이라고', '…)이나'), 큰따옴표 속 보기 답('“아직 없음”')은
    칸을 가리키는 말이 아니다(2026-12-07 감사: '아까 2생활관이라고 했는데'의 '이라고'가 징계번호 질문을 가리킨 것으로 읽혔다)."""
    body = _LIST_START.split(text or "", maxsplit=1)[0]
    body = re.sub(r"“[^”]*”|\(\s*예\s*[:：)][^)]*\)", " ", body)
    toks: list[tuple[str, bool, int, int]] = []  # (줄기, 명사인가, 시작, 끝)
    for m in _WORD2.finditer(body):
        before = body[m.start() - 1] if m.start() else " "
        if not (before.isspace() or before in _Q_OPEN):
            continue
        w = m.group(0)
        stem = _HEAD_JOSA.sub("", _STEM_JOSA.sub("", w))
        after = body[m.end()] if m.end() < len(body) else " "
        if _Q_PRED_END.search(stem):  # 작은따옴표 속 보기 답('‘없어요’')·물음 끝맺음('…이었나요')은 서술어다
            continue
        toks.append((stem, stem != w or before in "·‘(" or after in _Q_NOUN_AFTER, m.start(), m.end()))
    # 조사 없이 띄어 쓴 낱말이 바로 뒤 명사를 꾸미면 그 명사구의 앞 낱말이다('핵심 자료를', '담당자 의견으로', '그때 소속·직책을').
    # 끝 글자가 관형형(받침 ㄴ·ㄹ: '포함할 핵심', '같은 소속')이나 이음 어미('이름만 적고 파일은')면 용언이라 명사로 보지 않는다.
    nouns = [n for _s, n, _a, _b in toks]
    for k in range(len(toks) - 2, -1, -1):
        stem, noun, _a, end = toks[k]
        last = stem[-1]
        if (not noun and nouns[k + 1] and not body[end:toks[k + 1][2]].strip()
                and (ord(last) - 0xAC00) % 28 not in (4, 8) and last not in _Q_CONNECT):
            nouns[k] = True
    return {t[0] for t, n in zip(toks, nouns, strict=True) if n}


_AFTER_STEM = "하한해했할되된돼됐이가을를은는도만의에와과랑"


def _word_occurs(w: str, text: str) -> bool:
    """이름표 낱말 w가 말에 그 뜻으로 나왔는가: 말 속 낱말과 같거나, 그 낱말의 중심(끝)이거나, 낱말 첫머리에 조사·용언 어미가
    바로 붙은 꼴('진술이랑', '진술했대요'). 합성어 앞쪽의 일부('진술서'의 '진술', '청렴의무위반'의 '의무')는 다른 낱말이다(2026-12-07)."""
    for t in re.findall(r"[가-힣]+", text or ""):
        if t == w or t.endswith(w) or (t.startswith(w) and len(t) > len(w) and t[len(w)] in _AFTER_STEM):
            return True
    return False


# 관형사(지시·순서)와 의존 명사 '건'(…한 일): 닫힌 품사라 목록으로 둔다('이 건 징계건명은', '이번 건 자료는')
_DETERMINER = {"이", "그", "저", "이번", "그번", "해당", "본", "위", "각", "건", "이건", "그건"}


def _fact_words(case: dict) -> set[str]:
    """이 사건 행위 기록에 나온 낱말(조사 뗌, 두 글자 이상) — '이 위병소 건 …'의 '위병소'처럼 사건을 가리키는 꾸밈말."""
    out: set[str] = set()
    for a in case.get("acts") or []:
        for k in ("title", "content", "specific", "location"):
            v = plan.val(a["fields"], k)
            if isinstance(v, str):
                out |= {_HEAD_JOSA.sub("", _STEM_JOSA.sub("", w)) for w in _WORD2.findall(v)}
    return out


def _np_mods(mods: list[str], words: set[str], qwords: set[str], facts: set[str] | frozenset = frozenset()) -> bool:
    """주제어 중심어 앞 낱말들이 명사구의 꾸밈말인가: 그 질문의 이름표·질문 글 낱말(조사 뗌), 관형사·의존 명사('이 건'),
    이 사건 행위 기록의 낱말('위병소'), 끝 글자 받침이 ㄴ·ㄹ인 관형형('넣을', '들어갈', '정리한' — 받침이 ㄴ·ㄹ인 명사 '진술'도
    꾸밈말로 쓰일 수 있다). 조사 '로·를' 따위로 끝나거나 이음 어미('하고')로 끝난 낱말은 뒤에 서술어가 오는 절이므로 꾸밈말이 아니다."""
    for t in mods:
        stem = _HEAD_JOSA.sub("", _STEM_JOSA.sub("", t))
        if t in _DETERMINER or stem in qwords or (len(t) >= 2 and t in facts) or any(_same_head(stem, w) for w in words):
            continue
        last = t[-1]
        if "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 in (4, 8) and len(t) >= 2:  # 받침 ㄴ(4)·ㄹ(8)
            continue
        return False
    return True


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
    sents = _topic_clauses(ftext)
    if not any(_TOPIC.match(x) or (k and _REASON_SENT.search(x)) for k, x in enumerate(sents)):
        return []
    mine = _slot_labels(cur, case, st)
    own = cur.text + " " + " ".join(mine)
    mine_words = {w for lab in mine for w in _WORD2.findall(lab)}
    facts = _fact_words(case)
    ahead = []
    for nq in R.upcoming(case, step, st, cur, _TOPIC_AHEAD):
        try:
            paths = [i["path"] for i in R.slot_items(nq, case, st)[0]]
        except Exception:  # noqa: BLE001
            continue
        labs = _slot_labels(nq, case, st)
        words = {w for lab in labs for w in _WORD2.findall(lab)}
        # 질문 글(묻는 문장)의 낱말: 칸 이름표에 없는 말로 가리킨 경우('증거요지에는 …' — 질문이 '증거요지에 포함할 핵심 자료')
        qwords = _question_words(nq.text)
        if words:
            ahead.append((nq, paths, labs, words, qwords))
    if not ahead:
        return []
    out: list = []
    for k, x in enumerate(sents):
        m = _TOPIC.match(x)
        named = []
        # 뒤따르는 말에 지금 칸 이름의 낱말이 있으면 지금 질문의 답도 섞인 문장이다: 나누지 않는다.
        # 단, 지금 질문의 규칙이 그 말에서 아무것도 읽지 못하면 낱말이 다른 낱말 속에 든 것뿐이다('진술 의사'의 '진술'과 '진술서', 2026-12-07)
        if m and not (any(_word_occurs(w, m.group("rest")) for w in mine_words) and not _reads_nothing(case, st, cur, m.group("rest"))):
            toks = m.group("topic").split()
            # 주제어는 중심어(마지막 낱말)로 견준다: 우리말 명사구는 뒤가 중심이고 앞은 꾸밈말이다
            # ('증거요지에 넣을 자료는', '핵심 자료로는' → '자료', 2026-12-07). 중심어에 붙은 조사('…로는'의 '로')는 떼고 본다.
            # 중심어 앞 낱말은 그 명사구의 꾸밈말이어야 한다: 이름표·질문 낱말이거나 관형형('넣을', '정리한').
            # '인사과로 통보하고 명령은'처럼 절을 이루는 말이 앞에 있으면 주제어가 아니다(2026-12-07).
            if len(toks) >= 2 and _HEAD_JOSA.sub("", toks[-1]) in _LIGHT_HEAD:
                toks = toks[:-1]
            head = _HEAD_JOSA.sub("", _STEM_JOSA.sub("", toks[-1])) if toks else ""
            fresh = any(t not in own for t in toks)
            named = [(nq, paths, labs) for nq, paths, labs, words, qwords in ahead
                     if head and fresh and any(_same_head(head, w) for w in words) and _np_mods(toks[:-1], words, qwords, facts)]
            if not named:  # 칸 이름표로 가리킨 질문이 없으면 질문 글의 낱말로('건명은' — 질문이 '이 일의 징계건명을 정해 볼게요')
                named = [(nq, paths, labs) for nq, paths, labs, words, qwords in ahead
                         if head and fresh and any(_same_head(head, w) for w in qwords) and _np_mods(toks[:-1], words, qwords, facts)]
        if not named and k and _REASON_SENT.search(x):
            # 주제어로 가리킨 질문이 없고 이유로 끝맺은 뒤 문장('…화해했고 선도를 원하고 있어서요'):
            # 칸 이름에 '사유·이유'가 든 곧 물을 질문이 하나면 그 질문의 답(문장 전체)
            named = [(nq, paths, labs) for nq, paths, labs, words, _qw in ahead if words & _REASON_WORDS]
            if len(named) == 1:
                nq, paths, labs = named[0]
                out.append((x.strip(), R.Part("0", x.strip(), R.Target(0, "next", _place_label(paths) or (labs[0] if labs else ""),
                                                                       nq.slot, "", nq.act_id, nq.text))))
                continue
            named = []
        if len(named) > 1:  # 갈림길 너머 질문('서면경고(경고장) 건의')과 그 앞 질문('건의')을 함께 가리키면 앞 질문 — 너머 질문은 앞 질문을 답해야 묻는다
            named = [n for n in named if getattr(n[0], "cond", None) is None] or named
        if len(named) > 1 and len({nq.slot for nq, _p, _l in named}) == 1:
            # 같은 질문이 일마다 있으면(일이 둘인 사건의 징계건명) 지금 묻는 일의 것만 — 다른 일의 질문은 고르지 않는다
            named = [n for n in named if n[0].act_id and n[0].act_id == cur.act_id] or named
        if len(named) == 1:  # 가리킨 질문이 하나일 때만(둘 이상이면 짐작하지 않는다)
            nq, paths, labs = named[0]
            out.append((x.strip(), R.Part("0", m.group("rest").strip(),
                                          R.Target(0, "next", _place_label(paths) or (labs[0] if labs else ""), nq.slot, "", nq.act_id, nq.text))))
        else:
            out.append((x.strip(), None))
    return out if any(p for _x, p in out) else []


_REASON_SENT = re.compile(r"(?:[아어여]서|해서|라서|이라서|니까|으니까)(?:요|예요|이에요|입니다)?\s*[.!]?\s*$|때문(?:입니다|이에요|이고요|이죠|이야|에요)\s*[.!]?\s*$")
_REASON_WORDS = {"사유", "이유"}


def _topic_clauses(text: str) -> list[str]:
    """문장으로 나누고, 문장 안에서는 쉼표 뒤 마디가 주제어로 시작할 때만 나눈다
    ('의무 근거는 1번으로 하고요, 징계건명도 …' → 두 마디). 목록의 쉼표('진술서, 진료기록')는 나누지 않는다."""
    out: list[str] = []
    for sent in I._SENT.split((text or "").strip()):  # noqa: SLF001
        if not sent.strip():
            continue
        cur = ""
        for piece in re.split(r"(?<=,)\s+", sent):
            if cur and _TOPIC.match(piece):
                out.append(cur.strip())
                cur = piece
            else:
                cur = f"{cur} {piece}" if cur else piece
        if cur.strip():
            out.append(cur.strip())
    return out


# ---- 일을 가리키는 말(2026-12-07): 일이 둘 이상인 사건에서 '두 번째 (도박) 건은 …', '도박 건부터 말하면 …' ----
_NTH_ACT = re.compile(r"(?<![가-힣0-9])(첫|둘|두|셋|세|넷|네|다섯|[1-9])\s*(?:번\s*)?째(?P<tail>[가-힣]*)")
_NTH_NUM = {"첫": 1, "1": 1, "둘": 2, "두": 2, "2": 2, "셋": 3, "세": 3, "3": 3, "넷": 4, "네": 4, "4": 4, "다섯": 5, "5": 5}
# 일을 가리키는 말 뒤의 풀이 괄호('두 번째 일(도박) …', '두 번째 건(온라인 도박)은')는 건너뛴다(2026-12-09)
_GEON = re.compile(r"^(?:건|일|행위)(?:\([^()]*\))?(?:은|는|도|이|을|를|만|부터|의|에|에서|으로|로|이요|요)?[,.]?$")


def _act_words(case: dict) -> dict[int, set[str]]:
    """일마다 그 일에만 나오는 낱말(행위 기록, 조사 뗌) — '도박 건', '위병소 건'처럼 일을 가리킬 때 쓰는 말."""
    per: dict[int, set[str]] = {}
    for a in case.get("acts") or []:
        ws: set[str] = set()
        for k in ("title", "content", "specific", "location"):
            v = plan.val(a["fields"], k)
            if isinstance(v, str):
                ws |= {_HEAD_JOSA.sub("", _STEM_JOSA.sub("", w)) for w in _WORD2.findall(v)}
        per[a["position"]] = ws
    return {p: ws - set().union(*(o for q, o in per.items() if q != p)) for p, ws in per.items()}


def _act_mentions(case: dict, text: str) -> list[tuple[int, int]]:
    """말 속에서 일을 가리키는 곳(글자 위치, 일 번호). 서수는 뒤에 '건·일'이나 그 일의 낱말이 오거나, 서수가 둘 이상
    나란히 나올 때('첫 번째는 1번, 두 번째 …')만 일로 본다 — '두 번째 걸로'는 추천 목록의 번호다."""
    positions = {a["position"] for a in case.get("acts") or []}
    words = _act_words(case)
    # 풀이 괄호는 같은 길이의 빈칸으로 가리고 본다(글자 위치는 그대로): '두 번째 건(온라인 도박)은'의 '건'·'은'이 이어지게
    text = re.sub(r"\([^()]*\)", lambda g: " " * len(g.group()), text)
    toks = [(m.start(), m.group()) for m in re.finditer(r"\S+", text)]
    nth = list(_NTH_ACT.finditer(text))
    out: list[tuple[int, int]] = []
    for m in nth:
        n = _NTH_NUM.get(m.group(1))
        if n not in positions:
            continue
        after = [t for st_, t in toks if st_ >= m.end()][:3]
        tail = m.group("tail")
        joined = [tail] + after if tail else after
        near = any(_GEON.match(t) for t in joined[:3]) or any(
            _HEAD_JOSA.sub("", _STEM_JOSA.sub("", t)) in ws for t in joined[:3] for ws in words.values())
        contrast = tail[:1] in ("는", "은", "도") and len(nth) >= 2
        if near or contrast:
            out.append((m.start(), n))
    for i, (st_, t) in enumerate(toks):
        stem = _HEAD_JOSA.sub("", _STEM_JOSA.sub("", t))
        for n, ws in words.items():
            if stem in ws and any(_GEON.match(x) for _s, x in toks[i + 1:i + 3]):
                out.append((st_, n))
    out.sort()
    merged: list[tuple[int, int]] = []
    for st_, n in out:  # 같은 일을 잇달아 가리키면('두 번째 도박 건') 한 번으로
        if merged and merged[-1][1] == n:
            continue
        merged.append((st_, n))
    return merged


def _act_parts(case: dict, step: int, st: dict, cur: plan.Question, ftext: str) -> "list[tuple[str, R.Part | None, bool]] | None":
    """일이 둘 이상인 사건에서 지금 질문(어느 한 일에 대한 질문)의 답에 다른 일을 가리킨 마디가 있으면
    (마디, 그 일의 같은 질문 조각 | None, 다른 일인가). 다른 일을 가리킨 마디가 없으면 None.
    다른 일의 같은 질문이 곧 물을 질문에 없으면 조각은 None이고 그 마디는 넣지 않는다(지금 일에 넣지 않는다)."""
    acts = case.get("acts") or []
    if len(acts) < 2 or not cur.act_id or cur.slot in _FREE_SLOTS or not ftext:
        return None
    by_pos = {a["position"]: a["id"] for a in acts}
    ms = _act_mentions(case, ftext)
    if not any(by_pos.get(n) != cur.act_id for _s, n in ms):
        return None
    segs: list[tuple[int | None, str]] = []
    start, who = 0, None
    for at, n in ms:
        if at > start:
            segs.append((who, ftext[start:at]))
        start, who = at, n
    segs.append((who, ftext[start:]))
    ups = R.upcoming(case, step, st, cur, _TOPIC_AHEAD)
    out: list = []
    for n, seg in segs:
        seg = seg.strip()
        if not seg:
            continue
        aid = by_pos.get(n) if n is not None else cur.act_id
        if aid == cur.act_id:
            out.append((seg, None, False))
            continue
        nq = next((q for q in ups if q.slot == cur.slot and q.act_id == aid), None)
        part = None
        if nq is not None:
            try:
                paths = [i["path"] for i in R.slot_items(nq, case, st)[0]]
            except Exception:  # noqa: BLE001
                paths = []
            labs = _slot_labels(nq, case, st)
            part = R.Part("0", seg, R.Target(0, "next", _place_label(paths) or (labs[0] if labs else ""), nq.slot, "", nq.act_id, nq.text))
        out.append((seg, part, True))
    return out


def _cond_holds(case: dict, st: dict, cur: plan.Question, text: str, cond: tuple) -> bool:
    """갈림길 너머 질문(어떤 칸이 어떤 값일 때만 묻는 질문)을 받아도 되는가. 조건마다:
    그 칸이 이미 정해졌으면 그 값일 때만 / 이 말에서 지금 질문의 규칙이 그 칸을 읽으면 그 값일 때만 /
    정해지지 않았으면 그 칸이 지금 질문의 칸일 때만(지금 갈림길 질문을 미루고 뒤 질문에 먼저 답한 말: '건의는 잠시만요. 확인서 쪽은 …').
    갈림길이 아직 묻지 않은 앞 질문에 있으면 받지 않는다('달라진 점' 질문에서 '이유는 …'을 불요구 사유로 넣지 않음)."""
    import copy as _copy  # noqa: PLC0415
    its = None
    own = None
    for path, values in cond:
        parts = path.strip("/").split("/")
        now = plan.val(case["subject" if parts[0] == "subject" else "case_fields"], parts[1]) if len(parts) == 2 else None
        if now is not None:
            if now not in values:
                return False
            continue
        if its is None:
            try:
                its = _answer(cur.slot, cur, case, text, _copy.deepcopy(st), lambda *_a, **_k: [])[0] if text.strip() else []
            except Exception:  # noqa: BLE001
                its = []
        said = [i.get("value") for i in its if i["path"] == path and i.get("value") not in (None, "")]
        if said:
            if not all(v in values for v in said):
                return False
            continue
        if own is None:
            try:
                own = {i["path"] for i in R.slot_items(cur, case, st)[0]}
            except Exception:  # noqa: BLE001
                own = set()
        if path not in own:
            return False
    return True


def _reads_nothing(case: dict, st: dict, cur: plan.Question, text: str) -> bool:
    """지금 질문의 규칙(AI 없이)이 그 말에서 아무 항목도 읽지 못하는가. 미리 읽기는 실패해도 대화를 막지 않는다(그때는 '읽는다'로 본다)."""
    import copy as _copy  # noqa: PLC0415
    try:
        its, cands, _fol, _fl = _answer(cur.slot, cur, case, text, _copy.deepcopy(st), lambda *_a, **_k: [])
    except Exception:  # noqa: BLE001
        return False
    return not its and not cands


def _topic_reading(case: dict, step: int, st: dict, cur: plan.Question, ftext: str) -> "R.Reading | None":
    """주제어 규칙의 표시를 말 해석기의 읽기(Reading)와 같은 모양으로: 가리킨 문장은 '곧 물을 질문', 나머지는 '지금 질문'."""
    pairs = _topic_parts(case, step, st, cur, ftext)
    if not pairs:
        return None
    now = R.Target(0, "now", R.first_sentence(cur.text), cur.slot, "", cur.act_id, cur.text)
    return R.Reading([p or R.Part("0", x, now) for x, p in pairs], [])


def _extra_items(db, case: dict, step: int, st: dict, cur: plan.Question, parts: list, said: str, extractor: Extractor,
                 cued: bool = False, contract: bool = False):
    """말 해석기가 지금 질문 밖의 자리로 고른 조각을 반영할 항목으로 만든다. 판정·검증은 코드가 한다.
    - 이 단계의 다른 빈 칸(open): 원문·날짜 재해석·모양 검사(place.verify) + 근거 검사(place.sift)
    - 곧 물을 질문(next): 그 질문의 규칙(_answer)으로 읽는다. 다 읽히지 않으면 넣지 않는다(곧 묻는다)
    - 항목 이름으로 받는 칸(label)·이미 입력된 값(filled): 말에 그 이름표 낱말이 있어야 하고, 고칠 때는 고쳐 말하는 표지도 있어야 한다
    cued: 주제어 규칙이 가리킨 조각 — 주제어가 곧 그 질문을 가리킨 단서라 이름표 낱말 검사(_cued)를 다시 하지 않는다.
    contract(칸 계약, 마디 해석기): 갈림길 너머 질문은 조건(_cond_holds)이 맞을 때만, 앞 질문은 고쳐 말하는 표지가 없어도
    그 마디에 앞 질문 칸 이름의 낱말이 있고 그 질문의 규칙이 다 읽으면 받는다(AI 표시 + 이름표 낱말 + 규칙, 세 가지가 맞을 때).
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
            if t.cond is not None and not _cond_holds(case, st, cur, said, t.cond):
                loose += 1
                continue
            st2 = _copy.deepcopy(st)
            q2 = plan.Question(t.key, t.text, None, t.act_id)
            quote = p.quote
            try:
                if t.key == "duty" and t.act_id:
                    # 의무 조항은 지금 질문일 때와 같은 차례로 읽는다(번호·조문 번호로 고름, 문장을 그대로 적지 않음, 2026-12-07 감사).
                    # 일을 가리킨 주제어('두 번째 도박 건은')는 떼고 읽는다('두'를 2번으로 읽지 않게)
                    tm = _TOPIC.match(quote)
                    quote = tm.group("rest") if tm and _nth(tm.group("topic")) else quote
                    v = _duty_read(db, case, t.act_id, quote)
                    if v:
                        its, _c, fol, fl = [_it(_ap(t.act_id, "duty_basis"), v)], [], None, []
                    elif not _duty_statement(quote):
                        loose += 1
                        continue
                    else:
                        its, _c, fol, fl = _answer(t.key, q2, case, quote, st2, extractor)
                else:
                    its, _c, fol, fl = _answer(t.key, q2, case, quote, st2, extractor)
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
            if not cued and not _cued(_slot_labels(q2, case, st), said, own):  # 주제어 규칙은 주제어가 곧 단서(cued)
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
        elif t.kind == "prev":
            # 앞 답 고치기는 고쳐 말하는 표지가 말에 있고, 같은 조각을 다른 자리에도 배정하지 않았을 때만(AI 표시를 꼴로 확인)
            dup = any(o is not p and o.quote == p.quote for o in parts)
            cue = _FIX_CUE.search(_bare(said)) or _CHANGE_REQ.search(_bare(said)) or (
                contract and _cued(_slot_labels(plan.Question(t.key, t.text, None, t.act_id), case, st) + [t.label], p.quote, own))
            its = [] if dup or not cue else _prev_items(db, case, st, t, p.quote)
            if not its:
                loose += 1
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


def _plain_answer(text: str) -> bool:
    """겉모양이 뚜렷이 단순한 답인가(짧은 긍정·부정, 번호 고르기, 낱말 하나): 이런 말만 AI 없이 규칙으로 바로 읽는다(2026-12-07 'AI 적극 활용')."""
    b = _bare(text).strip(" .,!~")
    if len(b) <= _AGREE_MAX and (_short_no(b) or _AGREE.match(b) or _ITEM_PICK.match(b)):
        return True
    return len(b.split()) <= 1 and len(b) <= _AGREE_MAX


def _fully_read(cur: plan.Question, text: str) -> bool:
    """대상자·직책 질문의 답을 규칙이 남김없이 읽었는가(X.covered): 계급·성명·소속·직책 구절과 맺음뿐인 말.
    이런 말은 해석기(AI)도 추출 AI도 더 읽을 것이 없어 부르지 않는다(2026-12-09 사용자 요청: 1단계 AI 이중 호출 줄이기).
    남는 낱말이 하나라도 있으면(읽지 못한 이름·딴말·묻는 말·행위) 예전처럼 AI가 본다."""
    if cur.slot not in ("subject", "position") or not text.strip():
        return False
    spec = X.SPECS["s01_subject"]
    return X.covered(text, spec, X.rule_extract(text, spec, {}))


def _member_resize(case: dict, step: int, text: str) -> bool:
    """위원이 적힌 사건의 5·6단계에서 위원 수를 다시 말한 말인가(칸 고치기·'고쳐 주세요' 되묻기보다 먼저 읽는다)."""
    return step in (5, 6) and bool(case.get("members")) and late.resize_count(text) is not None


def handle(db: Database, case: dict, step: int, text: str, extractor: Extractor, rid, can_summarize: bool = False,
           router: "I.Router | None" = None, placer: "P.Placer | None" = None,
           reader: "R.Reader | None" = None, read_all: bool = False, read_wide: bool = False,
           structurer: "SU.Asker | None" = None, polisher=None, recommender=None, polish_later: bool = False,
           kinder=None, changer=None) -> list[dict]:
    """reader(말 해석기, P3)가 있으면 의도 판별(router)·자리 고르기(placer) 대신 한 번의 해석을 함께 쓴다.
    read_all: 규칙이 확신하는 말도 모두 AI에게 먼저 보인다('AI 먼저' 방식, 비교 측정용)."""
    if not isinstance(text, str) or not text.strip():
        raise ApiError(422, "EMPTY_MESSAGE", "내용을 입력해 주세요.")
    if len(text) > MAX_TEXT:
        raise ApiError(422, "MESSAGE_TOO_LONG", f"한 번에 {MAX_TEXT:,}자까지 입력할 수 있어요. 나누어 입력해 주세요.")
    _POLISHER.set(polisher)
    _KINDER.set(kinder)
    _CHANGER.set(changer)
    _POLISH_LATER.set(polish_later)
    _RECOMMENDER.set(recommender)
    _RECOMMEND_LATER.set(polish_later)  # 화면이 두 단계 요청을 지원하면(polish_later와 같은 경로) 추천 기다림도 두 단계
    _DB.set(db)
    rev0 = case["revision"]
    contract = bool(getattr(reader, "contract", False))  # 칸 계약 1단계(마디 해석기, 2~4단계)
    if structurer is not None:  # 한 턴에 같은 말을 여러 번 읽어도(미리 보기 등) AI는 한 번만 부른다
        seen: dict[str, dict | None] = {}

        def _once(t: str, _ask=structurer, _seen=seen):
            if t not in _seen:
                _seen[t] = _ask(t)
            return _seen[t]
        _STRUCTURER.set(_once)
    else:
        _STRUCTURER.set(None)
    st = _state(db, case["id"], step)
    u = _msg(db, case, step, "user", "user_text", {"text": text}, rid)
    text = normalize_input(text)  # 화면에는 원문, 해석에는 정규화한 글자
    out = [u]
    if _CANCEL.match(_bare(text)):
        return out + _cancel(db, case, step, rid)
    cmd = ED.parse(_bare(text), step)
    if cmd is None or cmd.kind == "swap":
        cmd = ED.parse(text, step) if (cmd is None and _QUOTED.search(text)) else cmd  # 따옴표로 묶은 구절 바꾸기
    if cmd and cmd.kind == "set" and (cmd.key == "act_sentence" or not cmd.value.strip()):
        cmd = ED.parse(text, step) or cmd  # 따옴표 속 문장이 곧 새 값인 경우(따옴표를 지우고 읽으면 값이 빈다)
    if cmd and cmd.kind == "set" and not cmd.value.strip():
        cmd = None
    if cmd and _member_resize(case, step, text):
        cmd = None  # '위원을 3명으로 바꿔 줘'는 칸 고치기가 아니라 위원 수를 다시 말한 것(late.answer가 더하거나 뺀다, 2026-12-07)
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
    st.pop("asked_shape", None)
    pend0 = st.get("pending") or {}
    confirm: bool | None = None  # '…인가요?' 되묻기의 답: True 넣는다 / False 넣지 않는다 / None 다른 말(새 말로 받는다)
    if pend0.get("need") == "confirm_place":
        st.pop("pending", None)
        b0 = _bare(text).strip(" .,!~")
        if len(b0) <= _AGREE_MAX:
            confirm = False if _short_no(b0) else True if _AGREE.match(b0) else None
    if pend0.get("need") == "confirm_answer":  # 'AI는 답이 아니라고 읽은 말을 그대로 적을까요?' 되물음에 대한 대답(2026-12-09)
        st.pop("pending", None)
        b0 = _bare(text).strip(" .,!~")
        if len(b0) <= _AGREE_MAX and _short_no(b0):
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.ANSWER_DROPPED}, rid))
            nq = _current(case, step, st)
            if nq:
                out.append(_question_msg(db, case, step, nq, rid))
            _save(db, case["id"], step, st)
            return out
        if len(b0) <= _AGREE_MAX and _AGREE.match(b0):
            text, force_answer = pend0["text"], True
            st["as_answer"] = True  # 사용자가 답이라고 확인했다: 묻는 꼴 검사 없이 읽는다(한 턴만)
    if pend0.get("need") == "q_or_a":  # '질문인가요, 답인가요?' 되물음에 대한 대답
        st.pop("pending", None)
        b0 = _bare(text).strip()
        if _SAY_Q.match(b0):
            text, force_q = pend0["text"], True
        elif _SAY_A.match(b0):
            text, force_answer = pend0["text"], True
    # 숫자만 한 답('14')은 물은 뜻(몇 시·몇 년도·몇 월 며칠·연도·날짜·시간)대로 읽고, 어떻게 읽었는지 알린다(2026-12-13 사용자 점검)
    wide = None if (force_q or force_answer) else when.expand_bare(text, when.asked_kind(_last_question(db, case["id"], step)))
    if wide and not re.fullmatch(r"\s*\d{4}\s*[.!]?\s*", text):  # '2026'은 뜻이 하나라 알리지 않는다
        ro = A_.josa(wide, "으로/로")[len(wide):]
        out.append(_msg(db, case, step, "assistant", "notice", {"text": C.BARE_READ.format(said=text.strip(), ro=f" → ‘{wide}’{ro}")}, rid))
    if wide:
        text = wide
    qtext, ftext = (text, "") if force_q else (None, text) if force_answer else _split_question(text)
    cur = _current(case, step, st) or plan.Question("done", C.AFTER_DONE)  # 단계가 끝난 뒤에도 고쳐 말하기는 받는다
    if cur.slot == "done" and step == 4 and route.proposed_nonref(case) and not plan.val(case["case_fields"], "authority_referral") \
            and re.search(r"징계권자|지휘관|대대장|연대장|사단장|결정", text or "") and authority_choice(text) not in (None, "unknown"):
        cur = plan.Question("authority_referral", C.ASK["authority_referral"])  # '아직' 뒤에 나중에 알려 준 징계권자 결정(2026-12-13)
    elif cur.slot == "done" and step == 4 and case["acts"] and re.search(r"확정", text or "") \
            and not re.search(r"확정\S*\s*(?:하지|말|않|안|전에|보류)|아직|나중", text or ""):
        # '혐의사실을 확정할까요?'는 묻지 않지만(2026-12-13), 말로 '확정해 주세요'라고 하면 예전처럼 바로 확정한다
        cur = plan.Question("confirm_snapshot", "")
    if cur.act_id and C.AI_KIND_NOTE.split("‘")[0] in cur.text and ftext and (
            _short_no(ftext) or _AI_KIND_NO.match(_bare(ftext).strip())):
        # AI가 고른 유형으로 물은 질문에 '해당 없음'·'아니요': 그 유형을 물리고 그 유형의 빈칸은 묻지 않는다(감사 6.2-2)
        a0 = _act(case, cur.act_id)
        label = "·".join(C.AI_KIND_LABEL[k] for k in plan.ai_kinds(a0)) if a0 else ""
        note = _msg(db, case, step, "assistant", "applied", {"text": C.AI_KIND_DROPPED.format(label=label), "changes": []}, rid)
        A.apply_values(db, case, [_it(_ap(cur.act_id, "kind_ai"), "-")], note["id"])
        case = _fresh(db, case["id"])
        out.append(note)
        nq = _current(case, step, st)
        if nq:
            out.append(_question_msg(db, case, step, nq, rid))
        elif not st.get("done"):
            st["done"] = True
            out += _finish(db, case, step, rid, polish=True)
        _save(db, case["id"], step, st)
        return out
    if (2 <= step <= 4 and qtext and ftext and not force_q and I.wonders(_bare(qtext)) and cur.slot in _ONE_FIELD
            and all(SH.defers(x) for x in SH.sentences(_bare(ftext)))):
        # 스스로 묻고('…뭐가 맞는지 모르겠습니다') 나중에 답하겠다는 말: 프로그램에 묻는 말이 아니라 '아직 모름'(2026-12-06)
        qtext, ftext = None, text
    if ftext and not force_answer and confirm is None and (
            P.asks_wait(_bare(ftext)) or (cur.slot not in _FREE_SLOTS and cur.slot != "done"  # 기다려 달라는 꼴(SH.waits)은 모든 단계(2026-12-14 감사: 1·7단계에서 '잠깐만요 … 확인해 볼게요'가 저장됨). '나중에'는 1단계에선 '모름' 답이라 2~4단계만
                                          and (SH.waits(_bare(ftext)) or _defers_all(step, cur.slot, ftext)
                                               or (2 <= step <= 4 and _defers_current(case, st, cur, ftext))
                                               or (2 <= step <= 4 and (SH.trails_off(_bare(ftext)) or SH.muses(_bare(ftext))))))):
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
            and cur.slot not in ("changes", "change") and _NOT_BUT.search(ftext) and not _FIX.match(_bare(ftext))
            # '항목은 값' 한 문장은 항목 고치기 규칙이 읽는다. 문장이 더 있으면 뒤 문장의 고쳐 말하기를 떼어 읽는다
            and (not _label(ftext) or len([x for x in I._SENT.split(ftext.strip()) if x.strip()]) > 1)):  # noqa: SLF001
        ftext, fix_extra = _inline_fixes(case, step, st, cur, ftext)
    if (ftext and confirm is None and not force_answer and not st.get("pending")
            and (cur.slot not in _READ_SKIP_SLOTS or cur.slot == "confirm_snapshot")  # 확정 전에 앞 답을 고쳐 말한 말도(2026-12-07)
            and cur.slot not in ("changes", "change") and _FIX_CUE.search(_bare(ftext)) and not _FIX.match(_bare(ftext))):
        # 답과 앞 답 고쳐 말하기가 섞인 말: 고쳐 말한 마디를 떼어 그 칸에(가릴 수 있을 때만, 2026-12-07).
        # 한 마디뿐인 말도 앞 칸을 고친 말이면('아까 비위 유형 없다고 했는데 갑질로 넣어 주세요') 지금 질문의 답으로 읽지 않는다(2026-12-07 감사)
        ftext, more_fix = _value_fixes(case, step, st, cur, ftext, prior=bool(fix_extra), db=db)
        fix_extra += [x for x in more_fix if x["path"] not in {y["path"] for y in fix_extra}]
        if more_fix and ftext and (P.asks_wait(_bare(ftext).strip(" ,")) or P.is_chatter(_bare(ftext).strip(" ,"))):
            ftext = ""  # 고쳐 말한 값을 떼고 남은 말이 '잠깐만요'뿐이면 지금 질문의 답이 아니다('확정하기 전에 …' — 확정으로 받지 않음)
    if (step == 4 and cur.slot not in ("changes", "change") and any(x["path"].startswith("/acts/") for x in fix_extra)
            and plan.rec(case["case_fields"], "allegation_change") and not any(x["path"] == "/case/allegation_change" for x in fix_extra)):
        # 4단계에서 혐의사실(행위 칸)을 고쳐 말했다: 조사 뒤 달라진 점이 있는 것이다(혐의사실 해석기 경로와 같은 규칙)
        fix_extra.append(_it("/case/allegation_change", "changed"))
    elif (ftext and cur.slot == "change" and confirm is None and not st.get("pending") and _FIX_CUE.search(_bare(ftext))
          and len(_fix_split(ftext)) > 1):
        # 달라진 점 질문에 다른 칸 고쳐 말하기가 섞인 말('…달라진 건 없습니다. 다만 신청일을 12월 4일로 잘못 적었는데 12월 3일로'):
        # 옛 값이 그대로 있는 행위 밖 칸만 뗀다. 행위 칸은 달라진 점 해석기가 읽는다.
        ftext, more_fix = _value_fixes(case, step, st, cur, ftext, fields_only=True, db=db)
        fix_extra += more_fix
    said = ftext  # 해석기가 읽는 말(질문 문장을 뗀 나머지). 아래에서 ftext를 좁혀도 원문 구절 검사는 이 말로 한다.

    def _read(_t: str = ""):
        if "rd" not in read:
            ts = R.targets_for(case, step, st, cur, said, contract=contract)
            from ..services.conversation import list_messages  # noqa: PLC0415
            turns = R.turns_of([m for m in list_messages(db, case["id"], step, 6) if m["id"] != u["id"]])
            read["raw"] = reader(said, ts, turns)
            read["rd"] = _vet(read["raw"], ts)
        return read["rd"]

    placer_fb = None
    extra = None         # 지금 질문 밖의 자리(다른 빈 칸·곧 물을 질문·이미 입력된 값)로 간 조각: (항목, 알림, 되물을 것, 버린 수)
    settled = False      # 해석기 결과로 이 말의 처리를 정했다(옛 의도 판별·자리 고르기를 다시 부르지 않는다)
    answered = False     # 해석기가 지금 질문의 답으로 표시한 부분을 읽는 중(묻는 꼴만으로는 빼지 않는다)
    hold = False         # 답도 질문도 아닌 말: 저장하지 않고 기다린다
    lost = False         # 다른 자리 조각만 있었는데 넣을 수 있는 것이 없었다
    structural = (pend0.get("need") in _READ_SKIP or cur.slot in _READ_SKIP_SLOTS or confirm is not None or force_answer
                  or bool(st.get("pending")) or not ftext or len(_bare(ftext).strip()) < R.QUOTE_MIN)
    ai_unknown = False   # 해석기가 '아직 모른다'로 읽은 말(꼴로 확인됨)
    blank = False        # 넓게 읽기로 AI를 불렀는데 쓸 조각이 없었다: 이 말은 AI가 없을 때와 똑같이 처리한다(되묻기로 빠지지 않게)
    topical = False      # 주제어 규칙으로 다른 질문의 답을 떼어 냈다(이 말은 AI 해석기에 다시 보이지 않는다)

    def _by_topic() -> bool:
        """주제어로 다른 질문을 가리킨 문장을 그 질문의 규칙으로 읽는다. 남김없이 읽힌 문장만 옮기고 나머지는 지금 질문의 답으로 둔다."""
        nonlocal extra, ftext
        if structural or fix_extra or _label(ftext) or _FIX.match(_bare(ftext)):
            return False
        import copy as _copy  # noqa: PLC0415
        got: list[dict] = []
        placed0: list[tuple[str, str]] = []
        keep: list[str] = []
        flags = set(st.get("flags", []))
        dropped = False
        rest = ftext
        acts = _act_parts(case, step, st, cur, ftext)
        if acts:  # 다른 일을 가리킨 마디는 그 일의 같은 질문으로(남김없이 읽혀야), 읽지 못하면 넣지 않는다(지금 일에 넣지 않음)
            mine_segs: list[str] = []
            for seg, part, other in acts:
                if not other:
                    mine_segs.append(seg)
                    continue
                later = all(SH.defers(x) or SH.undecided(x) for x in SH.sentences(_bare(seg)) or [""])
                if part is not None and not later:  # '두 번째 일은 그 질문 나올 때 답할게요'는 그 일의 답이 아니다
                    st_try = _copy.deepcopy(st)
                    its, pl, held0, loose0 = _extra_items(db, case, step, st_try, cur, [part], said, extractor, cued=True)
                    have = {i["path"] for i in got}
                    if its and held0 is None and not loose0 and not any(i["path"] in have for i in its):
                        got += its
                        placed0 += pl
                        flags |= set(st_try.get("flags", []))
                        continue
                dropped = True
            rest = " ".join(mine_segs)
        conds = {(q.slot, q.act_id): getattr(q, "cond", None) for q in R.upcoming(case, step, st, cur, _TOPIC_AHEAD)}
        parts = _topic_parts(case, step, st, cur, rest) or [(rest, None)]
        mine_text = " ".join(x for x, p in parts if p is None)
        for sent, part in parts:
            cond = conds.get((part.target.key, part.target.act_id)) if part is not None and part.target else None
            if cond is not None and not _cond_holds(case, st, cur, mine_text, cond):
                part = None  # 갈림길 뒤 질문(불요구 사유 등)인데 그 쪽으로 정해지지 않았다: 넣지 않고 지금 질문의 답으로 둔다
            if part is not None and any(SH.undecided(x) or SH.defers(x) for x in SH.clauses(_bare(sent)) or [""]):
                # 다른 질문의 주제어 뒤가 '아직 모른다·나중에'('집행 여건은 아직 확인 못 했어요'): 그 질문의 값('지장 없음')으로
                # 넣지 않고 지금 질문의 답으로도 읽지 않는다(그 질문은 차례가 오면 묻는다, 2026-12-07 감사)
                dropped = True
                continue
            if part is not None:
                st_try = _copy.deepcopy(st)  # 읽지 못한 문장이 단계 상태를 바꾸지 않게 사본으로 읽는다
                its, pl, held0, loose0 = _extra_items(db, case, step, st_try, cur, [part], said, extractor, cued=True)
                have = {i["path"] for i in got}
                if its and held0 is None and not loose0 and not any(i["path"] in have for i in its):
                    got += its
                    placed0 += pl
                    flags |= set(st_try.get("flags", []))
                    continue
            keep.append(sent)  # 가리킨 질문이 없거나 그 질문의 규칙이 읽지 못한 문장: 예전처럼 지금 질문의 규칙에 맡긴다
        if not got and not dropped:
            return False
        if flags != set(st.get("flags", [])):
            st["flags"] = sorted(flags)
        extra, ftext = (got, placed0, None, 0), " ".join(k for k in keep if k)
        return True

    if not read_all:  # 'AI 먼저' 방식에서는 AI가 읽지 못했을 때만 쓴다
        topical = _by_topic()
    if reader is not None:
        router = lambda t, question, step_, fields: R.route_of(_read(t), fields)  # noqa: E731
        placer_fb = placer if read_wide else None  # 넓게 읽기: 해석기가 다른 칸 값을 얻지 못하면 예전 자리 고르기를 쓴다
        placer = lambda t, question, keys: R.raw_placement(_read(t))  # noqa: E731
        full = _fully_read(cur, ftext)
        wide = read_wide and cur.slot not in _FREE_SLOTS and cur.slot != "done" and not _plain_answer(ftext) and not full
        wanted = not structural and not topical and (read_all or _read_wanted(case, step, st, cur, ftext))
        if not structural and not topical and (wanted or wide):
            rd = _read()
            blank = not wanted and (rd is None or not rd.parts)
            if read_all and (rd is None or not rd.parts):
                topical = _by_topic()
            if topical:
                pass
            elif rd is not None and rd.parts:
                asks = [p.quote for p in rd.asks]
                if R.only_unknown(rd) and cur.slot != "acts" and (
                        (known0 := _says_unknown(ftext)) or _decides_later(ftext)) and (
                        not _rule_reads(case, st, cur, ftext) or not _rule_reads(case, st, cur, _decided_rest(ftext))):
                    # AI의 '아직 모름·미정' 표시는 꼴로 확인될 때만 쓴다: 모른다는 마디가 있으면 그 칸을 '모름'으로,
                    # 앞으로 정하겠다는 마디만 있으면('…는 조사 끝나고 정할게요') 저장하지 않고 기다린다.
                    # 규칙이 값을 읽는 말은, 모른다·정하겠다는 마디를 뺀 나머지에서 값이 읽히지 않을 때만
                    # ('어떤 자료를 넣을지는 … 정할게요' → '어떤 자료'). 나머지에서 값이 읽히면('진술서는 넣을 건데 나머지는 …') 규칙에 맡긴다.
                    # 꼴로 확인되지 않는 표시는 쓰지 않는다(AI가 없을 때와 같게).
                    settled = True
                    if known0:
                        ai_unknown = True
                    else:
                        hold, ftext = True, ""
                elif R.only_unknown(rd):
                    blank = True  # 꼴로 확인되지 않은 '모름' 표시: AI가 읽지 못한 것과 같게 다룬다(AI 판정으로 되묻지 않는다)
                elif R.only_chat(rd) and _rule_reads(case, st, cur, ftext):
                    pass  # 딴말로 표시됐지만 지금 질문의 규칙이 값을 읽는 답('요구로 갈게요'): 아래에서 그 규칙이 읽는다
                elif R.only_chat(rd):
                    settled, hold, ftext = True, True, ""
                elif R.only_asks(rd):
                    settled, search_q = True, ("" if qtext else " ".join(rd.keywords))
                    qtext, ftext = " ".join(x for x in (qtext, ftext) if x), ""
                elif cur.slot in _FREE_SLOTS and rd.answers and not asks:
                    pass  # 행위 서술은 날짜·장소·상대방을 함께 말하는 답이다: 나누지 않고 그 질문의 규칙이 통째로 읽는다
                elif (rd.answers and not (rd.others or rd.fixes or asks or rd.chats or rd.unknowns)
                      and (mine0 := R.in_order([p.quote for p in rd.answers], said)) and mine0 != said.strip()
                      and _reads_nothing(case, st, cur, ftext) and not _reads_nothing(case, st, cur, mine0)):
                    # AI가 답으로 고른 부분만 읽으면 지금 질문의 규칙이 읽는 말('2번으로 할게요. (덧붙인 말)'): 그 부분으로 읽는다
                    ftext, answered = mine0, True
                elif rd.others or rd.fixes or asks or rd.chats:
                    # 한 말에 여러 내용: 지금 질문의 답이 되는 부분만 지금 칸의 규칙으로 읽고, 나머지는 각자 자리로 보낸다.
                    # 다른 자리 조각은 근거(이름표 낱말·값 모양)가 있어야 넣는다. 근거 없는 조각이 있고 지금 질문의 답으로
                    # 표시된 부분이 없으면 말을 통째로 지금 칸의 규칙에 맡긴다(규칙이 읽으면 그 값, 못 읽으면 되묻는다).
                    settled = True
                    extra = _extra_items(db, case, step, st, cur, rd.others + rd.fixes, said, extractor, contract=contract)
                    if asks:
                        if not qtext:
                            search_q = " ".join(rd.keywords)
                        qtext = " ".join(x for x in (qtext, *asks) if x)
                    mine = R.in_order([p.quote for p in rd.answers], said)
                    if mine and not (extra[0] or asks or rd.chats or rd.unknowns) and not _reads_nothing(case, st, cur, ftext):
                        # 답으로 표시한 부분 밖의 말을 어느 자리에도 넣지 못했다('피해자A 26.11.5 / 이가상 26.11.7'의 뒤쪽):
                        # 남은 말을 버리지 않고 통째로 지금 질문의 규칙이 읽는다(AI가 없을 때보다 덜 읽지 않게)
                        mine = ftext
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
    elif ftext and confirm is None and not force_answer and not _label(ftext) and not _FIX.match(_bare(ftext)):
        # '확인할 점'(points) 답은 원래 '…는지' 꼴이다('교대자가 있었는지, 근무일지에 어떻게 적혀 있는지요').
        # AI가 있으면 끝맺음이 모호한 말을 모두 AI에게, 없으면 묻는 꼴이 뚜렷한 말만 되묻는다.
        if blank:
            router = None
        uncertain = ((I.is_ambiguous if router else I.likely_question)(_bare(ftext))  # 인용한 말 속 물음·부탁은 보지 않는다
                     and not _is_unknown(ftext) and cur.slot not in _INDIRECT_SLOTS and not _fully_read(cur, ftext))
        if uncertain and cur.slot == "change" and RV.read(case, ftext, _nth(ftext)).items:
            uncertain = False  # 달라진 점: 해석기가 고칠 곳을 읽은 말('…에서 11월 5일로 바꿔야 해요')은 답이다(2026-12-07 감사)
        if uncertain and cur.slot == "change" and _CHANGER.get() is not None:
            uncertain = False  # 달라진 점: 끝맺음이 모호하거나 묻는 꼴('…빼야 돼요')도 그 질문의 AI(판단 종류에 '질문'이 있음)가 읽는다
        # 행위(acts) 질문은 어떤 말이든 행위로 받으므로, 짧은 말은 AI에 한 번 확인한다(인적사항·질문이 행위로 저장되는 것 방지).
        free = router is not None and ((cur.slot in _FREE_SLOTS and len(_bare(ftext).strip()) <= _FREE_MAX)
                                       or (cur.slot in _VERBATIM_SLOTS and _SUSPECT.search(_bare(ftext))))
        # 행위 질문: 비위사실을 말했는지는 그 질문의 해석기(구조 해석 AI)가 본다. 범용 의도 판별은 행위 문장 속
        # 장소·이름을 '다른 항목 정보'로 읽어 행위 답을 버렸다(실제 모델 실측 2026-12-07: 명사로 끝난 말·전해 들은 말).
        says_act = _says_act(ftext) if cur.slot == "acts" and not (st.get("pending") or {}).get("need") else None
        if says_act is True:
            uncertain = free = False
        elif says_act is False:
            uncertain = True
        if uncertain or (cur.slot == "done" and router) or free:
            r = router(ftext, "" if cur.slot == "done" else cur.text, step, ROUTE_FIELDS) if router else None
            used_router = router is not None
            # 판정은 코드가 한다: 사건 정보 없음·이미 입력된 정보 → 질문(핵심어 검색), 새 정보 → 입력(I.decide)
            d = I.decide(r, I.known_values(case), ftext, ROUTE_FIELDS, "" if cur.slot == "done" else _shown_question(db, case["id"], cur), _route_fits)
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
        sm = _SURCHARGE_SAY.search(bare)
        sur_aside = None
        if sm and "?" not in bare and confirm is None:
            # 지금 질문의 답에 덧붙인 징계부가금 말('2번으로 할게요. 징계부가금은 해당 없는 건입니다'): 그 문장만 떼어 고치고
            # 나머지는 지금 질문의 답으로 읽는다(전에는 말 전체가 고치기로 처리되어 답이 버려지고 같은 질문을 다시 물었다, 2026-12-08)
            sents0 = SH.sentences(ftext)
            rest0 = " ".join(x for x in sents0 if not _SURCHARGE_SAY.search(_bare(x)))
            if rest0 and len(sents0) > 1 and not _reads_nothing(case, st, cur, rest0):
                sur_aside = _it("/case/surcharge_applicable", "no" if sm.group(1) else "yes")
                ftext, bare, sm = rest0, _bare(rest0), None
        fx = _FIX.match(bare)
        lab = _label(ftext)
        # 달라진 점 질문: 행위 내용을 고쳐 말한 것은 혐의사실 해석기가 읽는다(값을 통째로 바꾸지 않고 문장 속 낱말을 고침)
        chg = cur.slot == "change" and confirm is None and not pend.get("need")
        if chg and fx and (fx.group(1) in ("장소", "상대방") or RV.read(case, ftext, _nth(ftext)).said
                           or _ADD_NB.search(RV._LEAD.sub("", ftext.strip()))):  # 'A 말고 B도 …'는 더한 말(2026-12-13 실측)
            fx = None
        if fx and fx.group(1):
            lab_field, lab_value = fx.group(1), fx.group(3)
        elif fx:
            path = _find_value(case, fx.group(2))
            if path:
                fix_items.append(_it(path, clean(fx.group(3))))
        elif lab and not A.is_correction_request(lab.group(2)) and not (chg and lab.group(1) in ("장소", "상대방")):  # 달라진 점의 '장소는 …'은 혐의사실 고치기로
            lab_field, lab_value = lab.group(1), lab.group(2)
        elif routed:
            lab_field, lab_value = routed
        if sm and not fix_items and "?" not in bare:  # 자동으로 정한 징계부가금 대상 여부를 말로 고친다(2026-12-05)
            fix_items.append(_it("/case/surcharge_applicable", "no" if sm.group(1) else "yes"))
        if sur_aside:
            items.append(sur_aside)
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
        elif A.is_correction_request(ftext) and not (lab_field or fix_items) and not chg and not _member_resize(case, step, ftext):
            st["correcting"] = True
            _save(db, case["id"], step, st)
            out.append(_msg(db, case, step, "assistant", "question", {"slot": "correction", "text": C.ASK["correction"]}, rid))
            return out
        elif fix_items:
            items += fix_items
            st.pop("correcting", None)
            if cur.slot == "change" and any(i["path"].startswith("/acts/") for i in fix_items):
                items.append(_it("/case/allegation_change", "changed"))  # 달라진 점 질문에서 고친 행위 내용은 '변경 있음'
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
        elif (ai_unknown or _is_unknown(ftext) or _undecided_all(step, cur.slot, ftext, lambda c: not _reads_nothing(case, st, cur, c))) and cur.slot != "acts" and not (
                cur.slot == "change" and (_unconfirmed_change(ftext) or _CHANGER.get() is not None)) and (
                cur.slot != "subject" or any(plan.rec(case["subject"], k) for k in ("unit", "rank", "name"))):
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
                if cur.slot == "victim_prefs" and unk:
                    # 담당자가 권리를 알렸다는 사실은 피해자의 답을 모르는 것과 별개다('다 알렸는데 답이 아직 안 왔습니다'):
                    # 마지막(모른다는) 마디 앞에서 말한 고지 여부는 그대로 적는다(2026-12-07 3차 점검)
                    head = [c for x in SH.sentences(_bare(ftext)) for c in SH.clauses(x)][:-1]
                    told = EY.victim_prefs(" ".join(head)).get("rights") if head else None
                    vpath = unk[0]["path"].rsplit("/", 1)[0] + "/rights_notified"
                    if told in ("yes", "no") and not any(i["path"] == vpath for i in unk):
                        unk = [_it(vpath, told)] + unk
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
        elif cur.slot == "duty" and cur.act_id and not _DUTY_NORM.search(ftext) and _duty_pick_any(db, case, cur.act_id, ftext):
            # 문장 속 번호('…사적 제재 금지인 1번으로 가야 한대요')로 고른 추천 조항(2026-12-06)
            items.append(_it(_ap(cur.act_id, "duty_basis"), _duty_pick_any(db, case, cur.act_id, ftext)))
        elif cur.slot == "duty" and cur.act_id and not _DUTY_NORM.search(ftext) and _duty_cite_any(db, case, cur.act_id, ftext):
            # 문장 속 조문 번호('…26조로 가라고 하시네요. 그걸로 해주세요')
            items.append(_it(_ap(cur.act_id, "duty_basis"), _duty_cite_any(db, case, cur.act_id, ftext)))
        elif cur.slot == "duty" and cur.act_id and not _DUTY_NORM.search(ftext) and (picked := _ai_option_pick(db, case, cur, ftext)):
            # 규칙이 번호를 읽지 못한 고르는 말('첫 번째 추천 문장 그대로 써 주세요'): AI가 목록 번호를 읽고 코드가 검증(2026-12-14)
            items.append(_it(_ap(cur.act_id, "duty_basis"), picked))
        elif (cur.slot == "duty" and cur.act_id and not re.search(r"[‘'“\"][^’'”\"]{6,}[’'”\"]", ftext) and not _duty_statement(ftext)
              and not _BARE_NUMBER.fullmatch(ftext)):  # 번호만 말한 답은 칸 읽기가 '추천 조항 없음'을 안내한다
            pass  # 고르는 말·딴말인데 번호도 조문도 읽지 못했다: 그대로 적지 않고 다시 묻는다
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
    st.pop("as_answer", None)
    if (st.pop("asked_shape", False) and not items and not cands and not follow and confirm is None and not force_answer
            and not (extra and extra[0]) and not st.get("pending")):
        # 자료 목록 칸에서 묻는 꼴뿐인 말('…넣으면 이름이 그대로 실리는 건 아니죠'): 저장하지 않고 답으로 적을지 되묻는다(2026-12-10 D4)
        st["pending"] = {"need": "confirm_answer", "text": text}
        follow, slot = C.ANSWER_CONFIRM.format(text=ftext.strip()), "confirm_answer"
    if (items and not cands and not follow and confirm is None and not force_answer and not fix_extra and not (extra and extra[0])
            and not _label(ftext) and cur.slot not in _FREE_SLOTS and cur.slot not in ("done", "confirm_snapshot") and not st.get("pending")
            and _ai_dissents(read.get("raw"), ftext) and _verbatim_items(items, ftext)):
        # 규칙이 말을 그대로 값으로 넣으려는데 AI는 이 말에 지금 질문의 답이 없다고 읽었다: 넣기 전에 되묻는다(2026-12-09)
        st["flags"] = sorted(flags_before)
        st["pending"] = {"need": "confirm_answer", "text": text}
        items, follow, slot = [], C.ANSWER_CONFIRM.format(text=ftext.strip()), "confirm_answer"
    if extra is not None:  # 해석기가 다른 자리로 고른 조각: 검증(원문·날짜·모양·근거)을 통과한 것만 넣고 알린다
        more, placed, held, _loose = extra
        rule_read = bool(items or cands or follow or flagged)
        # 지금 질문의 규칙이 곁들여 정한 칸(건의 → 서면경고 여부를 '말 없으면 없음'으로)보다, 그 칸을 주제로 따로 말한 문장
        # ('경고장은 줄 예정이에요')에서 읽은 값이 앞선다. 지금 질문 자체의 칸은 지금 질문의 규칙이 앞선다(2026-12-07 감사)
        try:
            own_paths = {i["path"] for i in R.slot_items(cur, case, st)[0]}
        except Exception:  # noqa: BLE001
            own_paths = set()
        over = {i["path"] for i in more} - own_paths
        items = [i for i in items if i["path"] not in over]
        have = {i["path"] for i in items}
        more = [i for i in more if i["path"] not in have]
        items += more
        items = _drop_shadowed_date(cur, items, placed)
        if placed and more:
            pre_note = P.note(P.Placement(placed=placed))
        if held is not None and not rule_read and not st.get("pending"):  # 규칙이 지금 칸의 답으로 읽었으면 되묻지 않는다
            st["pending"] = P.pending_of(held)
            follow, slot = P.confirm_text(st["pending"]["placed"]), "confirm_place"
        lost = not more and not rule_read and not follow and not qtext
    if step >= 5 and ftext and not qtext and confirm is None and cur.slot in late.SLOTS and not (st.get("pending") or {}).get("need") == "confirm_place":
        place_note, follow, qtext, items = _place_step(case, step, cur, ftext, items, misfit, follow, qtext, None if settled else placer,
                                                        nothing=not items and not cands and not follow and not flagged
                                                        and not any(m["type"] == "notice" for m in out), st=st,
                                                        fallback=None if (extra and extra[0]) else placer_fb)
        if (st.get("pending") or {}).get("need") == "confirm_place":  # 근거 없이 고른 칸은 넣지 않고 되묻는다(P2)
            follow, slot = P.confirm_text(st["pending"]["placed"]), "confirm_place"
    place_note = place_note or pre_note
    if misfit or place_note or confirm is not None:
        used_router = True  # 자리 고르기로 처리했으면 '못 알아들었어요' 전 AI 재확인은 하지 않는다
    if (router and not used_router and ftext and not items and not cands and not follow and not qtext and not flagged
            and not any(m["type"] == "notice" for m in out) and cur.slot not in ("confirm_snapshot", "done", "which_act")):
        # '못 알아들었어요' 전에 AI로 한 번 더: 질문이면 답하고(저장 안 함), 다른 항목이면 그 항목에, 답이면 AI 추출로 다시 읽는다.
        r = router(ftext, cur.text, step, ROUTE_FIELDS)
        d = I.decide(r, I.known_values(case), ftext, ROUTE_FIELDS, _shown_question(db, case["id"], cur), _route_fits)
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
        payload = {"text": _ack(res.changes, fixed, st), "changes": _shown_changes(res.changes, step), "undo_message_id": u["id"]}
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
        if step >= 5 and any(c["path"] == "/case/notice_special" for c in res.changes) and plan.val(case["case_fields"], "notice_special"):
            from ..rules import deadlines as DL  # noqa: PLC0415
            if DL.attend_late(case):  # 늦은 도달 + 특별한 사정 기록 → 경고 단계를 낮춘다(2026-12-13 사용자 요청)
                out.append(_msg(db, case, step, "assistant", "notice", {"text": C.NOTICE_EXCUSED}, rid))
        if was_current and case.get("allegation_snapshot") and not case["allegation_snapshot"]["is_current"]:
            out.append(_msg(db, case, step, "assistant", "notice", {"level": "warning", "text": C.SNAPSHOT_STALE}, rid))
        if after == "tally":  # 6단계 표결 반영 뒤: 군인 징계령 제14조제3항 방식으로 계산해 의결 결과를 '제안'하고 확인받는다
            out += _tally_proposal(db, case, step, st, rid)
        if after == "review_guide":  # 7단계 심사청구: 근거 조문 원문과 할 일 안내(청구서는 앱이 만들지 않음)
            from ..retrieval import knowledge  # noqa: PLC0415
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.REVIEW_GUIDE,
                                                                     "sources": knowledge.get_articles(db, ["LAW_MPA:제59조", "ADM_3084:제53조"])}, rid))
        if "authority_pending" in st.get("flags", []):  # 징계권자 결정 '아직': 단계를 바꾸지 않는다고 알린다(2026-12-13)
            st["flags"] = [f for f in st["flags"] if f != "authority_pending"]
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.AUTHORITY_PENDING}, rid))
        if after == "warning_withdrawn":  # 7단계 서면경고 철회(2026-12-13 사용자 요청): 경고장 없이 종결(보관)
            from ..retrieval import knowledge  # noqa: PLC0415
            out.append(_msg(db, case, step, "assistant", "notice", {"text": C.WARNING_WITHDRAWN,
                                                                     "sources": knowledge.get_articles(db, ["LAW_APA:제27조의2", "ADM_3084:제21조"])}, rid))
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
        if after == "change_note":  # 4단계 달라진 점: 이미 적힌 값이거나 문장을 바꾸지 못했음을 알린다
            out.append(_msg(db, case, step, "assistant", "notice", {"text": st.pop("change_note", "")}, rid))
        if after == "tally_cmp":  # 의결 결과는 사용자가 말한 값 그대로. 참고 집계와 다르면 다르다고만 알린다(대본 5~10 §3)
            out += _tally_diff(db, case, step, rid)
        if slot and slot != "done":
            out += _advice_msgs(db, case, step, slot, st, rid)
    elif after == "victim_kept":  # 8단계: 3단계에서 정한 결과 통보 희망을 확인만 함
        out.append(_msg(db, case, step, "assistant", "notice", {"text": C.VICTIM_KEPT}, rid))
    elif (ftext or lost) and not follow and not qtext and not flagged and not any(m["type"] == "notice" for m in out) and cur.slot not in ("confirm_snapshot", "done"):
        follow = _unread_ask(cur, case, st, ftext or text)
    guessed = st.pop("guessed_fix", None)
    if guessed:  # 짐작으로 말해 넣지 않은 고침: 무엇을 넣지 않았는지 알린다(2026-12-07 3차 점검)
        out.append(_msg(db, case, step, "assistant", "notice",
                        {"text": C.GUESS_SKIPPED.format(t=" ".join(x.rstrip(" .") for x in guessed))}, rid))
    if st.pop("do_snapshot", False):
        snap = case_svc.create_allegation_snapshot(db, case["id"], case["revision"])
        case = _fresh(db, case["id"])
        out.append(_msg(db, case, step, "assistant", "applied", {"text": C.SNAPSHOT_DONE.format(v=snap.get("version", 1)), "changes": []}, rid))
    # 질문 답변(법적 판단은 보류)
    if qtext:
        out.append(_answer_msg(db, case, step, qtext, rid, can_summarize, search_q))
    # 같은 질문의 되풀이(2026-12-13 사용자 요청): 두 번째는 다른 방법을 함께 안내하고, 세 번째는 묻지 않고 '모름'으로 두고 넘어간다
    # 규정 질문을 하거나 무언가 반영됐으면 못 알아들은 것이 아니다
    changed = bool(qtext) or _fresh(db, case["id"])["revision"] != rev0
    if follow:
        guard = _reask(db, case, step, st, plan.Question(slot or cur.slot, follow, act_id=cur.act_id), changed, rid, u["id"])
        out += guard[0]
        if guard[0] and follow.startswith(C.NOTHING):  # 안내에서 이미 못 알아들었다고 말했으니 질문 앞의 같은 말은 뺀다
            follow = follow[len(C.NOTHING):].strip()
        if guard[1]:
            case, follow = _fresh(db, case["id"]), None
    # 다음 질문 또는 단계 마무리
    if follow:
        out.append(_msg(db, case, step, "assistant", "question", {"slot": slot or "", "text": follow, "act_id": cur.act_id}, rid))
    else:
        if not st.get("pending"):
            auto, case = _auto_surcharge(db, case, step, rid, u["id"])
            out += auto
        nq = _current(case, step, st)
        if nq and not st.get("pending"):
            guard = _reask(db, case, step, st, nq, changed, rid, u["id"])
            out += guard[0]
            if guard[1]:
                case = _fresh(db, case["id"])
                nq = _current(case, step, st)
        if nq:
            if nq.act_id:
                st["asked_acts"] = sorted(set(st.get("asked_acts", [])) | {nq.act_id})
            out += _advice_msgs(db, case, step, nq.slot, st, rid)
            out.append(_question_msg(db, case, step, nq, rid))
        elif not st.get("done"):
            st["done"] = True
            out += _advice_msgs(db, case, step, "", st, rid, only_any=True)
            out += _finish(db, case, step, rid, polish=True)
    _save(db, case["id"], step, st)
    return out


_REASK_FREE = {"done", "which_act", "confirm_answer", "confirm_place", "confirm_snapshot", "correction"}


def _reask(db, case, step, st, q, changed: bool, rid, uid=None) -> tuple[list[dict], bool]:
    """같은 질문(칸·일)이 저장된 것 없이 다시 나오면 센다. 두 번째: 다른 방법 안내. 세 번째: 묻지 않고 '모름'으로 두고 넘어감
    (그 칸을 모름으로 둘 수 없으면 안내만). 앞서 반영한 내용은 건드리지 않는다. 돌려줌: (덧붙일 메시지, 넘어갔는지)."""
    key = f"{step}:{q.slot}:{q.act_id or ''}"
    if q.slot in _REASK_FREE:
        st.pop("reask", None)
        return [], False
    prev = st.get("reask") or {}
    n = prev.get("n", 0) + 1 if prev.get("key") == key and not changed else 0
    st["reask"] = {"key": key, "n": n}
    if n == 1:
        ex = _example(case, q.slot)
        return [_msg(db, case, step, "assistant", "notice", {"text": C.REASK_HELP.format(ex=f"(예: {ex})" if ex else "")}, rid)], False
    if n >= 2:
        items, fl = _unknown_items(q, case)
        if not items and fl:  # 적을 칸이 없는 질문(더 반영할 사실): 넘어간다는 표시만 두고 다음으로(끝없는 되풀이 방지, 2026-12-15)
            st["flags"] = sorted(set(st.get("flags", [])) | set(fl))
            st.pop("reask", None)
            return [_msg(db, case, step, "assistant", "notice", {"text": C.REASK_SKIP_MORE}, rid)], True
        if not items:
            return [], False
        A.apply_values(db, case, items, uid)
        st.pop("reask", None)
        label = _slot_label(q.slot, items)
        return [_msg(db, case, step, "assistant", "notice", {"text": C.REASK_SKIP.format(label=label, eun=A_.josa(label, "은/는")[len(label):])}, rid)], True
    return [], False


def _slot_label(slot: str, items: list[dict]) -> str:
    from ..domain.fields import FIELDS as SPEC  # noqa: PLC0415
    parts = items[0]["path"].strip("/").split("/") if items else []
    key = f"{parts[0]}/{parts[-1]}" if len(parts) >= 2 else ""
    if parts and parts[0] == "acts":
        key = f"act/{parts[-1]}"
    spec = SPEC.get(key)
    return spec.label if spec else "이 항목"


def _edit_target_act(case: dict, step: int, st: dict, cmd) -> dict | None:
    acts = case["acts"]
    if cmd.nth:
        return next((a for a in acts if a["position"] == cmd.nth), None)
    if len(acts) == 1:
        return acts[0]
    cur = _current(case, step, st)
    return _act(case, cur.act_id) if cur and cur.act_id else None


_FROM_OLD = re.compile(r"^(?P<a>.+?)에서\s+(?P<b>\S.*)$")


def _without_old_side(case: dict, act: dict | None, cmd):
    """'장소는 2생활관에서 흡연장으로 바꿔 줘': 'A에서 B'의 A가 그 칸에 지금 적힌 값이면 새 값은 B다(A가 지금 값이 아니면 그대로 —
    '본부에서 떨어진 창고'는 한 값이다). 옛 값은 `_old_part`로 견준다(값 전체 또는 낱말, 2026-12-07 3차 점검)."""
    m = _FROM_OLD.match(cmd.value.strip())
    if not m:
        return cmd
    box = act["fields"] if act else (case.get("subject") if cmd.scope == "subject" else case.get("case_fields")) or {}
    cur = plan.val(box, cmd.key)
    if cmd.key == "act_sentence" or not isinstance(cur, str) or not cur or len(cur) > 40:
        return cmd                       # 문장을 통째로 고치는 말의 '…에서'는 옛 값이 아니다
    a = m.group("a").strip()
    same_rank = _ranks.is_rank(cur) and _ranks.canonical(a) == _ranks.canonical(cur)   # '상병' = '상등병'
    if same_rank or _sq(a) == _sq(cur) or _old_part(a, cur):
        import dataclasses  # noqa: PLC0415
        return dataclasses.replace(cmd, value=m.group("b"))
    return cmd


# 구절 바꾸기에서 고치지 않는 칸(날짜·시각·선택 값)
_SWAP_SKIP = {"date_mode", "date_exact", "date_start", "date_end", "date_text", "time_text", "leave_from", "leave_to"}


def _swap_phrase(db, case, step, st, cmd, u, rid) -> list[dict] | None:
    """행위 기록(내용·실제 말·행동·상대방·장소 등) 속 구절 old를 new로 바꾼다(2026-12-13 사용자 점검: 4단계
    '‘소령 김한솔’을 ‘중령 정민영, 소령 김한솔’로 바꿔줘'가 반영되지 않음). 구절이 기록에 없으면 None(보통 답으로 읽음)."""
    acts = [a for a in case["acts"] if cmd.nth is None or a["position"] == cmd.nth]
    items = []
    for a in acts:
        for k, cell in (a.get("fields") or {}).items():
            v = (cell or {}).get("value")
            if k in _SWAP_SKIP or (cell or {}).get("knowledge_state") != "known" or not isinstance(v, str) or cmd.label not in v:
                continue
            items.append(_it(_ap(a["id"], k), RV.swap(v, cmd.label, cmd.value)))
    if not items:
        return None
    cq = _current(case, step, st) if step == 4 else None
    if cq is not None and cq.slot == "change":
        items.append(_it("/case/allegation_change", "changed"))  # 달라진 점 질문에서 행위 내용을 고쳤다
    res = A.apply_values(db, case, items, u["id"])
    case = _fresh(db, case["id"])
    payload = {"text": C.SWAPPED.format(old=cmd.label, new=cmd.value, ro=A_.josa(cmd.value, "으로/로")[len(cmd.value):]), "changes": _shown_changes(res.changes, step), "undo_message_id": u["id"]}
    pv = _preview(case, res.changes) if step <= 4 else None
    if pv:
        payload.update(preview=pv, preview_head=C.PREVIEW)
    out = [_msg(db, case, step, "assistant", "applied", payload, rid)]
    nq = _current(case, step, st)
    if nq:
        out.append(_question_msg(db, case, step, nq, rid, lead=C.BACK_TO))
    _save(db, case["id"], step, st)
    return out


def _edit(db, case, step, st, cmd, text, extractor, u, rid) -> list[dict] | None:
    """말로 고치기·지우기. 처리하지 못하면 None(보통 답으로 읽는다)."""
    out: list[dict] = []
    path = None
    act = None
    if cmd.kind == "swap":
        return _swap_phrase(db, case, step, st, cmd, u, rid)
    if cmd.scope == "act" and cmd.kind != "drop_act" and _CHANGER.get() is not None:
        cq = _current(case, step, st)
        if cq is not None and cq.slot == "change":
            return None  # '달라진 점' 질문의 고치기 말은 그 질문의 처리기(AI가 읽고 코드가 검증, 문장·'변경 있음' 함께)가 맡는다
    if cmd.scope == "act" or cmd.kind == "drop_act":
        act = _edit_target_act(case, step, st, cmd)
        if not act:
            if not case["acts"]:
                return None
            cq = _current(case, step, st)
            if cq is not None and cq.slot == "change":  # '달라진 점' 질문에서는 그 질문의 읽기(규칙·AI, 어느 일인지 가림)에 맡긴다
                return None
            return [_msg(db, case, step, "assistant", "notice", {"text": C.EDIT_WHICH.format(label=cmd.label)}, rid)]
    if cmd.kind == "set":
        cmd = _without_old_side(case, act, cmd)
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
        cq = _current(case, step, st) if step == 4 else None
        if cq is not None and cq.slot == "change" and act is not None:
            items = items + [_it("/case/allegation_change", "changed")]  # 달라진 점 질문에서 행위 내용을 고쳤다
        items = _cite_duty_items(db, case, items)
        res = A.apply_values(db, case, items, u["id"])
        case = _fresh(db, case["id"])
        fixed = [c for c in res.changes if c["old"] not in (None, "") and c["old"] != c["new"]]
        payload = {"text": _ack(res.changes, fixed, st), "changes": _shown_changes(res.changes, step), "undo_message_id": u["id"]}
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


def reask(db: Database, case: dict, step: int, rid, recommender=None) -> list[dict]:
    """되돌리기 뒤 지금 물을 것을 다시 묻는다(되돌린 칸이 비면 그 질문이 다시 나온다)."""
    _RECOMMENDER.set(recommender)
    _DB.set(db)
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


def _shown_question(db, case_id: str, cur: plan.Question) -> str:
    """지금 질문으로 화면에 보낸 글(질문 글 + 붙인 보기·추천 목록). 보기는 질문 글(cur.text)에 없고 메시지에만 붙는다."""
    from ..domain.util import loads  # noqa: PLC0415
    try:
        rows = db.q("SELECT payload_json FROM chat_messages WHERE case_id = ? ORDER BY rowid DESC LIMIT 12", (case_id,))
    except Exception:  # noqa: BLE001 — 미리 보기 실패는 대화를 막지 않는다
        rows = []
    for r in rows:
        p = loads(r["payload_json"]) or {}
        if p.get("slot") == cur.slot and p.get("text") and (not cur.act_id or p.get("act_id") in (None, cur.act_id)):
            return f"{cur.text} {p['text']}"
    return cur.text


def _last_question(db, case_id: str, step: int) -> str | None:
    """이 단계에서 프로그램이 마지막으로 물은 질문 문장(숫자만 한 답의 뜻을 정할 때 씀)."""
    from ..domain.util import loads  # noqa: PLC0415
    r = db.q1("SELECT payload_json FROM chat_messages WHERE case_id = ? AND step = ? AND role = 'assistant' AND type = 'question' "
              "ORDER BY rowid DESC LIMIT 1", (case_id, step))
    return str((loads(r["payload_json"]) or {}).get("text") or "") if r else None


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
        # 법령 조문 없이 참고자료(교재)만 찾았으면 그렇게 밝힌다. 교재 글로도 AI 설명을 만든다(2026-12-09 사용자 결정) —
        # 문장 강조는 만들지 않고(/highlight가 건너뜀) 설명은 '참고자료 · 법령 아님' 표시와 함께 원문 발췌 위에 보인다.
        legal = any(not s.get("reference") for s in sources)
        return _msg(db, case, step, "assistant", "answer", {"status": "cited", "question": qtext, **extra,
                                                            "text": C.CITED if legal else C.REFERENCE_ONLY, "sources": sources,
                                                            "term_hints": terms.hints(qtext), **({} if legal else {"reference_only": True}),
                                                            "highlight": "pending" if can_summarize else "unavailable"}, rid)
    if procedure.is_procedure_question(qtext):  # 절차를 묻는 꼴인데 근거를 못 찾았으면 보류 대신 단계 할 일을 보여 준다
        return guided()
    return _msg(db, case, step, "assistant", "answer", {"status": "withheld", "question": qtext, **extra, "text": C.WITHHELD,
                                                        "related_articles": _related_articles(db, qtext),
                                                        "term_hints": terms.hints(qtext)}, rid)
