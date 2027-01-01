"""사건 정보와 문서 글의 남은 불일치(2027-01-01 사용자 결정: 작성 완료 때 반드시 걸러 알린다).

저장해 둔 표시가 아니라 지금 사건에서 계산한다. 어느 길(대화·한글·되돌리기)로 바뀌었든 같은 답이 나온다. 고치지는 않는다.
① 직접 고친 혐의사실 문장에 반영되지 않은 사실(기준: 문장과 맞았던 때의 프로그램 문장 sentence_from)
② 그 문장의 일자·시각이 사건 정보의 일자·시각과 하나도 겹치지 않음
③ 징계건명이 지금 계급의 표(별표 7 간부·별표 8 병)에 없음(계급을 고친 뒤)
"""
from __future__ import annotations

import re

from ..domain.util import known

_DATE = re.compile(r"(\d{4})(?:\.|년)\s*(\d{1,2})(?:\.|월)\s*(\d{1,2})(?:\.|일)?")
_ISO = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
TABLE = {"officer": "별표 7(장교·준사관·부사관)", "enlisted": "별표 8(병)"}


def _dates(text: str) -> dict[tuple[int, ...], str]:
    return {tuple(map(int, m.groups())): "{}. {}. {}.".format(*map(int, m.groups())) for rx in (_DATE, _ISO) for m in rx.finditer(text or "")}


def _times(text: str) -> dict[str, str]:
    from ..dialogue import revise as RV  # noqa: PLC0415
    return {str(t.canon): str(t.canon) for t in RV.tokens(text or "", "time") if re.fullmatch(r"\d{2}:\d{2}", str(t.canon))}


def _apart(nth: int, name: str, said: dict, fact: dict) -> str | None:
    if not said or not fact or set(said) & set(fact):
        return None
    return f"{nth}항 혐의사실 문장의 {name}({', '.join(said.values())})가 사건 정보의 {name}({', '.join(fact.values())})와 달라요."


def act_mismatches(case: dict) -> list[dict]:
    from ..dialogue import directedit as DE  # noqa: PLC0415
    out = []
    for a in case.get("acts") or []:
        f = a["fields"]
        sent = known(f.get("act_sentence"))
        if not sent:
            continue
        nth, texts = a["position"], []
        src = known(f.get("sentence_from"))
        left = DE.resync(sent, src, DE.rule(case, a, f))[1] if src else []
        if left:
            texts.append(f"{nth}항 혐의사실 문장에 고친 내용({DE.shown(left)})이 들어가 있지 않아요.")
        day = " ".join(str(known(f.get(k)) or "") for k in ("date_exact", "date_start", "date_end"))
        clock = " ".join(str(known(f.get(k)) or "") for k in ("time_text", "leave_from", "leave_to"))
        texts += [x for x in (_apart(nth, "일자", _dates(sent), _dates(day)), _apart(nth, "시각", _times(sent), _times(clock))) if x and not left]
        out += [{"kind": "sentence", "act_id": a["id"], "text": t, "quote": sent} for t in texts]
    return out


def charge_mismatches(case: dict) -> list[dict]:
    from ..dialogue import charges as CH  # noqa: PLC0415
    cls, out = CH.subject_class(case), []
    for a in case.get("acts") or []:
        cat = known(a["fields"].get("charge_category"))
        if not cls or not cat or CH.match_official(cat, cls) or not CH.match_official(cat):
            continue  # 계급을 모르거나, 표에 있거나, 애초에 공식 건명이 아닌 옛 값(결론 문장 알림이 따로 있음)
        near = ", ".join(f"‘{x}’" for x in CH.nearest_official(cat, cls))
        out.append({"kind": "charge", "act_id": a["id"], "quote": cat,
                    "text": f"{a['position']}항 징계건명 ‘{cat}’은(는) 지금 계급에 쓰는 훈령 {TABLE[cls]}에 없어요." + (f" 가까운 건명: {near}." if near else "")})
    return out


def in_document(case: dict, blob: str | None) -> list[dict]:
    """이 문서에 쓰인 글의 불일치만. blob: 문서 값 묶음(None이면 모두)."""
    flat = None if blob is None else re.sub(r"\s+", "", blob)
    return [m for m in act_mismatches(case) + charge_mismatches(case)
            if flat is None or re.sub(r"\s+", "", m["quote"]).removeprefix("그럼에도불구하고").removeprefix("징계혐의자는").rstrip(".") in flat]
