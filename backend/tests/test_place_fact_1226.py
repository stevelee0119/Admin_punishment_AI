"""긴 장소 이름과 '…한 사실'로 끝난 말(2026-12-26): 낱말 목록이 아니라 품사 경계로 읽는다. 분석기가 없으면 예전 규칙 그대로다."""
import pytest

from app.dialogue import engine_text as ET
from app.dialogue import morph as M
from app.dialogue import style as ST
from app.dialogue import read_place

pytestmark = pytest.mark.skipif(not M.available(), reason="형태소 분석기 없음")


@pytest.mark.parametrize("text,place", [
    ("2026. 11. 3. 14시경 서울 용산구 밀리토피아 호텔 3층 세미나실에서 후임을 때렸다", "서울 용산구 밀리토피아 호텔 3층 세미나실"),
    ("3대대 본부 건물 2층 복도에서 욕했다", "3대대 본부 건물 2층 복도"),
    ("어제 강원도 화천군 화천읍 시장 앞 도로에서 음주운전을 했다", "강원도 화천군 화천읍 시장 앞 도로"),
    ("화가 나 1중대 행정반에서 소리쳤다", "1중대 행정반"),
    ("후임이 말을 안 들어 생활관 복도에서 때렸다", "생활관 복도"),
    ("작업장을 벗어나 PX 뒤 창고에서 숨어 있었다", "PX 뒤 창고"),
    ("점호 전 3생활관 2층에서 때렸다", "3생활관 2층"),
    ("김상병은 생활관에서 때렸다", "생활관"),
    ("지난 주말 생활관 복도에서 때렸다", "생활관 복도"),
    ("점심시간 병영식당 입구에서 때렸다", "병영식당 입구"),
    ("저녁 점호 직후 2중대 행정반에서 욕했다", "2중대 행정반"),
    ("2230경 생활관 복도에서 때렸다", "생활관 복도"),
    ("통신중대 정비고 안쪽 공구실에서 공구를 훔쳤다", "통신중대 정비고 안쪽 공구실"),
    ("도박을 영외 PC방에서 했다", "영외 PC방"),
    # 예전 결과를 지켜야 하는 꼴: 부서 이름 끝의 '과', 꾸밈을 받는 곳, 사람의 방
    ("11월 20일 16시경 인사기획과 사무실에서 어깨동무를 했다", "인사기획과 사무실"),
    ("동기 A(상병)의 관물대에서 현금을 가져갔다", "동기 A(상병)의 관물대"),
    ("중대장 김철수 대위 사무실에서 욕했다", "중대장 김철수 대위 사무실"),
])
def test_place_name_boundary(text, place):
    assert read_place._loc(text) == place


def test_place_in_quote_is_not_the_act_place():
    assert read_place._loc("징계혐의자는 '간부는 숙소에서 대기하라'는 지시를 받고도 이동했다") is None


@pytest.mark.parametrize("text,done", [
    ("생활관에서 후임을 때린 사실", "생활관에서 후임을 때렸다"),
    ("후임을 때린 사실이 있습니다", "후임을 때렸다"),
    ("물건을 훔친 것임", "물건을 훔쳤다"),
    ("부적절한 부탁을 한 사실", "부적절한 부탁을 하였다"),
    ("보고하지 않은 사실", "보고하지 않았다"),
])
def test_fact_noun_ending_becomes_predicate(text, done):
    assert ST.past(text) == done
    assert ET.close_connective(text).endswith("음")


@pytest.mark.parametrize("text", ["후임을 때린 사실이 없음", "술을 권하는 것", "본인이 인정한 사실)", "때린 게 아니다", "정도가 심한 것"])
def test_fact_noun_left_alone(text):
    assert M.fact_clause(text) is None


def test_modified_person_is_not_a_predicate():
    assert ST.past("후임을 때린 병장") == "후임을 때린 병장"        # '병장하였다' 방지
    assert ST.past("후임에게 심한 욕설") == "후임에게 심한 욕설을 하였다"
    assert ST.past("결제하도록 요구") == "결제하도록 요구하였다"


def test_without_analyzer_old_rules_apply(monkeypatch):
    monkeypatch.setattr(M, "on", lambda f: False)
    assert read_place._loc("3대대 본부 건물 2층 복도에서 욕했다") == "2층 복도"
