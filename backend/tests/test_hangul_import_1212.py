"""한글에서 고쳐 저장한 파일 되가져오기(2026-12-12 사용자 요청).

사용자 결정: 혐의사실 문장을 고치면 혐의사실 자체를 고치고, 여러 문서에 쓰이는 징계혐의자 정보는 사건 정보를 고치며,
서식 칸 밖 수정은 저장한 파일을 그 문서로 쓴다. 저장하면(파일 수정 시각이 바뀌면) 화면의 확인 요청(hangul-sync)이 읽어 반영한다.
한글이 실제로 저장한 파일 대신, 내보낸 사본의 글을 바꿔 다시 쓴 파일로 시험한다(Windows·한글 실측은 미실시).
"""
from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path

from tests.flow24 import flow  # noqa: F401 — 모듈마다 서버 하나

from app.documents import hwpimport


def _rewrite(path: str, old: str, new: str) -> None:
    """한글에서 고쳐 저장한 것처럼: 본문 XML의 글을 바꿔 같은 파일에 다시 쓰고 수정 시각을 바꾼다."""
    src = Path(path).read_bytes()
    zin = zipfile.ZipFile(io.BytesIO(src))
    buf = io.BytesIO()
    hit = 0
    with zipfile.ZipFile(buf, "w") as zout:
        for info in zin.infolist():
            data = zin.read(info.filename)
            if info.filename.startswith("Contents/section") and old.encode() in data:
                data = data.replace(old.encode(), new.encode(), 1)
                hit += 1
            zout.writestr(info, data)
    assert hit, f"바꿀 글을 찾지 못함: {old}"
    Path(path).write_bytes(buf.getvalue())
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))


def _open(flow, cid: str, type_id: str) -> dict:
    c = flow.case(cid)
    v = flow.api.post(f"/v1/cases/{cid}/documents", {"type_id": type_id, "expected_revision": c["revision"]})
    return flow.api.post(f"/v1/document-versions/{v['id']}/open-copy", {})


def _sync(flow, cid: str) -> dict:
    return flow.api.post(f"/v1/cases/{cid}/hangul-sync", {"step": 4})


def _sentence(flow, cid: str) -> str:
    lay = flow.api.get(f"/v1/cases/{cid}/documents/D09A/layout")
    return " ".join("".join(r["text"] for r in b["runs"]) for b in _walk(lay["layout"]["blocks"]) if b["type"] == "p")


def _walk(blocks):
    for b in blocks:
        yield b
        if b["type"] == "table":
            for c in b["cells"]:
                yield from _walk(c["blocks"])


def test_nothing_saved_changes_nothing(flow):
    cid, _q = flow.at("base", 4, "change")
    _open(flow, cid, "D09A")
    before = flow.case(cid)["revision"]
    r = _sync(flow, cid)
    assert r["applied"] == [] and r["watching"] == 1
    assert flow.case(cid)["revision"] == before


def test_edited_allegation_sentence_becomes_the_act_sentence(flow):
    cid, _q = flow.at("base", 4, "change")
    c = flow.case(cid)
    from app.services import allegation as AL
    line = next(x for x in AL.compose_act(c, c["acts"][0]).split("\n") if "징계혐의자는 " in x)
    word = line.split()[-2]  # 문장 속 낱말 하나를 바꾼다
    o = _open(flow, cid, "D09A")
    _rewrite(o["path"], word, word + " 다시")
    r = _sync(flow, cid)
    assert r["applied"] and "1항 혐의사실 문장" in r["applied"][0]["labels"]
    c = flow.case(cid)
    got = c["acts"][0]["fields"]["act_sentence"]["value"]
    assert word + " 다시" in got and got.startswith(line.split("징계혐의자는")[0].strip() or "징계혐의자는")
    assert word + " 다시" in _sentence(flow, cid)  # 우측 초안(다시 만든 글에도 고친 문장)
    # 같은 저장을 다시 묻면 아무것도 하지 않는다
    assert _sync(flow, cid)["applied"] == []


def test_subject_name_in_form_cell_updates_case_info(flow):
    cid, _q = flow.at("base", 4, "change")
    c = flow.case(cid)
    name = c["subject"]["name"]["value"]
    o = _open(flow, cid, "D09")
    _rewrite(o["path"], f">{name}<", ">김바뀜<")
    r = _sync(flow, cid)
    assert r["applied"], r
    assert flow.case(cid)["subject"]["name"]["value"] == "김바뀜"


def test_free_edit_keeps_saved_file_as_document_until_case_changes(flow):
    cid, _q = flow.at("base", 4, "change")
    o = _open(flow, cid, "D09A")
    _rewrite(o["path"], "징계혐의사실", "징계혐의사실(한글 수정)")  # 제목(서식 글자)을 고침 — 칸으로 옮길 수 없는 수정
    r = _sync(flow, cid)
    assert r["applied"] and r["applied"][0]["free"]
    lay = flow.api.get(f"/v1/cases/{cid}/documents/D09A/layout")
    assert lay["hangul"]["current"] is True
    assert "징계혐의사실(한글 수정)" in _sentence(flow, cid)


def test_read_back_needs_unchanged_frame_to_take_a_value():
    # 앞뒤 서식 글자가 그대로일 때만 칸 값으로 옮긴다(짐작하지 않음)
    assert hwpimport._between("성명: 김가상 (서명)", "김가상", "성명: 이가상 (서명)") == "이가상"
    assert hwpimport._between("성명: 김가상 (서명)", "김가상", "이름 이가상") is None
