"""행위 장소를 AI가 고르기(dialogue/where, 2026-12-27): AI는 원문에 있는 구절이나 '없음'만 내고, 코드는 원문·이름의 시작을 확인한다.
실제 모델 평가는 scripts/eval_where.py."""
import pytest

from app.dialogue import engine_ctx as CTX, morph as M, where as W
from app.dialogue import read_act


def _said(place, when="없음"):
    return {"행위": "가상", "때": when, "장소": place}


def test_only_a_phrase_written_before_eseo_is_taken():
    t = "생활관에서 나와 행정반에서 후임을 때렸다"
    assert W.vet(_said("행정반"), t) == (True, "행정반")
    assert W.vet(_said("행정반에서"), t) == (True, "행정반")
    assert W.vet(_said("없음"), t) == (True, None)
    for wrong in ("체력단련장", "정반", "후임", ""):  # 지어낸 곳·낱말 중간·'에서'가 붙지 않은 말
        assert W.vet(_said(wrong), t) == (False, None)
    assert W.vet(None, t) == (False, None) and W.vet({}, t) == (False, None)


@pytest.mark.skipif(not M.on("c"), reason="형태소 분석기 없음")
def test_code_finds_where_the_name_starts():
    t = "서울 마포구 서교동 나루빌딩 지하 1층 노래방에서 종업원에게 욕을 했다"
    assert W.choose(_said("노래방"), t) == (True, "서울 마포구 서교동 나루빌딩 지하 1층 노래방")
    t = "취침 소등 뒤 생활관에서 후임을 밀쳤다"
    assert W.choose(_said("생활관", "취침 소등 뒤"), t) == (True, "생활관")


@pytest.mark.skipif(not M.on("c"), reason="형태소 분석기 없음")
def test_modifier_is_kept_whole_or_the_place_is_left_empty():
    t = "창문이 깨진 폐막사에서 병사 넷이 도박했다"
    assert W.choose(_said("창문이 깨진 폐막사"), t) == (True, "창문이 깨진 폐막사")
    assert W.choose(_said("폐막사"), t) == (True, None)  # 이름만 떼면 '창문이 병사 넷이 …'가 된다


def test_failure_uses_the_rule_and_one_text_is_asked_once():
    def boom(*_a):
        raise RuntimeError("모델 오류")
    assert W.ask_with(boom, "생활관에서 욕했다") == (False, None)
    calls = []

    def fake(_s, user, *_a):
        calls.append(user)
        return _said("없음")
    ask = W.asker(fake)
    assert ask("위병소에서 나갔다") == ask("위병소에서 나갔다") == (True, None) and len(calls) == 1


def _place(text, answer):
    tok = CTX._LOCATOR.set(None if answer is None else (lambda _t: answer))  # noqa: SLF001
    try:
        items = {i["path"].split("/")[-1]: i["value"] for i in read_act._act_items(text)[0]}  # noqa: SLF001
    finally:
        CTX._LOCATOR.reset(tok)  # noqa: SLF001
    return items


def test_act_uses_the_chosen_place_and_keeps_the_sentence_whole():
    t = "생활관에서 나와 행정반에서 후임을 때렸다"
    got = _place(t, (True, "행정반"))
    assert got["location"] == "행정반" and "생활관에서 나와" in got["specific"] and "행정반" not in got["specific"]
    got = _place("위병소에서 출발해 시내까지 나갔다", (True, None))  # 행위 장소가 없으면 비우고 문장은 그대로
    assert "location" not in got and "위병소에서 출발해" in got["specific"]
    assert _place(t, (False, None))["location"] == _place(t, None)["location"]  # 답이 검사에 걸리면 AI가 없을 때와 같다


@pytest.mark.skipif(not M.on("c"), reason="형태소 분석기 없음")
def test_a_name_with_a_particle_is_not_a_modifier():
    for who in ("상병 이가상이", "병장 김가상은", "하사 박가상은"):  # '이'를 관형사로 읽어 맞는 장소를 비우던 것
        t = f"{who} 생활관에서 후임에게 욕을 했습니다"
        assert W.choose(_said("생활관"), t) == (True, "생활관")
    assert M.modified_before("비좁은 창고에서 때렸다", 4) and M.modified_before("그 창고에서 때렸다", 2)
