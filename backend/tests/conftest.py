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
    return Api(TestClient(app, base_url="http://127.0.0.1"))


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
