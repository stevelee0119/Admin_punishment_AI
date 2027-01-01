"""확인서 형사처벌 칸: 앞 답이 '모름'이면 뒤에 말한 사실을 그대로 적는다(2026-12-27 구조 정리 중 발견: 'None 벌금 …'으로 저장되던 결함)."""
from tests.flow24 import flow  # noqa: F401


def _after_unknown(flow, said: str):  # noqa: F811
    cid, q = flow.at("base", 4, "violation")
    first = flow.say(cid, 4, "형사처벌은 아직 확인 전이라 모르겠어요", q)
    assert first.diff["case/criminal_status"] == "<모름>"
    return flow.say(cid, 4, said).diff


def test_fact_said_after_unknown_is_stored_alone(flow):  # noqa: F811
    got = _after_unknown(flow, "형사처벌 여부는 벌금 100만원 받은 걸로 고쳐 주세요")["case/criminal_status"]
    assert "벌금 100만원" in got and "None" not in got


def test_later_fact_is_added_to_the_known_one():
    from app.dialogue.questions.step4 import _criminal_items  # noqa: PLC0415
    known = {"criminal_status": {"value": "벌금 100만원", "knowledge_state": "known"}}
    unknown = {"criminal_status": {"value": None, "knowledge_state": "unknown"}}
    assert _criminal_items(known, "합의금도 줬음", "합의금도 줬음", False)[0]["value"] == "벌금 100만원 합의금도 줬음"
    assert _criminal_items(unknown, "합의금 줬음", "합의금 줬음", False)[0]["value"] == "합의금 줬음"
    assert _criminal_items(unknown, "아직 모름", "<unknown>", False) == []
