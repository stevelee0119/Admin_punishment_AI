"""개정 표시와 부칙에서 시행일·적용 시점을 읽는다(scripts/law_changes.py)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("law_changes", ROOT / "scripts/law_changes.py")
LC = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(LC)
RAW = ROOT / "packages/content/raw"


def _sups(name):
    return LC.supplements((RAW / name).read_text("utf-8").splitlines())


def _art(aid):
    return next(a for a in json.loads((ROOT / "packages/content/dev-package/articles.json").read_text("utf-8")) if a["id"] == aid)


def test_start_days():
    assert LC.start_day("이 법은 공포한 날부터 시행한다.", "2024-12-03") == "2024-12-03"
    assert LC.start_day("이 법은 공포 후 6개월이 경과한 날부터 시행한다.", "2026-06-09") == "2026-12-10"  # 국가법령정보센터의 시행일과 같음
    assert LC.start_day("이 법은 2026년 1월 1일부터 시행한다.", "2025-03-01") == "2026-01-01"
    assert LC.start_day("이 법은 대통령령으로 정하는 날에 시행한다.", "2025-03-01") is None


def test_known_effective_days_from_supplements():
    """부칙에서 읽은 시행일이 국가법령정보센터 연혁의 시행일과 같다."""
    got = {s["law"]: s for s in _sups("군인사법.md")}
    for no, day in {"20639": "2025-07-08", "20803": "2025-09-19", "20538": "2024-12-03", "18680": "2022-07-05", "20355": "2024-08-28"}.items():
        assert got[f"법률 제{no}호"]["effective"] == day, no
    assert got["법률 제20538호"]["except"] == {"제48조": "2025-06-04", "제49조": "2025-06-04"}


def test_limitation_article_carries_its_transition_rule():
    c = next(x for x in LC.changes(_art("LAW_MPA:제60조의3"), _sups("군인사법.md")) if x["law"] == "법률 제20538호")
    assert c["effective"] == "2024-12-03" and "①" in c["at"]
    assert [r["title"] for r in c["rules"]] == ["부칙 제3조(징계시효 연장에 관한 경과조치)"] and "종전의 규정에 따른다" in c["rules"][0]["text"]


def test_decree_reduction_rule_applies_by_act_day():
    c = next(x for x in LC.changes(_art("DEC_MDD:제20조"), _sups("군인징계령.md")) if x["promulgated"] == "2024-07-02")
    assert "이 영 시행 이후 징계사유가 발생한 경우부터" in c["rules"][0]["text"]


def test_directive_without_amendment_marks_uses_supplements():
    c = LC.changes(_art("ADM_3084:제45조"), _sups("징계업무처리훈령.md"))
    assert any("2024. 7. 2. 이후 징계사유가 발생한 경우" in r["text"] for x in c for r in x["rules"])
    assert LC.changes(_art("ADM_3084:제49조의2"), _sups("징계업무처리훈령.md"))[0]["effective"] == "2025-09-19"


def test_other_laws_and_old_articles_are_not_taken():
    assert LC.cited("「형법」 제10조와 부칙 제1조 및 제20조제2항제19호의 개정규정") == ["제20조"]
