"""비위 당시 소속·직책 답에 소속이 없으면 서버 오류(TypeError)가 나던 결함(2026-12-06 전체 흐름 평가에서 발견)."""
from app.dialogue import read_act


def _case():
    return {"subject": {"unit": {"value": "제3보병대대 1중대", "knowledge_state": "known"},
                        "rank": {"value": "상등병", "knowledge_state": "known"},
                        "position": {"value": "운전병", "knowledge_state": "known"}}}


def test_rank_only_answer_does_not_crash():
    items = read_act._at_act_items(_case(), "그때는 일병이었어요")
    assert {"path": "/subject/rank_at_act", "value": "일등병"} in [{k: i[k] for k in ("path", "value")} for i in items]


def test_answer_with_unit_still_reads_unit():
    items = read_act._at_act_items(_case(), "그때는 인사과 행정병이었어")
    paths = {i["path"]: i["value"] for i in items}
    assert paths.get("/subject/unit_at_act") == "인사과"
    assert paths.get("/subject/position_at_act") == "행정병"
