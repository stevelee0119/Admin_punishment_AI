"""요청 본문의 값 종류 검사(2026-12-15 외부 감사 뒤 실측).

변경 요청 경로마다 본문 열쇠에 틀린 종류(숫자·목록·객체·null)를 넣어 보니 165건 중 22건이 서버 오류(500)였다
(사실 고치기의 changes, 설정의 values, 단계 번호 step, 서식 id·저장 위치 id 등). 이 경로들은 서비스에 넘기기 전에
값의 종류만 확인하고, 틀리면 400 '요청 형식이 올바르지 않습니다'와 틀린 칸을 돌려준다.

- 검사만 한다: 경로는 예전처럼 원래 본문(dict)을 그대로 쓴다(맞는 요청의 처리는 바뀌지 않음).
- 예전에 받던 값은 그대로 받는다: 단계 번호의 '1'(글자)·1.0, 없는 열쇠, 모르는 열쇠.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..domain.errors import ApiError


class _Body(BaseModel):
    model_config = ConfigDict(extra="allow")


class FactsPatch(_Body):
    changes: list[dict] | None = None


class SettingsPatch(_Body):
    values: dict | None = None


class DeletionPreview(_Body):
    case_ids: list[str] | None = None


class DocumentCreate(_Body):
    type_id: str = ""


class CapabilityExport(_Body):
    capability_id: str | None = None


class StepBody(_Body):
    """step이 없으면 지금 단계(경로가 정함). 있으면 정수여야 한다(null도 안 됨: 예전에는 int(None)으로 500)."""
    step: int = Field(default=None, validate_default=False)


class Unlock(_Body):
    """비밀번호는 글자여야 한다(목록·객체가 오면 예전에는 암호 계산에서 500). 틀린 칸 이름만 돌려주고 값은 돌려주지 않는다."""
    password: str = ""


class QuestionsSet(_Body):
    current_password: str = ""


class Lifecycle(_Body):
    """동작 이름만 본다(목록·객체는 표에서 찾다가 500이었다). 사유·일자의 꼴은 서비스가 예전처럼 422로 알린다."""
    action: str | None = None


class Feedback(_Body):
    """AI 설명의 맞음/틀림: 글 칸은 글자여야 한다(수·목록이 오면 예전에는 500). 판정 값과 글 길이는 경로가 예전처럼 본다."""
    verdict: str | None = None
    note: str | None = None
    note_title: str | None = None


class ClientError(_Body):
    """화면 오류 보고: 종류·위치만 받는다(오류 문장에는 사건 내용이 섞일 수 있어 꼴이 다르면 거절)."""
    model_config = ConfigDict(extra="forbid")
    source: Literal["render", "error", "rejection"]
    name: str = Field(pattern=r"^[A-Za-z]{1,40}$")
    where: list[Annotated[str, Field(pattern=r"^[A-Za-z0-9_.-]{1,80}:\d{1,7}:\d{1,7}$")]] = Field(max_length=12)
    screen: str = Field(pattern=r"^[a-z]{0,20}$")


def check(body: dict, model: type[_Body]) -> dict:
    """값 종류만 확인하고 본문을 그대로 돌려준다."""
    try:
        model.model_validate(body)
    except ValidationError as exc:
        errors = [{"path": "/" + "/".join(str(x) for x in e["loc"]), "message": e["msg"]} for e in exc.errors()]
        raise ApiError(400, "BAD_REQUEST", "요청 형식이 올바르지 않습니다.", field_errors=errors) from None
    return body
