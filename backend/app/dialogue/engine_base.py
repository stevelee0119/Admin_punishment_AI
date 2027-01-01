"""대화 엔진 공용 상수·정규식·자료형.

대화 엔진(engine.py)을 나눈 조각(2026-12-15 구조 정리, 동작 변경 없음). engine이 이 이름들을 그대로 다시 내보낸다.
"""
from __future__ import annotations

import re
from typing import Callable
from ..domain import ranks as _ranks
from ..inference.base import Candidate
from ..repositories.db import Database
from ..services import cases as case_svc
from . import concrete, late, plan, when  # noqa: F401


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
_LABEL = re.compile(r"^\s*(?:아\s*)?(소속|계급|성명|이름|직책|군번|장소|상대방|징계번호)(?:(?:은|는|가|을|를)\s*|이\s+|\s*[:：]\s*|\s+(?=\d))(.+)$")  # '성명 이가상'의 '이'는 조사가 아니라 성씨다


_SHEET = re.compile(r"(?:[,/;\n]|(?<=[고며]))\s*(?:\d{1,2}[.)]\s*)?(?:소속|계급|성명|이름|직책|보직|군번)\s*(?:[:：]|은\s|는\s|이\s|도\s|\s)")  # 항목을 이어 적은 말('소속: …, 계급: …'·'이름이 …이고 계급은 …')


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


def _fresh(db: Database, case_id: str) -> dict:
    return case_svc.get_case(db, case_id)
