"""5단계(의결요구·통지): 위원회·일시·전달·위원 구성. 서면경고 경로는 사전통지."""
from __future__ import annotations

import re

from .. import copy as C
from .. import when
from ..engine_text import _is_no, _it, _short_no, clean, formal
from ..late import (
    MEMBER_MAX,
    MEMBER_MIN,
    RECUSAL_GROUNDS,
    _HHMM,
    _SAME,
    _YEAR,
    _after_dt,
    _cf,
    _genders,
    _member_spans,
    _members,
    _place,
    _resolve_dt,
    auto_committee,
    committee_of,
    committee_parts,
    dt_parts,
    label_unnamed,
    member_count,
    recusal_note,
    recusal_reasons,
    shape,
)
from .common_late import read_tracked_date
from ...domain import route
from ..cells import Question, rec, val
from .ask import _q
from .common_late import sexual_charge
from .spec import Answer, AnswerCtx, QuestionSpec as Q


def read_committee(c: AnswerCtx) -> Answer:
    case, text = c.case, c.text
    if c.db is not None:  # 위원회 이름은 설정 › 부대 정보의 부대명 기준(2026-12-06): 지금 질문의 답을 읽을 때 설정 값을 함께 본다
        from ...documents.service import settings_values, with_settings  # noqa: PLC0415
        case = with_settings(case, settings_values(c.db))
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    # 원인(사용자 의견 2026-12-02): '본부근무대장이 징계권자입니다'처럼 직위를 앞에 말하면 징계권자를 못 읽어,
    # 두 칸이 다 차야 넘어가는 질문이 그대로 다시 나왔다. 앞뒤 어순을 모두 읽고, 징계권자에서 위원회 이름을 만든다.
    com, auth = committee_parts(text)
    if not com and not auth and not _cf(case, "committee_name") and not re.search(r"징계권자", text) and "위원회" in text:
        # 읽지 못한 말은 위원회 이름이라는 표시('위원회')가 있을 때만 그대로 받는다. 없으면 AI가 자리를 고르고 코드가 검증한다
        # (2026-12-14 감사: '5대대장님이세요'가 위원회 이름 '5대대장님이세'로 저장됨)
        com = clean(text) or None
    if not auth and not _cf(case, "authority_title") and _cf(case, "committee_name") and not com:
        auth = clean(text) or None  # 위원회만 들은 뒤 '징계권자 직위도…'에 대한 짧은 답('3대대장이요')
    if com and com != _cf(case, "committee_name"):
        items.append(it("/case/committee_name", com))
    if auth:
        items.append(it("/case/authority_title", auth))
        unit = (case.get("settings") or {}).get("unit.name")
        derived = committee_of(auth, unit)
        cur = _cf(case, "committee_name")
        if not com and derived and (not cur or (cur != derived and auto_committee(cur, _cf(case, "authority_title") or auth, unit))):
            items.append(it("/case/committee_name", derived))
    return Answer(items, [], follow, flags)


def read_referral_date(c: AnswerCtx) -> Answer:
    slot, text, st = c.slot, c.text, c.st
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    v, follow, _src = _resolve_dt(slot, text, st, need_time=False)
    if v:
        items.append(it("/case/referral_date", v))
    return Answer(items, [], follow, flags)


def read_hearing(c: AnswerCtx) -> Answer:
    slot, case, text, st = c.slot, c.case, c.text, c.st
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    pend = st.get("pending") or {}
    continuing = pend.get("slot") == slot
    if not continuing and not any(dt_parts(text).values()):
        place = _place(text)  # 장소만 말한 경우
        if place:
            items.append(it("/case/hearing_place", place))
    else:
        v, follow, src = _resolve_dt(slot, text, st, need_time=True)
        if v:
            items.append(it("/case/hearing_datetime", v))
        if not continuing and not _cf(case, "hearing_place"):
            place = _place(_after_dt(text))
            if place:
                items.append(it("/case/hearing_place", place))
    return Answer(items, [], follow, flags)


def read_directions(c: AnswerCtx) -> Answer:
    text = c.text
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    items.append(it("/case/hearing_directions", None, "explicitly_none") if _short_no(text) else it("/case/hearing_directions", shape("hearing_directions", text)))
    return Answer(items, [], follow, flags)


def read_notice_special(c: AnswerCtx) -> Answer:
    text = c.text
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    items.append(it("/case/notice_special", None, "explicitly_none") if _short_no(text) else it("/case/notice_special", formal(text)))
    return Answer(items, [], follow, flags)


def read_doc_delivery(c: AnswerCtx) -> Answer:
    slot, case, text, st = c.slot, c.case, c.text, c.st
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    if slot == "attend_delivery" and not (st.get("pending") or {}).get("slot") and _SAME.search(text) and not when.parse(text).dates \
            and _cf(case, "notice_doc_status"):
        # '같이 전달했어요'·'같은 날 줬어요'·'위와 같음': 앞의 고지서 전달을 이어 받는다(사용자 의견 2026-12-02).
        # '같은 날 14시에'처럼 시각만 새로 말하면 날짜만 이어 받는다.
        prev_at = _cf(case, "notice_received_at")
        hm = _HHMM.search(when.parse("2000년 1월 1일 " + text).time_text or "")
        items.append(it("/case/attend_doc_status", _cf(case, "notice_doc_status")))
        if prev_at:
            items.append(it("/case/attend_received_at", f"{prev_at[:10]} {hm.group(1)}:{hm.group(2)}" if hm else prev_at))
    elif slot in ("notice_delivery", "attend_delivery"):
        pend = st.get("pending") or {}
        extra = pend.get("extra") if pend.get("slot") == slot else None
        names = {"notice": bool(re.search(r"고지서", text)), "attend": bool(re.search(r"출석\s*통지서|출석\s*통지", text))}
        if not extra and names["notice"] and names["attend"] and not re.search(r"둘\s*다|모두|같이|함께", text):
            # 문서마다 따로 말한 경우: 마디별로 처리(연도는 다른 마디에서 빌려 쓸 수 있음)
            parts = re.split(r"(?:줬고|주었고|했고|전했고|받았고)\s*|,\s*", text)
            years = [y for y in (_YEAR.search(p_) for p_ in parts) if y]
            for p_ in parts:
                t_ = "notice" if "고지서" in p_ else "attend" if re.search(r"출석\s*통지", p_) else None
                if not t_:
                    continue
                w = when.parse(p_ if _YEAR.search(p_) or not years else f"{years[0].group(0)} {p_}")
                hm = _HHMM.search(w.time_text or "")
                if w.dates and hm:
                    items += [it(f"/case/{t_}_doc_status", "delivered"), it(f"/case/{t_}_received_at", f"{w.dates[0]} {hm.group(1)}:{hm.group(2)}")]
                elif re.search(r"아직|예정", p_):
                    items.append(it(f"/case/{t_}_doc_status", "not_yet"))
            if not items:
                follow = C.ASK["year"] if not years else C.ASK["time"]
            return Answer(items, [], follow, flags)
        if extra:
            targets = extra["targets"]
        else:
            both = re.search(r"둘\s*다|모두|같이|함께|두\s*(?:개|문서|서류)", text)
            targets = ["notice", "attend"] if both else (["attend"] if names["attend"] else ["notice"] if names["notice"] else [slot.split("_")[0]])
        if not extra and re.search(r"아직|예정", text):
            items += [it(f"/case/{t}_doc_status", "not_yet") for t in targets]
        elif not extra and re.search(r"거부|주소\s*불명|전하지\s*못|전달\s*(?:불가|못)|연락\s*(?:두절|안\s*돼)", text):
            items += [it(f"/case/{t}_doc_status", "undeliverable") for t in targets]
            prev = _cf(case, "notice_special")
            items.append(it("/case/notice_special", ((prev + " / ") if prev else "") + formal(text)))
        else:
            st["_extra"] = {"targets": targets}
            v, follow, _src = _resolve_dt(slot, text, st, need_time=True)
            st.pop("_extra", None)
            if v:
                for t in targets:
                    items += [it(f"/case/{t}_doc_status", "delivered"), it(f"/case/{t}_received_at", v)]
    return Answer(items, [], follow, flags)


def read_members(c: AnswerCtx) -> Answer:
    text = c.text
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    cnt = member_count(text)
    ms, problem = ([], None) if cnt else _members(text)
    if cnt:
        total, absent, chair_absent = cnt
        if not MEMBER_MIN <= total <= MEMBER_MAX:
            follow = C.ASK["members_range"].format(n=total)
        elif absent >= total:
            follow = C.ASK["members_count"]
        else:
            # 위원 수만 듣는다: 위원장 1 + 위원(나머지). 불참한 분이 누구인지 말하지 않았으면 위원 칸에 둔다.
            chair_off = bool(chair_absent and absent)
            off = absent - (1 if chair_off else 0)  # 위원 칸에 둘 불참 수
            ms = [{"role": "위원장", "position": None, "rank": None, "attendance": "불참" if chair_off else "출석"}]
            ms += [{"role": "위원", "position": None, "rank": None, "attendance": "불참" if i < off else "출석"}
                   for i in range(total - 1)]
    elif problem == "name":
        follow = C.ASK["members_no_name"]
    elif problem == "unclear" or not ms:
        follow = C.ASK["members_count"]
    for i, m in enumerate(ms, start=1):
        items += [it(f"/members/+{i}/role", m["role"]), it(f"/members/+{i}/attendance", m["attendance"])]
        if m["position"]:
            items.append(it(f"/members/+{i}/position", m["position"]))
        if m["rank"]:
            items.append(it(f"/members/+{i}/rank", m["rank"]))
    return Answer(items, [], follow, flags)


def read_gender(c: AnswerCtx) -> Answer:
    case, text, st = c.case, c.text, c.st
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    items, follow, skip = _genders(case, text)
    if skip or items:  # 일부만 말해도 다시 묻지 않는다(선택 질문)
        flags.append("gender")
    if items:
        st["after"] = "gender_check"  # 피해자와 같은 성별 위원 3분의 1 이상(징계령 제5조③) 확인(2026-12-06)
    return Answer(items, [], follow, flags)


def read_recusal(c: AnswerCtx) -> Answer:
    case, text, st = c.case, c.text, c.st
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    flags.append("recusal")
    pend = st.get("pending") or {}
    prior = ""
    # 위원 수만 받은 사건: 말에 나온 사람을 위원 자리에 직위로 적어 아래에서 그 위원을 찾을 수 있게 한다(2026-12-05)
    case, labeled = label_unnamed(case, ((pend.get("text") or "") + ", " if pend.get("need") == "recusal_check" else "") + text)
    for mid, who in labeled:
        if who != "위원장":
            items.append(it(f"/members/{mid}/position", who))
    if pend.get("need") == "recusal_check":  # 제30조 원문을 보여 주고 되물은 뒤의 답
        st.pop("pending", None)
        prior = pend.get("text") or ""
        hos = [int(n) for n in re.findall(r"([1-4])\s*호", text)]
        if hos and not _is_no(text):
            spans = _member_spans(case, text) or _member_spans(case, prior)
            mids = list(dict.fromkeys(mid for _a, _b, mid in spans))
            if mids:  # 위원을 특정하지 못하면 짐작하지 않는다
                by_ho = {ho: d for (_p, ho, d) in RECUSAL_GROUNDS}
                hits0 = {mid: [(f"제{n}호", f"제{n}호", by_ho[f"제{n}호"]) for n in hos] for mid in mids}
                for mb in case["members"]:
                    items.append(it(f"/members/{mb['id']}/recusal", "제척" if mb["id"] in hits0 else "해당 없음"))
                st["after"] = "recusal_advice"
                st["recusal_note"] = recusal_note(case, hits0)
                return Answer(items, [], follow, flags)
        if not _is_no(text):
            text = (prior + ", " + text) if prior else text
    kinds = list(re.finditer(r"제척|기피|회피", text))
    hit: dict[str, str] = {}
    for mb in case["members"]:
        pos = (mb["fields"].get("position") or {}).get("value") or ""
        for k in kinds:
            before = re.split(r"[,.]", text[: k.start()])[-1]
            if pos and pos in before:
                hit[mb["id"]] = k.group(0)
    if kinds and not hit and _is_no(text) and not _member_spans(case, text):
        kinds = []  # 위원을 짚지 않고 '기피 대상자는 없습니다': 제척·기피·회피는 주제어일 뿐이다(2026-12-25)
    reason_hits = {} if kinds else recusal_reasons(case, text)
    if reason_hits:  # '부소대장이 피해자야': 제척 사유(훈령 제30조①)에 해당하는 낱말 → 그 위원은 제척, 조문과 함께 제외 안내
        for mb in case["members"]:
            items.append(it(f"/members/{mb['id']}/recusal", "제척" if mb["id"] in reason_hits else "해당 없음"))
        st["after"] = "recusal_advice"
        st["recusal_note"] = recusal_note(case, reason_hits)
        return Answer(items, [], follow, flags)
    if not _is_no(text) and (not kinds or not hit) and not prior:
        # '없다'가 아닌데 제척 사유·위원을 맞추지 못했으면 훈령 제30조 원문을 보여 주고 어느 호에 해당하는지 되묻는다(2026-12-05)
        st["pending"] = {"need": "recusal_check", "text": text}
        st["after"] = "recusal_check"
    for mb in case["members"]:
        if kinds and not hit:
            v = "확인 필요"  # 누구인지 맞추지 못했으면 '해당 없음'으로 두지 않는다
        elif kinds:
            v = hit.get(mb["id"], "해당 없음")
        else:
            v = "해당 없음" if _is_no(text) else "확인 필요"
        items.append(it(f"/members/{mb['id']}/recusal", v))
    return Answer(items, [], follow, flags)


def read_opinion_office(c: AnswerCtx) -> Answer:
    text = c.text
    it = _it
    items: list[dict] = []
    follow = None
    flags: list[str] = []
    # 처분사전통지서 '제출처'(부서·연락처) — 말 그대로(끝맺음만 뗌)
    items.append(it("/case/opinion_office", re.sub(r"\s*(?:이에요|예요|입니다|이요|요)\.?$", "", text.strip())))
    return Answer(items, [], follow, flags)


def unknown_hearing(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    it = _it
    out = [it("/case/hearing_datetime", None, "unknown")]
    if not _cf(case, "hearing_place"):
        out.append(it("/case/hearing_place", None, "unknown"))
    return out, []


def unknown_doc_delivery(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    slot = q.slot
    it = _it
    pend = st.get("pending") or {}
    targets = (pend.get("extra") or {}).get("targets") or [slot.split("_")[0]]
    if pend.get("slot") == slot:  # 전한 것은 맞고 시각만 모름
        return [x for t in targets for x in (it(f"/case/{t}_doc_status", "delivered"), it(f"/case/{t}_received_at", None, "unknown"))], []
    return [it(f"/case/{t}_doc_status", None, "unknown") for t in targets], []


def unknown_recusal(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    return [_it(f"/members/{m['id']}/recusal", "확인 필요") for m in case["members"]], ["recusal"]


def _order_warning(cf: dict) -> Question | None:
    """서면경고 경로의 5단계: 처분사전통지일 → 의견제출기한 → 제출처."""
    if not rec(cf, "prenotice_date"):
        return _q("prenotice_date")
    if not rec(cf, "opinion_deadline"):
        return _q("opinion_deadline")
    if not rec(cf, "opinion_office"):
        return _q("opinion_office")
    return None


def order(case: dict, state: dict) -> Question | None:
    """5단계: 위원회·징계권자 → 의결요구일 → 개최 일시·장소 → 찾아오는 방법 → 통지 전달 → 위원 수·성별·제척 → 특별 사정. 빈 칸만, 한 번에 하나."""
    cf = case["case_fields"]
    flags = set(state.get("flags", []))
    if route.warning_path(case):  # 징계의결불요구(서면경고) 경로: 위원회를 열지 않는다(2026-12-13, domain/route.py)
        return _order_warning(cf)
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


SPECS = (
    Q("committee", steps=(5,), guide="s05_hearing", late=True, read=read_committee, unknown=("committee_name", "authority_title"), unknown_early="committee_name"),
    Q("referral_date", steps=(5,), late=True, date_only="referral_date", read=read_referral_date, unknown=("referral_date",), unknown_early="referral_date"),
    Q("hearing", steps=(5,), guide="s05_hearing", late=True, read=read_hearing, unknown=unknown_hearing),
    Q("directions", steps=(5,), late=True, read=read_directions, unknown=("hearing_directions",), unknown_early="hearing_directions"),
    Q("notice_delivery", steps=(5,), guide="s05_delivery", late=True, read=read_doc_delivery, unknown=unknown_doc_delivery),
    Q("attend_delivery", steps=(5,), guide="s05_delivery", prior_example=("notice_received_at", "{}에 직접 줬어요"), late=True, read=read_doc_delivery,
      unknown=unknown_doc_delivery),
    Q("notice_special", steps=(5,), guide="s05_delivery", why_from="s05_special", late=True, recount=True, read=read_notice_special, unknown=("notice_special",), unknown_early="notice_special"),
    Q("victim_notice", steps=(5,), late=True, read=read_tracked_date, unknown=("victim_notice_at",)),
    Q("members", steps=(5,), guide="s06_members", late=True, read=read_members, unknown_flags=("members_skip",)),
    Q("gender", steps=(5,), guide="s06_gender", late=True, recount=True, read=read_gender, unknown_flags=("gender",)),
    Q("recusal", steps=(5,), late=True, recount=True, read=read_recusal, unknown=unknown_recusal),
    Q("prenotice_date", steps=(5,), advice="w05_prenotice", late=True, read=read_tracked_date, unknown=("prenotice_date",)),
    Q("opinion_deadline", steps=(5,), late=True, read=read_tracked_date, unknown=("opinion_deadline",)),
    Q("opinion_office", steps=(5,), late=True, read=read_opinion_office, unknown=("opinion_office",)),
)
