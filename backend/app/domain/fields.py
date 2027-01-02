"""허용된 사건 필드 경로 카탈로그 (PRD §6.2, §8.3).

JSON Patch 임의 경로를 노출하지 않는다. 경로·타입·길이·선택지·지식 상태를 서버에서 검증한다.
경로 형식: /subject/<key>, /case/<key>, /<collection>/<uuid>/<key>
반복 객체(collection)는 case_entities에 ID·순서를 두고 속성은 case_facts에 둔다.
각 필드는 소속 단계(step)를 가진다 — 그 항목을 대화에서 실제로 묻는 단계(2026-12-06 사용자 요청). 지난 단계의 필드를 고치면
그 단계를 '재검토 필요'로 표시한다(§6.5). 예외로 넘긴 단계의 빈 칸을 나중에 채우는 것은 보완이라 표시하지 않는다(cases._mark_steps_review).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Any

from .errors import ApiError
from .util import is_uuid
from .util import ISO_DAY_TIME

KNOWLEDGE_STATES = ("known", "explicitly_none", "not_applicable", "unknown")
DATE_MODES = ("exact", "range", "free_text", "unknown")
YES_NO = ("yes", "no", "unknown")

# 경로의 컬렉션 이름 → case_entities.kind
COLLECTIONS = {"acts": "act", "parties": "related_party", "materials": "material", "awards": "award",
               "members": "member", "votes": "vote"}
# 항목 소속 단계 = 그 항목을 실제로 묻는 단계(2026-12-06 사용자 요청). 위원은 5단계에서 위원 수·성별·제척을 묻는다(의결기록 분리).
KIND_STEP = {"act": 1, "related_party": 2, "material": 3, "award": 3, "member": 5, "vote": 6}

# 군인사법 제57조제2항(병) 징계처분 구분. 경중 순서 적용은 법무 검토 전(vote 계산은 참고용).
# 무거운 순(군인사법 제57조: 장교·준사관·부사관 ① 파면·해임·강등·정직·감봉·근신·견책, 병 ② 강등·군기교육·감봉·휴가단축·근신·견책).
# 간부 처분(파면·해임·정직)이 빠져 '정직 1월 1표'가 표결에서 빠지던 오류(2026-12-06 사용자 점검). 정직과 군기교육은 한 사건에 함께 나오지 않는다.
DISPOSITIONS = ("파면", "해임", "강등", "정직", "군기교육", "감봉", "휴가단축", "근신", "견책", "불문", "징계하지 않음")
DELIVERY = ("delivered", "not_yet", "undeliverable")


# 값의 종류(대화에서 받는 값의 모양). 모양 검사(dialogue/place.why_not)와 AI 자리 고르기가 이 표를 읽는다.
# 'free'는 모양 검사를 하지 않는 글 칸 — 빠뜨린 것이 아니라 검사하지 않는다는 뜻이다(5~10단계 사건 글 칸은 반드시 밝힘, 시험이 확인).
KINDS = ("committee", "authority", "place", "short", "text", "date", "datetime", "delivery", "free")


@dataclass(frozen=True)
class FieldSpec:
    scope: str  # subject | case | act | related_party | material | award
    key: str
    label: str
    type: str  # text | date | datetime | int | enum | id_list | questions
    step: int
    max_length: int = 200
    choices: tuple[str, ...] = ()
    kind: str = ""  # 값의 종류(KINDS)
    talk: str = ""  # 대화·AI 지시문에 쓰는 칸 이름(label은 화면·문서의 항목 이름 — 둘이 달라도 그대로 둔다)


def _f(*a, **k) -> FieldSpec:
    return FieldSpec(*a, **k)


# 별지 제2호서식 확인서의 비위유형(상훈감경 제외대상) 체크 항목. 순서는 서식의 행 순서.
# 비위유형(상훈감경 제외대상) 값과 화면·알림에 쓰는 이름
VIOLATION_LABELS = {
    "s56_1": "징계부가금 대상(제56조의2제1항제1호)", "s56_2": "징계부가금 대상(제56조의2제1항제2호)", "sexual_violence": "성폭력",
    "harassment": "성희롱", "drunk_driving": "음주운전", "property_registration": "재산등록", "neglect": "직무태만",
    "abuse_of_power": "갑질", "coverup": "은폐", "hiring": "채용비리", "solicitation": "부정청탁", "secret_misuse": "비밀 이용"}
VIOLATION_TYPES = tuple(VIOLATION_LABELS)

FIELDS: dict[str, FieldSpec] = {
    f.scope + "/" + f.key: f
    for f in [
        # S01
        _f("subject", "name", "성명", "text", 1, 50),
        _f("subject", "rank", "계급", "text", 1, 20),
        _f("subject", "unit", "소속", "text", 1, 100),
        _f("case", "official_number", "공식 징계번호", "text", 1, 50),
        _f("case", "numbering_authority", "번호 부여기관", "text", 1, 100),
        _f("case", "investigation_notice", "수사·감사 관련 통보", "text", 1, 2000),
        # 훈령 제23조·별지 제5호의2: 통보기관·통보일자·사건번호, 절차 진행 여부 결정
        _f("case", "notice_kind", "통보 구분", "enum", 1, choices=("수사기관", "감사원", "기타")),
        _f("case", "notice_agency", "통보기관", "text", 1, 100),
        _f("case", "notice_date", "통보일자", "date", 1),
        _f("case", "notice_case_no", "사건번호", "text", 1, 100),
        _f("case", "proceed_decision", "징계절차 진행 여부", "enum", 1, choices=("proceed", "not_proceed")),
        _f("subject", "position", "직책", "text", 1, 50),
        _f("subject", "service_number", "군번", "text", 1, 30),
        _f("act", "title", "행위명", "text", 1, 100),
        _f("act", "charge_name", "징계 건명 후보", "text", 1, 100),
        _f("act", "content", "행위 내용", "text", 1, 4000),
        _f("act", "location", "장소", "text", 1, 200),
        _f("act", "date_mode", "일자 모드", "enum", 1, choices=DATE_MODES),
        _f("act", "date_exact", "행위일", "date", 1),
        _f("act", "date_start", "시작일", "date", 1),
        _f("act", "date_end", "종료일", "date", 1),
        _f("act", "date_text", "날짜 원문", "text", 1, 200),
        # 행위 사실 요소(재설계): 화면 입력란이 아니라 챗봇이 대화로 되물어 채우는 내부 자리. 기재례 문장을 엮는 재료.
        _f("act", "time_text", "시간", "text", 1, 50),
        _f("act", "target", "상대방", "text", 1, 100),
        _f("act", "specific", "실제 말·행동", "text", 1, 2000),
        _f("act", "circumstance", "경위·이유", "text", 1, 500),
        _f("act", "count_text", "횟수·기간", "text", 1, 100),
        _f("act", "on_duty", "당시 근무·직무", "text", 1, 200),
        _f("act", "result", "결과·피해", "text", 1, 500),
        _f("act", "means", "수단·물건", "text", 1, 200),
        _f("act", "body_part", "신체 부위", "text", 1, 100),          # 폭행 기재례: '피해자의 왼쪽 뺨을'
        _f("act", "bac", "혈중알코올농도", "text", 1, 20),            # 음주운전 기재례: '혈중알코올농도 0.080%의'
        _f("act", "act_sentence", "의무위반행위 문장", "text", 1, 2000),
        _f("act", "sentence_from", "직접 고친 문장의 기준", "text", 1, 2000),     # act_sentence가 사건 정보와 맞았던 때의 프로그램 문장(dialogue/directedit)
        _f("act", "polished", "AI가 다듬은 행위 문장", "text", 1, 2000),          # dialogue/polish: 검사를 통과한 글만(2026-12-09)
        _f("act", "polished_from", "다듬기 전 행위 문장", "text", 1, 2000),       # 이 문장이 지금 규칙 문장과 같을 때만 다듬은 글을 쓴다
        _f("act", "kind_ai", "AI가 본 비위 유형", "text", 1, 100),       # dialogue/kinds: 규칙이 유형을 못 찾을 때만, 질문 고르기에만 씀('-'는 '해당 없음')
        _f("act", "kind_ai_from", "유형을 판정한 행위 글", "text", 1, 2000),  # 이 글이 지금 행위 글과 같을 때만 kind_ai를 쓴다
        _f("act", "leave_from", "이탈 시작 시간", "text", 1, 20),     # 근무지 이탈: '14:00경부터'
        _f("act", "leave_to", "이탈 종료 시간", "text", 1, 20),
        _f("act", "late_arrival", "늦은 출근·복귀", "text", 1, 10),     # 근무지 이탈(지각): '출근'·'복귀'(사용자 의견 2026-12-02)
        _f("act", "distance", "음주상태 이동 거리", "text", 1, 200),   # 음주운전: '약 3km'
        _f("act", "classified", "군사자료·군사비밀", "text", 1, 200),  # 보안위규
        _f("act", "amount", "도박 금액", "text", 1, 100),             # 도박
        _f("act", "document", "문서명", "text", 1, 200),              # 공문서 위·변조
        _f("act", "used_for", "문서 사용(행사)", "text", 1, 300),
        _f("act", "doc_author", "문서 작성권자", "text", 1, 100),          # 위조
        _f("act", "doc_permission", "작성권자 허락 여부", "text", 1, 100),
        _f("act", "before_text", "변조 전 내용", "text", 1, 300),          # 변조
        _f("act", "after_text", "변조 후 내용", "text", 1, 300),  # 사용자가 말로 직접 고친 행위 문장(있으면 이 문장을 그대로 씀)
        # S02 — 행위별 확인 내용, 관련자(비식별 표기)
        _f("act", "narrative", "확인하려는 내용", "text", 2, 2000),
        _f("act", "issue_notes", "쟁점 메모", "text", 2, 2000),
        _f("related_party", "relation", "사건과의 관계", "enum", 2, choices=("피해자", "목격자", "기타")),
        _f("related_party", "alias", "표기", "text", 2, 30),
        _f("related_party", "linked_act_ids", "연결 행위", "id_list", 2),
        _f("related_party", "known_context", "알고 있는 내용", "text", 2, 1000),
        # S03 — 질문 채택, 피해자 의사, 자료 목록, 상벌유무, 마지막 확인사항
        _f("related_party", "questions", "질문 선택", "questions", 3),
        _f("related_party", "statement_intent", "피해사실 진술 의사", "enum", 3, choices=YES_NO),
        _f("related_party", "schedule_notice", "위원회 일정 안내 희망", "enum", 3, choices=YES_NO),
        _f("related_party", "result_notice", "결과 통보 요청", "enum", 3, choices=YES_NO),
        # 훈령 제27조① 피해자 진술권 고지와 개최일시 안내 신청 기록(2026-12-05 사용자 요청: 5단계 일정 안내 때 확인)
        _f("related_party", "rights_notified", "진술권(개최일시 안내 신청) 고지", "enum", 3, choices=YES_NO),
        _f("related_party", "schedule_request_date", "개최일시 안내 신청일", "date", 3),
        _f("related_party", "schedule_request_method", "개최일시 안내 신청 방법", "text", 3, 200),
        _f("material", "name", "자료 명칭", "text", 3, 100),
        _f("material", "kind", "자료 종류", "text", 3, 50),
        _f("material", "description", "간단한 설명", "text", 3, 500),
        _f("material", "made_date", "작성일", "date", 3),
        _f("case", "award_status", "상벌유무", "enum", 3, choices=("unknown", "none", "exists")),
        _f("award", "award_type", "구분", "enum", 3, choices=("상", "벌")),
        _f("award", "award_date", "일자", "date", 3),
        _f("award", "content", "내용", "text", 3, 500),
        _f("case", "final_notes", "마지막 확인사항", "text", 3, 2000),
        # S04 — 사실 변경 여부, 조사 의견, 일정·휴가(선택), 의결요구 검토
        _f("case", "allegation_change", "혐의사실 변경 여부", "enum", 4, choices=("none", "changed")),
        _f("case", "investigation_opinion", "조사 의견", "text", 4, 4000),
        _f("case", "schedule_note", "일정 현황(선택)", "text", 4, 1000),
        _f("case", "leave_note", "휴가 현황(선택)", "text", 4, 1000),
        # 2026-12-03 사용자 점검: '집행 여건(휴가 관련)'을 확인해 이상 유무를 표시할 항목(ok: 지장 없음, issue: 확인할 사정 있음)
        _f("case", "execution_check", "집행 여건 확인", "enum", 4, choices=("ok", "issue")),
        _f("case", "referral_decision", "건의", "enum", 4, choices=("request", "not_required")),
        _f("case", "not_required_reason", "의결불요구 사유", "text", 4, 2000, kind="text"),
        # 재설계(2026-11-30): 공식 서식 칸을 채우기 위한 항목 — 별지 제2호 확인서·제4호 경고장·제5호 중지결정서
        _f("subject", "unit_at_act", "비위 당시 소속", "text", 1, 100),
        _f("subject", "rank_at_act", "비위 당시 계급", "text", 1, 20),
        _f("case", "stop_reason", "절차 중지 사유", "text", 1, 1000),
        _f("case", "stop_decision_date", "절차 중지 결정일", "date", 1),
        _f("case", "conduct", "혐의자의 평소 행실", "text", 3, 2000),
        _f("case", "mitigation", "그 밖의 정상 참작 사유", "text", 3, 2000),
        _f("case", "violation_types", "비위유형(상훈감경 제외대상) 해당 항목", "choice_list", 4, choices=VIOLATION_TYPES),
        _f("case", "criminal_status", "형사처벌 및 변상책임 이행 상황", "text", 4, 1000),
        _f("case", "warning_planned", "서면경고(경고장) 건의", "enum", 4, choices=("yes", "no")),
        # 징계권자의 최종 결정(2026-12-13 사용자 결정): 이 값이 있을 때만 단계가 바뀐다(domain/route.py). 불요구를 건의했을 때만 묻는다.
        _f("case", "authority_referral", "징계권자 결정(의결요구 여부)", "enum", 4, choices=("request", "not_required", "warning")),
        _f("case", "subject_duty", "징계혐의자의 임무", "text", 8, 1000, kind="free"),
        _f("case", "future_attitude", "앞으로의 근무자세", "text", 8, 1000, kind="free"),
        _f("case", "writer_override", "작성자(소속|직책|계급|성명)", "text", 4, 200),
        # 우측 문서 초안에서 사용자가 직접 고친 칸 값(2026-12-03 사용자 요청): {"문서 번호": {"칸 키": "값"}} JSON 문자열
        _f("case", "doc_overrides", "문서 초안에서 직접 고친 내용", "text", 1, 60000),
        # S04 — 징계혐의사실 문안(기재례 구조: 직책·의무·의무위반행위·결론). 의무 근거는 사용자 입력만 쓴다.
        _f("subject", "position_at_act", "비위 당시 직책", "text", 1, 50),  # 1단계 비위 당시 소속·직책 질문(2026-12-06 단계 정리)
        _f("case", "allegation_position", "혐의사실 직책 문장", "text", 4, 1000),
        _f("act", "charge_category", "비위 유형", "text", 2, 100),  # 징계건명: 2단계에서 묻는다(2026-12-05 순서 변경, 2026-12-06 단계 정리)
        _f("act", "duty_basis", "의무 근거", "text", 2, 2000),  # 의무 조항: 2단계, 징계건명 앞
        # 같은 징계건명의 사실을 한 항으로 묶었는지(2026-12-14 사용자 요청: 2단계 마지막에 정리, '취소해 주세요'로 되돌림)
        _f("case", "allegation_grouped", "같은 징계건명 사실 묶기", "enum", 2, choices=("yes", "no")),
        _f("act", "allegation_text", "징계혐의사실 문안", "text", 4, 6000),
        # S05 — 의결요구·통지 (PRD §4.6). 실제 받은 일시는 사용자 입력이며 증빙 업로드 없음.
        _f("case", "authority_title", "징계권자(직위)", "text", 5, 100, kind="authority", talk="징계권자 직위"),
        _f("case", "committee_name", "관할 징계위원회", "text", 5, 100, kind="committee", talk="위원회 이름"),
        _f("case", "referral_date", "의결요구일", "date", 5, kind="date", talk="의결요구일"),
        _f("case", "hearing_datetime", "위원회 개최 예정 일시", "datetime", 5, kind="datetime", talk="위원회 개최 일시"),
        _f("case", "hearing_place", "개최 장소", "text", 5, 200, kind="place", talk="위원회 장소"),
        _f("case", "hearing_directions", "찾아오는 방법", "text", 5, 1000, kind="text", talk="찾아오는 방법"),
        _f("case", "surcharge_applicable", "징계부가금 부과 대상 여부", "enum", 2, choices=YES_NO),  # 2단계 건명을 정한 뒤 자동 판단(engine._auto_surcharge)
        _f("case", "notice_doc_status", "고지서 교부 상태", "enum", 5, choices=DELIVERY),
        _f("case", "notice_received_at", "고지서 실제 받은 일시", "datetime", 5, kind="delivery", talk="고지서 전달 일시"),
        _f("case", "attend_doc_status", "출석통지서 교부 상태", "enum", 5, choices=DELIVERY),
        _f("case", "attend_received_at", "출석통지서 실제 받은 일시", "datetime", 5, kind="delivery", talk="출석통지서 전달 일시"),
        _f("case", "victim_notice_at", "피해자 개최일시 안내 일시", "datetime", 5, kind="datetime", talk="피해자 개최일시 안내 일시"),  # 기한·확인사항 표(2026-12-05 사용자 요청)
        _f("case", "notice_special", "통지 관련 특별한 사정", "text", 5, 2000, kind="free"),
        _f("case", "ballot_members", "투표용지 위원 수", "int", 5),
        _f("case", "ballot_spare", "투표용지 여분", "int", 5),
        # 위원(5단계): 위원 수·성별·제척·기피·회피는 5단계 '징계등 의결기록' 작성 때 묻는다(2026-12-06). 불참은 위원회 때 위원장이 적는다.
        _f("member", "role", "역할", "enum", 5, choices=("위원장", "위원")),
        _f("member", "position", "직위", "text", 5, 50),
        _f("member", "rank", "계급(직급)", "text", 5, 20),
        _f("member", "member_type", "신분", "enum", 5, choices=("장교", "준사관", "부사관", "군무원", "민간위원", "기타")),
        _f("member", "gender", "성별", "enum", 5, choices=("남", "여")),
        _f("member", "attendance", "출석", "enum", 6, choices=("출석", "불참")),  # 출석은 위원회 당일 확정(6단계 표결 인원 확인)
        _f("member", "recusal", "제척·기피·회피", "enum", 5, choices=("해당 없음", "제척", "기피", "회피", "확인 필요")),
        # S06 — 위원회 심의 (§4.7). 위원회 기록은 사용자 입력이며 프로그램이 도출하지 않는다.
        _f("case", "hearing_held_at", "실제 개최 일시", "datetime", 6, kind="datetime", talk="위원회를 연 일시"),
        _f("case", "participation", "당사자 및 본인 참여여부", "text", 6, 1000, kind="text", talk="출석·진술 상황"),
        _f("case", "fact_admission", "심의대상사실 인정여부", "text", 6, 1000, kind="text", talk="혐의사실 인정 여부"),
        _f("case", "main_qa", "주요 문답", "text", 6, 4000, kind="text", talk="주요 문답"),
        _f("case", "final_statement", "최후 진술", "text", 6, 2000, kind="text", talk="최후 진술"),
        _f("case", "deliberation", "위원회 논의", "text", 6, 2000, kind="text", talk="위원회 논의"),
        _f("vote", "disposition", "의견(처분 종류)", "enum", 6, choices=DISPOSITIONS),
        _f("vote", "period", "기간", "text", 6, 20),
        _f("vote", "count", "표 수", "int", 6),
        _f("case", "decision_disposition", "의결 결과", "enum", 6, choices=DISPOSITIONS),
        _f("case", "decision_period", "의결 기간", "text", 6, 20, kind="free"),
        # S07 — 징계권자 조치 (§4.8). 승인·적법성심사 회신은 사용자 입력만 받는다.
        _f("case", "legality_review", "적법성심사 적용", "enum", 7, choices=("applicable", "not_applicable", "unknown")),
        _f("case", "legality_requested_date", "군인권지키미 요청일", "date", 7),
        _f("case", "legality_reply", "적법성심사 회신 내용", "text", 7, 2000, kind="free"),
        _f("case", "authority_action", "징계권자 조치", "enum", 7, choices=("확인", "감경", "유예", "심사청구")),  # 유예: 징계령 제21조(2026-12-05 사용자 지정). 별지 제9호 이면 '2. 징계권자 조치'
        _f("case", "final_disposition", "징계권자 최종 조치", "enum", 7, choices=DISPOSITIONS),
        _f("case", "final_period", "최종 조치 기간", "text", 7, 20, kind="free"),
        _f("case", "reduction", "감경 여부", "enum", 7, choices=("none", "reduced")),
        _f("case", "reduction_reason", "감경 사유", "text", 7, 2000, kind="free"),
        _f("case", "approval_needed", "승인 필요 여부", "enum", 7, choices=YES_NO),
        _f("case", "approval_request_date", "승인 건의일", "date", 7),
        _f("case", "approval_reply", "승인권자 회신 내용", "text", 7, 2000, kind="free"),
        _f("case", "action_date", "징계권자 조치일", "date", 7, kind="date", talk="징계권자 조치일"),
        # 징계유예(2026-12-06 사용자 요청): 별지 제14호 '4. 유예사유', 별지 제15호 '3. 징계유예취소 사유'(훈령 제46조①②)
        _f("case", "deferral_reason", "유예 사유", "text", 7, 2000, kind="free"),
        _f("case", "deferral_cancel_reason", "징계유예 취소 사유", "text", 7, 2000, kind="free"),
        # 징계의결불요구(서면경고) 경로(2026-12-13 사용자 요청): 5단계 처분사전통지(행정절차법 제21조, 훈령 제21조④),
        # 7단계 의견 반영·철회(행정절차법 제27조·제27조의2), 8단계 경고장 수여(훈령 제21조③, 별지 제4호)
        _f("case", "prenotice_date", "처분사전통지일", "date", 5),
        _f("case", "prenotice_received_date", "처분사전통지서 도달일", "date", 5),  # 의견제출 기간은 도달한 날부터(법무 검토 2026-12-31)
        _f("case", "opinion_deadline", "의견제출기한", "date", 5),
        _f("case", "opinion_office", "의견제출처(부서·연락처)", "text", 5, 500, kind="free"),
        _f("case", "opinion_summary", "제출 의견 요지", "text", 7, 2000, kind="free"),
        _f("case", "warning_decision", "서면경고 유지·철회", "enum", 7, choices=("keep", "withdraw")),
        _f("case", "warning_decision_date", "서면경고 유지·철회 결정일", "date", 7),
        _f("case", "warning_date", "경고장 수여일", "date", 8),
        _f("case", "warning_serial", "경고장 일련번호", "text", 8, 50, kind="free"),
        # S08 — 처분서 교부 (§4.9)
        _f("case", "disposition_date", "처분일", "date", 8, kind="date", talk="처분일"),
        _f("case", "delivery_status", "처분서 교부 상태", "enum", 8, choices=DELIVERY),
        _f("case", "delivered_at", "실제 교부(수령) 일시", "datetime", 8, kind="delivery", talk="처분서 전달 일시"),
        _f("case", "undeliverable_reason", "교부불능 사유", "text", 8, 1000, kind="free"),
        # S09 — 집행 관련 문서 (§4.10). 공문용 '예정' 값이며 실제 집행 추적이 아니다.
        _f("case", "order_request_note", "인사명령 요청 메모", "text", 9, 1000, kind="free"),
        _f("case", "order_date", "명령 발령일", "date", 9, kind="date", talk="명령 발령일"),
        _f("case", "edu_planned_date", "군기교육 입소 예정일(공문용)", "date", 9),
        _f("case", "edu_place", "입소 기관(공문용)", "text", 9, 100, kind="free"),
        # S10 — 결과 정리 (§4.11)
        _f("case", "result_summary", "결과 요약", "text", 10, 2000, kind="text", talk="결과 요약"),
        _f("case", "remaining_procedures", "남은 절차", "text", 10, 1000, kind="text", talk="남은 절차"),
        _f("case", "report_date", "최종 결과보고일", "date", 10, kind="date", talk="최종 결과보고일"),
        # 수신처(§4.12): 사건별 사용자 확정값
        _f("case", "recipient_approval", "승인 건의 수신처", "text", 7, 200, kind="free"),
        _f("case", "recipient_order", "인사명령 통보 수신처", "text", 9, 200, kind="short", talk="명령 통보처"),
        _f("case", "recipient_edu", "입소 의뢰 수신처", "text", 9, 200, kind="free"),
        _f("case", "recipient_report", "결과보고 수신처", "text", 10, 200, kind="short", talk="결과보고 받는 곳"),
    ]
}

_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_PATH = re.compile(r"^/(subject|case)/([a-z_0-9]+)$|^/(" + "|".join(COLLECTIONS) + r")/(" + _UUID + r")/([a-z_0-9]+)$")


@dataclass(frozen=True)
class FieldRef:
    path: str
    scope: str
    entity_id: str
    spec: FieldSpec


def parse_path(path: str) -> FieldRef:
    m = _PATH.match(path or "")
    if not m:
        raise ApiError(400, "INVALID_FIELD_PATH", "허용되지 않은 필드입니다.", field_errors=[{"path": path}])
    if m.group(1):
        scope, key, entity = m.group(1), m.group(2), ""
    else:
        scope, entity, key = COLLECTIONS[m.group(3)], m.group(4), m.group(5)
        if not is_uuid(entity):
            raise ApiError(400, "INVALID_FIELD_PATH", "항목 ID가 올바르지 않습니다.", field_errors=[{"path": path}])
    spec = FIELDS.get(scope + "/" + key)
    if spec is None:
        raise ApiError(400, "INVALID_FIELD_PATH", "허용되지 않은 필드입니다.", field_errors=[{"path": path}])
    return FieldRef(path, scope, entity, spec)


def _err(code: str, msg: str, path: str) -> ApiError:
    return ApiError(422, code, msg, field_errors=[{"path": path}])


def _id_list(ref: FieldRef, value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > 50 or not all(isinstance(v, str) and is_uuid(v) for v in value):
        raise _err("INVALID_LIST", f"{ref.spec.label} 값이 올바르지 않습니다.", ref.path)
    return sorted(set(value))


def _choice_list(ref: FieldRef, value: Any) -> list[str]:
    """빈 목록 = 모두 해당 없음(사용자가 확인한 값)."""
    choices = ref.spec.choices
    if not isinstance(value, list) or not all(isinstance(v, str) and v in choices for v in value):
        raise _err("INVALID_LIST", f"{ref.spec.label} 값이 올바르지 않습니다.", ref.path)
    return [c for c in choices if c in value]


def _question_list(ref: FieldRef, value: Any) -> list[dict]:
    if not isinstance(value, list) or len(value) > 30:
        raise _err("INVALID_QUESTIONS", "질문 목록이 올바르지 않습니다.", ref.path)
    out = []
    for q in value:
        if (not isinstance(q, dict) or not isinstance(q.get("text"), str) or not q["text"].strip()
                or len(q["text"]) > 300 or not isinstance(q.get("adopted"), bool) or q.get("source") not in ("basic", "edited", "user")):
            raise _err("INVALID_QUESTIONS", "질문 항목 형식이 올바르지 않습니다.", ref.path)
        out.append({"text": q["text"].strip(), "adopted": q["adopted"], "source": q["source"]})
    return out


def _is_date(text: str) -> bool:
    try:
        date.fromisoformat(text)
    except ValueError:
        return False
    return len(text) == 10


def _text_shape(ref: FieldRef, value: str) -> None:
    """글 값의 종류별 모양. 맞지 않으면 오류."""
    spec = ref.spec
    if spec.type == "date" and not _is_date(value):
        raise _err("INVALID_DATE", f"{spec.label}은(는) YYYY-MM-DD 형식이어야 합니다.", ref.path)
    if spec.type == "datetime":
        if not ISO_DAY_TIME.fullmatch(value):
            raise _err("INVALID_DATETIME", f"{spec.label}은(는) YYYY-MM-DD HH:MM 형식이어야 합니다.", ref.path)
        if not _is_date(value[:10]) or int(value[11:13]) > 23 or int(value[14:16]) > 59:
            raise _err("INVALID_DATETIME", f"{spec.label}의 날짜·시각이 올바르지 않습니다.", ref.path)
    if spec.type == "int" and not re.fullmatch(r"\d{1,3}", value):
        raise _err("INVALID_NUMBER", f"{spec.label}은(는) 0~999 사이 숫자여야 합니다.", ref.path)
    if spec.type == "enum" and value not in spec.choices:
        raise _err("INVALID_CHOICE", f"{spec.label} 선택값이 올바르지 않습니다.", ref.path)


_LIST_TYPES = {"id_list": _id_list, "choice_list": _choice_list, "questions": _question_list}


def validate_value(ref: FieldRef, value: Any, knowledge_state: str) -> Any:
    if knowledge_state not in KNOWLEDGE_STATES:
        raise _err("INVALID_KNOWLEDGE_STATE", "지식 상태가 올바르지 않습니다.", ref.path)
    if knowledge_state != "known":
        if value not in (None, "", []):
            raise _err("VALUE_NOT_ALLOWED", "알 수 없음·해당 없음 상태에는 값을 넣지 않습니다.", ref.path)
        return None
    spec = ref.spec
    if spec.type in _LIST_TYPES:
        return _LIST_TYPES[spec.type](ref, value)
    if not isinstance(value, str) or not value.strip():
        raise _err("VALUE_REQUIRED", f"{spec.label} 값을 입력해 주세요.", ref.path)
    value = value.strip()
    if len(value) > spec.max_length:
        raise _err("VALUE_TOO_LONG", f"{spec.label}은(는) {spec.max_length}자 이내로 입력해 주세요.", ref.path)
    _text_shape(ref, value)
    return value


def field_labels(paths: list[str]) -> list[str]:
    """경로들의 칸 이름(label)."""
    out = []
    for p in paths:
        parts = p.strip("/").split("/")
        scope = parts[0] if len(parts) == 2 else COLLECTIONS.get(parts[0], parts[0])
        spec = FIELDS.get(f"{scope}/{parts[-1]}")
        if spec and spec.label not in out:
            out.append(spec.label)
    return out


# ---- 항목을 부르는 이름(2027-01-01): 말로 고치기(dialogue/amend)가 글자 그대로 견주어 칸을 찾는다 ----
# 이름표(label)와 대화 이름(talk)은 저절로 들어간다. 여기에는 문서·실무에서 같은 칸을 달리 부르는 이름만 적는다.
GENERIC_PLACE = frozenset({"장소"})                      # 어느 장소·일시인지 이름만으로는 가릴 수 없는 말
GENERIC_WHEN = frozenset({"일시", "일자", "날짜", "시간", "시각"})
GENERIC_WHY = frozenset({"이유", "사유", "까닭"})  # 비위 동기인지, 건의·유예의 사유인지는 이름만으로 가릴 수 없다
REASONS = ("act/circumstance", "case/not_required_reason", "case/deferral_reason")  # '이유는 …'이 가리킬 수 있는, 대화로 받는 칸
_WHEN_WORDS = ("일시", "일자", "날짜", "시간", "시각")


def _mix(heads: tuple[str, ...], tails: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(h + t for h in heads for t in tails)


_GIVEN = _mix(("전달", "교부", "수령", "도달"), ("일", *_WHEN_WORDS))
_CALLED: dict[str, tuple[str, ...]] = {
    "subject/name": ("이름", "성명"),
    "subject/rank": ("계급",), "subject/unit": ("소속", "소속부대"), "subject/position": ("직책", "보직"), "subject/service_number": ("군번",),
    "subject/unit_at_act": ("당시소속", "혐의당시소속"), "subject/rank_at_act": ("당시계급", "혐의당시계급"),
    "subject/position_at_act": ("당시직책", "혐의당시직책"),
    "act/when": (*_mix(("비위", "행위", "사건", "혐의", "위반", "발생", "비위행위"), _WHEN_WORDS), "비위일", "행위일"),
    "act/location": _mix(("비위", "행위", "사건", "혐의", "위반", "발생", "비위행위"), ("장소",)),
    "act/target": ("상대방",),
    "act/circumstance": ("경위", "동기", "비위동기", "비위경위"),
    "act/charge_category": ("징계건명", "건명"),
    "case/official_number": ("징계번호",),
    "case/committee_name": ("징계위원회", "관할위원회", "관할징계위원회", "위원회이름", "징계위원회이름", "위원회명", "징계위원회명"),
    "case/authority_title": ("징계권자",),
    "case/referral_date": ("의결요구일자", "의결요구날짜", "징계의결요구일", "요구일"),
    "case/hearing_datetime": (*_mix(("위원회", "징계위원회", "개최", "위원회개최", "징계위원회개최", "개최예정", "위원회개최예정", "심의"), _WHEN_WORDS),
                              "개최일", "위원회개최일", "징계위원회개최일", "개최예정일", "위원회개최예정일", "심의일"),
    "case/hearing_place": _mix(("위원회", "징계위원회", "개최", "위원회개최", "징계위원회개최", "출석", "심의", "회의"), ("장소",)),
    "case/hearing_directions": ("찾아오는길", "오시는길"),
    "case/notice_received_at": _mix(("고지서", "징계의결요구고지서"), _GIVEN),
    "case/attend_received_at": _mix(("출석통지서",), _GIVEN),
    "case/hearing_held_at": (*_mix(("실제개최", "실제위원회개최"), ("일", *_WHEN_WORDS)),),
    "case/decision_disposition": ("의결결과", "의결처분"),
    "case/final_disposition": ("최종처분",),
    "case/action_date": ("조치일", "조치일자", "징계권자조치일자"),
    "case/disposition_date": ("처분일자", "처분날짜", "징계처분일"),
    "case/delivered_at": _mix(("처분서", "징계처분서"), _GIVEN),
    "case/recipient_order": ("인사명령통보처", "통보처", "인사명령통보수신처"),
    "case/order_date": ("발령일", "명령발령일자", "인사명령발령일"),
    "case/edu_planned_date": ("입소예정일", "입소일", "입교일", "군기교육입소일", "군기교육입소예정일"),
    "case/edu_place": ("입소기관",),
    "case/recipient_report": ("결과보고처", "결과보고받는곳", "보고처"),
    "case/report_date": ("결과보고일", "최종결과보고일자"),
    "member/count": ("위원수", "위원회위원수", "징계위원수", "위원인원"),
}
_AUTO_STEPS = 5  # 이 단계부터의 사건 칸은 이름표를 그대로 쓴다(앞 단계 칸은 위 표에 적은 것만 — 대화가 따로 읽는 칸이 많다)
_CALLED_INDEX: dict[str, tuple[str, ...]] = {}


def called() -> dict[str, tuple[str, ...]]:
    """붙여 쓴 이름 → 칸('case/hearing_place')들. 같은 이름이 둘 이상의 칸을 가리키면 함께 적는다(짐작하지 않고 묻게)."""
    if not _CALLED_INDEX:
        idx: dict[str, list[str]] = {}
        autos = [f"{s.scope}/{s.key}" for s in FIELDS.values()
                 if s.scope == "case" and s.step >= _AUTO_STEPS and s.type in ("text", "date", "datetime") and s.key != "doc_overrides"]
        for t in dict.fromkeys([*_CALLED, *autos]):
            s = FIELDS.get(t)
            own = (re.sub(r"\(.*?\)", "", x) for x in ((s.label, s.talk) if s and s.scope == "case" else ()) if x)
            for n in {re.sub(r"\s+", "", x) for x in (*own, *_CALLED.get(t, ()))} - GENERIC_PLACE - GENERIC_WHEN:
                idx.setdefault(n, []).append(t)
        _CALLED_INDEX.update({n: tuple(ts) for n, ts in idx.items()})
    return _CALLED_INDEX


def names_of(t: str) -> list[str]:
    """그 칸을 부르는 이름들."""
    return [n for n, ts in called().items() if t in ts]


def named() -> set[str]:
    """이름으로 부를 수 있는 칸들."""
    return {t for ts in called().values() for t in ts}
