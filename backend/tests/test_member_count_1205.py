"""6단계 위원 수 질문과 의결기록 위원 표 줄 수(2026-12-05 사용자 요청, 가상 사건).
구성(직위·계급)을 묻지 않고 위원 수를 물어, 별지 제9호 의결기록 위원 표(위원장 1 + 위원 2)를 인원수에 맞춘다."""
from __future__ import annotations

from app.dialogue import copy as C
from app.dialogue import engine as E
from app.dialogue import late as L
from app.documents import package
from app.dialogue import late_members
from app.dialogue import late_recusal
from app.documents import templates
from app.documents import versions
from tests.conftest import new_case
from tests.test_dialogue_review import _case, _db
from tests.test_dialogue_s5_10 import mem, q, say


def test_member_count_parse():
    assert L.member_count("5명이에요") == (5, 0, False)
    assert L.member_count("다섯 명, 한 명 불참") == (5, 1, False)
    assert L.member_count("위원장 포함 4명인데 1명은 결석했어요") == (4, 1, False)
    assert L.member_count("불참 1명, 위원은 모두 6명") == (6, 1, False)
    assert L.member_count("위원장은 부대대장 중령, 위원은 작전과장 소령") is None  # 수가 없으면 예전 방식으로 읽는다


def test_range_is_from_source_text(api):
    """3명 이상 7명 이하는 군인 징계령 제5조제1항·훈령 제18조제1항 원문 그대로다."""
    for sid in late_members.MEMBER_SOURCES:
        text = _db(api).q1("SELECT text FROM source_articles WHERE id = ?", (sid,))["text"]
        assert "위원장 1명을 포함하여 3명 이상 7명 이하의 위원으로 구성한다" in text
    assert (late_members.MEMBER_MIN, late_members.MEMBER_MAX) == (3, 7)


def test_step6_asks_count_and_stores_members(api):
    c = new_case(api)
    m = E.start_step(_db(api), _case(api, c), 6, None)
    assert q(m)["slot"] == "members" and q(m)["text"] == C.ASK["members"]
    m = say(api, c, "5명, 1명 불참", 6)
    ms = mem(api, c)
    assert [x["role"] for x in ms] == ["위원장", "위원", "위원", "위원", "위원"]
    assert [x["attendance"] for x in ms].count("불참") == 1 and ms[0]["attendance"] == "출석"
    assert q(m)["slot"] != "members"


def test_out_of_range_is_asked_again_without_saving(api):
    c = new_case(api)
    E.start_step(_db(api), _case(api, c), 6, None)
    m = say(api, c, "9명이요", 6)
    assert mem(api, c) == []
    assert q(m)["text"] == C.ASK["members_range"].format(n=9)


def _member_rows(api, c) -> list[str]:
    from app.documents import service as S
    from app.documents.layout import walk
    lay = S.layout_for(_db(api), _case(api, c), "D17R", True)["layout"]  # 5단계 징계등 의결기록(2026-12-06 분리)
    txt = lambda cell: "".join(r["text"] for p in cell["blocks"] if p["type"] == "p" for r in p["runs"]).strip()  # noqa: E731
    for b in walk(lay):
        if b["type"] == "table" and any(txt(x) == "위    원    장" for x in b["cells"]):
            rows = sorted({x["row"] for x in b["cells"]})
            assert rows == list(range(len(b["rows"])))  # 행 번호가 이어진다
            return [txt(next(x for x in b["cells"] if x["row"] == r and x["col"] == 0)) for r in rows]
    raise AssertionError("위원 표 없음")


def test_record_table_rows_follow_member_count(api):
    c = new_case(api)
    assert _member_rows(api, c) == ["직          위", "위    원    장", "위          원", "위          원"]  # 서식 그대로(3명)
    E.start_step(_db(api), _case(api, c), 6, None)
    say(api, c, "5명이에요", 6)
    assert _member_rows(api, c) == ["직          위", "위    원    장"] + ["위          원"] * 4  # 5명 → 위원 줄 2개 더함


def test_add_rows_keeps_last_row_border_and_hwpx_valid(api):
    """더한 줄은 가운데 줄 모양을 복제하고, 마지막 줄(아래 테두리)은 그대로 끝에 둔다. 저장한 HWPX가 다시 읽힌다."""
    import re
    import zipfile
    from io import BytesIO
    from app.documents import service as S
    c = new_case(api)
    E.start_step(_db(api), _case(api, c), 6, None)
    say(api, c, "4명", 6)
    t = templates.CATALOG["D17R"]
    values, _missing = t.build_values(versions._with_context(_db(api), _case(api, c)))
    data = versions._render(t, values)
    package.read_package(data)
    x = zipfile.ZipFile(BytesIO(data)).read("Contents/section0.xml").decode()
    j = x.find("징계 등 심의대상자 성명")
    tbl = x[x.find("<hp:tbl", j): x.find("</hp:tbl>", j)]
    assert 'rowCnt="5"' in tbl
    firsts = [re.search(r'borderFillIDRef="(\d+)"', tr).group(1) for tr in re.findall(r"<hp:tr>.*?</hp:tr>", tbl)]
    assert firsts == ["21", "24", "24", "24", "27"]


def test_recusal_names_member_when_only_count_known(api):
    """위원 수만 받은 사건에서 '인사과장이 피해자야' → 위원 한 자리를 인사과장으로 적고 제척(훈령 제30조제1항제2호)."""
    c = new_case(api)
    E.start_step(_db(api), _case(api, c), 6, None)
    say(api, c, "4명", 6)
    m = say(api, c, "인사과장이 피해자야", 6)
    ms = mem(api, c)
    hit = [x for x in ms if x.get("position") == "인사과장"]
    assert len(hit) == 1 and hit[0]["role"] == "위원" and hit[0]["recusal"] == "제척"
    assert all(x["recusal"] == "해당 없음" for x in ms if x.get("position") != "인사과장")
    assert any(x["type"] == "notice" and "제30조제1항제2호" in x["payload"]["text"] for x in m)


def test_recusal_none_with_count_only(api):
    c = new_case(api)
    E.start_step(_db(api), _case(api, c), 6, None)
    say(api, c, "3명", 6)
    m = say(api, c, "해당 없어요", 6)
    assert all(x["recusal"] == "해당 없음" for x in mem(api, c)) and q(m)["slot"] != "recusal"


def _to_vote(api, n_text):
    c = new_case(api)
    E.start_step(_db(api), _case(api, c), 6, None)
    for t in (n_text, "해당 없어요", "2026년 12월 10일 14시에 열렸어요", "본인이 출석했고 변호인은 없었어요", "모두 인정했어요", "없어요"):
        m = say(api, c, t, 6)
    assert q(m)["slot"] == "vote", q(m)
    return c


VOTES4 = "군기교육 10일 1표, 군기교육 5일 1표, 군기교육 3일 1표, 근신 10일 1표"


def test_vote_total_differs_from_members_asks_again(api):
    """위원 3명인데 표 4개 → 저장하지 않고 다시 확인. '출석 4명, 표결은 그대로' → 위원 4명·표결 확정, 과반수 3표로 계산."""
    c = _to_vote(api, "3명")
    m = say(api, c, VOTES4, 6)
    assert _case(api, c)["votes"] == []
    assert q(m)["text"] == C.ASK["vote_mismatch"].format(total=4, present=3)
    m = say(api, c, "출석 4명, 표결은 그대로예요", 6)
    cs = _case(api, c)
    assert len(cs["votes"]) == 4 and len(cs["members"]) == 4
    assert all((x["fields"]["attendance"]["value"] == "출석") for x in cs["members"])
    note = next(x for x in m if x["type"] == "notice" and "과반수" in x["payload"]["text"])["payload"]["text"]
    assert "출석위원 4명의 과반수는 3표" in note and "‘군기교육 3일’에서 과반수" in note
    assert note.endswith("(군인 징계령 제14조제3항)") and "법무 검토 전" not in note


def test_vote_corrected_to_match_members(api):
    c = _to_vote(api, "3명")
    say(api, c, VOTES4, 6)
    m = say(api, c, "3명 맞아요, 군기교육 10일 2표, 근신 10일 1표", 6)
    cs = _case(api, c)
    assert len(cs["members"]) == 3 and [v["fields"]["count"]["value"] for v in cs["votes"]] == ["2", "1"]


def test_vote_still_mismatched_asks_again(api):
    c = _to_vote(api, "3명")
    say(api, c, VOTES4, 6)
    m = say(api, c, "네 그대로예요", 6)
    assert _case(api, c)["votes"] == [] and q(m)["text"] == C.ASK["vote_mismatch"].format(total=4, present=3)


def test_recusal_leaving_too_few_members_advises_appointment(api):
    """3명 중 1명 제척 → 2명이라 군인 징계령 제5조제1항(3명 이상)에 못 미침 → 추가 임명 안내. '위원 수는 4명' → 위원을 더함."""
    c = new_case(api)
    E.start_step(_db(api), _case(api, c), 6, None)
    say(api, c, "3명", 6)
    m = say(api, c, "인사과장이 피해자야", 6)
    warn = next(x for x in m if x["type"] == "notice" and "제5조제1항" in x["payload"]["text"])["payload"]
    assert "남는 위원은 2명" in warn["text"] and "1명 이상 추가로 임명" in warn["text"]
    assert {s["id"] for s in warn["sources"]} >= {"DEC_MDD:제5조"} and warn["procedural"]
    say(api, c, "위원 수는 4명이에요", 6)
    ms = mem(api, c)
    assert len(ms) == 4 and sum(x["recusal"] == "제척" for x in ms) == 1


def test_recusal_with_enough_members_no_shortfall(api):
    c = new_case(api)
    E.start_step(_db(api), _case(api, c), 6, None)
    say(api, c, "5명", 6)
    m = say(api, c, "인사과장이 피해자야", 6)
    assert not any(x["type"] == "notice" and "제5조제1항" in x["payload"]["text"] for x in m)


def test_chair_recused_notes_new_chair(api):
    assert "최상위 서열자가 위원장" in late_recusal.recusal_shortfall({"members": [
        {"fields": {"role": {"value": "위원장"}, "recusal": {"value": "제척"}}},
        *({"fields": {"role": {"value": "위원"}, "recusal": {"value": "해당 없음"}}} for _ in range(4))]})


def test_officer_dispositions_counted_and_abstain_answer(api):
    """2026-12-06 사용자 점검: '정직 1월 1표, 감봉 3월 1표, 근신 10일 2표'가 3표로 계산되고(정직이 처분 목록에 없음),
    '나머지 한명은 기권'을 출석 1명으로 읽던 오류. 간부 처분(파면·해임·정직)도 읽고, 기권은 출석 인원 안에서 남은 표로 본다."""
    t = "정직 1월 1표, 감봉 3월 1표, 근신 10일 2표"
    assert [(m.group("d"), m.group("n")) for m in L._VOTE.finditer(t)] == [("정직", "1"), ("감봉", "1"), ("근신", "2")]
    assert late_members._abstain_n("나머지 한명은 기권했어요") == 1 and late_members._abstain_n("기권 1표") == 1 and late_members._abstain_n("나머지는 기권") == -1
    c = _to_vote(api, "5명")
    m = say(api, c, t, 6)  # 표 4 < 출석 5 → 다시 확인
    assert _case(api, c)["votes"] == [] and q(m)["text"] == C.ASK["vote_mismatch"].format(total=4, present=5)
    m = say(api, c, "나머지 한명은 기권했어요", 6)
    cs = _case(api, c)
    assert [(v["fields"]["disposition"]["value"], v["fields"]["count"]["value"]) for v in cs["votes"]] == \
        [("정직", "1"), ("감봉", "1"), ("근신", "2")]
    assert sum(1 for x in cs["members"] if x["fields"]["attendance"]["value"] == "출석") == 5  # 출석 인원은 그대로
    note = next(x for x in m if x["type"] == "notice" and "과반수" in x["payload"]["text"])["payload"]
    assert "기권 1표" in note["text"] and "출석위원 5명의 과반수는 3표" in note["text"]
    assert not any(w.startswith("표 수 합계(") for w in note.get("warnings", []))


def test_abstain_in_first_vote_answer(api):
    c = _to_vote(api, "5명")
    m = say(api, c, "정직 1월 1표, 감봉 3월 1표, 근신 10일 2표, 기권 1표", 6)
    assert len(_case(api, c)["votes"]) == 3
    assert "기권 1표" in next(x for x in m if x["type"] == "notice" and "과반수" in x["payload"]["text"])["payload"]["text"]
