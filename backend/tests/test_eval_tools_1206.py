"""평가 도구 자체의 시험(2026-12-06): 판정(`scripts/eval_dialogue.judge`)·앞선 판정과 비교(`compare`)·
다른 작성자 세트 나누기(`scripts/split_eval_set.py`).

평가 도구는 규칙을 고칠 때 '나빠지지 않았음'을 재는 자이므로, 자가 틀리면 회귀를 놓친다.
가상 값만 쓴다. 평가 세트의 문장은 읽지 않는다.
"""
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


E = _load("eval_dialogue")
S = _load("split_eval_set")


# ---- 판정 ----
def test_judge_exact_value_and_unexpected_change():
    before = {"case/a": "1"}
    assert E.judge(before, {"case/a": "2"}, {"case/a": "2"}) == ("ok", [])
    res, why = E.judge(before, {"case/a": "2", "case/b": "x"}, {"case/a": "2"})
    assert res == "wrong" and why == ["case/b='x'"]
    res, why = E.judge(before, {"case/a": "1"}, {"case/a": "2"})
    assert res == "missed" and why == ["case/a 빠짐"]


def test_judge_null_means_must_not_change():
    assert E.judge({"case/a": "1"}, {"case/a": "1"}, {"case/a": None}) == ("ok", [])
    assert E.judge({"case/a": "1"}, {"case/a": "9"}, {"case/a": None})[0] == "wrong"
    assert E.judge({"case/a": "1"}, {"case/a": "9"}, {})[0] == "wrong"      # 기대값이 비면 아무것도 바뀌면 안 된다


def test_judge_list_and_optional_and_pieces():
    assert E.judge({}, {"case/a": "unknown"}, {"case/a": ["<모름>", "unknown"]})[0] == "ok"
    assert E.judge({}, {"case/a": "yes"}, {"case/a": ["<모름>", "unknown"]})[0] == "wrong"
    assert E.judge({}, {"case/a": "뭐든"}, {"case/a": "?"})[0] == "ok"      # 바뀌어도 되고
    assert E.judge({}, {}, {"case/a": "?"})[0] == "ok"                      # 아니어도 된다
    assert E.judge({}, {"case/a": "3대대 본부 회의실"}, {"case/a": "*3대대|회의실"})[0] == "ok"
    assert E.judge({}, {"case/a": "3대대 본부"}, {"case/a": "*3대대|회의실"})[0] == "wrong"
    assert E.judge({}, {"case/a": "무엇"}, {"case/a": "~"})[0] == "ok"
    assert E.judge({}, {}, {"case/a": "~"})[0] == "missed"


def test_judge_victim_intent_left_unknown():
    """피해자 의사 질문: 따로 말하지 않은 의사가 '모름'이 된 것은 틀림이 아니다(사용자 결정 2026-12-06). 다른 질문·다른 칸·null 기대는 예전대로."""
    after = {"party1/result_notice": "yes", "party1/statement_intent": "<모름>", "party1/schedule_notice": "<모름>"}
    assert E.judge({}, after, {"party1/result_notice": "yes"}, slot="victim_prefs") == ("ok", [])
    assert E.judge({}, after, {"party1/result_notice": "yes"})[0] == "wrong"                       # 다른 질문
    assert E.judge({}, after, {"party1/result_notice": "yes", "party1/statement_intent": None}, slot="victim_prefs")[0] == "wrong"
    assert E.judge({}, {**after, "party1/statement_intent": "no"}, {"party1/result_notice": "yes"}, slot="victim_prefs")[0] == "wrong"
    assert E.judge({}, {"party1/relation": "<모름>"}, {}, slot="victim_prefs")[0] == "wrong"      # 의사가 아닌 칸


def test_judge_key_alternatives_either_field():
    """칸 이름 "a|b": 둘 중 한 칸에 적히면 된다. null이면 둘 다 바뀌면 안 된다."""
    key = "case/leave_note|case/schedule_note"
    assert E.judge({}, {"case/schedule_note": "전역 예정"}, {key: "~"})[0] == "ok"
    assert E.judge({}, {"case/leave_note": "휴가 중"}, {key: "~"})[0] == "ok"
    assert E.judge({}, {}, {key: "~"})[0] == "missed"
    assert E.judge({}, {"case/schedule_note": "전역 예정"}, {key: None})[0] == "wrong"
    assert E.judge({}, {"case/leave_note": "휴가 중"}, {key: None})[0] == "wrong"
    assert E.judge({}, {}, {key: None})[0] == "ok"


def test_judge_spoken_detail_is_not_punished_but_made_up_is():
    """행위 세부 칸은 말한 글자 그대로면 기대값에 없어도 잘못 저장이 아니다. 말하지 않은 값이면 잘못 저장."""
    said = "가상 물건으로 왼쪽 어깨를 한 번 밀쳤습니다"
    assert E.judge({}, {"act1/body_part": "왼쪽 어깨"}, {}, said)[0] == "ok"
    assert E.judge({}, {"act1/body_part": "오른쪽 다리"}, {}, said)[0] == "wrong"
    assert E.judge({}, {"case/authority": "왼쪽 어깨"}, {}, said)[0] == "wrong"   # 세부 칸이 아니면 봐주지 않는다


# ---- 앞선 판정과 비교 ----
def _rows(**results):
    return [{"id": k, "result": v, "split": "dev"} for k, v in results.items()]


def test_compare_counts_only_worse(capsys):
    base = {"A": "ok", "B": "missed", "C": "wrong", "D": "ok", "E": "missed"}
    rows = _rows(A="ok", B="wrong", C="missed", D="missed", E="ok")
    assert E.compare(rows, base) == 2                    # B(놓침→잘못 저장), D(바르게→놓침)
    out = capsys.readouterr().out
    assert "나빠짐 2 · 좋아짐 2 · 같음 1" in out
    assert "B(missed→wrong)" in out and "D(ok→missed)" in out
    assert "C(wrong→missed)" in out and "E(missed→ok)" in out


def test_compare_new_cases_are_not_regressions(capsys):
    assert E.compare(_rows(A="ok", Z="wrong"), {"A": "ok"}) == 0
    assert "앞선 판정에 없는 사례 1" in capsys.readouterr().out


def test_compare_hides_sealed_ids(capsys):
    rows = [{"id": "H-001", "result": "wrong", "split": "holdout"}, {"id": "H-002", "result": "ok", "split": "holdout"}]
    assert E.compare(rows, {"H-001": "ok", "H-002": "missed"}) == 1
    out = capsys.readouterr().out
    assert "H-001" not in out and "H-002" not in out
    assert "나빠짐(봉인): 1건" in out and "좋아짐(봉인): 1건" in out


def test_load_baseline_reads_both_shapes(tmp_path):
    compact = tmp_path / "a.json"
    compact.write_text(json.dumps({"A": "ok"}), encoding="utf-8")
    rows = tmp_path / "b.json"
    rows.write_text(json.dumps([{"id": "A", "result": "wrong", "text": "가상"}]), encoding="utf-8")
    assert E.load_baseline(compact) == {"A": "ok"}
    assert E.load_baseline(rows) == {"A": "wrong"}


def test_stored_baselines_cover_their_sets():
    """저장해 둔 고치기 전 판정은 세트의 사례와 하나씩 맞아야 한다(세트가 바뀌면 판정도 다시 저장)."""
    for path in sorted((ROOT / "tests/eval/baselines").glob("*.json")):
        name = path.name.split(".")[0]
        ids = {c["id"] for c in json.loads((ROOT / "tests/eval" / f"{name}.json").read_text(encoding="utf-8"))["cases"]}
        if name.startswith("recommend_"):  # 추천 평가(scripts/eval_recommend.py): 사례마다 [의무 조항 판정, 건명 판정]
            base = json.loads(path.read_text(encoding="utf-8"))
            assert set(base) == ids, path.name
            assert all(d in {"적중", "무관", "없음"} and ch in {"첫째", "3개 안", "무관"} for d, ch in base.values()), path.name
            continue
        base = E.load_baseline(path)
        assert set(base) == ids, path.name
        assert set(base.values()) <= {"ok", "missed", "wrong"}, path.name


# ---- 다른 작성자 세트 나누기 ----
ASKED = {("base", 2, "duty", 1), ("multi", 2, "duty", 2), ("base", 4, "execution", 1)}


def _case(i: int, **over):
    return {"id": f"Z2-{i:03}", "dim": "N", "variant": "base", "step": 2, "slot": "duty", "text": f"가상 문장 {i}",
            "expect": {"act1/duty_basis": "~"}, **over}


@pytest.mark.parametrize(("case", "why"), [
    (_case(1), None),
    (_case(1, variant="multi", nth=2), None),
    (_case(1, step=4, slot="execution", expect={"case/leave_note|case/schedule_note": "~"}), None),
    (_case(1, step="2"), None),                                   # 숫자 글자도 받는다
    ({"id": "Z2-001"}, "필수 항목 없음"),
    (_case(1, id="Z2-777"), "id 중복"),
    (_case(1, dim="Z"), "유형 표시"),
    (_case(1, step="둘"), "단계·번째 값"),
    (_case(1, slot="없는칸"), "그 경로에 없는 질문"),
    (_case(1, nth=2), "그 경로에 없는 질문"),                     # 그 경로에서 두 번 묻지 않는 질문
    (_case(1, text="  "), "빈 문장"),
    (_case(1, expect=["act1/duty_basis"]), "기대값 꼴"),
    (_case(1, expect={"엉뚱/칸": "~"}), "기대값 칸 이름"),
    (_case(1, expect={"case/a|엉뚱": "~"}), "기대값 칸 이름"),
])
def test_format_check(case, why):
    assert S.why_bad(case, ASKED, {"Z2-777"}) == why


def test_split_one_in_three_per_slot_and_independent_of_order():
    cases = [_case(i) for i in range(1, 11)] + [_case(100 + i, step=4, slot="execution") for i in range(1, 6)]
    dev, sealed = S.split([dict(c) for c in cases])
    assert len(sealed) == 4 + 2 and len(dev) == 6 + 3            # 칸마다 3건 중 1건(올림)
    assert all(c["split"] == "holdout" for c in sealed) and all(c["split"] == "dev" for c in dev)
    assert {c["id"] for c in dev}.isdisjoint(c["id"] for c in sealed)
    dev2, sealed2 = S.split([dict(c) for c in reversed(cases)])   # 받은 순서가 달라도 같은 사례가 봉인된다
    assert [c["id"] for c in sealed2] == [c["id"] for c in sealed]
    assert [c["id"] for c in dev2] == [c["id"] for c in dev]


def test_existing_split_follows_the_same_rule():
    """저장소의 2~4단계 세트(작성자 K)는 이 규칙으로 나눈 결과여야 한다(나누는 규칙이 바뀌면 봉인이 섞인다). id만 본다."""
    dev = json.loads((ROOT / "tests/eval/dialogue_dev2.json").read_text(encoding="utf-8"))["cases"]
    sealed = json.loads((ROOT / "tests/eval/dialogue_holdout2.json").read_text(encoding="utf-8"))["cases"]
    slim = [{"id": c["id"], "step": c["step"], "slot": c["slot"]} for c in dev + sealed]
    dev2, sealed2 = S.split(slim)
    assert {c["id"] for c in sealed2} == {c["id"] for c in sealed}
    assert {c["id"] for c in dev2} == {c["id"] for c in dev}


def test_load_cases_accepts_fenced_and_bare_list(tmp_path):
    body = json.dumps({"description": "x", "cases": [_case(1)]}, ensure_ascii=False)
    fenced = tmp_path / "a.json"
    fenced.write_text("```json\n" + body + "\n```\n", encoding="utf-8")
    bare = tmp_path / "b.json"
    bare.write_text(json.dumps([_case(1), _case(2)], ensure_ascii=False), encoding="utf-8")
    assert [c["id"] for c in S.load_cases(fenced)] == ["Z2-001"]
    assert [c["id"] for c in S.load_cases(bare)] == ["Z2-001", "Z2-002"]


def test_split_cli_refuses_resplit_and_existing_sealed(tmp_path, monkeypatch, capsys):
    ref = tmp_path / "ref.json"
    ref.write_text(json.dumps({"base": [{"step": 2, "slot": "duty", "nth": 1}]}), encoding="utf-8")
    src = tmp_path / "in.json"
    # 작성 지시문의 형식대로 모든 사례에 split "dev"가 적혀 온다 — 아직 나누지 않은 파일이다(2026-12-06 G 세트에서 잘못 거부한 결함)
    rows = [_case(i, split="dev") for i in range(1, 7)] + [_case(50, text="가상 문장 1"), _case(51, slot="없는칸")]
    src.write_text(json.dumps({"description": "x", "cases": rows}, ensure_ascii=False), encoding="utf-8")
    dev, sealed = tmp_path / "dev.json", tmp_path / "sealed.json"
    args = ["split_eval_set.py", str(src), "--author", "Z", "--dev", str(dev), "--sealed", str(sealed), "--reference", str(ref)]
    monkeypatch.setattr(S, "EVAL", tmp_path / "none")           # 저장소의 세트와 견주지 않는다
    monkeypatch.setattr("sys.argv", args)
    assert S.main() == 0
    out = capsys.readouterr().out
    assert "받은 건수 8 · 형식이 맞는 건수 6" in out and "'이미 있는 문장': 1" in out and "'그 경로에 없는 질문': 1" in out
    assert "가상 문장" not in out                               # 문장은 화면에 내지 않는다
    d, s = (json.loads(p.read_text(encoding="utf-8")) for p in (dev, sealed))
    assert len(d["cases"]) == 4 and len(s["cases"]) == 2
    assert s["description"].startswith("봉인.") and "divided" in d and "divided" in s
    assert all(c["split"] == "holdout" for c in s["cases"]) and all(c["split"] == "dev" for c in d["cases"])
    assert S.main() == 2                                        # 봉인 묶음이 이미 있으면 거부
    monkeypatch.setattr("sys.argv", ["split_eval_set.py", str(dev), "--author", "Z", "--dev", str(tmp_path / "d2.json"),
                                     "--sealed", str(tmp_path / "s2.json"), "--reference", str(ref)])
    assert S.main() == 2                                        # 이미 나눈 파일(나눔 표시)은 다시 나누지 않는다
    assert not (tmp_path / "s2.json").exists()


def test_already_divided_detection():
    assert not S.already_divided({"cases": [_case(1, split="dev")]})          # 지시문 형식 그대로 받은 파일
    assert not S.already_divided([_case(1)])
    assert S.already_divided({"divided": "x", "cases": [_case(1, split="dev")]})
    assert S.already_divided({"cases": [_case(1, split="dev"), _case(2, split="holdout")]})
    sealed = json.loads((ROOT / "tests/eval/dialogue_holdout2.json").read_text(encoding="utf-8"))
    assert S.already_divided({"cases": [{"split": c["split"]} for c in sealed["cases"]]})


# ---- 4단계 '달라진 점' 전용 세트의 채점(2026-12-26 되살림: 예전 rejudge.py가 저장소에 없어 점수가 어긋났다) ----
def _jc(expect, diff, text="", before=None):
    case = {"expect": {"case/allegation_change": "changed", **expect}, "text": text}
    diff = {"case/allegation_change": "changed", **diff}
    res, why = E.judge(before or {}, diff, case["expect"], text, "change")
    return E.judge_change(res, why, case, diff)[0]


def test_change_text_that_follows_the_corrected_value_is_not_wrong():
    new = "22시 15분경 생활관에서 때렸음"
    assert _jc({"act1/time_text": "22:15"}, {"act1/time_text": "22:15", "act1/content": new, "act1/title": new, "act1/specific": new}) == "ok"


def test_change_judge_still_catches_wrong_edits():
    exp = {"act1/time_text": "22:15"}
    # 기대한 값과 상관없이 문장이 바뀜 / 값 자체가 틀림 / 다른 일의 문장이 바뀜 / 다른 칸이 바뀜
    assert _jc(exp, {"act1/time_text": "22:15", "act1/content": "행정반에서 욕했음"}) == "wrong"
    assert _jc(exp, {"act1/time_text": "10:15", "act1/content": "10시 15분경 때렸음"}) == "wrong"
    assert _jc(exp, {"act1/time_text": "22:15", "act2/content": "22시 15분경 때렸음"}) == "wrong"
    assert _jc(exp, {"act1/time_text": "22:15", "act1/location": "행정반"}) == "wrong"
    assert _jc(exp, {"act1/time_text": "22:15", "act1/content": "22시 15분경 피해자의 뺨을"}) == "wrong"  # 문장이 끊김


def test_change_judge_missing_value_date_and_no_change():
    assert _jc({"act1/time_text": "22:15"}, {}) == "missed"
    assert _jc({}, {"act1/date_exact": "2026-11-04"}, "3일이 아니고 4일이에요") == "ok"
    assert _jc({}, {"act1/date_exact": "2026-11-05"}, "3일이 아니고 4일이에요") == "wrong"
    case, diff = {"expect": {}, "text": "확인 전이에요"}, {"act1/content": "바뀜"}
    assert E.judge_change(*E.judge({}, diff, {}), case, diff)[0] == "wrong"


def test_change_scope_excludes_only_relayed_claims_without_expectation():
    assert E.out_of_scope({"expect": {}, "text": "본인은 안 때렸다고 주장해요"})
    assert not E.out_of_scope({"expect": {"act1/amount": "3"}, "text": "본인은 안 때렸다고 주장해요"})
    assert not E.out_of_scope({"expect": {}, "text": "아직 확인 중이에요"})
