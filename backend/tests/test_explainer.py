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
    assert d["payload"]["explanation"]["state"] == "pending"  # 강조를 먼저 돌려주고 설명은 따로(2026-12-02)
    r = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/explain", {})
    assert r.status_code == 200, r.text
    d2 = r.json()["data"]
    e = d2["payload"]["explanation"]
    assert d2["id"] == d["id"] and e["state"] == "ok" and "3일 전" in e["text"] and "원문 확인 필요" in e["notice"]
    listed = api.get(f"/v1/cases/{c['id']}/messages", step=1).json()["data"]
    hl = next(m for m in listed if m["type"] == "answer_highlight")
    assert hl["payload"]["explanation"]["state"] == "ok"
    # 다시 불러도 모델을 다시 돌리지 않고 같은 결과
    again = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/explain", {}).json()["data"]
    assert again["payload"]["explanation"] == e


def test_explain_requires_highlight_first(api, monkeypatch):
    monkeypatch.setattr(X, "get", lambda: X.Explainer(None, complete=lambda s, u: "x [1]"))
    c = _new(api)
    ans, _u = _cited(api, c)
    r = api.post(f"/v1/cases/{c['id']}/messages/{ans['id']}/explain", {})
    assert r.status_code == 409 and r.json()["error"]["code"] == "HIGHLIGHT_FIRST"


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

        def complete_text(self, s, u, n, yield_to_waiting=False):
            self.calls.append(n)
            return "출석통지서는 개최일 3일 전에 도달해야 합니다. [1]"
    ax = Ax()
    X.share(ax)
    r = X.get().explain("언제까지?", SRC)
    assert r["state"] == "ok" and ax.calls == [X.MAX_TOKENS]


# ---------- 2026-12-02 점검: 숫자·조문 검사 ----------
def _src(*quotes, loc="제22조", title="징계시효"):
    return [{"document_name": "훈령", "article_locator": loc, "title": title, "quotes": list(quotes)}]


def test_check_number_must_not_match_inside_bigger_number():
    s = _src("그 밖의 경우: 11년")
    assert X.check("시효는 1년입니다. [1]", s)["state"] == "withheld"
    assert X.check("시효는 11년입니다. [1]", s)["state"] == "ok"
    assert X.check("기한은 0.5일입니다. [1]", _src("기한은 10.5일"))["state"] == "withheld"


def test_check_range_words_must_match_source():
    s = _src("위원장 1명을 포함하여 3명 이상 7명 이하의 위원으로 구성한다.", "징계위원회 개최일 3일 전에 도달", "10일 이내에 송부")
    assert X.check("3명 이상 7명 이하로 구성합니다. [1]", s)["state"] == "ok"
    assert X.check("7명 이상으로 구성합니다. [1]", s)["state"] == "withheld"
    assert X.check("10일 이상 지나야 합니다. [1]", s)["state"] == "withheld"
    assert X.check("10일 안에 보냅니다. [1]", s)["state"] == "ok"  # 범위 말이 없으면 숫자만 맞으면 됨


def test_check_article_references_must_exist_in_sources():
    s = _src("법 제59조에 따른 징계위원회는 제58조의2에 따라 구성한다.", loc="제18조", title="징계위원회의 구성")
    assert X.check("훈령 제18조와 법 제59조에 따릅니다. [1]", s)["state"] == "ok"
    assert X.check("제58조의2에 따라 구성합니다. [1]", s)["state"] == "ok"
    r = X.check("제99조에 따라 구성합니다. [1]", s)
    assert r["state"] == "withheld" and r["outside_numbers"] == ["제99조"]
    assert X.check("제58조에 따라 구성합니다. [1]", s)["state"] == "withheld"  # 제58조의2와 제58조는 다른 조문


def test_check_native_korean_numbers():
    s = _src("위원장 1명을 포함하여 3명 이상 7명 이하의 위원으로 구성한다.")
    assert X.check("위원은 세 명 이상입니다. [1]", s)["state"] == "ok"
    assert X.check("위원은 다섯 명 이상입니다. [1]", s)["state"] == "withheld"
    assert X.check("두 번째 문장을 보세요. [1]", s)["state"] == "ok"  # 서수는 세지 않음


def test_check_sentence_labels_become_source_numbers():
    r = X.check("3일 전에 도달해야 합니다. [1-1] [1-2]", SRC)
    assert r["state"] == "ok" and "[1]" in r["text"] and "[1-1]" not in r["text"] and r["text"].count("[1]") == 1


def test_select_uses_verified_prompt_and_explain_uses_shared():
    """(2026-12-02 재평가) 문장 고르기는 15/15로 검증된 원래 지시문·형식([질문] → [근거 문장])을 쓰고,
    AI 설명은 공용 지시문(설명 평가에 쓴 것)과 근거+질문 앞부분을 쓴다."""
    from app.dialogue import qa
    seen = []
    X.Explainer(None, complete=lambda s, u: seen.append((s, u)) or "3일 전입니다. [1]").explain("출석통지서는 언제까지?", SRC)
    es, eu = seen[0]
    ss, su = qa.build_prompt("출석통지서는 언제까지?", SRC)
    assert ss == qa.SELECT_SYSTEM and su.startswith("[질문]\n출석통지서는 언제까지?") and "[근거 문장]" in su
    assert es == qa.SYSTEM and eu.startswith("[근거]\n[1] ") and eu.rstrip().endswith("출석통지서는 언제까지?") and "[1-1]" not in eu


def test_prev_question_given_separately():
    from app.dialogue import qa
    u = qa.shared_user("병사는요?", SRC, prev="징계시효는 얼마나 되나요?")
    assert "[앞 질문]\n징계시효는 얼마나 되나요?" in u and u.endswith("[질문]\n병사는요?")


SRC_NEG = [{"document_name": "군인 징계령", "article_locator": "제20조", "title": "징계감경",
            "quotes": ["징계권자는 공적이 있는 경우 한 단계 감경하여 징계처분을 할 수 있다."]}]


def test_withhold_legal_judgement():
    """(2026-12-02) 위법·적법·복종 여부 같은 법적 판단 표현은 보이지 않는다."""
    r = X.check("명령을 내리는 사람의 의무가 있습니다. [1] 따라서 부당한 명령은 따를 필요가 없습니다. [1]", SRC_NEG)
    assert r["state"] == "withheld" and r["unsupported"]


def test_withhold_negative_claim_without_negative_source():
    r = X.check("공적이 있으면 감경할 수 있습니다. [1] 다만 처분받은 적이 있으면 감경할 수 없습니다. [1]", SRC_NEG)
    assert r["state"] == "withheld"


def test_negative_claim_grounded_in_source_is_ok():
    src = [{**SRC_NEG[0], "quotes": [*SRC_NEG[0]["quotes"], "징계사유가 성범죄인 경우에는 징계를 감경할 수 없다."]}]
    r = X.check("성범죄가 징계사유이면 감경할 수 없습니다. [1]", src)
    assert r["state"] == "ok"
