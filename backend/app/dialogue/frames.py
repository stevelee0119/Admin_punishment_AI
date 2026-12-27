"""행위의 비위 유형과 유형별 요소 칸 — 대화 모듈의 바탕(2026-12-27 질문 단위 재편에서 plan.py에서 내림).

요소 질문 고르기(plan)와 혐의사실 읽기·고치기(engine_read·revise)가 함께 쓴다. plan이 이 이름들을 그대로 다시 내보낸다.
"""
from __future__ import annotations

import re

from . import concrete
from .cells import rec, val


TARGET_KINDS = ("speech", "violence", "threat", "abuse", "sexual")


def act_kind(act: dict) -> str | None:
    f = act["fields"]
    return concrete.category(val(f, "content") or val(f, "title") or "")


def needs_target(act: dict) -> bool:
    f = act["fields"]
    k = act_kind(act) or concrete.kind(val(f, "content") or val(f, "specific") or val(f, "title") or "")
    return k in TARGET_KINDS or bool(val(act["fields"], "target"))


# 비위 유형별 기재례 빈칸(사용자 결정 2026-11-30, docs/혐의사실_문장_작성_한계와_대안.md 대안 A).
# 이미 말한 내용(문장 속 낱말)이 있으면 묻지 않는다. 모르면 '모름'으로 두고 문장에는 쓰지 않는다(지어내지 않음).
_HAS_BODY = re.compile(r"뺨|얼굴|머리|등을|배를|가슴|어깨|정강이|목을|팔을|다리|엉덩이|허벅지|옆구리|턱|코를|이마")
_HAS_BAC = re.compile(r"\d+(?:\.\d+)?\s*%")
_HAS_DEVICE = re.compile(r"휴대\s*폰|핸드폰|스마트폰|카메라|USB|노트북|문서|비밀|자료|파일")
_HAS_FORCE = re.compile(r"주먹|손바닥|손으로|발로|발길질|무릎|팔꿈치|머리로|박치기|던졌|던져|몽둥이|막대|도구|밀쳤|걷어|꼬집|할퀴|멱살")
_HAS_CLASSIFIED = re.compile(r"비밀|작전|문서|자료|도면|지도|좌표")
_HAS_GAME = re.compile(r"카드|토토|화투|사다리|포커|홀짝|바카라|경마|스포츠|게임|바둑|윷")
_HAS_AMOUNT = re.compile(r"\d[\d,]*\s*(?:만\s*)?원")
_HAS_DOCUMENT = re.compile(r"증|일지|문서|대장|보고서|명부|서류|기록|장부|확인서|신청서|일보|결재")
_CONTACT = re.compile(r"만졌|만지|접촉|껴안|안았|주물|쓰다듬|입맞|뽀뽀|비볐|엉덩이|가슴")


# 행위 칸 가운데 어느 비위에나 쓰는 요소와 비위 유형마다 쓰는 요소(questions.step1._frame_question이 묻는 칸과 같다)
_COMMON_KEYS = {"location", "target", "circumstance", "count_text", "time_text", "on_duty", "result", "means", "body_part", "amount"}
_KIND_KEYS = {"absence": {"leave_from", "leave_to", "late_arrival"}, "drunk_driving": {"bac", "distance"},
              "security": {"classified"}, "forgery": {"document", "doc_author", "doc_permission", "before_text", "after_text", "used_for"}}


def ai_kinds(act: dict) -> list[str]:
    """AI가 고른 비위 유형(dialogue/kinds, 감사 6.2-2). 규칙이 유형을 못 찾았을 때만 저장되고, 판정한 행위 글이 지금 글과 같을 때만 쓴다
    ('-'는 사용자가 '해당 없음'으로 물린 것). 질문을 고르는 데만 쓰고 값을 자동으로 읽는 데는 쓰지 않는다."""
    f = act["fields"]
    v = val(f, "kind_ai")
    if not v or v == "-" or val(f, "kind_ai_from") != val(f, "content"):
        return []
    return [k for k in str(v).split(",") if k in AI_FRAMED]


AI_FRAMED = ("violence", "absence", "drunk_driving", "security", "contact", "gambling", "forgery")
_RULE_FRAMED = ("violence", "absence", "drunk_driving", "security", "gambling", "forgery")  # 신체 접촉은 _CONTACT 꼴로 본다


def needs_ai_kind(text: str) -> bool:
    """규칙이 요소 질문 틀이 있는 유형을 하나도 못 찾았는가(그때만 AI 유형을 묻고 쓴다). 말·협박·괴롭힘처럼 틀이 없는 유형만 찾은 경우 포함."""
    return concrete.kind(text) not in _RULE_FRAMED and not _CONTACT.search(text)


def _rule_kind(act: dict) -> tuple[str | None, str]:
    f = act["fields"]
    text = " ".join(x for x in (val(f, "content"), val(f, "specific")) if x)
    return concrete.kind(text), text


def frame_keys(act: dict) -> set[str]:
    """이 일의 혐의사실에 쓰는 요소 칸: 공통 요소 + 비위 유형별 요소(폭행 사건에 '이동 거리'는 없다)."""
    k, text = _rule_kind(act)
    if needs_ai_kind(text) and ai_kinds(act):
        return _COMMON_KEYS.union(*(_KIND_KEYS.get(x, set()) for x in ai_kinds(act)))
    return _COMMON_KEYS | _KIND_KEYS.get(k or "", set())


_MD_ONLY = re.compile(r"^\s*(\d{1,2})\.\s*(\d{1,2})\.\s*$")


# 연도를 모른다고 들은 일의 대화 상태 표시(뒤에 행위 id)
YEAR_UNKNOWN = "year_unknown:"


def yearless_md(f: dict) -> str | None:
    """연도 없이 '12. 3.'처럼 월·일만 기록된 날짜면 '12월 3일'."""
    if val(f, "date_mode") != "free_text":
        return None
    m = _MD_ONLY.match(val(f, "date_text") or "")
    return f"{int(m.group(1))}월 {int(m.group(2))}일" if m else None


def needs_time(f: dict) -> bool:
    """날짜를 아는 일인데 시각(또는 '시간불상')이 기록되지 않았는지."""
    mode = val(f, "date_mode")
    has_date = (mode == "exact" and val(f, "date_exact")) or (mode == "range" and val(f, "date_start")) or (mode == "free_text" and val(f, "date_text"))
    return bool(has_date) and not rec(f, "time_text")
