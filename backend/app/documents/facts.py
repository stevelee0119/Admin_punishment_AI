"""여러 서식이 함께 쓰는 사건 사실: 확정한 혐의사실 문장, 징계건명, 출석장소."""
from __future__ import annotations

from ..domain.casefields import case_value
from ..dialogue.charges import said_category
from ..services import allegation
from .common import Missing, _join
from ..domain.util import known as v


# 단계별 주어(사용자 결정 2026-12-02): 사실조사결과 보고까지(1~4단계) '징계혐의자', 의결요구~징계위원회(5~6단계)
# '징계심의대상자', 처분·교부 이후(8단계~) '징계대상자'. 저장한 스냅샷은 바꾸지 않고 서식에 그릴 때만 바꾼다.
TERM_FACT, TERM_HEARING, TERM_DISPOSITION = "징계혐의자", "징계심의대상자", "징계대상자"


def with_term(rows: list[str], term: str) -> list[str]:
    return rows if term == TERM_FACT else [r.replace(TERM_FACT, term) for r in rows]


def _snapshot_rows(case, m: Missing, term: str = TERM_FACT) -> list[str]:
    """확정한 혐의사실 스냅샷. 확정 전이거나 이후 행위가 바뀌었으면 빠진 항목으로 알린다(서식에는 표시하지 않음).
    term: 문장 주어(단계별, with_term 참고)."""
    return with_term(_snapshot_rows_raw(case, m), term)


def _snapshot_rows_raw(case, m: Missing) -> list[str]:
    snap = case.get("allegation_snapshot")
    if not snap:
        m.items.append({"path": "allegation_snapshot", "label": "혐의사실 확정(4단계)"})
        return []
    if not snap["is_current"]:
        m.items.append({"path": "allegation_snapshot", "label": "혐의사실 재확정(확정 뒤 행위가 바뀜)"})
    rows = []
    pos = (case["case_fields"].get("allegation_position") or {})
    content = snap.get("content", [])
    if any(a.get("allegation_text") or a.get("specific") for a in content):  # 기재례 ① 직책 문장(저장한 것, 없으면 사건 정보로)
        rows.append(pos["value"] if pos.get("knowledge_state") == "known" and pos.get("value") else allegation.position_text(case)[0])
    written = [a for a in content if a.get("allegation_text") or a.get("specific")]
    if written and len(written) == len(content) and allegation.grouped(case):
        # 같은 징계건명의 사실은 2단계 마지막 정리 뒤에 한 항으로 묶는다(2026-12-14 사용자 요청, allegation.group_rows)
        return rows + allegation.group_rows([(a.get("charge_category"), a.get("allegation_text")
                                              or allegation.compose_act(case, allegation.act_from_snapshot(a)),
                                              allegation.act_from_snapshot(a)["fields"]) for a in content])
    for a in content:
        if a.get("allegation_text") or a.get("specific"):  # 저장한 문안, 없으면 대화로 모인 사실 요소로 엮은 기재례 문장
            head = f"{a['position']}. {a['charge_category']}" if a.get("charge_category") else f"{a['position']}."
            rows.append(head + "\n" + (a.get("allegation_text") or allegation.compose_act(case, allegation.act_from_snapshot(a))))
            continue
        mode = a.get("date_mode")
        d = {"exact": a.get("date_exact"), "range": f"{a.get('date_start')} ~ {a.get('date_end')}", "free_text": a.get("date_text")}.get(mode)
        what = a.get("content") or a.get("title") or ""
        loc = a.get("location")
        rows.append(f"{a['position']}. {_join(d, (loc + '에서') if loc else None, what)}".strip())
    return rows


def _charges(case) -> str | None:
    return ", ".join(_charge_names(case)) or None


def act_charges(case) -> list[str | None]:
    """행위마다 고른 징계건명(행위 내용은 건명이 아님)."""
    return [v(a["fields"].get("charge_category")) or v(a["fields"].get("charge_name")) for a in case["acts"]]


def _charge_names(case) -> list[str]:
    snap = case.get("allegation_snapshot")
    acts = snap.get("content", []) if snap else []
    # 징계건명은 2단계에서 고른 건명(charge_category)이다. 행위 내용(title)을 건명으로 쓰지 않는다(사용자 의견 2026-12-02).
    names = [n for n in (a.get("charge_category") or a.get("charge_name") for a in acts) if n]
    if not names:
        names = [n for n in act_charges(case) if n]
    # 예전 판에서 말 전체('…으로 해줘')가 건명으로 저장된 값도 건명만 쓴다(2026-12-04 사용자 점검).
    names = [said_category(n) or n for n in names]
    return list(dict.fromkeys(names))


def hearing_place_text(case) -> str | None:
    """출석장소에 찾아오는 방법을 괄호로 덧붙인다(2026-12-05 사용자 요청: '대대 본부 회의실(내비게이션 목적지 : 남성대 교회)').
    출석통지서와 피해자 개최일시 안내에 같이 쓴다. 장소를 모르면 None(방법만으로 장소를 채우지 않음)."""
    place = case_value(case, "hearing_place")
    if not place:
        return None
    how = (case_value(case, "hearing_directions") or "").strip()
    if not how or how in place:
        return place
    return f"{place}({how})"
