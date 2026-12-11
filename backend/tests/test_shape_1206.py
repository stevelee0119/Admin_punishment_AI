"""말의 꼴 판별(`dialogue/shape.py`, 2026-12-06): 문장 목록이 아니라 끝맺음·마디의 꼴로 가른다.

새 개발 세트(2~4단계)의 실제 문장과, 같은 꼴의 다른 문장·반대 꼴 문장을 함께 둔다(가상 문장).
"""
from __future__ import annotations

import pytest

from app.dialogue import shape as SH


# ---- 오타를 견디는 끝맺음 ----
@pytest.mark.parametrize("text,want", [("일번으로 하겟습니다", "일번으로 하겠습니다"), ("특이사항 업음", "특이사항 없음"),
                                       ("확인햇어요", "확인했어요"), ("1번청렴의무조항으루할게요", "1번청렴의무조항으로할게요"),
                                       ("알려 드릴께요", "알려 드릴게요"), ("그렇게 했구요", "그렇게 했고요")])
def test_norm_fixes_common_ending_typos(text, want):
    assert SH.norm(text) == want


@pytest.mark.parametrize("text", ["업무 인수인계를 받았습니다", "엇갈린 진술이 있습니다", "잇따라 두 번 때렸습니다"])
def test_norm_leaves_ordinary_words(text):
    assert SH.norm(text) == text


# ---- 문장·마디 ----
def test_sentences_keep_dates_whole():
    assert SH.sentences("신청일은 2026. 11. 28.입니다. 전화로 했어요.") == ["신청일은 2026. 11. 28.입니다.", "전화로 했어요."]
    assert SH.sentences("2026. 12. 1. 15:00경 행정반에서 때렸어요") == ["2026. 12. 1. 15:00경 행정반에서 때렸어요"]


def test_clauses_split_on_connectives():
    assert SH.clauses("출석해서 진술하겠다고 했고 결과 통보는 원하지 않는대요") == ["출석해서 진술하겠다고 했고", "결과 통보는 원하지 않는대요"]
    assert SH.clauses("권리는 알려 줬는데 진술은 안 한대요") == ["권리는 알려 줬는데", "진술은 안 한대요"]
    assert len(SH.clauses("형사처벌은 없고요, 변상도 없습니다")) == 2


# ---- 하겠다는 끝맺음 ----
@pytest.mark.parametrize("text", ["1번으로 할게요", "내일 알려드릴게요.", "그걸로 하겠습니다", "좀 더 보려고요", "넣을께요"])
def test_intends(text):
    assert SH.intends(text)


@pytest.mark.parametrize("text", ["그렇게 하게 됐어요", "후임을 때렸어요", "함께 가게 앞에서 만났어요", "받은 게 맞아요"])
def test_not_intends(text):
    assert not SH.intends(text)


# ---- 아직 모른다·정하지 못했다 ----
UNDECIDED = [
    # 개발 세트의 실제 문장
    "아직 어떤 조문을 적용할지 못 정했습니다.",
    "둘 중에 뭐가 맞는지 모르겠습니다.",
    "피해자 추가 조사가 아직 안 끝나서 달라진 게 있는지 지금은 모르겠습니다.",
    "사유는 아직 정리를 못 했어요.",
    "아직 확인 못 했습니다.",
    "전역일이랑 휴가 계획은 인사과에 물어봐야 알아요.",
    "어느 의무 조항을 걸어야 할지 상급부대 법무실에 질의해 놔서 아직 못 정했어요.",
    "아직 대상자 최종 문답서 대조가 안 끝나서 처음 보고랑 달라진 게 있는지 확정을 못 지었어요.",
    "불요구 사유 문구를 법무참모님이 다듬어 주시기로 해서 정확한 내용은 아직 못 받았습니다.",
    "포대 행정반에 파견이나 진료 일정 있는지 물어봐 놨는데 아직 답이 안 와서 모르겠어요.",
    "신청한 건 맞는데 언제 어떻게 했는지는 인수인계를 못 받아서 모르겠어요",
    # 같은 꼴의 다른 문장
    "그건 아직 미정입니다",
    "지금 확인 중이에요",
    "아직 결재를 못 받았어요",
    "법무실 회신이 아직 안 왔어요",
    "결정을 아직 못 햇습니다",
    "아직 검토 전이라서요",
    "그건 저도 알 수가 없네요",
]


@pytest.mark.parametrize("text", UNDECIDED)
def test_undecided(text):
    assert SH.undecided(text), text


@pytest.mark.parametrize("text", [
    "본인은 모른다고 진술했습니다",                 # 남이 모른다고 한 말은 사실
    "당시 술을 마셔서 기억을 못 했다고 합니다",
    "피해자는 처벌을 원하지 않는다고 했어요",
    "후임이 지시를 따르지 않았다는 이유로 때렸습니다",
    "달라진 내용은 없습니다",
    "서면경고로 건의하겠습니다",
    "확인했습니다",
    "결재를 받았습니다",
])
def test_fact_or_decision_is_not_undecided(text):
    assert not SH.undecided(text), text


# ---- 나중에 답하겠다 ----
@pytest.mark.parametrize("text", ["법무실 회신 받으면 알려 드릴게요.", "조사 끝나면 알려 드릴게요.", "내일 알려드릴게요.",
                                  "중대장님 의견 받아서 나중에 넣을게요.", "조항은 좀 더 보고요.", "법무관한테 물어보고 다시 말씀드릴게요.",
                                  "확인하고 나서 말씀드리겠습니다", "근무지 이탈 건은 좀 더 볼게요", "다음 주에 정하겠습니다"])
def test_defers(text):
    assert SH.defers(text), text


@pytest.mark.parametrize("text", ["내일 징계위원회를 열 예정입니다", "다시 조사하겠습니다", "나중에 사과했다고 합니다",
                                  "서면경고로 하겠습니다", "1번으로 할게요", "처음에 거부했다가 나중에 받았어요"])
def test_decision_or_fact_is_not_deferral(text):
    assert not SH.defers(text), text


# ---- 기다려 달라는 말 ----
@pytest.mark.parametrize("text", [
    "아 서면 신청서 어디 뒀더라… 잠시만요",
    "잠깐만 증거요지에 쓸 서류 봉투가 캐비닛 맨 밑칸에 있어서 좀 꺼내 올게",
    "잠시만요 조사결과 보고서 초안 출력해 놓은 거 보고 대조 좀 해 볼게요",
    "잠깐만요 국방인사정보체계 열어서 김가상 상병 전역일이랑 휴가 잔여일수 좀 띄워 볼게요",
    "잠깐만요",
    "잠시만 기다려 주세요",
    "어 잠깐, 기록 좀 찾아보겠습니다",
])
def test_waits(text):
    assert SH.waits(text), text


@pytest.mark.parametrize("text", [
    "잠깐 자리를 비운 사이에 일어난 일입니다",
    "잠시 후 15시에 복귀했습니다",
    "잠깐만요, 2026. 12. 2.에 전화로 신청했어요",     # 값이 함께 있으면 기다려 달라는 말이 아니다
    "어디 뒀더라",                                  # 혼잣말만으로는 아니다
    "전화로 신청했습니다",
])
def test_not_waits(text):
    assert not SH.waits(text), text


# ---- 부탁·허용·전해 들은 말의 끝맺음 ----
@pytest.mark.parametrize("text", ["그건 추천대로 해 주세요", "알아서 넣어 주시면 됩니다", "그렇게 적어 줘", "반영해 주십시오"])
def test_requests(text):
    assert SH.requests(text), text


@pytest.mark.parametrize("text", ["적용하면 돼요", "그걸로 하면 됩니다", "알아서 넣어 주시면 됩니다"])
def test_permits(text):
    assert SH.permits(text), text


@pytest.mark.parametrize("text", ["법무실에서 정해 준대요", "1번으로 가야 한대요", "21조 적용하면 된다던데요", "26조로 가라고 하시네요", "그렇게 하라고 했어요"])
def test_hearsay(text):
    assert SH.hearsay(text), text


@pytest.mark.parametrize("text", ["군인은 사적 제재를 하여서는 아니 된다", "피해자에게 사과했습니다", "절대 안 된대도 했어요", "행정반에서 때렸어요"])
def test_plain_statement_is_none_of_them(text):
    assert not (SH.requests(text) or SH.permits(text) or SH.hearsay(text)), text
