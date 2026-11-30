"""재설계(2026-11-30) 1~4단계 공식 서식 채움: 별지 제2호 확인서, 제4호 경고장, 제5호 징계절차 중지결정서, 붙임 「징계혐의사실」.

- 칸 위치는 공개 별지 원본(packages/content/raw/forms/ADM_3084)의 머리글 문구를 기준으로 한다(official.py).
- 작성자·징계권자 정보는 최초 등록 때 받은 설정값(case["settings"])을 쓰고, 사건별 작성자 수정(case/writer_override)이 있으면 그것을 쓴다.
- 비어 있는 값은 서식 칸을 비워 둔다(누락 목록으로 알림). 체크란은 사용자가 확인한 경우에만 표시한다.
"""
from __future__ import annotations

import re
from functools import lru_cache

from ..domain.fields import VIOLATION_TYPES
from .catalog_b2 import Missing, _fmt_date, v
from .catalog_c import _snapshot_rows

# 별지 제2호 비위유형 행의 시작 문구(서식 원본 순서와 같은 순서) — VIOLATION_TYPES와 짝
_VT_LABELS = ("「군인사법」 제56조의2(「군무원인사법」 제37조의2)제1항제1호", "「군인사법」 제56조의2(「군무원인사법」 제37조의2)제1항제2호",
              "성폭력 범죄", "성희롱 또는 성매매", "음주운전 또는 음주측정 불응", "재산등록 및 주식의 매각", "부작위 또는 직무태만",
              "「공무원 행동강령」 제13조의3에 따른 부당한 행위(", "성 관련 비행사실", "채용관련 비리행위", "부정청탁금지법에 따른",
              "직무상 비밀이나 미공개정보")
_BOX = re.compile(r"\[\s*\]")


def _cf(case, k):
    return v(case["case_fields"].get(k))


def _set(case, k):
    return case.get("settings", {}).get(k)


def writer(case) -> dict:
    ov = _cf(case, "writer_override")
    if ov and ov.count("|") == 3:
        u, p, r, n = (x.strip() for x in ov.split("|"))
        return {"unit": u, "position": p, "rank": r, "name": n}
    return {k: _set(case, "writer." + k) or "" for k in ("unit", "position", "rank", "name")}


@lru_cache(maxsize=1)
def _form2_rows() -> dict[str, str]:
    """별지 제2호 원본에서 체크란이 있는 칸의 원래 문구(머리글 매칭용)를 읽는다."""
    from . import layout  # noqa: PLC0415
    from .service import FORMS_DIR  # noqa: PLC0415
    d = layout.extract((FORMS_DIR / "ADM_3084" / "별지2.hwpx").read_bytes())
    out = {}
    for b in layout.walk(d):
        if b["type"] == "table":
            for c in b["cells"]:
                t = "".join(r["text"] for blk in c["blocks"] if blk["type"] == "p" for r in blk["runs"])
                out[re.sub(r"\s+", "", t)] = t
    return out


def _row(prefix: str) -> str:
    key = re.sub(r"\s+", "", prefix)
    for k, t in _form2_rows().items():
        if k.startswith(key):
            return t
    raise KeyError(prefix)


def _check(text: str, yes: bool) -> str:
    """'[ ] 해당함, [ ] 해당 없음'에서 해당하는 쪽 칸에 √를 넣는다."""
    i = 0

    def sub(m):
        nonlocal i
        i += 1
        return "[√]" if (i == 1) == yes else "[ ]"
    return _BOX.sub(sub, text, count=2)


def official_d35(case):
    """별지 제2호서식 확인서(훈령 제20조: 징계의결등 요구 시 관할 징계위원회에 제출)."""
    from .official import Ops  # noqa: PLC0415

    m = Missing()
    s = case["subject"]
    unit = m.need("/subject/unit", "소속", v(s.get("unit")))
    rank = m.need("/subject/rank", "계급", v(s.get("rank")))
    name = m.need("/subject/name", "성명", v(s.get("name")))
    sn = v(s.get("service_number"))
    unit_at = v(s.get("unit_at_act")) or unit
    rank_at = v(s.get("rank_at_act")) or rank
    cells = [("소속", "below!", f"(현재) {unit}\n(혐의 당시) {unit_at}"),
             ("계급(군번)", "below!", f"(현재) {rank}({sn or '      '})\n(혐의 당시) {rank_at}"),
             ("성명", "below", name)]
    vt = case["case_fields"].get("violation_types") or {}
    if vt.get("knowledge_state") == "known":
        chosen = set(vt.get("value") or [])
        for code, label in zip(VIOLATION_TYPES, _VT_LABELS):
            orig = _row(label)
            cells.append((orig, "inline", _check(orig, code in chosen)))
    else:
        m.items.append({"path": "/case/violation_types", "label": "비위유형 해당 여부"})
    sur = _cf(case, "surcharge_applicable")
    if sur in ("yes", "no"):
        orig = _row("대상 여부(")
        cells.append((orig, "inline", _check(orig, sur == "yes")))
    crim = _cf(case, "criminal_status")
    if crim:
        cells.append((_row("형사처벌 및 변상책임 이행 상황 등"), "right", crim))
    if _cf(case, "award_status") == "exists":
        awards = [a for a in case.get("awards", []) if v(a["fields"].get("award_type")) == "상"]
        puns = [a for a in case.get("awards", []) if v(a["fields"].get("award_type")) == "벌"]
        if awards:
            cells += [("포상일", "below", "\n".join(_fmt_date(v(a["fields"].get("award_date"))) or "" for a in awards)),
                      ("포상 종류", "below", "\n".join(v(a["fields"].get("content")) or "" for a in awards))]
        if puns:
            cells += [("날짜", "below", "\n".join(_fmt_date(v(a["fields"].get("award_date"))) or "" for a in puns)),
                      ("종류", "below", "\n".join(v(a["fields"].get("content")) or "" for a in puns))]
    conduct, mitig = _cf(case, "conduct"), _cf(case, "mitigation")
    if conduct:
        cells.append((_row("근무실적, 직무수행 능력"), "inline", conduct))
    else:
        m.items.append({"path": "/case/conduct", "label": "혐의자의 평소 행실"})
    if mitig:
        cells.append((_row("그 밖의 정상 참작 사유 기재"), "inline", mitig))
    w = writer(case)
    if not all(w.values()):
        m.items.append({"path": "settings.writer", "label": "작성자(소속·직책·계급·성명)"})
    sign = _row("년월일")
    cells.append((sign, "inline", f"      년         월         일\n소속 {w['unit']}   직책 {w['position']}   계급 {w['rank']}   성명 {w['name']}   (서명 또는 인)"))
    ops = Ops(cells=cells)
    preview = {"subject": f"{unit} {rank} {name}", "writer": " ".join(w.values()), "__ops__": ops}
    return preview, m.items


def official_d33(case):
    """별지 제4호서식 경고장(훈령 제21조: 의결 불요구 후 경고장 수여). 작성요령 ①~⑩을 따른다."""
    from .official import Ops  # noqa: PLC0415

    m = Missing()
    s = case["subject"]
    unit = m.need("/subject/unit", "소속", v(s.get("unit")))
    rank = m.need("/subject/rank", "계급", v(s.get("rank")))
    name = m.need("/subject/name", "성명", v(s.get("name")))
    unit_at = v(s.get("unit_at_act"))
    unit_txt = unit + (f"({unit_at})" if unit_at and unit_at != unit else "")  # ② 전 소속은 괄호
    sn = v(s.get("service_number")) or ""
    pos = v(s.get("position")) or ""
    charges = [v(a["fields"].get("charge_category")) or v(a["fields"].get("charge_name")) for a in case["acts"]]
    charge = ", ".join(c for c in charges if c)
    duty = m.need("/case/subject_duty", "징계혐의자의 임무", _cf(case, "subject_duty"))
    facts = _snapshot_rows(case, m) if case.get("allegation_snapshot") else [
        v(a["fields"].get("allegation_text")) or v(a["fields"].get("content")) or "" for a in case["acts"]]
    fact_txt = "\n".join(f for f in facts if f).rstrip(". ")
    reason = m.need("/case/not_required_reason", "경고에 그치는 참작사항", _cf(case, "not_required_reason"))
    future = _cf(case, "future_attitude") or ""
    auth = " ".join(x for x in (_set(case, "authority.title"), _set(case, "authority.rank"), _set(case, "authority.name")) if x)
    if not auth:
        m.items.append({"path": "settings.authority", "label": "징계권자 직위·계급·성명"})
    ops = Ops(replace_para=[
        ("② 소", f"  ② 소     속 : {unit_txt}"),
        ("계     급 :", f"     계     급 : {rank}        {name}"),
        ("군     번 :", f"     군     번 : {sn}"),
        ("직     책 :", f"     직     책 : {pos}"),
        ("징계건명:", f"    징계건명: {charge}"),
        ("③", f"  ③ {duty}"),
        ("④", f"  ④ {fact_txt} 엄중 문책하여야 할 것이나"),
        ("⑥", f"  ⑥ {reason}"),
        ("⑦", f"  ⑦ {future}"),
        ("⑧", f"⑧  {auth}            직  인" if auth else "⑧  직     위             계    급               성    명                   직  인"),
    ])
    return {"subject": f"{unit} {rank} {name}", "charge": charge, "__ops__": ops}, m.items


def official_d36(case):
    """별지 제5호서식 징계절차 중지결정서(훈령 제23조: 절차를 중지한 경우 기록에 첨부)."""
    from .official import Ops  # noqa: PLC0415

    m = Missing()
    s = case["subject"]
    unit = m.need("/subject/unit", "소속", v(s.get("unit")))
    rank = m.need("/subject/rank", "계급", v(s.get("rank")))
    name = m.need("/subject/name", "성명", v(s.get("name")))
    charges = [v(a["fields"].get("charge_category")) or v(a["fields"].get("charge_name")) or v(a["fields"].get("title")) for a in case["acts"]]
    facts = [v(a["fields"].get("allegation_text")) or v(a["fields"].get("content")) or "" for a in case["acts"]]
    reason = m.need("/case/stop_reason", "중지사유", _cf(case, "stop_reason"))
    cells = [("소  속", "right", unit), ("계  급", "right", rank), ("군  번", "right", v(s.get("service_number")) or ""),
             ("성 명", "right", name), ("징계건명", "right", ", ".join(c for c in charges if c)),
             ("징계혐의사실(징계심의대상사실)", "right", "\n".join(f"{i + 1}. {f}" for i, f in enumerate(facts) if f)),
             ("중지사유", "right", reason)]
    # '징계번호' 문단은 표를 품고 있어 문단 교체 대신 글자 바꾸기로 채운다.
    sub = [("징계번호 : 20    -", f"징계번호 : {_cf(case, 'official_number')}")] if _cf(case, "official_number") else []
    repl = [("부 대 명", _set(case, "unit.name"))] if _set(case, "unit.name") else []
    return {"subject": f"{unit} {rank} {name}", "reason": reason, "__ops__": Ops(cells=cells, replace_para=repl, substr=sub)}, m.items


def d09a(case):
    """붙임 「징계혐의사실」(별지 제1호서식이 ‘붙임’으로 지정). 공식 양식이 없어 기재례 형식의 본문만 둔다."""
    m = Missing()
    return {"facts_block": _snapshot_rows(case, m) if case.get("allegation_snapshot") else _draft_rows(case)}, m.items


def _draft_rows(case) -> list[str]:
    """혐의사실 확정 전: 저장한 문안이 있으면 그것을, 없으면 대화로 모인 사실 요소로 엮은 기재례 문장을 보여 준다(1단계부터)."""
    from ..services import allegation  # noqa: PLC0415
    rows = [_cf(case, "allegation_position") or allegation.position_text(case)[0]]
    for a in case["acts"]:
        f = a["fields"]
        head = f"{a['position']}. {v(f.get('charge_category'))}" if v(f.get("charge_category")) else f"{a['position']}."
        rows.append(head + "\n" + (v(f.get("allegation_text")) or allegation.compose_act(case, a)))
    return rows


def only_request(case):
    ok = _cf(case, "referral_decision") == "request"
    return ok, None if ok else "‘의결요구 절차로 진행’을 정한 경우에 만듭니다(징계위원회 제출용)."


def only_warning(case):
    ok = _cf(case, "referral_decision") == "not_required" and _cf(case, "warning_planned") == "yes"
    return ok, None if ok else "의결을 요구하지 않고 경고장을 주기로 한 경우에 만듭니다(훈령 제21조)."
