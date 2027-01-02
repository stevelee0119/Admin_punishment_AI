"""법적 규칙 8개의 판정 기준(2026-12-31 군 법무관 검토 답변 반영).

질문서 `docs/법무검토_질문서_2026-12-31.md`에 대한 답변(`docs/법무검토_답변_2026-12-31.md`)에서 '맞음'은 그대로,
'고칠 것'과 의견은 아래에 반영했다(반영한 곳마다 '법무 검토 Qn-n'). 그래서 REVIEW_STATE가 'reviewed'다.
새 법적 규칙을 더하거나 기준을 넓힐 때는 다시 검토를 받는다 — 검토 전 규칙은 엔진이 판정을 화면에 내지 않는다(engine.shown).

원칙(Q0-1): 조문·검토 답변만으로 답이 하나로 정해질 때만 pass·fail. 단서('부득이한 경우')·사유의 법적 분류·기록에 없는 사실이 끼면
needs_confirmation으로 두고 무엇을 확인할지 적는다. 사건 정보를 바꾸거나 새 날짜를 저장하지 않는다.
조문은 국가법령정보센터의 시행 중 원문과 대조했다(2026-12-31: 군인사법 법률 제21857호, 군인 징계령 대통령령 제36911호,
행정절차법 법률 제18748호).
"""
from __future__ import annotations

import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, timedelta

from ..dialogue.late_members import MEMBER_MAX, MEMBER_MIN, gender_composition_note, victim_gender
from ..domain import fields as F
from ..domain import ranks, route
from ..domain.casefields import case_value
from ..domain.util import known
from ..services.casefacts import surcharge_guess
from . import deadlines as DL

REVIEW_STATE = "reviewed"  # 2026-12-31 군 법무관 검토 답변 반영(검토자·검토일 칸은 답변서에 적혀 있지 않음)


@dataclass
class Outcome:
    status: str  # pass | fail | needs_confirmation | not_applicable
    message: str
    remediation: list[dict] = field(default_factory=list)
    by_law: bool = False  # '해당 없음'이 절차 갈래가 아니라 법 해석에서 나온 결론인가(검토 전에는 내지 않는다)


def _today() -> date:
    return date.today()


def _src(rule_id: str) -> list[dict]:
    return [{"action": "open_sources", "target": rule_id}]


def _focus(path: str) -> list[dict]:
    """보완할 칸(화면 '보완하기'가 대화 입력창에 이 칸 이름을 보인다, 2026-12-15 외부 감사: 예전 입력 칸 id를 찾아 아무 일도 하지 않았음)."""
    parts = path.strip("/").split("/")
    key = ("act/" + parts[-1]) if parts[0] == "acts" else "/".join(parts[:2])
    spec = F.FIELDS.get(key)
    return [{"action": "focus_field", "target": path, **({"label": spec.label} if spec else {})}]


def _day(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _show(d: date) -> str:
    return f"{d.year}. {d.month}. {d.day}."


def _span_end(start: date, months: int) -> date:
    """start를 첫날로 하는 months개월의 마지막 날(민법 제160조제2항·제3항: 해당일의 전날, 해당일이 없으면 그 달 말일)."""
    y, m = divmod(start.month - 1 + months, 12)
    y, m = start.year + y, m + 1
    last = monthrange(y, m)[1]
    return date(y, m, last) if start.day > last else date(y, m, start.day) - timedelta(days=1)


def rank_class(case: dict) -> str | None:
    """장성 | 장교 | 준사관 | 부사관 | 병(군인사법 제3조). 계급을 모르면 None."""
    r = known((case.get("subject") or {}).get("rank"))
    return _class_of(r)


def _class_of(r: str | None) -> str | None:
    if ranks.is_enlisted(r):
        return "병"
    b = ranks.base(r)
    if b in ranks.NCO:
        return "부사관"
    if b in ranks.WARRANT:
        return "준사관"
    if b in ("원수", "대장", "중장", "소장", "준장"):
        return "장성"
    return "장교" if b in ranks.OFFICER else None


# ---- R01 시효: 군인사법 제60조의3 ----
# 기간 계산(법무 검토 Q1-1): 사유가 발생한 날과 같은 날짜까지(2023. 3. 5. → 2026. 3. 5., 2021. 2. 28. → 2024. 2. 28.).
# 말일이 토요일·공휴일이면 다음 날(민법 제161조) — 공휴일 달력이 없어 말일 뒤 14일은 지났다고 하지 않는다.
# 요구한 날(Q1-2): 징계권자가 징계사실조사결과보고서에 '징계의결요구'로 결재한 날(5단계 '의결요구일' 칸).
# 성 비위 등 10년(제1항제1호)은 2024. 12. 3. 개정으로 생겼고, 그 전에 발생한 사유는 종전 규정(3년, 제56조의2제1항 사유 5년)에 따른다
# (법률 제20538호 부칙 제1조·제3조). 2014년·2021년 개정 전 규정의 차이는 그때의 사유가 어느 기준으로도 이미 지나 따로 두지 않는다.
SEXUAL_10Y_FROM = date(2024, 12, 3)
# 유형을 정하는 것이 아니라 '더 긴 시효일 수 있는가'만 본다. 이 낱말이 있으면 단정하지 않고 확인을 부탁한다.
_SEX = re.compile(r"성폭력|성희롱|성추행|성폭행|추행|강간|성범죄|성매매|불법\s*촬영")
# '사기'는 앞에 한글이 붙지 않을 때만('인사기획과'의 '사기'가 걸리던 오류)
_PROPERTY = re.compile(r"청렴|횡령|배임|절도|훔|(?<![가-힣])사기|편취|유용|군수품|부정\s*수령|여비|수당")
_HOLIDAYS = timedelta(days=14)  # 말일 뒤 이 안에서는 지났다고 하지 않는다(연휴가 이어진 경우의 민법 제161조)
_SOON = 30
_ORDINAL = ("첫", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉", "열")


def years_last_day(day: date, years: int) -> date:
    """사유가 발생한 날부터 years년 뒤의 같은 날짜(이 날까지 요구할 수 있다). 2. 29.에 해당하는 날이 없으면 2. 28."""
    y = day.year + years
    return date(y, day.month, min(day.day, monthrange(y, day.month)[1]))


def _words(act: dict) -> str:
    return " ".join(str(known(act["fields"].get(k)) or "") for k in ("charge_category", "content", "specific", "title", "act_sentence"))


def _money_word(case: dict, acts: list[dict]) -> bool:
    return surcharge_guess({**case, "acts": acts})[0] == "yes" or any(_PROPERTY.search(_words(a)) for a in acts)


def _open_type(act: dict) -> bool:
    """건명이 아직 없거나 세부 항목이 '기타…'·'그 밖의 …'여서 건명만으로는 사유의 종류가 정해지지 않는다."""
    name = known(act["fields"].get("charge_category"))
    m = re.search(r"\(([^()]*(?:\([^()]*\)[^()]*)*)\)\s*$", name or "")
    return not name or bool(m and (m.group(1).startswith("기타") or "그 밖" in m.group(1)))


def _act_days(act: dict) -> tuple[date, date] | None:
    """사유가 발생한 날로 볼 수 있는 가장 이른 날과 가장 늦은 날. 날짜 하나면 둘이 같다."""
    f = act["fields"]
    if known(f.get("date_mode")) == "range":
        a, b = _day(known(f.get("date_start"))), _day(known(f.get("date_end")))
        return (a, b) if a and b and a <= b else None
    d = _day(known(f.get("date_exact")))
    return (d, d) if d else None


def _limit_one(case: dict, act: dict, ref: date) -> tuple[str, str]:
    days = _act_days(act)
    if not days:
        return "needs_confirmation", "행위일을 몰라 계산하지 못했습니다."
    first, last = days
    safe = years_last_day(first, 3)
    if ref <= safe:
        left = (safe - ref).days
        return "pass", f"{_show(safe)}까지 요구할 수 있습니다(가장 짧은 3년 기준{f', {left}일 남았습니다' if left <= _SOON else ''})."
    sexual, money, open_type = bool(_SEX.search(_words(act))), _money_word(case, [act]), _open_type(act)
    longer = []  # 이 사유에 적용될 수 있는 더 긴 시효 (년, 유형)
    if last >= SEXUAL_10Y_FROM and (sexual or open_type):
        longer.append((10, "성매매·성폭력범죄·아동청소년 대상 성범죄·성희롱"))
    if money or open_type:
        longer.append((5, "금품·향응 수수, 예산·군수품 등의 횡령·배임·절도·사기·유용(제56조의2제1항 각 호)"))
    three = years_last_day(last, 3)
    final = max([three, *(years_last_day(last, y) for y, _w in longer)])
    old = (" 2024. 12. 3. 전에 발생한 사유는 성 비위도 10년이 아니라 종전 규정(3년)에 따릅니다(법률 제20538호 부칙 제3조)."
           if sexual and last < SEXUAL_10Y_FROM else "")
    if ref > final:
        if ref - final <= _HOLIDAYS:
            return "needs_confirmation", f"시효 마지막 날({_show(final)})이 막 지났습니다. 그날이 토요일·공휴일이면 다음 날까지입니다(민법 제161조)." + old
        if case_value(case, "notice_kind"):
            return "needs_confirmation", (f"시효가 {_show(final)}에 지났습니다. 다만 조사·수사 때문에 절차를 진행하지 못했다면 종료 통보를 받은 날부터 "
                                          "1개월이 지난 날까지 늘어납니다(제60조의3제3항). 통보받은 날을 확인해 주세요." + old)
        return "fail", f"시효가 {_show(final)}에 지났습니다." + old
    why = []
    if ref <= three:  # 날짜 하나였다면 위에서 끝났다: 기간으로 적힌 일
        why.append(f"{_show(first)}부터 {_show(last)}까지가 계속된 일련의 행위이면 마지막 날을 기준으로 {_show(three)}까지 요구할 수 있습니다"
                   f"(대법원 1986. 1. 21. 선고 85누841 판결). 따로 떨어진 행위이면 앞의 것은 {_show(safe)}에 지났습니다.")
    else:
        why.append(f"3년은 {_show(three)}에 지났습니다.")
        why += [f"{w}이면 {y}년이라 {_show(years_last_day(last, y))}까지입니다." for y, w in longer]
        why.append("해당하는 유형인지 확인해 주세요.")
    return "needs_confirmation", " ".join(why) + old


def limitation(case: dict, ctx: dict) -> Outcome:
    if route.final(case) in ("warning", "not_required"):
        return Outcome("not_applicable", "징계의결을 요구하지 않는 사건이라 시효를 확인하지 않습니다.")
    if not case["acts"]:
        return Outcome("needs_confirmation", "행위를 입력하면 행위별로 시효를 계산합니다.", [{"action": "focus_field", "target": "acts"}])
    demand = _day(case_value(case, "referral_date") or "")
    rows = [_limit_one(case, a, demand or _today()) for a in case["acts"]]
    worst = min((s for s, _t in rows), key=("fail", "needs_confirmation", "pass").index)
    many = len(rows) > 1
    text = " ".join((f"{_ORDINAL[i] if i < 10 else i + 1} 번째 일: " if many else "") + t for i, (s, t) in enumerate(rows) if s == worst)
    base = f"의결요구일 {_show(demand)} 기준" if demand else "오늘 요구한다고 볼 때"
    signed = " 요구한 날은 징계권자가 징계사실조사결과보고서에 ‘징계의결요구’로 결재한 날입니다."
    tail = (" 항고심사위원회나 법원이 절차상 흠 등으로 처분을 취소해 다시 요구하는 사건이면 확정일부터 3개월 안에 요구할 수 있습니다(제60조의3제2항)."
            if worst == "fail" else signed if worst == "pass" and not demand else "")
    return Outcome(worst, f"[{base}] {text}{tail}", _src("R01_LIMITATION"))


# ---- R01 징계권자: 군인사법 제58조제1항 ----
# 직위 이름이 조문에 그대로 있는 경우와, 법무 검토 Q2-2가 장성급 지휘관이라고 한 '사령관'·'학교장'만 읽는다
# (제58조제1항제2호 '그와 같은 급 이상의 부대 또는 기관의 장'). 단장·대장 등은 개별 판단이라 확인을 부탁한다.
# '부사단장' 같은 부지휘관은 제외한다('본부중대장'의 '본부'는 부대 이름).
_GENERAL_GRADE = r"사령관|학교장"
_LEVELS = ((1, r"국방부\s*장관|합동참모의장|합참의장|참모총장"), (2, r"사단장|여단장|전단사령관|비행단장|" + _GENERAL_GRADE),
           (3, r"연대장|함정장|전대장"), (4, r"대대장"), (5, r"중대장"))
_MAJOR = ("파면", "해임", "강등", "정직")  # 군인사법 제57조제1항 중징계


def _level(title: str) -> int | None:
    t = re.sub(r"\s+", "", title)
    return next((n for n, p in _LEVELS if re.search(rf"(?<!(?<!본)부)(?:{p})$", t)), None)


def _reach(level: int, cls: str) -> str:
    """full(모든 징계) | minor(경징계만) | none."""
    if cls == "병":
        return "full"
    if cls == "장성":
        return "full" if level == 1 else "none"
    if cls == "부사관":
        return "full" if level <= 3 else "minor" if level == 4 else "none"
    return "full" if level <= 2 else "minor" if level == 3 else "none"


def jurisdiction(case: dict, ctx: dict) -> Outcome:
    src = _src("R01_JURISDICTION")
    title = case_value(case, "authority_title") or ctx.get("authority_title")  # 5단계에서 말한 직위, 없으면 설정의 징계권자 직위
    cls = rank_class(case)
    if not title:
        return Outcome("needs_confirmation", "징계권자 직위를 설정의 부대 정보에 넣으면 계급에 맞는 징계권자인지 확인합니다.",
                       [{"action": "open_settings", "target": "unit"}])
    if not cls:
        return Outcome("needs_confirmation", "징계혐의자의 계급을 입력하면 징계권자를 확인합니다.", _focus("/subject/rank"))
    lv = _level(title)
    if lv is None:
        return Outcome("needs_confirmation", f"‘{title}’이 군인사법 제58조제1항의 어느 지휘관에 준하는지 직위 이름만으로는 알 수 없습니다. {cls}에 대한 징계권이 있는지 확인해 주세요.", src)
    also = " 소속·감독 관계와 상급부대에서 처리할 사유(훈령 제16조제2항)는 따로 확인해 주세요."
    if re.search(rf"(?:{_GENERAL_GRADE})$", re.sub(r"\s+", "", title)) and not re.search(r"전단사령관$", title):
        also += f" ‘{title}’은 장성급 지휘관으로 보았습니다(법무 검토 의견). 대령급 이하가 맡는 직위이면 확인해 주세요."
    reach = _reach(lv, cls)
    if reach == "none":
        return Outcome("fail", f"‘{title}’은 {cls}에 대한 징계권자가 아닙니다(군인사법 제58조제1항). 관할 징계권자를 확인해 주세요.", src)
    if reach == "minor":
        kind = case_value(case, "final_disposition") or case_value(case, "decision_disposition")
        if kind in _MAJOR:
            return Outcome("fail", f"‘{title}’은 {cls}에게 경징계(감봉·근신·견책)만 할 수 있어 {kind} 처분을 할 수 없습니다(군인사법 제58조제1항).", src)
        if not kind:
            return Outcome("needs_confirmation", f"‘{title}’은 {cls}에게 경징계(감봉·근신·견책)만 할 수 있습니다(군인사법 제58조제1항). 중징계가 예상되면 "
                           "상급부대에서 처리하는 것이 원칙입니다(훈령 제16조제2항제4호).", src)
    return Outcome("pass", f"계급과 직위로 볼 때 ‘{title}’은 이 {cls}에 대한 징계권자입니다(군인사법 제58조제1항)." + also)


# ---- R02 징계부가금: 군인사법 제56조의2 ----
def surcharge(case: dict, ctx: dict) -> Outcome:
    src = _src("R02_SURCHARGE")
    flag = case_value(case, "surcharge_applicable")
    if flag == "yes":
        return Outcome("needs_confirmation", "징계부가금 대상으로 표시했습니다. 징계의결과 함께 취득·제공한 금액의 5배 이내에서 부과 의결을 요구해야 합니다"
                       "(군인사법 제56조의2제1항). 금액과 이미 낸 벌금·변상금(제2항)을 확인해 주세요.", src)
    if flag != "no" or not case["acts"]:
        return Outcome("needs_confirmation", "금품·향응 수수나 예산·군수품 등의 횡령·배임·절도·사기·유용인지 확인해 주세요(군인사법 제56조의2제1항).", src)
    if _money_word(case, case["acts"]):
        return Outcome("needs_confirmation", "‘해당 없음’으로 표시했지만 혐의사실·건명에 금품이나 재산과 관련된 표현이 있습니다. "
                       "군인사법 제56조의2제1항 각 호(특히 군수품·예산의 절도·사기·유용)에 해당하지 않는지 확인해 주세요.", src)
    return Outcome("not_applicable", "혐의사실·건명에 금품·향응·예산·군수품과 관련된 표현이 없어 ‘해당 없음’으로 표시했습니다. 다르면 ‘징계부가금 대상이에요’라고 알려 주세요.", by_law=True)


# ---- R05 출석통지: 군인 징계령 제9조제1항 ----
def notice_period(case: dict, ctx: dict) -> Outcome:
    # 계산은 rules/deadlines 하나(대화 안내·기한 표와 같은 기준)
    due = DL.last_day(case)
    if not due:
        return Outcome("needs_confirmation", "위원회 개최 예정 일시를 입력하면 출석통지서 도달 기한을 계산합니다.", _focus("/case/hearing_datetime"))
    until = f"출석통지서 도달 기한은 {_show(due)}입니다(개최일과 도달일을 빼고 온전한 3일)."
    if not DL.parse(case_value(case, "attend_received_at")):
        if case_value(case, "attend_doc_status") == "undeliverable":
            return Outcome("needs_confirmation", until + " 출석통지서를 교부하지 못했다고 기록했습니다. 수령을 거부한 것이면 진술권을 포기한 것으로 보지만"
                           "(군인 징계령 제9조제6항), 그 밖의 사유이면 소속 부대장을 통한 교부(제2항)를 확인해 주세요.", _src("R05_NOTICE_PERIOD"))
        return Outcome("needs_confirmation", until + " 실제 받은 일시를 입력하면 기한 안에 도달했는지 확인합니다.", _focus("/case/attend_received_at"))
    if not DL.attend_late(case):
        return Outcome("pass", until + " 기한 안에 도달했습니다.")
    # 법무 검토 Q4-3: 심의대상자가 3일 미보장에 동의했거나 이의 없이 출석해 진술했으면 통지 하자는 치유된 것으로 본다
    # (같은 취지: 대법원 2016. 11. 24. 선고 2015두54759 판결 — 이의 제기 없이 출석해 충분히 소명한 경우).
    # 동의·이의 여부는 기록에 없으므로 출석 기록이나 사정 기록이 있으면 판정하지 않고 확인을 부탁한다.
    cure = "심의대상자가 3일을 보장받지 못한 데 동의했거나 통지 절차에 이의를 제기하지 않고 출석해 진술했다면 하자는 치유된 것으로 봅니다(법무 검토 의견)."
    came = case_value(case, "participation") or ""
    if "출석" in came and not re.search(r"불출석|출석하지|출석\s*(?:안|못)|불참", came):
        return Outcome("needs_confirmation", until + " 기한보다 늦게 도달했지만 심의대상자가 출석했다고 기록되어 있습니다. " + cure
                       + " 이의 제기가 있었는지 확인해 주세요(대법원 2016. 11. 24. 선고 2015두54759 판결).", _src("R05_NOTICE_PERIOD"))
    if case_value(case, "notice_special"):
        return Outcome("needs_confirmation", until + " 기한보다 늦게 도달했지만 특별한 사정을 기록했습니다. 군인 징계령 제9조제1항 단서의 ‘부득이한 경우’인지, "
                       "심의대상자가 동의했는지 확인해 주세요. " + cure, _src("R05_NOTICE_PERIOD"))
    return Outcome("fail", until + " 실제로는 기한보다 늦게 도달해 군인 징계령 제9조제1항 위반 소지가 있습니다. 부득이한 사정이나 심의대상자의 동의가 있었다면 "
                   "‘통지 관련 특별한 사정’을 기록해 주세요. " + cure, _focus("/case/notice_special"))


# ---- R05W 의견제출기한: 행정절차법 제21조제3항 ----
def opinion_period(case: dict, ctx: dict) -> Outcome:
    """법무 검토 Q5-1: 송달은 도달해야 효력이 있으므로(행정절차법 제15조) 통지서가 도달한 날부터 센다(도달한 날은 빼고 셈)."""
    if not route.warning_path(case):
        return Outcome("not_applicable", "서면경고 사건에서만 확인합니다.")
    sent, got, due = (_day(case_value(case, k)) for k in ("prenotice_date", "prenotice_received_date", "opinion_deadline"))
    if not (sent and due):
        return Outcome("needs_confirmation", "처분사전통지일과 의견제출기한을 입력하면 기간을 계산합니다.", _focus("/case/prenotice_date" if not sent else "/case/opinion_deadline"))
    law = "행정절차법 제21조제3항은 통지서가 도달한 날부터 10일 이상을 두도록 합니다."
    if got and got < sent:
        return Outcome("needs_confirmation", f"도달일({_show(got)})이 통지일({_show(sent)})보다 앞입니다. 날짜를 확인해 주세요.", _focus("/case/prenotice_received_date"))
    start = got or sent  # 도달일을 모르면 가장 이른 경우(통지한 날 도달)로 본다: 그래도 모자라면 언제 도달했든 모자란다
    days = (due - start).days
    if days < 10:
        text = f"도달일({_show(got)})" if got else f"통지일({_show(sent)})에 바로 도달했다고 보아도 그날"
        return Outcome("fail", f"{text}부터 의견제출기한({_show(due)})까지 {days}일입니다. {law} 기한을 {_show(start + timedelta(days=10))} 또는 그 뒤로 정해야 합니다.",
                       _focus("/case/opinion_deadline"))
    if not got:
        return Outcome("needs_confirmation", f"{law} 의견제출기한이 {_show(due)}이므로 통지서가 {_show(due - timedelta(days=10))}까지 도달했어야 합니다. "
                       "징계혐의자가 통지서를 받은 날을 알려 주세요.", _focus("/case/prenotice_received_date"))
    return Outcome("pass", f"도달일({_show(got)})부터 의견제출기한({_show(due)})까지 {days}일입니다(도달한 날은 빼고 셈). {law}")


# ---- R06 위원회 구성·정족수: 군인사법 제58조의2, 군인 징계령 제5조·제14조 ----
def _member(m: dict, key: str):
    return known(m["fields"].get(key))


def _kind(m: dict) -> str | None:
    t = _member(m, "member_type")
    if t:
        return t
    c = _class_of(_member(m, "rank"))
    return "장교" if c == "장성" else c


def _gender_ask(case: dict, here: list[dict]) -> tuple[bool, str]:
    """성폭력범죄·성희롱 사건: (확인이 필요한가, 안내 문장). 구성 계산은 대화 안내와 같은 gender_composition_note.
    법무 검토 Q6-6: 같은 성별의 위원은 임명만으로는 모자라고 의결에 참석해야 요건이 충족된다 — 구성이 맞아도
    출석한 같은 성별 위원이 필요한 수(제척을 뺀 위원의 3분의 1)에 못 미치면 확인을 부탁한다."""
    note = gender_composition_note(case)
    if not note:
        return False, ""
    vg = victim_gender(case)
    gs = [_member(m, "gender") for m in case["members"]]
    if vg is None or any(g not in ("남", "여") for g in gs) or sum(g == vg for g in gs) * 3 < len(gs):
        return True, " " + note[0]
    need = -(-len(here) // 3)
    came = sum(1 for m in here if _member(m, "gender") == vg and _member(m, "attendance") == "출석")
    if any(_member(m, "attendance") not in ("출석", "불참") for m in here) or came >= need:
        return False, " " + note[0]
    word = "여성" if vg == "여" else "남성"
    return True, (f" 피해자와 같은 성별({word})의 위원은 의결에 참석해야 요건이 충족됩니다(징계령 제5조제3항, 법무 검토 의견). "
                  f"필요한 {need}명 중 {came}명만 출석했습니다.")


def _composition(case: dict, ms: list[dict], here: list[dict]) -> tuple[list[str], list[str]]:
    """구성(징계령 제5조, 군인사법 제58조의2제2항): (어긋난 것, 확인할 것)."""
    bad: list[str] = []
    ask: list[str] = []
    if not MEMBER_MIN <= len(ms) <= MEMBER_MAX:
        bad.append(f"위원이 {len(ms)}명이라 3명 이상 7명 이하(징계령 제5조제1항)가 아닙니다")
    elif len(here) < MEMBER_MIN:
        bad.append(f"제척·기피·회피를 빼면 위원이 {len(here)}명이라 3명에 못 미칩니다(징계령 제5조제1항, 추가 임명 필요)")
    if any(_member(m, "attendance") == "출석" for m in ms if m not in here):
        ask.append("제척·기피·회피로 표시한 위원이 심의·의결에서 빠졌는지")
    if any(_member(m, "recusal") == "확인 필요" for m in ms):
        ask.append("‘확인 필요’로 둔 위원의 제척 여부")
    kinds, cls = [_kind(m) for m in here], rank_class(case)
    if cls is None:
        ask.append("징계혐의자의 계급(위원 자격 확인용)")
    elif cls in ("장성", "장교", "준사관"):
        if "부사관" in kinds:
            bad.append("심의대상자가 부사관·병이 아니면 위원은 장교 중에서 임명해야 하는데 부사관 위원이 있습니다(징계령 제5조제2항)")
        if "준사관" in kinds:
            # 법무 검토 Q6-1은 준사관이 '하급자' 사건의 위원이 될 수 있다고 했다. 장교·준사관 사건에서는 선임인지에 달려 있다
            ask.append("준사관 위원이 심의대상자보다 선임인지(군인사법 제58조의2제2항)")
    elif cls == "부사관" and None not in kinds and "장교" not in kinds:
        bad.append("장교 위원이 1명도 없습니다(군인사법 제58조의2제2항)")
    return bad, ask


def _turnout(case: dict, here: list[dict], att: list[dict]) -> tuple[list[str], list[str]]:
    """출석(징계령 제14조제1항·제2항): (어긋난 것, 확인할 것). 법무 검토 Q6-4: 제척·기피·회피 위원은 전체 위원 수에서 뺀다."""
    if any(_member(m, "attendance") not in ("출석", "불참") for m in here):
        return [], ["위원별 출석 여부"]
    bad: list[str] = []
    n = len(here)
    if not (len(att) * 2 > n and (n > 4 or len(att) >= 3)):
        bad.append(f"출석 {len(att)}명으로 위원 {n}명(제척·기피·회피 제외)의 과반수(위원이 4명 이하면 3명 이상)에 못 미칩니다(징계령 제14조제1항)")
    if rank_class(case) not in ("부사관", "병") or any(_kind(m) == "부사관" for m in att):
        return bad, []
    if all(_kind(m) for m in att):
        return [*bad, "부사관 위원이 1명도 출석하지 않았습니다(징계령 제14조제2항)"], []
    return bad, ["부사관 위원이 1명 이상 출석했는지(징계령 제14조제2항)"]


def quorum(case: dict, ctx: dict) -> Outcome:
    ms = case.get("members") or []
    if not ms:
        return Outcome("needs_confirmation", "위원 수를 입력하면 구성·정족수를 확인합니다.", _focus("members"))
    here = [m for m in ms if _member(m, "recusal") not in ("제척", "기피", "회피")]
    att = [m for m in here if _member(m, "attendance") == "출석"]
    nco = sum(_kind(m) == "부사관" for m in att)
    chair = any(_member(m, "role") == "위원장" for m in att)
    (bad, ask), (bad2, ask2) = _composition(case, ms, here), _turnout(case, here, att)
    bad, ask = bad + bad2, ask + ask2
    g_ask, note = _gender_ask(case, here)
    if g_ask:
        ask.append("피해자와 같은 성별의 위원 비율과 참석(징계령 제5조제3항)")
    head = (f"위원 {len(ms)}명 중 출석 {len(att)}명(부사관 위원 출석 {nco}명), 제척·기피·회피 {len(ms) - len(here)}명."
            + ("" if chair or not att else " 위원장이 출석하지 않았으면 차상위 서열자가 직무를 대행합니다(징계령 제6조제2항)."))
    if bad:
        return Outcome("fail", f"{head} {'. '.join(bad)}.{note}", _src("R06_QUORUM"))
    if ask:
        return Outcome("needs_confirmation", f"{head} 확인해 주세요: {', '.join(ask)}.{note}", _src("R06_QUORUM"))
    return Outcome("pass", f"{head} 구성과 출석이 징계령 제5조·제14조에 맞습니다. 위원이 심의대상자보다 선임인지는 따로 확인해 주세요.{note}")


# ---- R07 적법성심사: 군인사법 제59조의2, 훈령 제42조 ----
def legality(case: dict, ctx: dict) -> Outcome:
    """법무 검토 Q7-1~3: 심사 대상은 징계위원회가 군기교육을 '의결'한 경우뿐이다(훈령 제42조제1항). 징계권자는 그 심사 결과를 보고
    확인·감경하며 감경하는 데 별도 심사는 필요 없다. 다른 의결을 감경해 군기교육이 된 경우는 대상이 아니다."""
    src = _src("R07_LEGALITY")
    decided, final = case_value(case, "decision_disposition"), case_value(case, "final_disposition")
    if not decided:
        return Outcome("needs_confirmation", "의결 결과를 입력하면 적법성심사 대상인지 확인합니다.", _focus("/case/decision_disposition"))
    if decided != "군기교육":
        more = " 감경해 군기교육으로 처분하는 때에도 받지 않습니다." if final == "군기교육" else ""
        return Outcome("not_applicable", f"적법성심사는 징계위원회가 군기교육을 의결한 경우에 받습니다(군인사법 제59조의2제3항, 훈령 제42조제1항, 법무 검토 의견). "
                       f"이 사건의 의결은 {decided}입니다.{more}", by_law=True)
    if case_value(case, "legality_reply"):
        return Outcome("pass", "인권담당 군법무관의 회신을 기록했습니다. 징계사유에 해당하지 않는다는 의견이면 군기교육을 할 수 없고, 의견과 달리 처분하려면 "
                       "의결서에 사유를 적어 보내야 합니다(군인사법 제59조의2제5항, 징계령 제18조제4항). 회신을 받은 뒤 감경하는 데는 별도 심사가 필요 없습니다.")
    if final and final != "군기교육":
        return Outcome("needs_confirmation", f"군기교육 의결을 {final}(으)로 감경했는데 의결에 대한 적법성심사 회신 기록이 없습니다. 감경에 별도 심사는 필요 없지만, "
                       "군기교육을 의결하면 징계권자는 심사 결과를 보고 조치합니다(훈령 제42조제1항). 요청·회신 여부를 확인해 주세요.", src)
    if case_value(case, "legality_review") == "not_applicable":
        return Outcome("fail", "군기교육 의결은 적법성심사 대상인데 ‘해당 없음’으로 기록되어 있습니다(군인사법 제59조의2제3항).", _focus("/case/legality_review"))
    if case_value(case, "authority_action") in ("확인", "감경"):
        return Outcome("fail", "군기교육은 징계권자가 조치하기 전에 적법성심사를 거쳐야 하는데 회신 기록이 없습니다(군인사법 제59조의2제3항, 훈령 제42조제1항).",
                       _focus("/case/legality_reply"))
    if case_value(case, "legality_requested_date"):
        return Outcome("needs_confirmation", "적법성심사를 요청했습니다. 회신을 받은 뒤 징계권자가 조치합니다. 회신을 받으면 알려 주세요.", _focus("/case/legality_reply"))
    return Outcome("needs_confirmation", "군기교육은 군인권지키미에서 인권담당 군법무관에게 적법성심사를 요청해야 합니다. 요청일과 회신을 알려 주세요.", src)


# ---- R09 처분 종류·기간: 군인사법 제57조·제58조제3항, 군인 징계령 제24조 ----
_OFFICER = {"파면": None, "해임": None, "강등": None, "정직": ("개월", 1, 3), "감봉": ("개월", 1, 3), "근신": ("일", 1, 10), "견책": None}
_ENLISTED = {"강등": None, "군기교육": ("일", 1, 15), "감봉": ("개월", 1, 3), "휴가단축": ("일", 1, 5), "근신": ("일", 1, 15), "견책": None}
_PERIOD = re.compile(r"(\d{1,3})(일|개월|월)")
_NO_DEMOTION = {"이등병": "더 낮은 계급이 없습니다", "하사": "부사관에서 병으로는 강등하지 못합니다", "소위": "장교에서 준사관으로는 강등하지 못합니다"}
# 승인을 받아야 하는 처분(제58조제3항 각 호): 장교 파면·해임·강등, 준사관·부사관 파면·해임, 병 강등
_APPROVAL = {"장성": ("파면", "해임", "강등"), "장교": ("파면", "해임", "강등"), "준사관": ("파면", "해임"), "부사관": ("파면", "해임"), "병": ("강등",)}
_REFUSED = re.compile(r"불승인|반려|승인\s*(?:하지|안|불가|거부|되지)")


def _runs(case: dict, kind: str, unit: str, n: int) -> str:
    """처분 기간이 시작하는 날과 끝나는 날(법무 검토 Q8-4): 처분을 한 날 = 처분서를 교부한 날, 그날을 첫날로 센다
    (근신 10일, 12. 20. 교부 → 12. 29.까지 / 감봉 2개월, 12. 20. 교부 → 2. 19.까지). 군기교육은 시작일부터(징계령 제24조 단서) —
    기록된 날이 입소 예정일뿐이라 예정이라고 밝힌다. 시작하는 날을 모르면 날짜를 만들지 않는다."""
    if kind == "군기교육":
        start, label = _day(case_value(case, "edu_planned_date") or ""), "입소 예정일"
        rule = " 기간은 군기교육 시작일부터 셉니다(징계령 제24조)."
    else:
        start, label = _day(case_value(case, "delivered_at") or ""), "처분서를 교부한 날"
        rule = " 기간은 처분을 한 날(처분서를 교부한 날)부터 셉니다(징계령 제24조)."
    if not start:
        return rule
    end = start + timedelta(days=n - 1) if unit == "일" else _span_end(start, n)
    return f" {label} {_show(start)}부터 세어 {_show(end)}까지입니다(징계령 제24조, 첫날 포함)."


def execution(case: dict, ctx: dict) -> Outcome:
    src = _src("R09_EXECUTION")
    final = case_value(case, "final_disposition")
    kind = final or case_value(case, "decision_disposition")
    period = case_value(case, "final_period") if final else case_value(case, "decision_period")
    if not kind:
        return Outcome("needs_confirmation", "의결 결과를 입력하면 처분의 종류와 기간이 법에 맞는지 확인합니다.", _focus("/case/decision_disposition"))
    if kind in ("불문", "징계하지 않음"):
        return Outcome("not_applicable", f"{kind}이라 집행할 처분이 없습니다.")
    cls = rank_class(case)
    tables = [_ENLISTED] if cls == "병" else [_OFFICER] if cls else [_OFFICER, _ENLISTED]
    if not any(kind in t for t in tables):
        return Outcome("fail", f"{kind}은 {cls or '군인'}에게 할 수 있는 징계가 아닙니다(군인사법 제57조).", src)
    if cls is None:
        return Outcome("needs_confirmation", "징계혐의자의 계급을 입력하면 처분의 종류와 기간을 확인합니다.", _focus("/subject/rank"))
    rank = ranks.canonical(known(case["subject"].get("rank")))
    if kind == "강등" and ranks.base(rank) in _NO_DEMOTION:
        return Outcome("fail", f"{rank}은(는) 강등할 수 없습니다. {_NO_DEMOTION[ranks.base(rank)]}(군인사법 제57조).", src)
    limit = tables[0][kind]
    tail = ""
    if limit:
        unit, lo, hi = limit
        rule = f"{hi}일 이내" if unit == "일" else f"{lo}개월 이상 {hi}개월 이하"
        m = _PERIOD.fullmatch(re.sub(r"\s+", "", period or ""))
        if not m or (m.group(2) == "일") != (unit == "일"):
            return Outcome("needs_confirmation", f"{kind} 기간은 {rule}입니다(군인사법 제57조). "
                           + (f"‘{period}’이 이 범위인지 확인해 주세요." if period else "기간을 알려 주세요."), src)
        if not lo <= int(m.group(1)) <= hi:
            return Outcome("fail", f"{kind} {period}은 {cls}에 대한 법정 기간({rule})을 벗어납니다(군인사법 제57조).", src)
        if kind == "휴가단축":
            return Outcome("needs_confirmation", f"{period}은 1회 한도(5일) 안입니다. 복무기간 중 단축한 날이 모두 15일을 넘지 않는지 확인해 주세요(군인사법 제57조제2항제4호).", src)
        tail = _runs(case, kind, unit, int(m.group(1)))
    if kind in _APPROVAL[cls] and case_value(case, "approval_needed") != "no":
        reply = case_value(case, "approval_reply")
        if not reply:
            return Outcome("needs_confirmation", f"{cls}의 {kind}은 승인을 받기 전에는 효력이 없습니다(군인사법 제58조제3항, 훈령 제44조제3항). 승인권자의 회신을 알려 주세요.",
                           _focus("/case/approval_reply"))
        if _REFUSED.search(reply):
            return Outcome("needs_confirmation", f"승인권자 회신이 ‘{reply}’입니다. 승인을 받지 못한 {kind}은 효력이 없습니다(훈령 제44조제3항).", src)
    fits = f"{kind} {period}은 {cls}에 대한 법정 종류와 기간에 맞습니다" if limit else f"{kind}은 {cls}에게 할 수 있는 징계입니다"
    return Outcome("pass", f"{fits}(군인사법 제57조).{tail}")
