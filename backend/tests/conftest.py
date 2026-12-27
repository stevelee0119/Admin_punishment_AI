from __future__ import annotations

import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api.app import create_app
from app.config import Settings
from app.inference.mock import MockInferenceAdapter

TOKEN = "t" * 48
PASSWORD = "가상 시험용 공용 비밀번호 123"
FAST_KDF = {"memory_kib": 8 * 1024, "time_cost": 1}  # 시험 속도용. 운영 기본값은 crypto.ARGON2_DEFAULTS


class Api:
    def __init__(self, client: TestClient):
        self.c = client
        self.session: str | None = None

    def _h(self, idem: str | None = None, mutate: bool = False) -> dict:
        h = {"X-DA-Token": TOKEN}
        if self.session:
            h["X-DA-Session"] = self.session
        if mutate:
            h["Idempotency-Key"] = idem or str(uuid.uuid4())
        return h

    def get(self, path: str, **params):
        return self.c.get(path, headers=self._h(), params=params)

    def post(self, path: str, body: dict | None = None, idem: str | None = None, mutate: bool = True):
        return self.c.post(path, json=body or {}, headers=self._h(idem, mutate))

    def patch(self, path: str, body: dict, idem: str | None = None):
        return self.c.patch(path, json=body, headers=self._h(idem, True))


def make_api(tmp: Path, profile: str = "development") -> Api:
    settings = Settings(profile=profile, data_dir=tmp)
    app = create_app(settings, TOKEN, kdf_overrides=FAST_KDF, adapter=MockInferenceAdapter() if profile == "development" else None)
    client = TestClient(app, base_url="http://127.0.0.1")
    # 이벤트 루프 하나를 계속 쓴다(2026-12-27). 그냥 쓰면 요청마다 새 루프를 만드는데, Windows에서는 루프마다 소켓 쌍을 만들다가
    # 가끔 accept가 돌아오지 않아 시험이 멈춘다(스택으로 확인: socket._fallback_socketpair). 앱에 시작·종료 훅은 없다.
    client.__enter__()
    _OPEN.append(client)
    return Api(client)


_OPEN: list[TestClient] = []


@pytest.fixture(autouse=True)
def _close_clients():
    """시험이 끝나면 그 시험이 연 클라이언트의 루프를 닫는다(스레드·소켓이 쌓이지 않게)."""
    yield
    while _OPEN:
        try:
            _OPEN.pop().__exit__(None, None, None)
        except Exception:  # noqa: BLE001, S110 — 닫기 실패가 시험 결과를 바꾸지 않게
            pass


@pytest.fixture()
def api(tmp_path: Path) -> Api:
    a = make_api(tmp_path)
    r = a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False)
    assert r.status_code == 201, r.text
    a.session = r.json()["data"]["session"]
    return a


def new_case(api: Api) -> dict:
    r = api.post("/v1/cases")
    assert r.status_code == 201, r.text
    return r.json()["data"]
