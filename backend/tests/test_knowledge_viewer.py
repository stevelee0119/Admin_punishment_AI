"""법령·서식 화면(2026-12-02 사용자 요청): 자료 이름을 누르면 오른쪽에서 전문·원본 서식을 바로 본다."""
import pytest

from app.domain.errors import ApiError
from app.retrieval import knowledge


def test_form_layout_draws_hwpx_original():
    r = knowledge.form_layout("ADM_3084:별지1")
    assert r["reason"] is None and r["layout"]["blocks"]


def test_form_layout_without_hwpx_gives_reason():
    r = knowledge.form_layout("RUL_MDD:별지제1호서식")
    assert r["layout"] is None and "HWPX" in r["reason"]


def test_form_layout_unknown_form():
    with pytest.raises(ApiError):
        knowledge.form_layout("ADM_3084:별지999")
