"""질문마다 뽑을 칸의 정의(FieldDef·QuestionSpec·SPECS)."""
from __future__ import annotations

from dataclasses import dataclass, field

from .extract_names import RANKS


@dataclass(frozen=True)
class FieldDef:
    key: str  # LLM이 쓰는 항목 이름
    label: str  # 프롬프트에 보이는 설명
    path: str  # 경로 템플릿: {act}=대상 행위 ID, +N=새 객체
    kind: str = "text"  # text | date | enum
    choices: dict[str, tuple[str, ...]] = field(default_factory=dict)  # 값 → 원문 키워드


@dataclass(frozen=True)
class QuestionSpec:
    id: str
    fields: tuple[FieldDef, ...]
    required: tuple[str, ...] = ()  # 빠지면 챗봇이 다시 묻는 항목(key)
    follow_up: str = ""  # 빠진 항목을 다시 물을 때 문장 틀: {missing}
    examples: tuple[tuple[str, str], ...] = ()  # (사용자 문장, 기대 JSON) 소수 예시
    multi: bool = False  # 여러 객체(+1, +2…)를 한 번에 말할 수 있음


YN = {"yes": ("원함", "원합니다", "원한다", "희망", "요청", "예", "네", "있습니다", "있음"), "no": ("원하지 않", "원치 않", "희망하지 않", "요청하지 않", "아니", "없"), "unknown": ("모르", "미확인", "확인하지 못", "확인 못")}
SPECS: dict[str, QuestionSpec] = {s.id: s for s in [
    QuestionSpec("s01_subject", (
        FieldDef("name", "대상자 성명", "/subject/name"),
        FieldDef("rank", "계급(이병~병장·하사~원사·준위·소위~원수, 중령(진)·(임)중령·<임>대령 표기 포함)", "/subject/rank", "enum", {r: (r,) for r in RANKS}),
        FieldDef("unit", "소속 부대", "/subject/unit"),
        FieldDef("position", "직책", "/subject/position"),
    ), required=("name", "rank", "unit"), follow_up="{missing}도 알려주시겠어요?",
        examples=(("제3보병대대 병장 홍길동입니다.", '{"items":[{"field":"unit","entity":"","quote":"제3보병대대"},{"field":"rank","entity":"","quote":"병장"},{"field":"name","entity":"","quote":"홍길동"}]}'),)),
    QuestionSpec("s01_acts", (
        FieldDef("date", "행위 일자", "/acts/+{n}/date_exact", "date"),
        FieldDef("location", "장소", "/acts/+{n}/location"),
        FieldDef("content", "무엇을 했는지(행위 내용)", "/acts/+{n}/content"),
        FieldDef("title", "짧은 행위명", "/acts/+{n}/title"),
    ), required=("date", "content"), follow_up="행위의 {missing}을(를) 알려주시겠어요? 모르면 ‘모름’이라고 답해 주세요.", multi=True,
        examples=(("2025년 3월 10일 부대 내 PX에서 노트북을 무단 사용했습니다.", '{"items":[{"field":"date","entity":"1","quote":"2025년 3월 10일"},{"field":"location","entity":"1","quote":"부대 내 PX"},{"field":"content","entity":"1","quote":"노트북을 무단 사용했습니다"}]}'),)),
    # 혐의사실 기재례 빈칸(대안 B): 처음 말한 행위 문장에서 부위·도구·농도를 원문 구절 그대로 고른다(문장은 규칙이 만든다).
    QuestionSpec("s01_act_detail", (
        FieldDef("target", "행위를 당한 사람(예: 후임병 이서현, 피해자 A)", "/acts/+1/target"),  # 규칙이 못 찾은 상대방만 반영(2026-12-04)
        FieldDef("body_part", "때리거나 맞은 신체 부위(예: 왼쪽 뺨)", "/acts/+1/body_part"),
        FieldDef("means", "사용한 도구·차량·기기(예: 주먹, 승용차, 개인 휴대폰)", "/acts/+1/means"),
        FieldDef("bac", "혈중알코올농도 숫자(예: 0.08)", "/acts/+1/bac"),
    ), examples=(("후임의 왼쪽 뺨을 손바닥으로 두 번 때렸어요.", '{"items":[{"field":"target","entity":"","quote":"후임"},{"field":"body_part","entity":"","quote":"왼쪽 뺨"},{"field":"means","entity":"","quote":"손바닥"}]}'),
                 ("술 마시고 승용차를 운전했는데 혈중알코올농도가 0.08%였어요.", '{"items":[{"field":"means","entity":"","quote":"승용차"},{"field":"bac","entity":"","quote":"0.08"}]}'))),
    QuestionSpec("s01_notice", (
        FieldDef("kind", "통보 구분", "/case/notice_kind", "enum", {"감사원": ("감사원",), "수사기관": ("수사", "군사경찰", "헌병", "검찰", "경찰"), "기타": ("기타",)}),
        FieldDef("agency", "통보기관 이름", "/case/notice_agency"),
        FieldDef("date", "통보일자", "/case/notice_date", "date"),
        FieldDef("case_no", "사건번호", "/case/notice_case_no"),
        FieldDef("decision", "징계 절차 진행 여부", "/case/proceed_decision", "enum", {"not_proceed": ("진행하지 않", "중지", "보류"), "proceed": ("진행합니다", "진행하기로", "계속 진행")}),
    ), required=("agency", "date"), follow_up="통보의 {missing}도 알려주시겠어요?",
        examples=(("11월 20일에 군사경찰대에서 수사 개시 통보를 받았고 사건번호는 2026-123입니다.", '{"items":[{"field":"agency","entity":"","quote":"군사경찰대"},{"field":"case_no","entity":"","quote":"2026-123"}]}'),)),
    QuestionSpec("s02_narrative", (FieldDef("narrative", "확인하려는 내용", "/acts/{act}/narrative"),)),
    QuestionSpec("s02_parties", (
        FieldDef("alias", "사람 표기(예: 목격자 B)", "/parties/+{n}/alias"),
        FieldDef("relation", "사건과의 관계", "/parties/+{n}/relation", "enum", {"피해자": ("피해자", "피해를"), "목격자": ("목격자", "목격", "봤", "보았"), "기타": ("기타", "동료", "관계자")}),
        FieldDef("known", "그 사람이 알고 있는 내용", "/parties/+{n}/known_context"),
    ), required=("alias", "relation"), follow_up="그 사람을 어떻게 표기할지(예: 목격자 B)와 사건과의 관계를 알려주시겠어요?", multi=True,
        examples=(("당시 목격자 B가 옆에 있었고, 피해자 A는 후임입니다.", '{"items":[{"field":"alias","entity":"1","quote":"목격자 B"},{"field":"alias","entity":"2","quote":"피해자 A"},{"field":"known","entity":"1","quote":"옆에 있었고"}]}'),)),
    QuestionSpec("s03_prefs", (
        FieldDef("statement", "피해사실 진술 의사", "/parties/{victim}/statement_intent", "enum", YN),
        FieldDef("schedule", "위원회 일정 안내 희망", "/parties/{victim}/schedule_notice", "enum", YN),
        FieldDef("result", "결과 통보 요청", "/parties/{victim}/result_notice", "enum", YN),
    )),
    # 질문이 '명칭만' 묻는다. 종류 필드를 두면 모델이 명칭을 종류로 잘못 넣는 경우가 실측됨(평가 세트).
    QuestionSpec("s03_materials", (FieldDef("name", "자료 명칭", "/materials/+{n}/name"),), multi=True),
    QuestionSpec("s03_awards", (FieldDef("status", "상벌유무", "/case/award_status", "enum", {"none": ("없",), "exists": ("있", "받았", "표창", "징계받")}),)),
    QuestionSpec("s03_notes", (FieldDef("notes", "추가 확인할 내용", "/case/final_notes"),)),
    QuestionSpec("s04_change", (FieldDef("change", "혐의사실 변경 여부", "/case/allegation_change", "enum", {"none": ("변경 없", "없습니다", "없어요", "그대로"), "changed": ("변경", "추가", "제외", "수정")}),)),
    QuestionSpec("s04_opinion", (FieldDef("opinion", "조사 의견", "/case/investigation_opinion"),)),
    QuestionSpec("s04_schedule", (FieldDef("schedule", "일정 현황", "/case/schedule_note"), FieldDef("leave", "휴가 현황", "/case/leave_note"))),
    QuestionSpec("s04_decision", (
        FieldDef("decision", "의결요구 여부", "/case/referral_decision", "enum", {"not_required": ("불필요", "불요구", "요구하지 않"), "request": ("요구", "진행")}),
        FieldDef("reason", "의결불요구 사유", "/case/not_required_reason"),
    )),
]}
DISP = {d: (d,) for d in ("파면", "해임", "강등", "정직", "군기교육", "감봉", "휴가단축", "근신", "견책", "불문")}
DELIV = {"undeliverable": ("교부불능", "교부하지 못", "전달하지 못", "받지 않"), "not_yet": ("아직", "교부 전"),
         "delivered": ("교부했", "교부함", "전달했", "받았", "수령했", "줬", "주었")}
# 문장 전체가 곧 답인 질문(메모·의견 등). 규칙으로 처리하고 LLM을 부르지 않는다.
WHOLE_TEXT = {"s02_narrative": "narrative", "s03_notes": "notes", "s04_opinion": "opinion", "s05_special": "special"}


def resolve_path(fd: FieldDef, entity: str, context: dict) -> str | None:
    p = fd.path
    if "{n}" in p:
        n = entity if entity and entity.isdigit() else "1"
        p = p.replace("+{n}", "+" + n)
    if "{act}" in p:
        act = context.get("target_act")
        if not act:
            return None
        p = p.replace("{act}", act)
    if "{victim}" in p:
        v = context.get("target_victim")
        if not v:
            return None
        p = p.replace("{victim}", v)
    return p
