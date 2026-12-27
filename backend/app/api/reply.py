"""응답 만들기: 성공·오류 봉투와 응답 기록을 이을 사건 찾기."""
from __future__ import annotations

from fastapi import Request
from fastapi.responses import JSONResponse
from typing import Any

from ..domain.errors import ApiError


def _ok(data: Any, request_id: str, revision: int | None = None, status: int = 200) -> JSONResponse:
    meta = {"request_id": request_id}
    if revision is not None:
        meta["case_revision"] = revision
    return JSONResponse({"data": data, "meta": meta}, status_code=status)


def _err(e: ApiError, request_id: str) -> JSONResponse:
    body = {"error": {"code": e.code, "message": e.message, "field_errors": e.field_errors, "retryable": e.retryable,
                      **({"details": e.details} if e.details else {})}, "meta": {"request_id": request_id}}
    return JSONResponse(body, status_code=e.status)


def _case_of(request: Request, db, op: str, data: Any) -> str | None:
    """응답 기록을 어느 사건에 이을지(사건을 지우면 함께 지움). 사건과 관계없는 요청은 None."""
    cid, vid = request.path_params.get("case_id"), request.path_params.get("version_id")
    if cid is None and vid:
        row = db.q1("SELECT d.case_id FROM document_versions dv JOIN documents d ON d.id = dv.document_id WHERE dv.id = ?", (vid,))
        cid = row["case_id"] if row else None
    if cid is None and op == "cases.create" and isinstance(data, dict):
        cid = data.get("id")
    return cid
