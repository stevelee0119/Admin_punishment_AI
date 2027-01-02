"""한글에서 고쳐 저장한 파일 되가져오기."""
from __future__ import annotations

import json
import re
from pathlib import Path

from ..domain import ranks
from ..domain.errors import not_found
from ..domain.util import loads
from ..repositories.db import Database
from ..services import allegation as AL
from . import agree, facts, hwpimport, official
from .templates import ROLES, TemplateDef, _apply_overrides, _template_of, doc_overrides, editable_keys
from .versions import HANGUL_MARK, _render, _version_row, _with_context, load_blob, store_version


# --- 한글에서 고쳐 저장한 파일 되가져오기(2026-12-12 사용자 요청) ---
# 사용자 결정: ① 혐의사실 문장을 고치면 혐의사실 자체를 고친다(이후 모든 문서에 반영) ② 여러 문서에 쓰이는 값(징계혐의자 계급·성명·
# 소속·직책·군번)은 사건 정보를 고친다 ③ 그 밖의 칸은 그 문서에만(문서 초안 직접 고치기와 같은 doc_overrides)
# ④ 서식 칸 밖의 수정(문구·줄·글자 모양)은 저장한 파일을 그 문서로 쓴다(사건 정보가 바뀌면 새 초안, 화면에서 되살릴 수 있음).
SUBJECT_KEYS = {"rank": "rank", "name": "name", "unit": "unit", "position": "position", "service_number": "service_number"}


def _fields_of(t: TemplateDef, case: dict) -> dict:
    fill = ROLES.get(t.role)
    if fill is None:
        return {}
    _pv, fields, _m = fill(case)
    ov = doc_overrides(case).get(t.type_id)
    return _apply_overrides(fields, ov, t.anchors or {}) if ov else fields


def _marked(t: TemplateDef, fields: dict) -> bytes | None:
    """고칠 수 있는 칸마다 표지 글자를 넣어 한 번 더 만든 파일(칸 자리 찾기용, 저장하지 않음)."""
    if t.origin != "official_public":
        return None
    f = dict(fields)
    for k, _label in editable_keys(t.anchors or {}):
        if isinstance(f.get(k), str) or f.get(k) is None:
            f[k] = hwpimport.MARK_L + k + hwpimport.MARK_R
    try:
        return _render(t, {"__ops__": official.ops_from(t.anchors or {}, f)})
    except Exception:  # noqa: BLE001 — 표지 글자로 채울 수 없는 서식이면 자리 찾기 없이 견준다
        return None


def _act_lines(case: dict) -> list[tuple[str, str, str, str]]:
    """문서에 보일 수 있는 혐의사실 줄: (행위 id, 'sentence'|'duty', 줄, 문서 용어). 지금 행위와 확정한 스냅샷 모두."""
    acts = list(case.get("acts", []))
    snap = case.get("allegation_snapshot") or {}
    acts += [AL.act_from_snapshot(r) for r in snap.get("content", []) if r.get("act_id")]
    out = []
    for a in acts:
        duty = (a["fields"].get("duty_basis") or {}).get("value")
        for line in AL.compose_act(case, a).split("\n"):
            kind = "duty" if duty and line == duty else "sentence" if "징계혐의자는 " in line else None
            if kind:
                # 같은 건명으로 묶인 항(allegation.group_rows)은 사실 문장 앞의 '그럼에도 불구하고'를 묶음 머리로 올리므로 그 꼴도 둔다
                forms = [line] + ([line.removeprefix(AL.SOFT_LEAD)] if kind == "sentence" and line.startswith(AL.SOFT_LEAD) else [])
                for term in (facts.TERM_FACT, facts.TERM_HEARING, facts.TERM_DISPOSITION):
                    for form in forms:
                        out.append((a["id"], kind, form.replace(facts.TERM_FACT, term), term))
    return out


def _stored(key: str, v: str) -> str:
    """사건 정보에 저장되는 꼴('상병'은 '상등병'으로 저장되어 바뀐 것이 아니다)."""
    return ranks.canonical(v) if key == "rank" else v


def _subject_spans(shown: str, subj: dict) -> tuple[list[str], list[str]] | None:
    """칸에 보이던 글이 인적사항 값 둘 이상과 그 사이 기호로만 이루어졌으면 (값의 칸 이름들, 사이 글자들). 아니면 None."""
    spans: list[tuple[int, int, str]] = []
    for k in sorted(SUBJECT_KEYS, key=lambda k: -len(str((subj.get(k) or {}).get("value") or ""))):
        val = str((subj.get(k) or {}).get("value") or "")
        i = shown.find(val) if val else -1
        if i >= 0 and not any(i < e and s < i + len(val) for s, e, _k in spans):
            spans.append((i, i + len(val), k))
    spans.sort()
    gaps = [shown[a:b] for a, b in zip([0] + [e for _s, e, _k in spans], [s for s, _e, _k in spans] + [len(shown)])]
    if len(spans) < 2 or any(re.search(r"[0-9A-Za-z가-힣]", g) for g in gaps) or not all(gaps[1:-1]):
        return None
    return [k for _s, _e, k in spans], gaps


def _subject_parts(shown: str, typed: str, subj: dict) -> dict[str, str] | None:
    """인적사항이 둘 이상 합쳐진 칸('상등병(25-71234567)', '상등병 김가상')을 고친 글에서 바뀐 항목만(2027-01-01, 2026-12-12 결정
    '여러 문서에 쓰이는 징계혐의자 정보는 사건 정보를 고친다'). 칸 이름이 아니라 보이던 글이 사건 정보 값들과 기호로만 이루어졌는지로 본다.
    고친 글이 같은 꼴이 아니거나 계급·군번으로 읽히지 않으면 None(이 문서에만)."""
    got = _subject_spans(shown, subj)
    if not got:
        return None
    keys, gaps = got
    loose = [r"\s*".join(map(re.escape, g.split())) for g in gaps]  # 사이 글자: 띄어쓰기는 달라도 된다
    rx = loose[0] + "".join(rf"\s*(?P<{k}>\S.*?)\s*" + ((loose[n + 1] or r"\s+") if n < len(keys) - 1 else "") for n, k in enumerate(keys)) + loose[-1]
    m = re.fullmatch(rx, typed.strip())
    said = m.groupdict() if m else {}
    if not said or not ranks.is_rank(said.get("rank", "병장")) or not re.fullmatch(r"[\d-]{4,20}", said.get("service_number", "00-0000")):
        return None
    return {k: v for k, v in said.items() if _stored(k, v) != str(subj[k]["value"])}


def _fact_items(case: dict, rb) -> tuple[list[dict], list[str]]:
    """고친 혐의사실 문장·의무 조항 문장 → (그 일의 칸에 넣을 항목, 알림에 쓸 이름)."""
    items, labels = [], []
    acts = {a["id"]: a for a in case.get("acts", [])}
    for texts, key, name in ((rb.sentences, "act_sentence", "혐의사실 문장"), (rb.duties, "duty_basis", "의무 조항 문장")):
        for aid, text in texts.items():
            if aid in acts:
                items.append({"path": f"/acts/{aid}/{key}", "value": text})
                labels.append(f"{acts[aid]['position']}항 {name}")
    return items, labels


def _cell_items(db: Database, case: dict, t: TemplateDef, edited: dict, vals: dict, keys: dict) -> tuple[list[dict], list[str]]:
    """고친 서식 칸 → (넣을 항목, 알림에 쓸 이름). 징계혐의자 칸은 사건 정보로, 그 밖은 이 문서에만."""
    items, labels = [], []
    ov = dict(doc_overrides(case))
    mine = dict(ov.get(t.type_id) or {})
    subj = case.get("subject") or {}
    for k, new in edited.items():
        cur = (subj.get(SUBJECT_KEYS[k]) or {}).get("value") if k in SUBJECT_KEYS else None
        name = keys.get(k) or k
        if cur is not None and str(cur) == vals.get(k) and _stored(SUBJECT_KEYS[k], new) != str(cur):
            items.append({"path": f"/subject/{SUBJECT_KEYS[k]}", "value": new})  # 사건 정보 값 그대로 채운 칸 → 사건 정보를 고침
        elif parts := _subject_parts(vals.get(k) or "", new, subj):
            items += [{"path": f"/subject/{x}", "value": v} for x, v in parts.items()]
        else:
            mine[k] = new
            name += "(이 문서에만)"
        labels.append(name)
    if mine != (ov.get(t.type_id) or {}):
        ov[t.type_id] = mine
        items.append({"path": "/case/doc_overrides", "value": agree.with_basis(db, case, json.dumps(ov, ensure_ascii=False))})
    return items, labels


def import_hangul(db: Database, blobs_dir: Path, blob_key: bytes, case: dict, version_id: str, edited: bytes) -> dict:
    """한글에서 저장한 파일을 읽어 바뀐 내용을 사건 정보·혐의사실·이 문서의 칸에 넣을 항목과 새 판(저장한 파일)으로 돌려준다.
    사건 정보에 넣는 일(반영 알림·되돌리기)은 부르는 쪽(dialogue 반영)이 한다. 돌려주는 값:
    {"items": [...], "labels": [...], "free": [...], "changed": bool}"""
    v = _version_row(db, version_id)
    if case["id"] != v["case_id"]:
        raise not_found("문서 버전")
    t = _template_of(v["type_id"])
    orig = load_blob(db, blobs_dir, blob_key, v["blob_id"])
    ctx = _with_context(db, case)
    fields = _fields_of(t, ctx) if t.origin == "official_public" else {}
    keys = dict(editable_keys(t.anchors or {})) if t.origin == "official_public" else {}
    vals = {k: ("\n".join(str(x) for x in fields[k]) if isinstance(fields.get(k), list) else str(fields.get(k) or ""))
            for k in keys}
    rb = hwpimport.read_back(orig, edited, vals, _marked(t, fields) if keys else None, _act_lines(case))
    items, labels = _fact_items(case, rb)
    more, named = _cell_items(db, case, t, rb.values, vals, keys)
    items, labels = items + more, labels + named
    return {"items": items, "labels": labels, "free": rb.free, "changed": rb.changed, "type_id": t.type_id, "title": t.title,
            "cells": list(rb.values)}


def store_hangul_version(db: Database, blobs_dir: Path, blob_key: bytes, case_id: str, type_id: str, data: bytes) -> dict:
    """한글에서 저장한 파일을 이 문서의 새 판으로 둔다(지금 사건 정보 판 번호와 함께 — 사건 정보가 바뀌면 화면은 새 초안을 보인다)."""
    t = _template_of(type_id)
    with db.tx():
        rev = db.q1("SELECT revision FROM cases WHERE id = ?", (case_id,))["revision"]
        return store_version(db, blobs_dir, blob_key, case_id, t, rev, data, {HANGUL_MARK: True}, [])


def hangul_version(db: Database, case: dict, type_id: str):
    """이 문서의 최신 판이 한글에서 저장한 파일이면 그 판(아니면 None)."""
    row = db.q1("SELECT dv.* FROM documents d JOIN document_versions dv ON dv.id = d.latest_version_id "
                "WHERE d.case_id = ? AND d.type_id = ?", (case["id"], type_id))
    if row is None or not (loads(row["snapshot_json"]) or {}).get(HANGUL_MARK):
        return None
    return row


def adopt_hangul(db: Database, blobs_dir: Path, blob_key: bytes, case: dict, version_id: str) -> dict:
    """사건 정보가 바뀐 뒤에도 한글에서 저장한 파일을 계속 쓴다(지금 사건 판 번호로 새 판)."""
    v = _version_row(db, version_id)
    if case["id"] != v["case_id"] or not (loads(v["snapshot_json"]) or {}).get(HANGUL_MARK):
        raise not_found("한글 수정본")
    return store_hangul_version(db, blobs_dir, blob_key, case["id"], v["type_id"], load_blob(db, blobs_dir, blob_key, v["blob_id"]))
