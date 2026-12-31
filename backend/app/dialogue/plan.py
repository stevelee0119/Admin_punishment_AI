"""질문 계획: 사건 정보를 보고 '다음에 물을 것' 하나를 정한다(대본 3차안 §4~§7 순서, 빈 칸만, 한 번에 하나).

- 값이 이미 기록된 칸(known·explicitly_none·unknown)은 다시 묻지 않는다. 대화 상태(state)의 skipped·flags도 본다.
- 행위마다 기재례 수준의 사실 요소를 빠짐없이 묻는다. 상대방·경위·횟수는 상대가 있는 행위(말·폭행·괴롭힘 등)에서만 묻는다.
"""
from __future__ import annotations

import re

from dataclasses import dataclass

from ..domain import route
from ..domain.util import known
from . import charges as CH
from . import concrete
from . import copy as C

TARGET_KINDS = ("speech", "violence", "threat", "abuse", "sexual")


@dataclass
class Question:
    slot: str
    text: str
    why: str | None = None
    act_id: str | None = None


def _cell(d: dict, k: str) -> dict:
    return d.get(k) or {}


def rec(d: dict, k: str) -> bool:
    return bool(_cell(d, k))


def val(d: dict, k: str):
    return known(_cell(d, k))


def act_kind(act: dict) -> str | None:
    f = act["fields"]
    return concrete.category(val(f, "content") or val(f, "title") or "")


def needs_target(act: dict) -> bool:
    f = act["fields"]
    k = act_kind(act) or concrete.kind(val(f, "content") or val(f, "specific") or val(f, "title") or "")
    return k in TARGET_KINDS or bool(val(act["fields"], "target"))


# 대화 칸(slot) → 옛 안내 항목 id. 표 하나(2026-12-05 점검: engine·plan에 따로 있어 어긋났음).
# 이 표는 질문과 함께 보이는 단계 유의사항과 '못 알아들었어요' 전 AI 추출 틀을 고른다.
SLOT_GUIDE = {"subject": "s01_subject", "when": "s01_acts", "notice": "s01_notice",
              "charge": "s02_narrative", "victim_prefs": "s03_prefs",
              "decision": "s04_decision", "execution": "s04_schedule",
              "committee": "s05_hearing", "hearing": "s05_hearing", "notice_delivery": "s05_delivery", "attend_delivery": "s05_delivery",
              "notice_special": "s05_delivery", "members": "s06_members", "gender": "s06_gender", "vote": "s06_vote",
              "decision_result": "s06_vote", "record": "s06_record", "legality": "s07_legality", "final": "s07_final",
              "approval": "s07_approval", "approval_reply": "s07_approval", "delivery": "s08_delivery", "victim_result": "s08_victim",
              "order": "s09_order", "edu": "s09_edu", "result_summary": "s10_result"}
# 질문 이유(WHY) 문장만 고르는 칸. 위 표에 넣으면 유의사항이 앞 질문으로 당겨지거나(행위 질문에 시효 안내)
# 자기 해석 규칙이 있는 칸에 AI 추출이 붙으므로 따로 둔다. '특별한 사정'의 유의사항(수령 거부 안내)은 교부 항목과 함께,
# 이유 문장은 s05_special('통지 기간에 문제가 있을 때 그 사정을 기록')을 쓴다.
WHY_ID = {"acts": "s01_acts", "victim_request": "s03_prefs", "materials": "s03_materials", "change": "s04_change",
          "duty": "s04_allegation", "notice_special": "s05_special"}


def _why(slot: str) -> str | None:
    from ..services.procedure import WHY  # noqa: PLC0415
    legacy = SLOT_GUIDE
    extra = {"specific": "혐의사실에는 ‘폭언’ 같은 평가 대신 실제로 한 말·행동이 들어가야 해요.",
             "at_act": "확인서의 ‘혐의 당시’ 칸과 혐의사실 첫 문장에 들어가요.",
             "service_number": "확인서·조사결과 보고의 계급(군번)란에 들어가요.",
             "violation": "확인서의 비위유형·형사처벌 칸에 들어가요.",
             "charge": "조사결과 보고의 징계건명과 혐의사실 결론 문장에 들어가요.",
             "deferral_reason": "징계유예 통지서(별지 제14호) ‘4. 유예사유’에 들어가요.",
             "more_acts": "더 말씀하신 일은 징계혐의사실의 다음 항으로 들어가고, 앞의 일과 같은 확인 질문을 거쳐요.",
             "number": "사건 목록의 사건 이름과 조사결과 보고(별지 제1호) 등 서식의 징계번호 칸에 들어가요.",
             "prenotice_date": "처분사전통지서(행정절차법 시행규칙 별지 제8호서식)의 시행일에 써요.",
             "prenotice_received": "의견제출 기간(10일 이상)은 통지서가 도달한 날부터 세요(행정절차법 제15조·제21조제3항).",
             "opinion_deadline": "처분사전통지서 ‘제출기한’에 들어가요. 의견제출에 필요한 기간을 10일 이상으로 고려해 정해요(행정절차법 제21조제3항).",
             "opinion_office": "처분사전통지서 ‘의견제출 - 제출처’에 들어가요.",
             "opinion": "징계권자가 경고장을 줄지 정할 때 고려해요(행정절차법 제27조의2제1항).",
             "warning_decision": "유지하면 8단계에서 경고장을 작성하고, 철회하면 경고장 없이 종결(보관)해요.",
             "subject_duty": "경고장 ③란(징계혐의자의 임무)에 들어가요.",
             "future_attitude": "경고장 ⑦란(앞으로의 근무자세)에 들어가요.",
             "authority_referral": "징계권자가 최종 결정해야 다음 단계가 정해져요. 불요구면 10단계 결과 정리로, 서면경고면 위원회 없이 사전통지·경고장 순서로 바뀌어요.",
             "warning_date": "경고장의 날짜와 ①란 일련번호에 들어가요. 일련번호는 연도마다 수여일 순서로 매겨요(훈령 제21조제3항).",
             "decision": "조사결과 보고의 ‘건의’란에 들어가요. ‘징계권자의 조치’란은 징계권자가 출력본에 직접 적도록 비워 둬요."}
    return extra.get(slot) or WHY.get(WHY_ID.get(slot) or legacy.get(slot, ""))


def _q(slot: str, text: str | None = None, act: dict | None = None, prefix: str = "") -> Question:
    return Question(slot, prefix + (text or C.ASK[slot]), _why(slot), act["id"] if act else None)


from ..domain import ranks as _ranks  # noqa: E402  계급 목록 하나(군인사법 제3조, 진·임 표기 포함)
_CIVIL_TITLES = ("주무관", "사무관", "서기관", "군무원")
_TITLES = _ranks.ALL + _CIVIL_TITLES
_TITLE_ALT = _ranks.BARE + "|" + "|".join(_CIVIL_TITLES)
_SURNAMES = set("김이박최정강조윤장임한오서신권황안송전홍유고문양손배백허남심노하곽성차주우구민류나진지엄채원천방공현함변염여추도소석선설마길연위표명기반왕금옥육인맹제모탁국어은편용예경봉")


# 징계부가금(군인사법 제56조의2) 관련 낱말: 금전·물품·향응 등 재산상 이익의 취득·제공, 공금 횡령·유용
_SURCHARGE_WORDS = re.compile(r"금품|향응|공금|횡령|유용|뇌물|재산상\s*이익|제56조의2|" + CH.MONEY_RECEIPT)


def surcharge_guess(case: dict) -> tuple[str, str]:
    """징계부가금 대상 여부를 묻지 않고 혐의사실·징계건명에 금품·공금 관련 낱말이 있는지로 정한다(2026-12-05 사용자 결정).
    법적 적용 판단이 아니라 낱말 확인이므로 반영 메시지로 알리고 사용자가 고칠 수 있다. (값, 찾은 낱말)."""
    for a in case["acts"]:
        f = a["fields"]
        for k in ("charge_category", "content", "specific", "title"):
            m = _SURCHARGE_WORDS.search(val(f, k) or "")
            if m:
                return "yes", m.group(0)
    return "no", ""


_STATEMENT = re.compile(r"(?:진술서|자술서|확인서|경위서|진술조서)$")


def undated_statements(case: dict) -> list[dict]:
    """작성일이 없는 진술서류(이름 끝이 진술서·확인서 등). 증거요지에 작성일을 적기 위해 묻는다."""
    return [m for m in case["materials"] if _STATEMENT.search(val(m["fields"], "name") or "") and not rec(m["fields"], "made_date")]


_SEXUAL_CHARGE = re.compile(r"성폭력|성희롱")


def sexual_charge(case: dict) -> bool:
    """징계건명(행위별 charge_category)에 '성폭력'·'성희롱'이 들어 있는가. 예: 품위유지의무위반(성폭력등)."""
    return any(_SEXUAL_CHARGE.search(str(val(a["fields"], "charge_category") or "")) for a in case.get("acts", []))


def material_dates_text(undated: list[dict], need_year: bool) -> str:
    names = [val(m["fields"], "name") for m in undated]
    who = [re.sub(r"(?:의)?\s*" + _STATEMENT.pattern, "", n) or n for n in names]
    example = ", ".join(f"{w} 2026년 11월 {5 + i}일" for i, w in enumerate(who[:2]))
    joined = "와 ".join(names) if len(names) == 2 else ", ".join(names)
    if len(names) == 1:
        joined = names[0] + A_josa(names[0])
        example = "2026년 11월 5일"
    elif len(names) == 2:
        joined = joined + A_josa(names[-1])
    else:
        joined = joined + A_josa(names[-1])
    return (C.ASK_MATERIAL_YEAR if need_year else C.ASK_MATERIAL_DATES).format(names=joined, example=example)


def A_josa(word: str) -> str:
    """'진술서는'의 은/는."""
    ch = word[-1:] if word else ""
    return "은" if ch and "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 else "는"


def _ga(word: str) -> str:
    """피해자 A가 / 피해자 갑이"""
    ch = word[-1:] if word else ""
    return "이" if ch and "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 else "가"


def _ra(word: str) -> str:
    """‘폭언’이라고 / ‘욕설’이라고 / ‘갑질’이라고 / ‘구타’라고"""
    ch = word[-1:] if word else ""
    return "이라고" if ch and "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 else "라고"


def _act_prefix(case: dict, act: dict) -> str:
    if len(case["acts"]) < 2:
        return ""
    f = act["fields"]
    title = when_where(f) or short_title(val(f, "title") or val(f, "content") or "")
    return C.ACT_PREFIX.format(nth=C.NTH.get(act["position"], f"{act['position']}번째"), title=title)


def _spoken_time(t: str) -> str | None:
    m = re.fullmatch(r"(\d{2}):(\d{2})", t or "")
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    half = "오전" if h < 12 else "오후"
    h12 = h if h <= 12 else h - 12
    return f"{half} {h12 or 12}시" + (f" {mi}분" if mi else "")


def when_where(f: dict) -> str | None:
    """여러 일을 가리킬 때 쓰는 이름: '12. 1. 오후 3시경 행정반에서 발생'(2026-12-05 사용자 점검: 어떤 일을 묻는지 알기 쉽게).
    날짜·시각·장소 중 아는 것만 쓰고, 날짜도 장소도 모르면 None(행위 내용 앞부분으로 대신)."""
    d = val(f, "date_exact") or val(f, "date_start")
    md = None
    if d and re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
        md = f"{int(d[5:7])}. {int(d[8:10])}."
    elif val(f, "date_text"):
        md = re.sub(r"\s+", " ", val(f, "date_text")).strip()
    tt = (val(f, "time_text") or "").split("~")[0].split(" ·")[0]
    spoken = _spoken_time(tt)
    loc = val(f, "location")
    if not md and not loc:
        return None
    parts = [x for x in (md, spoken + "경" if spoken else None, f"{loc}에서" if loc else None) if x]
    return " ".join(parts) + " 발생"


def short_title(t: str, n: int = 20) -> str:
    """질문에 붙이는 일 이름: 낱말 중간에서 자르지 않고 '…'를 붙인다('…갚아주)'처럼 잘리던 문제, 2026-12-05)."""
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= n:
        return t
    cut = t[:n]
    sp = cut.rfind(" ")
    return (cut[:sp] if sp >= n // 2 else cut).rstrip(" ,") + "…"


_MD_ONLY = re.compile(r"^\s*(\d{1,2})\.\s*(\d{1,2})\.\s*$")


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


def _act_question(case: dict, act: dict, asked_acts: set) -> Question | None:
    f = act["fields"]
    pre = _act_prefix(case, act) if act["id"] not in asked_acts else ""
    kind = act_kind(act)
    if not rec(f, "specific"):
        if kind:
            word = concrete.lead_word(val(f, "content") or "", kind)
            lead = C.CONCRETE_LEAD.format(word=word, ra=_ra(word)) if word else ""
            return _q("specific", lead + concrete.prompt(kind), act, pre)
        return _q("specific", None, act, pre)
    if needs_target(act) and not rec(f, "target"):
        return _q("target", None, act, pre)
    if not rec(f, "date_mode"):
        return _q("when", None, act, pre)
    md = yearless_md(f)
    if md:  # 월·일만 들은 날짜는 그 일의 다른 것보다 연도를 먼저 묻는다(2026-12-05: 두 번째 일의 연도를 묻지 않던 문제)
        return _q("when", C.YEAR_OF.format(md=md, eun="은" if md.endswith("일") else "는"), act, pre)
    if needs_time(f):  # 날짜는 있는데 시각이 없으면('오후'만 말한 경우 포함) 시각을 묻는다(2026-12-05 사용자 점검)
        return _q("when", C.ASK["time"], act, pre)
    if not rec(f, "location"):
        k0, t0 = _rule_kind(act)
        if k0 == "absence" or (needs_ai_kind(t0) and "absence" in ai_kinds(act)):
            return _q("location", C.ASK["duty_place"], act, pre)  # 근무지 이탈: 근무해야 하는 장소
        return _q("location", None, act, pre)
    if needs_target(act) and not rec(f, "circumstance"):
        return _q("circumstance", None, act, pre)
    # '이런 일이 한 번이었나요, 여러 번이었나요?'는 묻지 않는다(2026-12-14 사용자 결정). 횟수를 말했으면 그대로 적고,
    # 도박처럼 횟수가 기재례 요소인 유형은 _frame_question이 묻는다.
    return _frame_question(act, pre)


# 비위 유형별 기재례 빈칸(사용자 결정 2026-11-30, docs/혐의사실_문장_작성_한계와_대안.md 대안 A).
# 이미 말한 내용(문장 속 낱말)이 있으면 묻지 않는다. 모르면 '모름'으로 두고 문장에는 쓰지 않는다(지어내지 않음).
_HAS_BODY = re.compile(r"뺨|얼굴|머리|등을|배를|가슴|어깨|정강이|목을|팔을|다리|엉덩이|허벅지|옆구리|턱|코를|이마")
_HAS_BAC = re.compile(r"\d+(?:\.\d+)?\s*%")
_HAS_DEVICE = re.compile(r"휴대\s*폰|핸드폰|스마트폰|카메라|USB|노트북|문서|비밀|자료|파일")


_HAS_FORCE = re.compile(r"주먹|손바닥|손으로|발로|발길질|무릎|팔꿈치|머리로|박치기|던졌|던져|몽둥이|막대|도구|밀쳤|걷어|꼬집|할퀴|멱살")
_HAS_CLASSIFIED = re.compile(r"비밀|군사\s*자료|작전|문서|자료|도면|지도|좌표")
_HAS_GAME = re.compile(r"카드|토토|화투|사다리|포커|홀짝|바카라|경마|스포츠|게임|바둑|윷")
_HAS_AMOUNT = re.compile(r"\d[\d,]*\s*(?:만\s*)?원")
_HAS_DOCUMENT = re.compile(r"증|일지|문서|대장|보고서|명부|서류|기록|장부|확인서|신청서|일보|결재")
_CONTACT = re.compile(r"만졌|만지|접촉|껴안|안았|주물|쓰다듬|입맞|뽀뽀|비볐|엉덩이|가슴")


# 행위 칸 가운데 어느 비위에나 쓰는 요소와 비위 유형마다 쓰는 요소(아래 _frame_question이 묻는 칸과 같다)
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
    return [k for k in str(v).split(",") if k in _AI_FRAMED]


_AI_FRAMED = ("violence", "absence", "drunk_driving", "security", "contact", "gambling", "forgery")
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


def _frame_question(act: dict, pre: str) -> Question | None:
    """비위 유형별 기재례 빈칸(사용자 결정 2026-12-01).
    폭행: 신체 부위·유형력의 행사·동기 / 근무지 이탈: 근무 장소·이탈 시작·종료 시간·동기 / 음주운전: 혈중알코올농도·이동 거리 /
    보안위규: 군사자료·군사비밀·기기 / 성희롱(신체 접촉): 부위 / 도박: 종류·금액·횟수 / 공문서 위·변조: 문서명·사용(행사)."""
    f = act["fields"]
    k, text = _rule_kind(act)
    if needs_ai_kind(text) and ai_kinds(act):
        for x in ai_kinds(act):  # 규칙이 유형을 못 찾은 일: AI가 고른 유형의 빈칸을 묻되 AI 판단임을 밝힌다('해당 없음'으로 물림)
            q = _kind_question(act, f, text, x, pre + C.AI_KIND_NOTE.format(label=C.AI_KIND_LABEL[x]), contact=x == "contact")
            if q:
                return q
        return None
    return _kind_question(act, f, text, k, pre, contact=bool(_CONTACT.search(text)))


def _kind_question(act: dict, f: dict, text: str, k: str | None, pre: str, contact: bool) -> Question | None:
    if k == "violence":
        if not rec(f, "body_part") and not _HAS_BODY.search(text):
            return _q("body_part", None, act, pre)
        if not rec(f, "means") and not _HAS_FORCE.search(text):
            return _q("force", None, act, pre)
    if k == "absence":
        if not rec(f, "leave_from"):
            return _q("leave_time", None, act, pre)
        if not rec(f, "circumstance"):
            return _q("circumstance", C.ASK["absence_why"], act, pre)
    if k == "drunk_driving":
        if not rec(f, "bac") and not _HAS_BAC.search(text):
            return _q("bac", None, act, pre)
        if not rec(f, "distance"):
            return _q("distance", None, act, pre)
    if k == "security":
        if not rec(f, "classified") and not _HAS_CLASSIFIED.search(text):
            return _q("classified", None, act, pre)
        if not rec(f, "means") and not _HAS_DEVICE.search(text):
            return _q("device", None, act, pre)
    if contact and not rec(f, "body_part") and not _HAS_BODY.search(text.replace("몸을", "")):
        return _q("body_part", C.ASK["contact_part"], act, pre)
    if k == "gambling":
        if not rec(f, "means") and not _HAS_GAME.search(text):
            return _q("gamble_kind", None, act, pre)
        if not rec(f, "amount") and not _HAS_AMOUNT.search(text):
            return _q("amount", None, act, pre)
        if not rec(f, "count_text"):
            return _q("count", None, act, pre)
    if k == "forgery":  # 위조: 작성권자·허락 부재·문서명·제출/사용처 / 변조: 문서·변조 전·후 내용·제출/사용처
        if not rec(f, "document") and not _HAS_DOCUMENT.search(text):
            return _q("document", None, act, pre)
        if concrete.forgery_type(text) == "forgery":
            if not rec(f, "doc_author"):
                return _q("doc_author", None, act, pre)
            if not rec(f, "doc_permission"):
                return _q("doc_permission", None, act, pre)
        else:
            if not rec(f, "before_text"):
                return _q("before_text", None, act, pre)
            if not rec(f, "after_text"):
                return _q("after_text", None, act, pre)
        if not rec(f, "used_for"):
            return _q("used_for", None, act, pre)
    return None


def final_kind(case: dict) -> str | None:
    """7단계 조건의 기준 처분: 최종 조치(감경 뒤)가 있으면 그것, 없으면 위원회 의결 결과."""
    cf = case["case_fields"]
    return val(cf, "final_disposition") or val(cf, "decision_disposition")


def _ask_step1(case: dict, state: dict) -> Question | None:
    """1단계(대상자·행위)에서 다음에 물을 질문."""
    s, cf, acts = case["subject"], case["case_fields"], case["acts"]
    flags = set(state.get("flags", []))
    asked = set(state.get("asked_acts", []))
    miss = [lab for k, lab in (("unit", "소속"), ("rank", "계급"), ("name", "성명")) if not rec(s, k)]
    if len(miss) == 3:
        return _q("subject")
    if miss:  # 일부만 들었으면 남은 것만 묻는다(같은 질문 반복 방지)
        return _q("subject", C.SUBJECT_MORE.format(items="·".join(miss)))
    if not rec(s, "position"):
        return _q("position")
    if not rec(s, "service_number"):
        return _q("service_number")
    if not rec(s, "unit_at_act"):
        return _q("at_act")
    if not acts:
        return _q("acts")
    for a in acts:
        q = _act_question(case, a, asked)
        if q:
            return q
    if "more_acts_done" not in flags:
        # 사실관계 확인이 끝나면 징계번호 전에 더 반영할 사실이 있는지 묻는다(2026-12-14 사용자 요청). 있다고 하면 새 일로 받아
        # 앞과 같은 확인 질문을 거치고 다시 이 질문으로 돌아온다. 없다고 하면 징계번호로 넘어간다.
        return _q("more_acts")
    if not rec(cf, "official_number"):  # 2026-12-05 사용자 요청: 징계번호를 묻고 '아직 없음'을 고를 수 있게
        return _q("number")
    if not (rec(cf, "notice_kind") or rec(cf, "investigation_notice")):
        return _q("notice")
    if val(cf, "notice_kind") == "수사기관" and not rec(cf, "proceed_decision"):
        return _q("proceed")
    if val(cf, "proceed_decision") == "not_proceed" and not rec(cf, "stop_reason"):
        return _q("stop_reason")
    return None


def _ask_step2(case: dict, state: dict) -> Question | None:
    """2단계(의무 조항·징계건명)에서 다음에 물을 질문."""
    acts = case["acts"]
    flags = set(state.get("flags", []))
    # 의무 조항 추천은 징계건명 선정 직전에 한다(2026-12-05 사용자 결정, 예전에는 4단계).
    for a in acts:
        if not rec(a["fields"], "duty_basis"):
            return _q("duty", None, a, _act_prefix(case, a) if len(acts) > 1 and "duty_all" not in flags else "")
    for a in acts:
        if not rec(a["fields"], "charge_category"):
            return _q("charge", None, a, _act_prefix(case, a))
    # '조사로 확인할 점'·'현장 목격자' 질문은 묻지 않는다(2026-12-05 사용자 결정: 관련자별 조사 질문 추천 기능이 없음).
    # 피해자·목격자는 행위 문장에 '피해자 A'처럼 나오면 그대로 등록된다(engine._act_items).
    # 징계부가금 대상 여부도 묻지 않고 혐의사실·징계건명의 낱말로 정한다(surcharge_guess, engine._auto_surcharge).
    return None


def _ask_step3(case: dict, state: dict) -> Question | None:
    """3단계(조사 자료·피해자)에서 다음에 물을 질문."""
    flags = set(state.get("flags", []))
    victims = [p for p in case["parties"] if val(p["fields"], "relation") == "피해자"]
    if victims and not rec(victims[0]["fields"], "result_notice") and "victim_prefs" not in flags:
        return _q("victim_prefs")
    vf = victims[0]["fields"] if victims else {}
    if victims and val(vf, "schedule_notice") == "yes" and not (rec(vf, "schedule_request_date") and rec(vf, "schedule_request_method")) \
            and "victim_request" not in flags:
        return _q("victim_request")
    # 포상·처벌 내역과 평소 근무 태도는 묻지 않는다(2026-12-05 사용자 결정: 의결요구 때 함께 작성하는 확인서와 중복).
    # 정상 참작 사유는 묻지 않는다(사용자 결정 2026-12-02): 조사결과 보고의 정상자료는 '상벌발췌확인서'로 고정.
    if "materials" not in flags and not case["materials"]:
        return _q("materials")
    undated = undated_statements(case)
    if undated and "material_dates" not in flags:
        return Question("material_dates", material_dates_text(undated, "material_year" in flags))
    return None


def _ask_step4(case: dict, state: dict) -> Question | None:
    """4단계(조사결과 보고)에서 다음에 물을 질문."""
    cf = case["case_fields"]
    flags = set(state.get("flags", []))
    if not rec(cf, "allegation_change"):
        return _q("change")
    if "more_times" in flags and "more_times_done" not in flags:
        return _q("more_times")
    # 조사 의견은 묻지 않는다(2026-12-05 사용자 결정).
    if not rec(cf, "referral_decision"):
        return _q("decision")
    if route.requested(case):  # 건의가 의결요구이거나, 불요구 건의에도 징계권자가 의결요구로 결정했을 때(2026-12-13)
        if not (rec(cf, "violation_types") and rec(cf, "criminal_status")):
            # 한쪽만 들었으면 남은 것만 묻고 앞 답을 알려 준다(2026-12-06 사용자 점검: 같은 질문 반복)
            if rec(cf, "violation_types"):
                from .engine import VT_LABEL  # noqa: PLC0415
                got = "·".join(VT_LABEL.get(t, t) for t in (val(cf, "violation_types") or [])) or "해당 없음"
                return _q("violation", C.VIOLATION_CRIMINAL.format(types=got))
            if rec(cf, "criminal_status"):
                return _q("violation", C.VIOLATION_TYPES_ONLY.format(crim=val(cf, "criminal_status")))
            return _q("violation")
        if not rec(cf, "execution_check"):  # 집행 여건 확인(2026-12-03 사용자 점검)
            return _q("execution")
        # '혐의사실을 확정할까요?'는 묻지 않는다(2026-12-13 사용자 의견): '다음 단계로 이동'할 때 그때까지의 혐의사실로 확정한다
        # (workflow/transitions). 말로 '확정해 줘'라고 하면 예전처럼 바로 확정한다(engine confirm_snapshot 처리 유지).
    if val(cf, "referral_decision") == "not_required" and not route.requested(case):
        if not rec(cf, "not_required_reason"):
            return _q("not_required_reason")
        if not rec(cf, "warning_planned"):
            return _q("warning")
        # 단계를 정하는 것은 징계권자의 최종 결정(2026-12-13 사용자 결정): 건의만으로는 단계를 바꾸지 않는다.
        if not rec(cf, "authority_referral"):
            return _q("authority_referral")
        # 경고장 칸(임무·앞으로의 근무자세)은 묻지 않는다: 처분사전통지서를 보내고 의견을 받은 뒤 경고장을 줄지 정하므로
        # 8단계(경고장 수여)에서 묻는다(2026-12-13 사용자 지적).
    return None


def _ask_step5(case: dict, state: dict) -> Question | None:
    """5단계(의결 요구·통지)에서 다음에 물을 질문."""
    cf = case["case_fields"]
    flags = set(state.get("flags", []))
    if not (rec(cf, "committee_name") or rec(cf, "authority_title")):
        return _q("committee")
    if not rec(cf, "authority_title"):  # 들은 것은 다시 묻지 않고 남은 것만(사용자 의견 2026-12-02)
        return _q("committee", C.ASK["authority_only"])
    if not rec(cf, "committee_name"):
        return _q("committee", C.ASK["committee_only"])
    if not rec(cf, "referral_date"):
        return _q("referral_date")
    if not (rec(cf, "hearing_datetime") or rec(cf, "hearing_place")):
        return _q("hearing")
    if not rec(cf, "hearing_place"):  # 일시는 들었으면 장소만 묻는다(2026-12-04 사용자 점검)
        return _q("hearing", C.ASK["hearing_place_only"])
    if not rec(cf, "hearing_datetime"):
        return _q("hearing", C.ASK["hearing_time_only"])
    if not rec(cf, "hearing_directions"):
        return _q("directions")
    if not rec(cf, "notice_doc_status"):
        return _q("notice_delivery")
    if not rec(cf, "attend_doc_status"):
        return _q("attend_delivery")
    if not rec(cf, "victim_notice_at") and any(val(p["fields"], "relation") == "피해자" and val(p["fields"], "schedule_notice") == "yes"
                                               for p in case["parties"]):
        return _q("victim_notice")  # 개최일시 안내를 신청한 피해자가 있을 때만(훈령 제27조제1항, 기한·확인사항 표)
    # 위원 수·성별·제척은 5단계 '징계등 의결기록'(별지 제9호 뒤쪽) 작성에 쓴다(2026-12-06 사용자 요청: 의결기록은 의결서보다 먼저 작성).
    # 불참은 위원회 때 확정되므로 여기서는 처음 정한 위원 수대로 위원 표 칸을 만들고, 불참 칸은 위원장이 직접 적는다.
    if not case.get("members") and "members_skip" not in flags:
        return _q("members")
    if "gender" not in flags and sexual_charge(case) and any(not rec(m["fields"], "gender") for m in case["members"]):
        # 징계건명에 성폭력·성희롱이 있을 때만 묻는다(군인 징계령 제5조③ 같은 성별 위원 3분의 1, 사용자 결정 2026-12-05)
        return _q("gender")
    if "recusal" not in flags and any(not rec(m["fields"], "recusal") for m in case["members"]):
        return _q("recusal")
    if not rec(cf, "notice_special"):
        return _q("notice_special")
    return None


def _ask_step6(case: dict, state: dict) -> Question | None:
    """6단계(징계위원회 심의·의결)에서 다음에 물을 질문."""
    cf = case["case_fields"]
    flags = set(state.get("flags", []))
    # 5단계를 건너뛰어(예외 진행) 위원 정보가 없으면 표결 집계에 필요하므로 여기서 묻는다(5단계에서 받았으면 묻지 않음)
    if not case.get("members") and "members_skip" not in flags:
        return _q("members")
    if "gender" not in flags and sexual_charge(case) and any(not rec(m["fields"], "gender") for m in case["members"]):
        # 징계건명에 성폭력·성희롱이 있을 때만 묻는다(군인 징계령 제5조③ 같은 성별 위원 3분의 1, 사용자 결정 2026-12-05)
        return _q("gender")
    if "recusal" not in flags and any(not rec(m["fields"], "recusal") for m in case["members"]):
        return _q("recusal")
    if not rec(cf, "hearing_held_at"):
        return _q("held_at")
    if not rec(cf, "participation"):
        return _q("participation")
    if not rec(cf, "fact_admission"):
        return _q("admission")
    if "record" not in flags and not any(rec(cf, k) for k in ("main_qa", "final_statement", "deliberation")):
        return _q("record")
    if not case.get("votes") and "vote_skip" not in flags:
        return _q("vote")
    if not rec(cf, "decision_disposition"):
        prop = state.get("proposal")
        if prop and case.get("votes"):  # 제14조제3항 방식으로 계산한 제안을 확인받는다(쓰지 않고 묻기만)
            r = prop["disposition"] + (f" {prop['period']}" if prop.get("period") else "")
            ch = r[-1]
            jong = (ord(ch) - 0xAC00) % 28 if "가" <= ch <= "힣" else 0
            return _q("decision_result", C.ASK["decision_confirm"].format(result=r, ro="으로" if jong not in (0, 8) else "로"))
        return _q("decision_result")
    return None


def _ask_step7(case: dict, state: dict) -> Question | None:
    """7단계(징계권자 조치)에서 다음에 물을 질문."""
    cf = case["case_fields"]
    # 사용자 결정(2026-12-02): 적법성심사는 군기교육일 때만(훈령 제42조①, 군인사법 제59조의2③),
    # 승인은 강등일 때만(군인사법 제58조③). 기준은 최종 조치(감경 뒤 처분), 정하기 전이면 의결 결과.
    disp = final_kind(case)
    if disp == "군기교육" and not rec(cf, "legality_review"):
        return _q("legality")
    if disp == "군기교육" and val(cf, "legality_review") == "applicable" and not rec(cf, "legality_reply") \
            and not (rec(cf, "legality_requested_date") and not val(cf, "legality_requested_date")):  # 요청 전('아직')이면 회신을 묻지 않음
        return _q("legality_reply")
    # 징계권자 조치 내용(확인·감경·유예·심사청구)과 일자를 한 질문으로 받는다(2026-12-05 사용자 지정).
    # 의결기록 '(1) 조치'는 징계권자 자필이라 채우지 않고, 징계(원심)사건기록 '조치 결과·일자'와 기한·확인사항 표에 쓴다.
    act, adate = rec(cf, "authority_action"), rec(cf, "action_date")
    if not act or not adate:
        text = C.ASK["final_date"] if act and not adate else (C.ASK["final_action"] if adate and not act else C.ASK["final"])
        if disp == "군기교육" and not act:  # 적법성심사 의견 회신 → 그에 따른 조치 순서를 안내(2026-12-13 사용자 요청)
            lr = val(cf, "legality_review")
            not_yet = rec(cf, "legality_requested_date") and not val(cf, "legality_requested_date")
            if (lr != "applicable" and lr != "not_applicable") or (lr == "applicable" and not_yet):
                text = C.LEGALITY_NOT_REQUESTED + text
            elif lr == "applicable" and not val(cf, "legality_reply"):
                text = C.LEGALITY_BEFORE_ACTION + text
        return _q("final", text)
    if val(cf, "authority_action") == "확인" and not val(cf, "final_disposition"):
        return _q("final", C.ASK["final_confirmed"])  # 6단계 의결 결과가 비어 있으면 '확인'의 처분을 알 수 없다
    if val(cf, "authority_action") == "감경" and not rec(cf, "final_disposition"):
        return _q("final", C.ASK["final_reduced"])  # 처분서에 들어갈 감경한 처분
    if val(cf, "authority_action") == "유예" and not rec(cf, "deferral_reason"):
        return _q("deferral_reason")  # 별지 제14호 징계유예 통지서 '4. 유예사유'(훈령 제46조①, 2026-12-06 사용자 요청)
    if final_kind(case) == "강등" and not rec(cf, "approval_needed"):
        return _q("approval")
    # 승인 회신(규칙 P07_APPROVAL이 확인하는 값). 묻지 않으면 강등 사건은 늘 '회신 없음'으로 막혔다(2026-12-06 감사)
    if final_kind(case) == "강등" and val(cf, "approval_needed") == "yes" and not rec(cf, "approval_reply"):
        return _q("approval_reply")
    return None


def _ask_step8(case: dict, state: dict) -> Question | None:
    """8단계(처분)에서 다음에 물을 질문."""
    cf = case["case_fields"]
    flags = set(state.get("flags", []))
    if not rec(cf, "disposition_date"):
        return _q("disposition_date")
    if not rec(cf, "delivery_status"):
        return _q("delivery")
    victims = [p for p in case["parties"] if val(p["fields"], "relation") == "피해자"]
    if victims and "victim_result" not in flags:
        if all(val(p["fields"], "result_notice") == "yes" for p in victims):  # 3단계에서 원했으면 확인만(대본 §5)
            who = "·".join(val(p["fields"], "alias") or "피해자" for p in victims)
            return _q("victim_result", C.ASK["victim_result_confirm"].format(who=who, ga=_ga(who)))
        return _q("victim_result")  # 원하지 않았거나 모르면 다시 묻고 기록
    return None


def _ask_step9(case: dict, state: dict) -> Question | None:
    """9단계(집행)에서 다음에 물을 질문."""
    cf = case["case_fields"]
    flags = set(state.get("flags", []))
    if not rec(cf, "recipient_order"):
        return _q("order")
    if val(cf, "final_disposition") == "군기교육" and not rec(cf, "recipient_edu"):
        return _q("edu_recipient" if "edu" in flags or rec(cf, "edu_planned_date") else "edu")
    if not rec(cf, "order_date"):  # 입소 예정일 답이 발령일로 들어가지 않게 마지막에 묻는다
        return _q("order_date")
    return None


def _ask_step10(case: dict, state: dict) -> Question | None:
    """10단계(결과 정리)에서 다음에 물을 질문."""
    cf = case["case_fields"]
    if not rec(cf, "result_summary"):
        return _q("result_summary")
    if not rec(cf, "remaining_procedures"):
        return _q("remaining")
    if not rec(cf, "recipient_report"):
        return _q("recipient_report")
    if not rec(cf, "report_date"):
        return _q("report_date")
    return None


_STEP_QUESTIONS = {1: _ask_step1, 2: _ask_step2, 3: _ask_step3, 4: _ask_step4, 5: _ask_step5, 6: _ask_step6, 7: _ask_step7, 8: _ask_step8, 9: _ask_step9, 10: _ask_step10}


def next_question(case: dict, step: int, state: dict) -> Question | None:
    """이 단계에서 다음에 물을 질문(없으면 None). 단계마다 한 함수(_ask_stepN)에 차례를 둔다."""
    if step not in (1, 2, 3, 4, 10) and route.warning_path(case):  # 1~4단계는 경로가 갈리기 전, 10단계 결과 정리는 모든 경로가 같다(2026-12-14)
        return _warning_step(case, step, case["case_fields"])
    ask = _STEP_QUESTIONS.get(step)
    return ask(case, state) if ask else None


def _warning_step(case: dict, step: int, cf: dict) -> Question | None:
    """징계의결불요구(서면경고) 경로 5~8단계(2026-12-13 사용자 요청, domain/route.py). 위원회를 열지 않으므로
    5단계에 불요구 사유서·처분사전통지(행정절차법 제21조, 훈령 제21조④)를 모으고 6단계는 건너뛴다.
    7단계는 제출 의견과 서면경고 유지·철회(행정절차법 제27조의2), 8단계는 유지했을 때만 경고장(별지 제4호) 칸을 묻는다."""
    if step == 5:
        if not rec(cf, "prenotice_date"):
            return _q("prenotice_date")
        if not rec(cf, "prenotice_received_date"):
            return _q("prenotice_received")
        if not rec(cf, "opinion_deadline"):
            return _q("opinion_deadline")
        if not rec(cf, "opinion_office"):
            return _q("opinion_office")
        return None
    if step == 7:
        if not rec(cf, "opinion_summary"):
            return _q("opinion")
        if not rec(cf, "warning_decision") or not rec(cf, "warning_decision_date"):
            return _q("warning_decision", C.ASK["warning_decision_date"] if rec(cf, "warning_decision") else None)
        return None
    if step == 8 and val(cf, "warning_decision") != "withdraw":
        if not rec(cf, "subject_duty"):
            return _q("subject_duty")
        if not rec(cf, "future_attitude"):
            return _q("future_attitude")
        if not rec(cf, "warning_date"):
            return _q("warning_date")
        return None
    return None
