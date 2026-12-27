"""5~10단계 질문이 함께 쓰는 답 읽기: 위원 수 다시 말하기, 날짜만 받는 기록 질문."""
from __future__ import annotations

import re

from .. import copy as C
from ..cells import val
from ..engine_text import _it
from ..late_members import MEMBER_MAX, MEMBER_MIN, _plain_member, resize_count
from ..late_when import _resolve_dt
from .spec import Answer, AnswerCtx


# 기한·확인사항 표의 일자 질문: 질문 이름 → (사건 칸, 시각까지 받는지)
_TRACK_DATES = {"victim_notice": ("victim_notice_at", True), "action_date": ("action_date", False),
                "order_date": ("order_date", False), "report_date": ("report_date", False),
                "prenotice_date": ("prenotice_date", False), "opinion_deadline": ("opinion_deadline", False)}


def recount_members(case: dict, text: str) -> Answer | None:
    """위원 수 질문 뒤의 질문에서 위원 수를 다시 말한 답이면 위원을 더하거나 뺀다(그 질문의 답 읽기보다 먼저). 아니면 None."""
    it = _it
    items: list[dict] = []
    flags: list[str] = []
    n = resize_count(text)
    if n is not None and case.get("members"):
        # 위원 수 질문 뒤에 위원 수를 다시 말함('위원 수는 4명' — 제척 등으로 추가 임명, '위원을 3명으로 바꿔 줘' — 잘못 말한 수를 고침):
        # 위원을 더하거나 빼 의결기록 위원 표도 맞춘다(2026-12-05 더하기, 2026-12-07 빼기)
        have = len(case["members"])
        if not MEMBER_MIN <= n <= MEMBER_MAX:
            return Answer([], [], C.ASK["members_range"].format(n=n), flags)
        if n == have:
            return Answer([], [], C.ASK["members_same"].format(n=n), flags)
        if n < have:
            # 뒤에서부터, 자리만 있는 위원을 뺀다. 그 사람에 대해 적은 것(직위·성별·제척)이 있는 위원은 짐작해서 빼지 않는다
            plain = [mb for mb in reversed(case["members"]) if _plain_member(mb)][: have - n]
            if len(plain) < have - n:
                return Answer([], [], C.ASK["members_fewer"].format(n=n, have=have), flags)
            return Answer([{"path": f"/members/{mb['id']}", "archive": True, "total": n} for mb in plain], [], None, flags)
        for k in range(n - have):
            items += [it(f"/members/+{k + 1}/role", "위원"), it(f"/members/+{k + 1}/attendance", "출석"),
                      it(f"/members/+{k + 1}/recusal", "해당 없음")]
        return Answer(items, [], None, flags)
    return None


def read_tracked_date(c: AnswerCtx) -> Answer:
    slot, text, st = c.slot, c.text, c.st
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    # 기한·확인사항 표에 쓰는 일자(2026-12-05 사용자 요청). '아직'이면 모름으로 두어 같은 질문을 되풀이하지 않는다.
    key, need_time = _TRACK_DATES[slot]
    if (st.get("pending") or {}).get("slot") != slot and re.search(r"아직|안\s*했|하지\s*않았|없(?:어|습니다|음)", text) and not re.search(r"\d", text):
        items.append(it(f"/case/{key}", None, "unknown"))
    else:
        v, follow, _src = _resolve_dt(slot, text, st, need_time=need_time)
        if v:
            items.append(it(f"/case/{key}", v))
    return Answer(items, [], follow, flags)


_SEXUAL_CHARGE = re.compile(r"성폭력|성희롱")


def sexual_charge(case: dict) -> bool:
    """징계건명(행위별 charge_category)에 '성폭력'·'성희롱'이 들어 있는가. 예: 품위유지의무위반(성폭력등)."""
    return any(_SEXUAL_CHARGE.search(str(val(a["fields"], "charge_category") or "")) for a in case.get("acts", []))


def final_kind(case: dict) -> str | None:
    """7단계 조건의 기준 처분: 최종 조치(감경 뒤)가 있으면 그것, 없으면 위원회 의결 결과."""
    cf = case["case_fields"]
    return val(cf, "final_disposition") or val(cf, "decision_disposition")
