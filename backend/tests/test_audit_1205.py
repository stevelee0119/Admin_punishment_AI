"""코드 점검(2026-12-05) 반영 시험: 계급 목록 통일·사건명·기한 계산 하나·조문 원문 DB(진술서 조문은 test_feedback_1205_install)·작업 목록·모델 목록·목록 조회."""
from __future__ import annotations

import json
import re
from pathlib import Path

from app.domain import ranks as R
from app.inference import extract as X
from tests.conftest import new_case
from tests.test_dialogue_engine import _db

ROOT = Path(__file__).resolve().parents[2]


def _cell(v):
    return {"value": v, "knowledge_state": "known"}


def _subject(text):
    return {c.path: c.value for c in X.rule_extract(text, X.SPECS["s01_subject"], {})}


def test_ranks_match_military_personnel_act_article_3(api):
    """계급 목록이 군인사법 제3조 원문의 모든 계급을 담는다(자료 패키지 원문과 대조)."""
    text = _db(api).q1("SELECT text FROM source_articles WHERE id = ?", ("LAW_MPA:제3조",))["text"]
    named = set(re.findall(r"[가-힣]{2,3}", re.sub(r"\([^)]*\)|<[^>]*>|\[[^\]]*\]", "", text)))
    for rank in R.STATUTE:
        assert rank in text and rank in R.ALL, rank
    # 원문에 나오는 계급 낱말 중 목록에 없는 것이 없어야 한다
    words = {w for w in named if w.endswith(("수", "장", "령", "위", "사", "병"))} - {"구분", "장성", "영관", "위관", "준사관", "부사관"}
    assert words <= set(R.ALL), words - set(R.ALL)


def test_every_statute_rank_extracted():
    for rank in R.STATUTE:
        got = _subject(f"제3보병대대 {rank} 홍길동입니다.")
        assert got.get("/subject/rank") == rank and got.get("/subject/name") == "홍길동", (rank, got)


def test_enlisted_short_names_saved_as_statute_names(api):
    """병 계급은 통상 두 글자로 줄여 말하지만 저장은 군인사법 제3조제4항 정식 명칭(2026-12-05 사용자 요청)."""
    for short, full in (("상병", "상등병"), ("일병", "일등병"), ("이병", "이등병")):
        got = _subject(f"제3보병대대 {short} 홍길동입니다.")
        assert got.get("/subject/rank") == full and got.get("/subject/name") == "홍길동", (short, got)
        assert R.canonical(short + "(진)") == full + "(진)" and R.canonical("(임)" + short) == "(임)" + full
    assert R.canonical("병장") == "병장" and R.canonical("중령(진)") == "중령(진)"
    # 대화 API로 말해도, 직접 고쳐도 정식 명칭으로 저장된다
    c = new_case(api)
    api.post(f"/v1/cases/{c['id']}/dialogue/start", {"step": 1})
    cur = api.get(f"/v1/cases/{c['id']}").json()["data"]
    r = api.post(f"/v1/cases/{c['id']}/dialogue/messages",
                 {"text": "제3보병대대 1중대 일병 김가상이에요.", "step": 1, "expected_revision": cur["revision"]})
    assert r.status_code == 201, r.text
    cur = api.get(f"/v1/cases/{c['id']}").json()["data"]
    assert cur["subject"]["rank"]["value"] == "일등병" and cur["title"] == "김가상 병 징계사건"
    r = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": cur["revision"], "changes": [
        {"path": "/subject/rank", "value": "상병", "knowledge_state": "known"}]})
    assert r.status_code == 200, r.text
    assert api.get(f"/v1/cases/{c['id']}").json()["data"]["subject"]["rank"]["value"] == "상등병"
    from app.dialogue import late
    assert late._members("위원장은 대대장 중령이고 위원은 행정병 상병이에요.")[0][1]["rank"] == "상등병"


def test_promotion_and_temporary_rank_marks_extracted():
    """진급예정자 '중령(진)', 임시계급 '(임)중령', 임기제 진급자 '<임>대령'(2026-12-05 사용자 요청)."""
    cases = {"중령(진)": "중령(진)", "중령 (진)": "중령(진)", "(임)중령": "(임)중령", "(임) 중령": "(임)중령",
             "<임>대령": "<임>대령", "〈임〉대령": "〈임〉대령", "상사(진)": "상사(진)", "준장(진)": "준장(진)", "(임)준위": "(임)준위"}
    for said, want in cases.items():
        got = _subject(f"제3보병대대 {said} 홍길동입니다.")
        assert got.get("/subject/rank") == want and got.get("/subject/name") == "홍길동", (said, got)
        assert R.is_rank(said) and R.base(said) in R.ALL
    assert _subject("계급은 (임)중령입니다.")["/subject/rank"] == "(임)중령"
    assert R.base("중령(진)") == "중령" and R.base("<임>대령") == "대령" and R.base("(진)") is None
    assert not R.is_enlisted("(임)중령") and R.is_enlisted("병장(진)") and R.is_enlisted("상등병")


def test_marked_rank_through_dialogue(api):
    """실제 대화 API(규칙 추출 경로)로 '(임)중령 홍길동'을 말하면 표기 그대로 반영된다."""
    from app.services.cases import case_title
    c = new_case(api)
    api.post(f"/v1/cases/{c['id']}/dialogue/start", {"step": 1})
    cur = api.get(f"/v1/cases/{c['id']}").json()["data"]
    r = api.post(f"/v1/cases/{c['id']}/dialogue/messages",
                 {"text": "제3보병대대 1중대 (임)중령 홍길동이에요.", "step": 1, "expected_revision": cur["revision"]})
    assert r.status_code == 201, r.text
    s = api.get(f"/v1/cases/{c['id']}").json()["data"]["subject"]
    assert s["rank"]["value"] == "(임)중령" and s["name"]["value"] == "홍길동"
    assert case_title("홍길동", "(임)중령", "X") == "홍길동 (임)중령 징계사건"
    assert case_title("홍길동", "병장(진)", "X") == "홍길동 병 징계사건"
    from app.dialogue import charges
    assert charges.rank_class("(임)중령") == "officer" and charges.rank_class("상등병") == "enlisted"


def test_position_words_not_read_as_rank():
    # '중대장'의 '중', '연구소장'의 '소장'을 계급으로 읽지 않는다
    assert "/subject/rank" not in _subject("중대장이 보고했습니다.")
    assert "/subject/rank" not in _subject("연구소장에게 보고했습니다.")
    assert R.is_enlisted("병장") and R.is_enlisted("이병") and not R.is_enlisted("하사") and not R.is_enlisted("소령")
    assert len(R.ALL) == len(set(R.ALL))


def test_case_title_uses_byeong_only_for_enlisted(api):
    from app.services.cases import case_title
    assert case_title("홍길동", "병장", "X-1") == "홍길동 병 징계사건"
    assert case_title("홍길동", "소령", "X-1") == "홍길동 소령 징계사건"
    assert case_title("홍길동", None, "X-1") == "홍길동 징계사건"
    assert case_title(None, "소령", "X-1") == "새 사건 · X-1"


def test_deadlines_one_calculation_shared():
    from app.dialogue import late
    from app.rules import deadlines as DL
    from app.services import reminders
    case = {"case_fields": {"hearing_datetime": _cell("2026-12-10 14:00"), "attend_received_at": _cell("2026-12-08 09:00")},
            "parties": [], "acts": [], "subject": {}}
    assert DL.due(case).strftime("%Y-%m-%d %H:%M") == "2026-12-07 14:00"
    assert DL.attend_late(case) and reminders._attend_late(case)
    note = late.notice_period_note(case, {"/case/attend_received_at"})
    assert note and note["level"] == "warning"
    # 실제 개최 일시가 있으면 그것이 기준(예정 일시보다 앞섬)
    case["case_fields"]["hearing_held_at"] = _cell("2026-12-20 14:00")
    assert not DL.attend_late(case) and not reminders._attend_late(case)
    assert DL.parse("2026-12-10") is None  # 시각 없는 값으로 기한을 계산하지 않는다


def test_rule_14_3_matches_db_article(api):
    from app.dialogue.copy import RULE_14_3
    row = _db(api).q1("SELECT text FROM source_articles WHERE id = ?", ("DEC_MDD:제14조",))
    assert row, "자료 패키지에 군인 징계령 제14조가 없음"
    text = re.sub(r"\s*<개정[^>]*>", "", row["text"])
    para = next(p for p in re.split(r"(?=[①②③④⑤⑥])", text) if p.startswith("③"))
    assert re.sub(r"\s+", " ", para[1:]).strip() == RULE_14_3


def test_only_ax4_model_allowed():
    from app.inference.kanana import ALLOWED_MODELS, AX4_ID
    assert ALLOWED_MODELS == (AX4_ID,)


def test_removed_operations_absent():
    ops = json.loads((ROOT / "packages/contracts/operations.json").read_text(encoding="utf-8"))
    names = {o["name"] if isinstance(o, dict) else o for o in (ops["operations"] if isinstance(ops, dict) else ops)}
    for gone in ("drafts.get", "messages.post", "candidates.confirm", "votes.calculate", "cases.delete", "documents.livePreview"):
        assert gone not in names
    for kept in ("entities.add", "reminders.overview", "cases.deleteMany", "messages.explain"):
        assert kept in names


def test_list_cases_matches_get_case(api):
    a, b = new_case(api), new_case(api)
    for c, rank, name in ((a, "소령", "홍길동"), (b, "병장", "김가상")):
        cur = api.get(f"/v1/cases/{c['id']}").json()["data"]
        r = api.patch(f"/v1/cases/{c['id']}/facts", {"expected_revision": cur["revision"], "changes": [
            {"path": "/subject/rank", "value": rank, "knowledge_state": "known"},
            {"path": "/subject/name", "value": name, "knowledge_state": "known"}]})
        assert r.status_code == 200, r.text
    rows = api.get("/v1/cases").json()["data"]
    by = {r["id"]: r for r in rows}
    for c in (a, b):
        full = api.get(f"/v1/cases/{c['id']}").json()["data"]
        for k in ("internal_number", "title", "official_number", "current_step", "lifecycle", "updated_at", "revision"):
            assert by[c["id"]][k] == full[k], k
    assert by[a["id"]]["title"] == "홍길동 소령 징계사건" and by[b["id"]]["title"] == "김가상 병 징계사건"
    assert [r["id"] for r in api.get("/v1/cases", q="김가상").json()["data"]] == [b["id"]]
    assert api.get("/v1/cases", step=2).json()["data"] == []
