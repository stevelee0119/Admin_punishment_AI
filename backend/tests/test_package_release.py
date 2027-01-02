"""릴리스 내려받기 묶음(scripts/package_release.py): 설치본 zip 하나 + AI 모델 조각 zip(첫 zip에 설치 명령·라이선스)."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("package_release", ROOT / "scripts" / "package_release.py")
PR = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(PR)

NAME = "A.X-4.0-Light-Q4_K_M.gguf"


def _fake_model(d: Path, size: int = 10_000) -> bytes:
    data = os.urandom(size)
    d.mkdir()
    (d / NAME).write_bytes(data)
    (d / "model-manifest.json").write_text(json.dumps(
        {"file": NAME, "sha256": hashlib.sha256(data).hexdigest(), "size": size}), encoding="utf-8")
    for f in ("NOTICE", "SOURCE_LICENSE", "SOURCE_README.md"):
        (d / f).write_text(f, encoding="utf-8")
    return data


def test_model_zips_split_under_limit_and_rejoin(tmp_path):
    data = _fake_model(tmp_path / "ax4")
    zips = PR.build_model(tmp_path / "ax4", tmp_path / "out", part_size=4_000)
    assert [z.name for z in zips] == [f"DisciplineAssistant-AI-Model-ax4-{i}of3.zip" for i in (1, 2, 3)]
    joined = b""
    for i, z in enumerate(zips, start=1):
        with zipfile.ZipFile(z) as zf:
            names = set(zf.namelist())
            assert "model-package.json" in names
            info = zf.getinfo(f"{NAME}.part{i}")
            assert info.compress_type == zipfile.ZIP_STORED
            joined += zf.read(f"{NAME}.part{i}")
            if i == 1:
                assert {"install_model.cmd", "install_model.ps1", "README.txt", "model-manifest.json",
                        "NOTICE", "SOURCE_LICENSE", "SOURCE_README.md"} <= names
                pkg = json.loads(zf.read("model-package.json"))
                assert pkg["parts"] == 3 and pkg["zips"] == [z.name for z in zips]
                assert zf.read("README.txt").startswith("﻿".encode())
                assert b"\r\n" in zf.read("install_model.cmd")
            else:
                assert "install_model.cmd" not in names
    assert joined == data


def test_model_single_zip_when_small(tmp_path):
    _fake_model(tmp_path / "ax4", 100)
    zips = PR.build_model(tmp_path / "ax4", tmp_path / "out", part_size=4_000)
    assert [z.name for z in zips] == ["DisciplineAssistant-AI-Model-ax4-1of1.zip"]


def test_model_requires_license_files(tmp_path):
    _fake_model(tmp_path / "ax4")
    (tmp_path / "ax4" / "NOTICE").unlink()
    try:
        PR.build_model(tmp_path / "ax4", tmp_path / "out")
    except SystemExit as e:
        assert "NOTICE" in str(e)
    else:
        raise AssertionError("NOTICE 없이 묶음을 만들었다")


def test_installer_zip_has_setup_scripts_licenses(tmp_path):
    exe = tmp_path / "DisciplineAssistant Setup 0.1.0.exe"
    exe.write_bytes(b"MZ fake")
    lic = tmp_path / "licenses"
    (lic / "models").mkdir(parents=True)
    (lic / "README.txt").write_text("r", encoding="utf-8")
    (lic / "models" / "x.txt").write_text("x", encoding="utf-8")
    extra = tmp_path / "release-unsigned.json"
    extra.write_text("{}", encoding="utf-8")
    name = "DisciplineAssistant-Setup-v0.1.0-pilot.9-x64"
    models = tmp_path / "models"
    shas = {}
    for role, folder in PR.SEARCH_MODELS.items():
        models.mkdir(exist_ok=True)
        shas[role] = hashlib.sha256(_fake_model(models / folder, 500)).hexdigest()
    zp = PR.build_installer(exe, name, tmp_path / "out", lic, [extra], models)
    assert zp.name == f"{name}.zip"
    with zipfile.ZipFile(zp) as zf:
        names = set(zf.namelist())
        kinds = {i.filename: i.compress_type for i in zf.infolist()}
        assert zf.read(f"{name}.exe") == b"MZ fake"
    # 설치 파일은 다시 압축하지 않고 담기만 한다(이미 압축돼 있음, 2026-12-21). 글 파일은 압축한다.
    assert kinds[f"{name}.exe"] == zipfile.ZIP_STORED and kinds["README.txt"] == zipfile.ZIP_DEFLATED
    assert {f"{name}.exe", "README.txt", "install_all.cmd", "install_all.ps1", "install_model.cmd",
            "install_model.ps1", "release-unsigned.json", "licenses/README.txt", "licenses/models/x.txt", "update-server.txt"} <= names
    # 검색용 모델은 설치 파일 대신 이 묶음에 들어간다(2027-01-03). 폴더 이름에 확인값 앞 12자를 넣어 판마다 섞이지 않게 한다.
    for role, sha in shas.items():
        d = f"models/{role}-{sha[:12]}"
        assert {f"{d}/{f}" for f in (NAME, *PR.MODEL_FILES)} <= names and kinds[f"{d}/{NAME}"] == zipfile.ZIP_STORED
    # 압축을 풀지 않은 폴더도 남겨 CI 산출물(artifact)로 올린다
    assert (tmp_path / "out" / name / f"{name}.exe").is_file()


def test_windows_scripts_have_bom_and_crlf():
    for f in ("install_model.ps1", "install_all.ps1"):
        b = (ROOT / "scripts" / "windows" / f).read_bytes()
        assert b.startswith("﻿".encode()), f  # Windows PowerShell 5.1이 한글을 읽도록
        assert b.count(b"\n") == b.count(b"\r\n"), f
    for f in ("install_model.cmd", "install_all.cmd"):
        b = (ROOT / "scripts" / "windows" / f).read_bytes()
        assert b.count(b"\n") == b.count(b"\r\n"), f


def test_model_manifest_with_bom(tmp_path):
    # Windows PowerShell 5.1의 Set-Content -Encoding UTF8은 BOM을 붙인다
    _fake_model(tmp_path / "ax4", 100)
    m = tmp_path / "ax4" / "model-manifest.json"
    m.write_bytes("﻿".encode() + m.read_bytes())
    assert PR.build_model(tmp_path / "ax4", tmp_path / "out", part_size=4_000)


def test_update_server_file_has_no_address_yet():
    """저장소에는 실제 서버 주소를 적지 않는다. 안내 줄(#)만 있어야 한다."""
    lines = (ROOT / "scripts/windows/update-server.txt").read_text("utf-8-sig").splitlines()
    assert lines and all(not x.strip() or x.startswith("#") for x in lines)
