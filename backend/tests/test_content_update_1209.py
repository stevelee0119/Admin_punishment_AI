"""자료 업데이트 뒤 검색이 따라오는지(2026-12-09 사용자 요청: 법령 개정·교재 변경을 쉽게 업데이트).

교재를 고쳐 버전을 올린 패키지를 서명 → 검사(추가·삭제·수정 수) → 적용 → 없어진 대목은 안 나오고 새 대목이 나온다.
바뀐 조각의 의미 검색 벡터는 그 PC에서 보충해 데이터 폴더에 저장한다(업데이트 파일에 색인을 싣지 않는다).
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.retrieval import guide as G, knowledge, semantic as S
from tests.guide_fixture import p, sample, write
from tests.test_dialogue_engine import _db

ROOT = Path(__file__).resolve().parents[2]


def _build(src: Path, out: Path, version: str) -> Path:
    r = subprocess.run([sys.executable, "-I", str(ROOT / "scripts/build_guide_package.py"), str(src), "--name", "가상 교재", "--out", str(out),
                        "--version", version], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return out


def _daup(pkg_dir: Path, priv) -> bytes:
    files = {n: (pkg_dir / n).read_bytes() for n in ("package.json", "articles.json", "attachments.json")}
    pkg = json.loads(files["package.json"])
    m = {"package_id": pkg["package_id"], "type": "content", "version": pkg["version"], "min_app_version": "0.1.0", "signing_key_id": "dev-test",
         "files": [{"name": n, "size": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in files.items()]}
    mb = json.dumps(m, ensure_ascii=False, sort_keys=True).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("manifest.json", mb)
        zf.writestr("manifest.sig", base64.b64encode(priv.sign(mb)))
        for n, d in files.items():
            zf.writestr("files/" + n, d)
    return buf.getvalue()


def _revised(path: Path) -> Path:
    """2판: '징계시효의 계산' 절을 지우고, 제척 문단을 고치고, '항고' 장을 더한다. 나머지는 1판(guide_fixture.sample)과 같다."""
    from tests.guide_fixture import box  # noqa: PLC0415
    H = lambda t, **kw: p(t, char=1, **kw)  # noqa: E731
    return write(path, [
        H("제1장 징계의 개시", v=0),
        H("1. 징계사유의 발견", v=1000),
        p("징계권자는 소속 군인의 비행사실을 알게 된 때에는 지체 없이 조사를 시작한다.", v=2000),
        p("1. 조사 담당자를 지정한다.", v=3000),
        p("가. 진술서를 받는다.", v=4000),
        H("제2장 징계위원회", v=0),
        H("1. 위원회의 구성", v=1000),
        p("위원회는 위원장 1명을 포함하여 3명 이상 7명 이하의 위원으로 구성한다.", v=2000, extra=box("실무 참고: 위원은 심의대상자보다 선임이어야 한다.")),
        H("가. 제척과 기피", v=3000),
        p("피해자와 친족 관계에 있거나 있었던 위원은 그 사건의 심의에서 제척된다. 군인 징계령 제5조를 확인한다.", v=4000),
        H("제3장 항고", v=0),
        H("1. 항고의 제기", v=1000),
        p("징계처분을 받은 사람은 처분을 통지받은 날부터 30일 이내에 항고할 수 있다.", v=2000),
    ])


def test_guide_update_adds_removes_and_changes(api, tmp_path, monkeypatch):
    db = _db(api)
    assert knowledge.install_package(db, _build(sample(tmp_path / "v1.hwpx"), tmp_path / "p1", "1.0.0"))["installed"]
    assert G.find(db, "징계시효 계산은 어떻게 하나요?", alone=True)
    assert not G.find(db, "항고 제기는 며칠 이내인가요?", alone=True)

    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    monkeypatch.setenv("DA_UPDATE_DEV_PUBKEY", base64.b64encode(pub).decode())
    upd = tmp_path / "updates"
    upd.mkdir(exist_ok=True)
    (upd / "same.daup").write_bytes(_daup(_build(_revised(tmp_path / "v2.hwpx"), tmp_path / "p1b", "1.0.0"), priv))
    assert api.post("/v1/updates/inspect", {"file_name": "same.daup"}, mutate=False).json()["error"]["code"] == "UPDATE_NOT_NEWER"
    (upd / "v2.daup").write_bytes(_daup(_build(tmp_path / "v2.hwpx", tmp_path / "p2", "1.1.0"), priv))
    ins = api.post("/v1/updates/inspect", {"file_name": "v2.daup"}, mutate=False).json()["data"]
    assert ins["previous_version"] == "1.0.0" and ins["changes"] == {"added": 1, "removed": 1, "changed": 1}
    res = api.post("/v1/updates/commit", {"inspect_token": ins["inspect_token"]}).json()["data"]
    assert res["installed"] and res["version"] == "1.1.0"

    assert not G.find(db, "징계시효 계산은 어떻게 하나요?", alone=True)  # 지운 절은 더 나오지 않는다
    got = G.find(db, "항고 제기는 며칠 이내인가요?", alone=True)
    assert got and "30일 이내" in got[0]["quotes"][0]  # 더한 장
    got = G.find(db, "위원이 피해자와 친족이면 제척되나요?", alone=True)
    assert got and "있었던 위원" in got[0]["quotes"][0]  # 고친 문단


def _embed(texts):
    return [[float(len(t) % 7 + 1), float(sum(map(ord, t)) % 11 + 1), 1.0] for t in texts]


def test_index_is_filled_locally_saved_and_pruned(api, tmp_path):
    db = _db(api)
    knowledge.install_package(db, _build(sample(tmp_path / "v1.hwpx"), tmp_path / "p1", "1.0.0"))
    extra = tmp_path / "extra"
    s = S.SemanticSearch(None, index_dir=tmp_path / "none", embed=_embed, extra_dir=extra)
    texts = S.index_texts(db)
    assert len(s.missing(texts)) == len(texts) > 0
    assert S.sync(db, background=False, instance=s)["running"] is False
    assert S.sync_state()["last"] == len(texts) and not s.missing(texts)
    saved = json.loads((extra / "index.json").read_text("utf-8"))
    assert set(saved["keys"]) == set(texts)

    again = S.SemanticSearch(None, index_dir=tmp_path / "none", embed=lambda t: (_ for _ in ()).throw(AssertionError("다시 계산하면 안 된다")),
                             extra_dir=extra)
    assert not again.missing(texts)  # 다시 켜도 저장한 벡터를 쓴다

    knowledge.install_package(db, _build(_revised(tmp_path / "v2.hwpx"), tmp_path / "p2", "1.1.0"))
    texts2 = S.index_texts(db)
    new = set(texts2) - set(texts)
    assert new and set(s.missing(texts2)) == new  # 바뀐 조각만 새로 계산한다
    S.sync(db, background=False, instance=s)
    assert S.sync_state()["last"] == len(new)
    assert set(json.loads((extra / "index.json").read_text("utf-8"))["keys"]) == set(texts2)  # 지워진 조각의 벡터는 버린다


def test_nothing_missing_means_no_model_work(api, tmp_path):
    db = _db(api)
    s = S.SemanticSearch(None, index_dir=tmp_path / "none", embed=_embed, extra_dir=tmp_path / "extra")
    S.sync(db, background=False, instance=s)
    s._embed = lambda t: (_ for _ in ()).throw(AssertionError("빠진 조각이 없으면 계산하지 않는다"))  # noqa: SLF001
    S.sync(db, background=False, instance=s)
    assert S.sync_state()["last"] == 0


def test_content_builder_takes_version():
    src = (ROOT / "scripts/build_content_package.py").read_text("utf-8")
    assert '"--version"' in src and '"version": version' in src
