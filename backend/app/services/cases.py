"""CaseService: 확정 필드·revision·반복 객체 (PRD §5.4, §6).

UI의 원본 상태는 대화 재해석이 아니라 여기 저장된 확정 데이터다.
"""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from ..domain import fields as F
from ..domain.errors import ApiError, not_found, revision_conflict
from ..domain.util import dumps, loads, new_id, now_utc
from ..repositories.db import Database
from ..rules import engine as rules
from ..domain.util import fingerprint
from ..domain.ranks import is_enlisted
from ..domain import ranks as _ranks
from ..domain import route

SEOUL = ZoneInfo("Asia/Seoul")


def _next_internal_number(db: Database) -> str:
    prefix = datetime.now(SEOUL).strftime("%y%m")
    # 번호는 수로 견준다: 글자로 견주면 '-1000'이 '-999'보다 앞서 같은 번호를 다시 만들고, 그달에는 새 사건을 만들 수 없었다(2026-12-15)
    row = db.q1(
        "SELECT MAX(CAST(substr(internal_number, ?) AS INTEGER)) AS n FROM cases WHERE internal_number LIKE ?",
        (len(prefix) + 2, prefix + "-%"),
    )
    n = int(row["n"]) + 1 if row and row["n"] is not None else 1
    return f"{prefix}-{n:03d}"


def create_case(db: Database) -> dict:
    """신규 임시 사건. step=1 강제, 이름 없이 생성 가능(PRD §3.1)."""
    cid = new_id()
    ts = now_utc()
    with db.tx():
        number = _next_internal_number(db)
        db.x(
            "INSERT INTO cases(id, internal_number, current_step, lifecycle, revision, created_at, updated_at) "
            "VALUES (?, ?, 1, 'active', 1, ?, ?)",
            (cid, number, ts, ts),
        )
        for step in range(1, 11):
            db.x(
                "INSERT INTO case_step_states(case_id, step, state) VALUES (?, ?, ?)",
                (cid, step, "active" if step == 1 else "not_started"),
            )
    return get_case(db, cid)


def _row_case(db: Database, case_id: str):
    row = db.q1("SELECT * FROM cases WHERE id = ?", (case_id,))
    if row is None:
        raise not_found("사건")
    return row


def _collect(db: Database, case_id: str, kind: str, fields: dict[str, dict]) -> list[dict]:
    return [
        {"id": e["id"], "position": e["position"], "fields": fields.get(e["id"], {})}
        for e in db.q(
            "SELECT * FROM case_entities WHERE case_id = ? AND kind = ? AND archived_at IS NULL ORDER BY position",
            (case_id, kind),
        )
    ]


def _get_case_base(db: Database, case_id: str) -> dict:
    row = _row_case(db, case_id)
    facts = db.q("SELECT * FROM case_facts WHERE case_id = ?", (case_id,))
    subject: dict = {}
    case_fields: dict = {}
    entity_fields: dict[str, dict] = {}
    for f in facts:
        cell = {"value": loads(f["value_json"]), "knowledge_state": f["knowledge_state"], "revision": f["revision"]}
        if f["scope"] == "subject":
            subject[f["field_key"]] = cell
        elif f["scope"] == "case":
            case_fields[f["field_key"]] = cell
        else:
            entity_fields.setdefault(f["entity_id"], {})[f["field_key"]] = cell
    steps = [
        {"step": s["step"], "state": s["state"], "needs_review": bool(s["needs_review"])}
        for s in db.q("SELECT * FROM case_step_states WHERE case_id = ? ORDER BY step", (case_id,))
    ]
    snap = db.q1("SELECT * FROM allegation_snapshots WHERE case_id = ? ORDER BY version DESC LIMIT 1", (case_id,))
    title = case_title(subject.get("name", {}).get("value"), subject.get("rank", {}).get("value"), row["internal_number"])
    acts = _collect(db, case_id, "act", entity_fields)
    return {
        "id": row["id"],
        "internal_number": row["internal_number"],
        "title": title,
        "official_number": case_fields.get("official_number", {}).get("value"),
        "service": row["service"],
        "subject_type": row["subject_type"],
        "current_step": row["current_step"],
        "lifecycle": row["lifecycle"],
        "closed_at": row["closed_at"],
        "close_reason": row["close_reason"],
        "revision": row["revision"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "subject": subject,
        "case_fields": case_fields,
        "acts": acts,
        "parties": _collect(db, case_id, "related_party", entity_fields),
        "materials": _collect(db, case_id, "material", entity_fields),
        "awards": _collect(db, case_id, "award", entity_fields),
        "members": _collect(db, case_id, "member", entity_fields),
        "votes": _collect(db, case_id, "vote", entity_fields),
        "lifecycle_reason": row["lifecycle_reason"],
        "lifecycle_since": row["lifecycle_since"],
        "steps": steps,
        "allegation_snapshot": None if snap is None else {
            "id": snap["id"], "version": snap["version"], "act_ids": loads(snap["act_ids_json"]),
            "confirmed_at": snap["confirmed_at"], "is_current": snap["content_fingerprint"] == acts_fingerprint(acts),
            "content": loads(snap["content_json"]),
        },
    }


ALLEGATION_KEYS = ("title", "charge_name", "content", "location", "date_mode", "date_exact", "date_start", "date_end", "date_text")
# 4단계 문안 항목. 값이 있을 때만 스냅샷에 넣어, 이 항목이 생기기 전에 확정한 스냅샷의 지문이 바뀌지 않게 한다.
ALLEGATION_TEXT_KEYS = ("charge_category", "duty_basis", "allegation_text",
                        "time_text", "target", "specific", "circumstance", "count_text", "on_duty", "result", "means",
                        "body_part", "bac", "act_sentence", "polished", "polished_from", "leave_from", "leave_to", "late_arrival", "distance", "classified",
                        "amount", "document", "used_for", "doc_author", "doc_permission", "before_text", "after_text")


def allegation_content(acts: list[dict]) -> list[dict]:
    out = []
    for a in acts:
        row = {"act_id": a["id"], "position": a["position"], **{k: (a["fields"].get(k) or {}).get("value") for k in ALLEGATION_KEYS}}
        for k in ALLEGATION_TEXT_KEYS:
            cell = a["fields"].get(k) or {}
            if cell.get("knowledge_state") == "known" and cell.get("value"):
                row[k] = cell["value"]
        out.append(row)
    return out


def get_case(db: Database, case_id: str) -> dict:
    """사건 정보. 지난 단계마다 남은 '확인할 항목'(open_items)을 붙인다 — 확인할 항목이 남아도 다음 단계로 갈 수 있으므로
    상단 단계 번호에 표시해 알린다(2026-12-03 사용자 요청). 저장하지 않는 계산이다."""
    c = _get_case_base(db, case_id)
    ctx = rules.settings_ctx(db)
    c["steps"] = [{**s, "open_items": rules.open_items(c, s["step"], ctx) if s["step"] < c["current_step"] else []} for s in c["steps"]]
    return c

def acts_fingerprint(acts: list[dict]) -> str:
    return fingerprint(allegation_content(acts))


def _short_rank(rank: str | None) -> str:
    # 병 계급은 사건명에 '병'으로 표기한다(시안: '홍길동 병 징계사건'). 간부는 계급을 그대로('홍길동 소령 징계사건', 2026-12-05 점검).
    r = (rank or "").strip()
    return "병" if r and is_enlisted(r) else r


def case_title(name, rank, internal_number: str) -> str:
    """사건 목록·상세에 같은 이름을 쓰도록 한 곳에서 만든다."""
    return f"{name} {_short_rank(rank)} 징계사건".replace("  ", " ") if name else f"새 사건 · {internal_number}"


def list_cases(db: Database, q: str | None, lifecycle: str | None, step: int | None) -> list[dict]:
    """목록에 필요한 칸만 한 번에 읽는다(사건마다 상세·확인할 항목을 계산하지 않음, 2026-12-05 점검)."""
    where, args = [], []
    if lifecycle:
        where.append("lifecycle = ?"); args.append(lifecycle)
    if step:
        where.append("current_step = ?"); args.append(step)
    rows = db.q("SELECT id, internal_number, current_step, lifecycle, updated_at, revision FROM cases"
                + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY updated_at DESC, id", tuple(args))
    vals: dict[str, dict] = {}
    for f in db.q("SELECT case_id, scope, field_key, value_json FROM case_facts WHERE "
                  "((scope = 'subject' AND field_key IN ('name', 'rank')) OR (scope = 'case' AND field_key = 'official_number'))"):
        vals.setdefault(f["case_id"], {})[f["field_key"]] = loads(f["value_json"])
    out = []
    for r in rows:
        v = vals.get(r["id"], {})
        c = {"id": r["id"], "internal_number": r["internal_number"],
             "title": case_title(v.get("name"), v.get("rank"), r["internal_number"]),
             "official_number": v.get("official_number"), "current_step": r["current_step"],
             "lifecycle": r["lifecycle"], "updated_at": r["updated_at"], "revision": r["revision"]}
        if q:
            hay = " ".join(filter(None, [c["title"], c["internal_number"], c["official_number"] or ""]))
            if q.strip().lower() not in hay.lower():
                continue
        out.append(c)
    # 같은 이름이 있어도 자동 병합하지 않고 중복 가능성만 표시(PRD §3.8).
    names: dict[str, int] = {}
    for c in out:
        names[c["title"]] = names.get(c["title"], 0) + 1
    for c in out:
        c["possible_duplicate"] = names[c["title"]] > 1 and not c["title"].startswith("새 사건")
    return out


def assert_revision(db: Database, case_id: str, expected: int | None) -> int:
    if expected is None:
        raise ApiError(400, "EXPECTED_REVISION_REQUIRED", "expected_revision이 필요합니다.")
    row = _row_case(db, case_id)
    if row["revision"] != expected:
        raise revision_conflict()
    if row["lifecycle"] in ("closed", "archived"):
        raise ApiError(422, "CASE_CLOSED", "종결·보관된 사건은 재개 후 수정할 수 있습니다.")
    return row["revision"]


def bump_revision(db: Database, case_id: str) -> int:
    db.x("UPDATE cases SET revision = revision + 1, updated_at = ? WHERE id = ?", (now_utc(), case_id))
    return db.q1("SELECT revision FROM cases WHERE id = ?", (case_id,))["revision"]


def add_entity(db: Database, case_id: str, kind: str, expected_revision: int) -> tuple[str, int]:
    if kind not in F.KIND_STEP:
        raise ApiError(400, "BAD_KIND", "추가할 수 없는 항목입니다.")
    with db.tx():
        assert_revision(db, case_id, expected_revision)
        had = db.q1("SELECT 1 AS x FROM case_entities WHERE case_id = ? AND kind = ? AND archived_at IS NULL", (case_id, kind)) is not None
        eid = _insert_entity(db, case_id, kind)
        rev = bump_revision(db, case_id)
        _mark_documents_review(db, case_id)
        # 같은 종류가 하나도 없던 예외 진행 단계에 처음 넣는 것은 보완(예: 5단계를 넘긴 뒤 첫 위원)
        if had or not _skipped_step(db, case_id, F.KIND_STEP[kind]):
            _mark_steps_review(db, case_id, {F.KIND_STEP[kind]})
    return eid, rev


def _insert_entity(db: Database, case_id: str, kind: str) -> str:
    pos = db.q1("SELECT coalesce(max(position), 0) AS p FROM case_entities WHERE case_id = ? AND kind = ?", (case_id, kind))["p"] + 1
    eid = new_id()
    db.x("INSERT INTO case_entities(id, case_id, kind, position) VALUES (?, ?, ?, ?)", (eid, case_id, kind, pos))
    return eid


def archive_entity(db: Database, case_id: str, entity_id: str, expected_revision: int) -> int:
    """행위·관련자 등을 현재 대상에서 제외한다. 수정 이력은 보관한다(§4.5)."""
    with db.tx():
        assert_revision(db, case_id, expected_revision)
        row = db.q1("SELECT id, kind FROM case_entities WHERE id = ? AND case_id = ? AND archived_at IS NULL", (entity_id, case_id))
        if row is None:
            raise not_found("항목")
        db.x("UPDATE case_entities SET archived_at = ? WHERE id = ?", (now_utc(), entity_id))
        if row["kind"] == "act":
            # 제외한 행위를 가리키던 관련자 연결도 정리한다.
            for f in db.q("SELECT * FROM case_facts WHERE case_id = ? AND scope = 'related_party' AND field_key = 'linked_act_ids'", (case_id,)):
                ids = [i for i in (loads(f["value_json"]) or []) if i != entity_id]
                db.x("UPDATE case_facts SET value_json = ? WHERE id = ?", (dumps(ids), f["id"]))
        rev = bump_revision(db, case_id)
        _mark_documents_review(db, case_id)
        _mark_steps_review(db, case_id, {F.KIND_STEP[row["kind"]]})
    return rev


def apply_changes(db: Database, case_id: str, changes: list[dict], source_message_id: str | None = None) -> set[int]:
    """검증된 변경을 case_facts에 쓴다. 호출자가 트랜잭션·revision을 관리한다. 변경된 필드의 소속 단계를 돌려준다."""
    if not changes:
        raise ApiError(400, "NO_CHANGES", "변경할 값이 없습니다.")
    rev_row = db.q1("SELECT revision FROM cases WHERE id = ?", (case_id,))
    next_rev = rev_row["revision"] + 1
    ts = now_utc()
    steps: set[int] = set()
    for ch in changes:
        ref = F.parse_path(ch.get("path", ""))
        ks = ch.get("knowledge_state", "known")
        value = F.validate_value(ref, ch.get("value"), ks)
        if ref.spec.key in ("rank", "rank_at_act") and isinstance(value, str):
            if _ranks.is_rank(value):  # 병 줄임말은 정식 명칭으로('상병' → '상등병', 군인사법 제3조제4항)
                value = _ranks.canonical(value)
        if ref.entity_id:
            ent = db.q1(
                "SELECT id FROM case_entities WHERE id = ? AND case_id = ? AND kind = ? AND archived_at IS NULL",
                (ref.entity_id, case_id, ref.scope),
            )
            if ent is None:
                raise ApiError(404, "NOT_FOUND", "항목을 찾을 수 없습니다.", field_errors=[{"path": ref.path}])
        if ref.spec.type == "id_list" and value:
            live = {r["id"] for r in db.q("SELECT id FROM case_entities WHERE case_id = ? AND kind = 'act' AND archived_at IS NULL", (case_id,))}
            if not set(value) <= live:
                raise ApiError(422, "UNKNOWN_ACT", "연결한 행위를 찾을 수 없습니다.", field_errors=[{"path": ref.path}])
        old = db.q1("SELECT value_json, knowledge_state FROM case_facts WHERE case_id = ? AND scope = ? AND entity_id = ? AND field_key = ?",
                    (case_id, ref.scope, ref.entity_id, ref.spec.key))
        # 재검토 표시 단계 = 항목을 실제로 묻는 단계(spec.step). 예외로 넘긴 단계의 빈 칸(값 없음·'모름')을 채우는 것은
        # 보완이라 넣지 않는다 — 상단 '확인 N'이 사라지는 것으로 충분하다(2026-12-06 사용자 요청).
        blank = old is None or old["knowledge_state"] == "unknown"
        if not (blank and _skipped_step(db, case_id, ref.spec.step)):
            steps.add(ref.spec.step)
        seq = db.q1("SELECT coalesce(max(seq), 0) AS n FROM fact_history WHERE case_id = ?", (case_id,))["n"] + 1
        db.x("INSERT INTO fact_history(id, case_id, path, old_value_json, old_state, new_value_json, new_state, message_id, created_at, seq) "
             "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
             (new_id(), case_id, ref.path, old["value_json"] if old else None, old["knowledge_state"] if old else None,
              dumps(value), ks, source_message_id, ts, seq))
        db.x(
            "INSERT INTO case_facts(id, case_id, scope, entity_id, field_key, value_json, knowledge_state, source_message_id, confirmed_at, revision) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(case_id, scope, entity_id, field_key) DO UPDATE SET "
            "value_json = excluded.value_json, knowledge_state = excluded.knowledge_state, "
            "source_message_id = excluded.source_message_id, confirmed_at = excluded.confirmed_at, revision = excluded.revision",
            (new_id(), case_id, ref.scope, ref.entity_id, ref.spec.key, dumps(value), ks, source_message_id, ts, next_rev),
        )
        if ref.scope == "subject" and ref.spec.key == "name":
            db.x("UPDATE cases SET title = ? WHERE id = ?", (value, case_id))
    return steps


def patch_facts(db: Database, case_id: str, expected_revision: int, changes: list[dict]) -> int:
    with db.tx():
        assert_revision(db, case_id, expected_revision)
        steps = apply_changes(db, case_id, changes)
        rev = bump_revision(db, case_id)
        _mark_documents_review(db, case_id)
        _mark_steps_review(db, case_id, steps)
    return rev


def _skipped_step(db: Database, case_id: str, step: int) -> bool:
    """빈 칸을 처음 채우는 것이 보완인 단계인가: 확인할 항목이 남은 채 예외로 넘어갔거나(2026-12-03 사용자 결정: 남은 항목은 보완하면 사라진다)."""
    r = db.q1("SELECT state FROM case_step_states WHERE case_id = ? AND step = ?", (case_id, step))
    if r is not None and r["state"] == "advanced_with_exception":
        return True
    # 프로그램이 업데이트되어 마친 단계에 새로 생긴 질문에 답하는 중(dialogue/resume.py)이면 처음 채우는 것이라 보완이다
    return bool((get_drafts(db, case_id, step).get("dialogue") or {}).get("content", {}).get("resumed"))


def _mark_steps_review(db: Database, case_id: str, steps: set[int]) -> None:
    """이미 진행한 단계의 정보가 바뀌면 그 단계를 '재검토 필요'로 표시한다. 단계를 되돌리지 않는다(§6.5)."""
    for st in steps:
        db.x("UPDATE case_step_states SET needs_review = 1 WHERE case_id = ? AND step = ? "
             "AND state IN ('advanced', 'advanced_with_exception')", (case_id, st))


def acknowledge_review(db: Database, case_id: str, step: int, expected_revision: int) -> int:
    with db.tx():
        assert_revision(db, case_id, expected_revision)
        db.x("UPDATE case_step_states SET needs_review = 0, acknowledged_at = ? WHERE case_id = ? AND step = ?", (now_utc(), case_id, step))
        return bump_revision(db, case_id)


def create_allegation_snapshot(db: Database, case_id: str, expected_revision: int) -> dict:
    """사용자가 확인한 혐의사실 버전을 고정한다. 고지·의결·처분 문서에서 같은 사실을 재사용한다(§4.5, §6.2)."""
    with db.tx():
        assert_revision(db, case_id, expected_revision)
        case = get_case(db, case_id)
        if not case["acts"]:
            raise ApiError(422, "NO_ACTS", "확정할 행위가 없습니다. 행위를 하나 이상 입력해 주세요.")
        n = db.q1("SELECT coalesce(max(version), 0) AS n FROM allegation_snapshots WHERE case_id = ?", (case_id,))["n"] + 1
        sid = new_id()
        content = allegation_content(case["acts"])
        db.x("INSERT INTO allegation_snapshots(id, case_id, version, act_ids_json, content_json, content_fingerprint, confirmed_at, case_revision) "
             "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
             (sid, case_id, n, dumps([a["id"] for a in case["acts"]]), dumps(content), acts_fingerprint(case["acts"]), now_utc(), case["revision"]))
        rev = bump_revision(db, case_id)
    return {"id": sid, "version": n, "case_revision": rev}


LIFECYCLE_ACTIONS = {
    # action: (허용 현재 상태, 다음 상태, 사유 필수, 날짜 필수)
    "suspend": (("active", "waiting"), "suspended", True, True),     # 중지(수사 등) — §3 예외 흐름
    "waiting": (("active",), "waiting", True, False),                 # 회신 대기
    "transfer": (("active", "waiting", "suspended"), "transferred", True, True),  # 이송(실제 송부는 앱이 하지 않음)
    "resume": (("suspended", "waiting", "transferred"), "active", True, True),   # 새 확인 정보로 재개
    "close": (("active",), "closed", True, False),
    "reopen": (("closed",), "active", False, False),
}
LIFECYCLE_LABEL = {"suspend": "절차 중지", "waiting": "회신 대기", "transfer": "이송", "resume": "재개", "close": "종결(보관)", "reopen": "종결 사건 재개"}


def _check_lifecycle_reason(action: str, reason, need_reason: bool) -> None:
    if need_reason and (not isinstance(reason, str) or not reason.strip()):
        code = "CLOSE_REASON_REQUIRED" if action == "close" else "LIFECYCLE_REASON_REQUIRED"
        raise ApiError(422, code, "사유를 입력해 주세요.", field_errors=[{"path": "reason"}])
    if isinstance(reason, str) and len(reason) > 2000:
        raise ApiError(422, "LIFECYCLE_REASON_TOO_LONG", "사유는 2,000자 이내로 입력해 주세요.", field_errors=[{"path": "reason"}])


def _check_lifecycle_date(on) -> None:
    try:
        date.fromisoformat(on or "")
        assert len(on) == 10
    except (ValueError, AssertionError, TypeError) as exc:
        raise ApiError(422, "LIFECYCLE_DATE_REQUIRED", "관련 일자(YYYY-MM-DD)를 입력해 주세요.",
                       field_errors=[{"path": "date"}]) from exc


def _transfer_destination(body: dict) -> str:
    dest = body.get("destination")
    if not isinstance(dest, str) or not dest.strip() or len(dest) > 200:
        raise ApiError(422, "TRANSFER_DESTINATION_REQUIRED", "이송받을 부대·기관을 입력해 주세요.",
                       field_errors=[{"path": "destination"}])
    return dest.strip()


def _check_closable(db: Database, case_id: str, cur: int) -> None:
    """종결(보관)할 수 있는 단계인가."""
    case = get_case(db, case_id)
    # 서면경고(2026-12-13 사용자 요청): 철회했으면 7단계에서, 아니면 경고장을 수여하는 8단계에서 종결(보관)
    warn_end = route.warning_path(case) and (cur == route.WARNING_LAST_STEP
                                              or (cur == 7 and route.withdrawn(case)))
    # 4단계 종결은 징계권자가 징계의결불요구로 최종 결정했을 때만(건의만으로는 안 됨, 2026-12-13 사용자 결정)
    if not (cur == 4 and route.nonref_final(case)) and cur != 10 and not warn_end:
        raise ApiError(422, "CLOSE_NOT_AVAILABLE",
                       "종결은 4단계에서 징계권자가 징계의결불요구로 결정했거나, 서면경고 사건의 경고장 수여(철회했으면 징계권자 조치) 단계, "
                       "또는 10단계 결과 정리에서 할 수 있습니다.")


def set_lifecycle(db: Database, case_id: str, body: dict) -> int:
    """종결은 보관이다. 삭제와 분리한다(§12.6). 중지·대기·이송은 사유·관련 일자를 기록하고 재개할 수 있다(개발계획 §3)."""
    action = body.get("action")
    spec = LIFECYCLE_ACTIONS.get(action)
    if spec is None:
        raise ApiError(400, "BAD_ACTION", "지원하지 않는 상태 변경입니다.")
    allowed, nxt, need_reason, need_date = spec
    with db.tx():
        row = _row_case(db, case_id)
        if row["revision"] != body.get("expected_revision"):
            raise revision_conflict()
        if row["lifecycle"] not in allowed:
            raise ApiError(422, "LIFECYCLE_BLOCKS", f"지금 상태에서는 ‘{LIFECYCLE_LABEL[action]}’을 할 수 없습니다.")
        reason = body.get("reason")
        _check_lifecycle_reason(action, reason, need_reason)
        on = body.get("date")
        if need_date:
            _check_lifecycle_date(on)
        detail = {}
        if action == "transfer":
            detail["destination"] = _transfer_destination(body)
        if action == "close":
            _check_closable(db, case_id, row["current_step"])
            db.x("UPDATE cases SET lifecycle = 'closed', closed_at = ?, close_reason = ?, lifecycle_reason = ?, lifecycle_since = ? WHERE id = ?",
                 (now_utc(), reason.strip(), reason.strip(), now_utc()[:10], case_id))
        elif action == "reopen":
            db.x("UPDATE cases SET lifecycle = 'active', closed_at = NULL, lifecycle_reason = NULL, lifecycle_since = NULL WHERE id = ?", (case_id,))
        else:
            r = reason.strip() if isinstance(reason, str) else None
            db.x("UPDATE cases SET lifecycle = ?, lifecycle_reason = ?, lifecycle_since = ? WHERE id = ?",
                 (nxt, None if nxt == "active" else (r + (f" (이송처: {detail['destination']})" if detail.get("destination") else "")),
                  None if nxt == "active" else on, case_id))
        rev = bump_revision(db, case_id)
        db.x("INSERT INTO case_events(id, case_id, event_type, step, occurred_on, reason, detail_json, case_revision, created_at) "
             "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
             (new_id(), case_id, "lifecycle." + action, row["current_step"], on, reason.strip() if isinstance(reason, str) else None,
              dumps(detail), rev, now_utc()))
        return rev


EVENT_TYPES = {"note": "업무 메모", "delivery": "문서 교부·도달", "reply": "회신 수령", "request": "요청·건의 발송"}


def add_event(db: Database, case_id: str, body: dict) -> dict:
    """사용자가 입력한 실제 업무 이벤트 기록(§8.2). 프로그램이 원본을 검증한 결과로 표시하지 않는다."""
    et = body.get("event_type")
    if et not in EVENT_TYPES:
        raise ApiError(422, "BAD_EVENT_TYPE", "지원하지 않는 기록 종류입니다.")
    text = body.get("text")
    if not isinstance(text, str) or not text.strip() or len(text) > 2000:
        raise ApiError(422, "EVENT_TEXT_REQUIRED", "내용을 2,000자 이내로 입력해 주세요.", field_errors=[{"path": "text"}])
    on = body.get("date")
    if on is not None:
        try:
            date.fromisoformat(on)
        except (ValueError, TypeError) as exc:
            raise ApiError(422, "INVALID_DATE", "일자는 YYYY-MM-DD 형식이어야 합니다.", field_errors=[{"path": "date"}]) from exc
    with db.tx():
        row = _row_case(db, case_id)
        if row["revision"] != body.get("expected_revision"):
            raise revision_conflict()
        rev = bump_revision(db, case_id)
        eid = new_id()
        db.x("INSERT INTO case_events(id, case_id, event_type, step, occurred_on, reason, detail_json, case_revision, created_at) "
             "VALUES (?, ?, ?, ?, ?, ?, '{}', ?, ?)", (eid, case_id, et, row["current_step"], on, text.strip(), rev, now_utc()))
    return {"id": eid, "case_revision": rev}


def list_events(db: Database, case_id: str) -> list[dict]:
    _row_case(db, case_id)
    return [{"id": r["id"], "event_type": r["event_type"], "label": LIFECYCLE_LABEL.get(r["event_type"].split(".")[-1]) if r["event_type"].startswith("lifecycle.") else EVENT_TYPES.get(r["event_type"]),
             "step": r["step"], "date": r["occurred_on"], "reason": r["reason"], "detail": loads(r["detail_json"]), "created_at": r["created_at"]}
            for r in db.q("SELECT * FROM case_events WHERE case_id = ? ORDER BY created_at", (case_id,))]


def _mark_documents_review(db: Database, case_id: str) -> None:
    """정정 영향(PRD §6.5): 기존 생성 버전은 보존하고 재검토 필요만 표시한다."""
    db.x(
        "UPDATE document_versions SET review_required = 1 "
        "WHERE document_id IN (SELECT id FROM documents WHERE case_id = ?) AND case_revision < "
        "(SELECT revision FROM cases WHERE id = ?)",
        (case_id, case_id),
    )


def history(db: Database, case_id: str, path: str | None = None, limit: int = 200) -> list[dict]:
    """사건 정보 변경 이력(최신순). 바로 반영·말로 수정·되돌리기의 근거로 보관한다."""
    rows = db.q("SELECT * FROM fact_history WHERE case_id = ?" + (" AND path = ?" if path else "") + " ORDER BY seq DESC LIMIT ?",
                (case_id, path, limit) if path else (case_id, limit))
    def label(path: str) -> str:
        try:
            return F.parse_path(path).spec.label
        except ApiError:
            return {"acts": "행위", "parties": "관련자", "materials": "자료", "awards": "상벌"}.get(path.split("/")[1], path)
    return [{"id": r["id"], "path": r["path"], "label": label(r["path"]), "old_value": loads(r["old_value_json"]) if r["old_value_json"] else None,
             "old_state": r["old_state"], "new_value": loads(r["new_value_json"]) if r["new_value_json"] else None, "new_state": r["new_state"],
             "message_id": r["message_id"], "created_at": r["created_at"], "seq": r["seq"]} for r in rows]


def get_value(case: dict, path: str):
    ref = F.parse_path(path)
    if ref.scope == "subject":
        return case["subject"].get(ref.spec.key)
    if ref.scope == "case":
        return case["case_fields"].get(ref.spec.key)
    coll = {"act": "acts", "related_party": "parties", "material": "materials", "award": "awards",
            "member": "members", "vote": "votes"}[ref.scope]
    for a in case[coll]:
        if a["id"] == ref.entity_id:
            return a["fields"].get(ref.spec.key)
    return None


def save_draft(db: Database, case_id: str, step: int, widget: str, content) -> str:
    _row_case(db, case_id)
    ts = now_utc()
    db.x(
        "INSERT INTO draft_inputs(case_id, step, widget_id, content_json, saved_at) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT(case_id, step, widget_id) DO UPDATE SET content_json = excluded.content_json, saved_at = excluded.saved_at",
        (case_id, step, widget, dumps(content), ts),
    )
    return ts


def get_drafts(db: Database, case_id: str, step: int) -> dict:
    return {
        r["widget_id"]: {"content": loads(r["content_json"]), "saved_at": r["saved_at"]}
        for r in db.q("SELECT * FROM draft_inputs WHERE case_id = ? AND step = ?", (case_id, step))
    }
