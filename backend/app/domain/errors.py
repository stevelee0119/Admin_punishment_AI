"""API 오류 계약 (PRD §8.1)."""
from __future__ import annotations


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        field_errors: list[dict] | None = None,
        retryable: bool = False,
        details: dict | None = None,
    ):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.field_errors = field_errors or []
        self.retryable = retryable
        self.details = details or {}


def revision_conflict() -> ApiError:
    return ApiError(409, "REVISION_CONFLICT", "정보가 변경되었습니다. 다시 확인해 주세요.")


def not_found(what: str = "대상") -> ApiError:
    return ApiError(404, "NOT_FOUND", f"{what}을(를) 찾을 수 없습니다.")


def locked() -> ApiError:
    return ApiError(401, "LOCKED", "잠금 상태입니다. 비밀번호를 입력해 주세요.")
