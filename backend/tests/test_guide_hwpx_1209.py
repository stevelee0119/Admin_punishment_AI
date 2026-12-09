"""HWPX 교재 → 검색 단위(2026-12-09 사용자 요청: 500쪽 교재를 RAG로 찾을 수 있게)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import guide_hwpx as G  # noqa: E402

from .guide_fixture import p, sample, write  # noqa: E402


@pytest.mark.parametrize("outline", [False, True])
def test_sections_carry_heading_path_and_pages(tmp_path, outline):
    arts, rep = G.articles(sample(tmp_path / "g.hwpx", outline), "REF_T", "가상 교재", "참고자료", "x", "2026-12-09")
    assert rep["heading_mode"] == ("outline" if outline else "marker")
    locs = [a["article_locator"] for a in arts]
    assert locs == ["제1장 징계의 개시 > 1. 징계사유의 발견 (2쪽)", "제1장 징계의 개시 > 2. 징계시효의 계산 (2쪽)",
                    "제2장 징계위원회 > 1. 위원회의 구성 (3쪽)", "제2장 징계위원회 > 1. 위원회의 구성 > 가. 제척과 기피 (3쪽)"]
    assert arts[0]["chapter"] == "제1장 징계의 개시" and arts[3]["title"] == "가. 제척과 기피"


def test_body_list_items_are_not_headings(tmp_path):
    arts, _ = G.articles(sample(tmp_path / "g.hwpx"), "REF_T", "가상 교재", "참고자료", "x", "2026-12-09")
    assert "1. 조사 담당자를 지정한다.\n가. 진술서를 받는다." in arts[0]["text"]  # 굵지 않은 번호 줄은 본문


def test_tables_footnotes_boxes_kept_and_running_headers_dropped(tmp_path):
    arts, rep = G.articles(sample(tmp_path / "g.hwpx"), "REF_T", "가상 교재", "참고자료", "x", "2026-12-09")
    text = "\n".join(a["text"] for a in arts)
    assert "구분: 일반 비위 | 시효: 3년" in text and "구분: 금품·향응 수수 | 시효: 5년" in text
    assert "(각주: 금품 수수는 5년이다.)" in text
    assert "실무 참고: 위원은 심의대상자보다 선임이어야 한다." in text
    assert "징계업무 보충교재" not in text  # 머리말
    assert "차 례" not in text.split("징계권자는")[0] or rep["front_matter_chars"] <= 5
    assert "·········" not in text and "\t15" not in text  # 목차 줄
    assert rep["tables"] == 1 and rep["boxed_paragraphs"] == 1


def test_long_sections_split_at_paragraphs_with_numbered_titles(tmp_path):
    body = [p("제1장 긴 절", char=1)] + [p(f"문단 {i}. " + "가" * 290 + "다.", v=i * 100) for i in range(10)]
    arts, _ = G.articles(write(tmp_path / "l.hwpx", body), "REF_T", "가상", "참고자료", "x", "2026-12-09")
    assert len(arts) >= 3 and all(len(a["text"]) <= G.MAX_CHARS for a in arts)
    assert arts[0]["title"] == "제1장 긴 절 (1)" and arts[1]["title"] == "제1장 긴 절 (2)"
    assert "".join(a["text"].replace("\n", "") for a in arts).count("문단") == 10  # 잃은 문단 없음


def test_no_headings_falls_back_to_one_front_section(tmp_path):
    arts, rep = G.articles(write(tmp_path / "n.hwpx", [p("제목 없는 글이다."), p("둘째 문단이다.")]), "REF_T", "가상", "참고자료", "x", "2026-12-09")
    assert rep["heading_mode"] == "none" and arts[0]["article_locator"].startswith("(앞부분)")


def test_dates_are_not_number_headings():
    assert G._marker("2026. 12. 1. 시행") is None and G._marker("1. 총칙")[0] == 4


def test_real_form_hwpx_is_readable():
    f = ROOT / "packages/content/raw/forms/ADM_3084/별지1.hwpx"
    arts, rep = G.articles(f, "REF_T", "서식", "참고자료", "x", "2026-12-09")
    assert rep["tables"] >= 1 and "징계" in "".join(a["text"] for a in arts)


def test_builder_writes_package(tmp_path):
    src = sample(tmp_path / "g.hwpx")
    out = tmp_path / "pkg"
    r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts/build_guide_package.py"), str(src), "--name", "가상 교재", "--out", str(out)],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    pkg = json.loads((out / "package.json").read_text("utf-8"))
    arts = json.loads((out / "articles.json").read_text("utf-8"))
    assert pkg["documents"][0]["doc_id"] == "REF_GUIDE" and pkg["documents"][0]["article_count"] == len(arts) == 4
    assert json.loads((out / "attachments.json").read_text()) == []
    bad = subprocess.run([sys.executable, "-I", str(ROOT / "scripts/build_guide_package.py"), str(src), "--name", "x", "--doc-id", "REF_OTHER"],
                         capture_output=True, text=True)
    assert bad.returncode == 2
