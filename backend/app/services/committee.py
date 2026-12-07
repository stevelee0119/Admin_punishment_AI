"""위원회 표결 계산(§4.7, §8.2 vote-calculations)과 수신처 후보(§4.12).

표결 계산
- 군인징계령 제14조제3항의 방식(가장 불리한 의견부터 차례로 더해 출석위원 과반수에 이르는 지점)을 참고로 집계한다.
- 처분 경중 순서(군인사법 제57조제2항의 열거 순서)와 기간 비교, 기권·무효표·동률·정족수 판단은 법무 검토 전이다.
  따라서 결과는 항상 'needs_confirmation'이며, 사용자가 '이 결과를 의결서 초안에 반영'해야 저장된다.
- 계산은 위원회의 의결행위를 대신하지 않는다. 채택 시 계산 당시 사건 revision과 입력 지문이 그대로인지 다시 확인한다.
"""
from __future__ import annotations

import re

from ..domain.errors import ApiError, not_found, revision_conflict
from ..domain.fields import DISPOSITIONS
from ..domain.util import dumps, fingerprint, loads, new_id, now_utc
from ..repositories.db import Database
from . import cases as case_svc

SOURCE_IDS = ["DEC_MDD:제14조", "LAW_MPA:제57조"]


def _val(cell):
    return cell.get("value") if cell and cell.get("knowledge_state") == "known" else None


def _period_days(p: str | None) -> float | None:
    if not p:
        return 0.0
    m = re.fullmatch(r"\s*(\d{1,3})\s*(일|개월|월)?\s*", p)
    if not m:
        return None
    n = int(m.group(1))
    return n * 30.0 if (m.group(2) or "") in ("개월", "월") else float(n)


def _inputs(case: dict) -> dict:
    votes = []
    for vt in case.get("votes", []):
        f = vt["fields"]
        votes.append({"id": vt["id"], "disposition": _val(f.get("disposition")), "period": _val(f.get("period")),
                      "count": _val(f.get("count"))})
    members = [{"id": m["id"], "role": _val(m["fields"].get("role")), "attendance": _val(m["fields"].get("attendance")),
                "member_type": _val(m["fields"].get("member_type")), "recusal": _val(m["fields"].get("recusal"))}
               for m in case.get("members", [])]
    return {"votes": votes, "members": members}


def ordered_votes(case: dict) -> list[dict]:
    """기록된 표결을 불리한 의견(무거운 처분·긴 기간)부터 늘어놓는다(징계령 제14조제3항의 더하는 순서, calculate와 같은 기준).
    처분이나 표 수가 빠진 의견은 뺀다."""
    rows = []
    for v in _inputs(case)["votes"]:
        if not v["disposition"] or v["count"] in (None, "") or v["disposition"] not in DISPOSITIONS:
            continue
        rows.append({**v, "count": int(v["count"]), "severity": DISPOSITIONS.index(v["disposition"]), "days": _period_days(v["period"]) or 0.0})
    rows.sort(key=lambda r: (r["severity"], -r["days"]))
    return rows


def calculate(db: Database, case_id: str) -> dict:
    case = case_svc.get_case(db, case_id)
    inp = _inputs(case)
    warnings: list[str] = []
    rows = []
    for v in inp["votes"]:
        if not v["disposition"] or v["count"] in (None, ""):
            warnings.append("처분 종류나 표 수가 빠진 의견은 집계에서 뺐습니다.")
            continue
        days = _period_days(v["period"])
        if days is None:
            warnings.append(f"‘{v['period']}’ 기간을 비교할 수 없어 같은 처분 안의 순서를 정하지 못했습니다.")
        rows.append({**v, "count": int(v["count"]), "severity": DISPOSITIONS.index(v["disposition"]), "days": days or 0.0})
    if not rows:
        raise ApiError(422, "NO_VOTES", "처분 종류와 표 수를 입력한 의견이 없습니다.")
    rows.sort(key=lambda r: (r["severity"], -r["days"]))  # 불리한 의견(무거운 처분·긴 기간)부터
    attending = [m for m in inp["members"] if m["attendance"] == "출석"]
    total = sum(r["count"] for r in rows)
    base = len(attending) if attending else total
    if attending and total != len(attending):
        warnings.append(f"표 수 합계({total})가 입력한 출석위원 수({len(attending)})와 다릅니다. 기권·무효표 처리 기준은 법무 검토 전입니다.")
    if not attending:
        warnings.append("출석위원을 입력하지 않아 표 수 합계를 출석위원 수로 보고 계산했습니다.")
    majority = base // 2 + 1
    cum, result = 0, None
    table = []
    for r in rows:
        cum += r["count"]
        table.append({"disposition": r["disposition"], "period": r["period"], "count": r["count"], "cumulative": cum})
        if result is None and cum >= majority:
            result = {"disposition": r["disposition"], "period": r["period"]}
    if result is None:
        warnings.append("어느 지점에서도 출석위원 과반수에 이르지 못했습니다. 결과를 정하지 않았습니다.")
    members = inp["members"]
    checks = []
    if members:
        chair = any(m["role"] == "위원장" for m in attending)
        nco = sum(1 for m in attending if m["member_type"] == "부사관")
        checks = [f"위원 {len(members)}명 중 출석 {len(attending)}명", f"위원장 출석: {'예' if chair else '아니오'}",
                  f"부사관 위원 출석: {nco}명", "정족수·구성 판정은 법무 검토 전이라 하지 않습니다."]
    out = {"status": "needs_confirmation", "result": result, "table": table, "majority": majority, "base": base,
           "checks": checks, "warnings": list(dict.fromkeys(warnings)), "source_ids": SOURCE_IDS,
           "notice": "군인징계령 제14조제3항 방식의 참고 집계입니다. 처분 경중 순서·기권·동률·정족수 기준은 법무 검토 전입니다. "
                     "계산은 위원회 의결을 대신하지 않으며, ‘이 결과를 의결서 초안에 반영’해야 저장됩니다."}
    cid = new_id()
    db.x("INSERT INTO vote_calculations(id, case_id, case_revision, input_fingerprint, input_json, result_json, created_at) "
         "VALUES (?, ?, ?, ?, ?, ?, ?)", (cid, case_id, case["revision"], fingerprint(inp), dumps(inp), dumps(out), now_utc()))
    return {"id": cid, "case_revision": case["revision"], **out}


def accept(db: Database, case_id: str, calc_id: str, expected_revision: int) -> int:
    row = db.q1("SELECT * FROM vote_calculations WHERE id = ? AND case_id = ?", (calc_id, case_id))
    if row is None:
        raise not_found("표결 계산")
    case = case_svc.get_case(db, case_id)
    if case["revision"] != expected_revision:
        raise revision_conflict()
    if row["case_revision"] != case["revision"] or row["input_fingerprint"] != fingerprint(_inputs(case)):
        raise ApiError(409, "CALCULATION_STALE", "표결 입력이 바뀌었습니다. 다시 계산해 주세요.")
    res = loads(row["result_json"])["result"]
    if not res:
        raise ApiError(422, "NO_RESULT", "계산 결과가 없어 반영할 수 없습니다.")
    changes = [{"path": "/case/decision_disposition", "value": res["disposition"], "knowledge_state": "known"}]
    changes.append({"path": "/case/decision_period", "value": res["period"], "knowledge_state": "known"} if res.get("period")
                   else {"path": "/case/decision_period", "value": None, "knowledge_state": "not_applicable"})
    rev = case_svc.patch_facts(db, case_id, expected_revision, changes)
    db.x("UPDATE vote_calculations SET accepted_at = ? WHERE id = ?", (now_utc(), calc_id))
    return rev


# ---------- 수신처 후보(§4.12) ----------
PURPOSES = {"approval": "승인 건의", "order": "인사명령 통보", "edu": "입소 의뢰", "report": "결과보고",
            "numbering": "징계번호 부여", "appeal": "항고 접수"}


def routes(db: Database, purpose: str) -> dict:
    """검토된 부대 디렉터리는 아직 없다. 사용자가 설정에 등록한 경로(user_configured)만 후보로 보이며,
    없으면 '수신처 확인 필요'를 돌려준다. 부대 이름에서 계층을 추론하지 않는다."""
    if purpose not in PURPOSES:
        raise ApiError(400, "BAD_PURPOSE", "지원하지 않는 목적입니다.")
    r = db.q1("SELECT value_json FROM settings WHERE key = 'recipient.routes'")
    configured = loads(r["value_json"]) if r else []
    cands = [{"id": f"user:{i}", "destination": x["destination"], "verification_state": "user_configured",
              "basis": "설정에서 사용자가 등록한 수신처(검증된 디렉터리 아님)"}
             for i, x in enumerate(configured) if x.get("purpose") == purpose and x.get("destination")]
    return {"purpose": purpose, "label": PURPOSES[purpose], "routes": cands,
            "status": "candidates" if cands else "needs_confirmation",
            "notice": "검토된 부대 매핑이 없어 수신처를 자동으로 정하지 않습니다. 확인한 수신처를 직접 입력하거나 설정에 등록한 후보에서 고르세요."}


def validate_route_settings(value) -> list[dict]:
    if not isinstance(value, list) or len(value) > 50:
        raise ApiError(400, "BAD_ROUTES", "수신처 목록 형식이 올바르지 않습니다.")
    out = []
    for x in value:
        if (not isinstance(x, dict) or x.get("purpose") not in PURPOSES or not isinstance(x.get("destination"), str)
                or not x["destination"].strip() or len(x["destination"]) > 200):
            raise ApiError(400, "BAD_ROUTES", "수신처 항목 형식이 올바르지 않습니다.")
        out.append({"purpose": x["purpose"], "destination": x["destination"].strip()})
    return out
