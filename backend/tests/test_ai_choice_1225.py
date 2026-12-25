"""AI 사용 여부 선택과 AI 사용 안내 확인(2026-12-25, 공공 AI 서비스 UI/UX 가이드라인 UJ 1-4-a·UJ 1-1-a)."""
from __future__ import annotations

from .conftest import PASSWORD, make_api


def _ai(api):
    return api.get("/v1/settings").json()["data"]["ai"]


def test_user_can_turn_ai_off_and_back_on(api):
    assert _ai(api)["available"] is True and _ai(api)["user_off"] is False
    assert api.patch("/v1/settings", {"values": {"ai.enabled": False}}).status_code == 200
    off = _ai(api)
    assert off["available"] is False and off["user_off"] is True
    assert off["installed"] is True  # 모델은 그대로 — 켜면 바로 쓴다
    assert "꺼" in off["reason"]
    assert api.get("/v1/system/check").json()["data"]["ai"]["available"] is False
    assert api.patch("/v1/settings", {"values": {"ai.enabled": True}}).status_code == 200
    assert _ai(api)["available"] is True and _ai(api)["user_off"] is False


def test_ai_off_survives_restart_and_is_not_stored_as_case_data(tmp_path):
    a = make_api(tmp_path)
    a.session = a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    a.patch("/v1/settings", {"values": {"ai.enabled": False}})
    assert "ai.enabled" not in a.get("/v1/settings").json()["data"]["values"]
    b = make_api(tmp_path)  # 프로그램을 다시 켬
    b.session = b.post("/v1/auth/unlock", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    assert _ai(b)["user_off"] is True and _ai(b)["available"] is False


def test_ai_enabled_must_be_a_boolean(api):
    r = api.patch("/v1/settings", {"values": {"ai.enabled": "no"}})
    assert r.status_code == 400
    assert _ai(api)["user_off"] is False


def test_ai_notice_ack_is_kept(api):
    assert "notice.ai_ack" not in api.get("/v1/settings").json()["data"]["values"]
    assert api.patch("/v1/settings", {"values": {"notice.ai_ack": "2026-12-25"}}).status_code == 200
    assert api.get("/v1/settings").json()["data"]["values"]["notice.ai_ack"] == "2026-12-25"
