"""AI 설명(A.X 4.0 Light, 사용자 결정 2026-12-01): 근거 밖 숫자는 보이지 않고, 없는 근거 번호는 지우며, 원문·강조와 함께 내려간다."""
from __future__ import annotations

from app.inference import explainer as X
from tests.test_qa_highlight import SRC, _cited
from tests.test_dialogue_review import _new


def test_check_ok_keeps_valid_cites_and_drops_unknown():
    r = X.check("개최일 3일 전에 도달해야 합니다. [1] 예외도 있습니다. [7]", SRC)
    assert r["state"] == "ok" and "[1]" in r["text"] and "[7]" not in r["text"]


def test_check_withholds_numbers_not_in_sources():
    r = X.check("개최일 5일 전에 도달해야 합니다. [1]", SRC)
    assert r["state"] == "withheld" and r["text"] == "" and r["outside_numbers"] == ["5일"]


def test_check_not_found_and_empty():
    assert X.check("제시된 근거에서 답을 찾지 못했습니다.", SRC)["state"] == "not_found"
    assert X.check("<think>…</think>", SRC)["state"] == "failed"


def test_prompt_masks_names_and_has_numbered_sources():
    seen = []
    ex = X.Explainer(None, complete=lambda s, u: seen.append((s, u)) or "3일 전입니다. [1]")
    r = ex.explain("김가상 사건 출석통지서는 언제까지?", SRC, redact=["김가상"])
    s, u = seen[0]
    assert r["state"] == "ok" and "김가상" not in u and "[1] 군인 징계령 제9조" in u and "[2] 훈령 제22조" in u and s == X.SYSTEM


def test_model_error_is_failed():
    def boom(_s, _u):
        raise RuntimeError("x")
    assert X.Explainer(None, complete=boom).explain("q", SRC)["state"] == "failed"


def test_get_off_without_manifest(monkeypatch):
    monkeypatch.setattr(X, "_CHECKED", False)
    monkeypatch.setattr(X, "_INSTANCE", None)
    monkeypatch.delenv("DA_EXPLAIN_MANIFEST", raising=False)
    assert X.get() is None


def test_highlight_endpoint_includes_explanation(api, monkeypatch):
    ex = X.Explainer(None, complete=lambda s, u: "출석통지서는 개최일 3일 전에 도달해야 합니다. [1]")
    monkeypatch.setattr(X, "get", lambda: ex)
    c = _new(api)
    ans, _u = _cited(api, c)
    d = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/highlight", {}).json()["data"]
    e = d["payload"]["explanation"]
    assert e["state"] == "ok" and "3일 전" in e["text"] and "원문 확인 필요" in e["notice"]


def test_highlight_without_explainer_has_no_explanation(api, monkeypatch):
    monkeypatch.setattr(X, "get", lambda: None)
    c = _new(api)
    ans, _u = _cited(api, c)
    d = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/highlight", {}).json()["data"]
    assert "explanation" not in d["payload"]


def test_share_uses_main_ax4_adapter(monkeypatch):
    """A.X 하나로 통합(2026-12-01): 주 모델이 A.X면 AI 설명도 같은 인스턴스를 쓴다. 다른 모델이면 쓰지 않는다."""
    monkeypatch.setattr(X, "_CHECKED", False)
    monkeypatch.setattr(X, "_INSTANCE", None)

    class Other:
        model_id = "kakaocorp/kanana-1.5-2.1b-instruct-2505"

        def complete_text(self, s, u, n):
            return "x"
    X.share(Other())
    assert X._INSTANCE is None

    class Ax:
        model_id = "skt/A.X-4.0-Light"
        calls = []

        def complete_text(self, s, u, n):
            self.calls.append(n)
            return "출석통지서는 개최일 3일 전에 도달해야 합니다. [1]"
    ax = Ax()
    X.share(ax)
    r = X.get().explain("언제까지?", SRC)
    assert r["state"] == "ok" and ax.calls == [X.MAX_TOKENS]
