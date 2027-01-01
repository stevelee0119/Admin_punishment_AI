"""비위 유형 판정 보조(dialogue/kinds, 감사 6.2-2, 2026-12-12 사용자 결정): 규칙이 요소 질문 틀이 있는 유형을 못 찾은 행위만
AI가 유형을 고르고, 그 유형은 질문을 고르는 데만 쓴다. 실제 모델 평가는 scripts/eval_ai_roles.py --program."""
import pytest

from app.dialogue import kinds as K
from app.dialogue import frames
from tests.flow24 import Flow


def test_pick_keeps_only_framed_kinds_in_the_list():
    t = "불침번 서다가 근무지에서 자리 떴음, 당직사관한테는 순찰 다 돌았다고 보고"
    assert K.pick({"갈래": ["근무지 이탈", "기타", "근무지이탈", "없는갈래", 3]}, t) == ["absence"]  # 틀 없는 갈래·목록 밖·중복은 버림
    assert K.pick({"갈래": [{"이름": "보안위반"}]}, t) == ["security"]                              # 이름을 객체로 내도 읽음
    assert K.pick(None, t) == [] and K.pick({"갈래": "근무지이탈"}, t) == []


def test_ask_failure_is_none():
    def boom(*_a):
        raise RuntimeError("모델 오류")
    assert K.ask_with(boom, "자리 떴음") is None


class _Kinder:
    def __init__(self, answer):
        self.answer, self.calls = answer, []

    def __call__(self, text):
        self.calls.append(text)
        return self.answer


@pytest.fixture(scope="module")
def flow(tmp_path_factory):
    return Flow(tmp_path_factory.mktemp("kinds"))


@pytest.fixture()
def kinder(monkeypatch):
    """화면과 같은 API 경로(/v1/cases/{id}/messages)에서 엔진에 가짜 AI 판정을 넣는다."""
    from app.dialogue import engine as E
    box = {"fn": None}
    real = E.handle

    def handle(*a, **kw):
        kw["kinder"] = box["fn"]
        return real(*a, **kw)
    monkeypatch.setattr(E, "handle", handle)
    return box


def _act(flow, cid):
    return flow.case(cid)["acts"][0]["fields"]


def test_ai_kind_drives_the_element_question_and_can_be_dropped(flow, kinder):
    k = kinder["fn"] = _Kinder(["security"])
    cid, _q = flow.at("base", 1, "acts")
    t = flow.say(cid, 1, "2026. 11. 20. 14시경 부대 밖으로 군용 노트북을 몰래 가지고 나가서 카페에서 잃어버렸대요")
    f = _act(flow, cid)
    assert k.calls and f["kind_ai"]["value"] == "security" and f["kind_ai_from"]["value"] == f["content"]["value"]
    # 다른 질문(상대방·장소 등)을 지나 요소 질문에 이르면 AI 판단임을 밝혀 묻는다
    for _ in range(8):
        if "AI가 이 일을 ‘보안 위반’ 건으로 보고" in t.text():
            break
        t = flow.say(cid, 1, "모름")
    assert "AI가 이 일을 ‘보안 위반’ 건으로 보고" in t.text() and t.next in ("classified", "device")
    t = flow.say(cid, 1, "해당 없음")
    assert _act(flow, cid)["kind_ai"]["value"] == "-"
    assert "‘보안 위반’ 건이 아니면" in t.text() and t.next not in ("classified", "device")


def test_ai_kind_never_fills_values_by_itself(flow, kinder):
    """AI가 근무지 이탈로 잘못 봐도 두 시각을 이탈 시작·종료로 저장하지 않는다(값 자동 읽기는 규칙 유형만)."""
    kinder["fn"] = _Kinder(["absence"])
    cid, _q = flow.at("base", 1, "acts")
    flow.say(cid, 1, "2026. 11. 21. 22시에 당직사관한테 순찰 다 돌았다고 보고했는데 23시에 확인해 보니 순찰을 안 돌았음")
    f = _act(flow, cid)
    assert f.get("kind_ai", {}).get("value") == "absence"
    assert not f.get("leave_from") and not f.get("leave_to")


def test_rule_kind_is_not_sent_to_ai(flow, kinder):
    k = kinder["fn"] = _Kinder(["absence"])
    cid, _q = flow.at("base", 1, "acts")
    flow.say(cid, 1, "2026. 11. 22. 22시경 생활관에서 후임 일병의 뺨을 손바닥으로 두 번 때렸대요")
    assert k.calls == [] and not _act(flow, cid).get("kind_ai")


def test_without_ai_nothing_changes(flow, kinder):
    kinder["fn"] = None
    cid, _q = flow.at("base", 1, "acts")
    flow.say(cid, 1, "2026. 11. 23. 14시경 부대 밖으로 군용 노트북을 몰래 가지고 나가서 카페에서 잃어버렸대요")
    assert not _act(flow, cid).get("kind_ai")


def test_stale_ai_kind_is_ignored():
    act = {"id": "a1", "fields": {"content": {"value": "고친 행위 글", "knowledge_state": "known"},
                                  "kind_ai": {"value": "security", "knowledge_state": "known"},
                                  "kind_ai_from": {"value": "처음 행위 글", "knowledge_state": "known"}}}
    assert frames.ai_kinds(act) == []
    act["fields"]["kind_ai_from"]["value"] = "고친 행위 글"
    assert frames.ai_kinds(act) == ["security"] and "classified" in frames.frame_keys(act)
    act["fields"]["kind_ai"]["value"] = "-"
    assert frames.ai_kinds(act) == []


def test_rule_kind_without_element_frame_still_asks_ai(flow, kinder):
    """규칙이 '말' 유형만 찾은 섞인 행위('욕을 하면서 … 밀쳤대요')는 AI가 폭행 틀을 더할 수 있다(실측 설계와 같음)."""
    from app.dialogue import concrete
    text = "2026. 11. 24. 21시경 생활관에서 욕을 하면서 후임 일병을 밀쳤대요"
    assert concrete.kind(text) == "speech"
    k = kinder["fn"] = _Kinder(["violence"])
    cid, _q = flow.at("base", 1, "acts")
    flow.say(cid, 1, text)
    assert k.calls and _act(flow, cid)["kind_ai"]["value"] == "violence"


def test_kinds_default_on_and_env_off(monkeypatch, tmp_path):
    """사용자 결정(2026-12-12): 비위 유형 판정 보조는 기본 켬, DA_KINDS=0으로 끈다."""
    from app.config import load_settings

    monkeypatch.setenv("DA_USE_MOCK", "1")
    monkeypatch.setenv("DA_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("DA_KINDS", raising=False)
    assert load_settings().kinds is True
    monkeypatch.setenv("DA_KINDS", "0")
    assert load_settings().kinds is False
