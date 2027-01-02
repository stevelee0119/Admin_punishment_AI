"""릴리스 내려받기 묶음 만들기(2026-12-04 사용자 요청: 필요한 것만 받도록 설치본·AI 모델을 나눠 압축).

GitHub 릴리스 파일은 하나에 2GiB를 넘을 수 없다. 그래서
- 설치본 묶음: DisciplineAssistant-Setup-<tag>-x64.zip 하나(설치 파일·검색용 모델·안내·라이선스·설치 명령 파일)
  검색용 모델은 설치 파일에서 빼 따로 담는다(2027-01-03): 프로그램을 업데이트할 때마다 다시 받지 않게 하기 위해서다.
- AI 모델 묶음: DisciplineAssistant-AI-Model-<label>-<i>of<n>.zip 여러 개(각 2GiB 미만, 압축하지 않고 담음)
  첫 번째 zip에 설치 명령 파일·안내·라이선스·확인값 목록을 넣는다. install_model.ps1은 같은 폴더(또는 상위 폴더)의
  모델 zip을 풀지 않고 직접 읽어 합친다.
설치본+모델 통합본은 만들지 않는다(사용자 결정: 두 묶음을 받아 install_all.cmd로 이어서 설치).
표준 라이브러리만 쓴다(Linux·Windows CI 공용).

사용:
  python3 -I scripts/package_release.py model --src models/ax4 --out dist-model [--label ax4] [--part-size 1992294400]
  python3 -I scripts/package_release.py installer --exe <설치 파일.exe> --name DisciplineAssistant-Setup-<tag>-x64 --out dist-pkg
      [--licenses apps/web/licenses] [--extra release-unsigned.json] [--models models]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WIN = ROOT / "scripts" / "windows"
PART_SIZE = 1900 * 1024 * 1024  # 2GiB 한도 아래
MODEL_FILES = ("model-manifest.json", "NOTICE", "SOURCE_LICENSE", "SOURCE_README.md")
PACKAGE_INFO = "model-package.json"
SEARCH_MODELS = {"embed": "e5", "rerank": "rerank"}  # 역할 → models 아래 폴더
CHUNK = 16 * 1024 * 1024


def _readme(md: Path) -> bytes:
    # 메모장에서 한글이 깨지지 않도록 UTF-8 BOM + CRLF
    text = md.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\n", "\r\n")
    return "﻿".encode("utf-8") + text.encode("utf-8")


def _crlf(p: Path) -> bytes:
    return p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


def model_zip_name(label: str, i: int, n: int) -> str:
    return f"DisciplineAssistant-AI-Model-{label}-{i}of{n}.zip"


def build_model(src: Path, out: Path, label: str = "ax4", part_size: int = PART_SIZE) -> list[Path]:
    manifest = json.loads((src / "model-manifest.json").read_text(encoding="utf-8-sig"))
    name = manifest["file"]
    model = src / name
    for f in MODEL_FILES:
        if not (src / f).is_file() or (src / f).stat().st_size == 0:
            raise SystemExit(f"모델 묶음에 {f}가 없습니다: {src}")
    size = model.stat().st_size
    if size != manifest["size"]:
        raise SystemExit(f"모델 크기가 model-manifest.json과 다릅니다: {size} != {manifest['size']}")
    n = max(1, -(-size // part_size))
    zips = [model_zip_name(label, i, n) for i in range(1, n + 1)]
    info = json.dumps({"file": name, "sha256": manifest["sha256"], "size": size, "parts": n, "zips": zips},
                      ensure_ascii=False, indent=2).encode("utf-8")
    out.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    with model.open("rb") as fin:
        for i, zname in enumerate(zips, start=1):
            zp = out / zname
            with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_STORED, allowZip64=True) as z:
                z.writestr(PACKAGE_INFO, info)
                if i == 1:
                    z.writestr("install_model.cmd", _crlf(WIN / "install_model.cmd"))
                    z.write(WIN / "install_model.ps1", "install_model.ps1")
                    z.writestr("README.txt", _readme(ROOT / "docs" / "모델_설치_안내.md"))
                    for f in MODEL_FILES:
                        z.write(src / f, f)
                remaining = min(part_size, size - (i - 1) * part_size)
                with z.open(f"{name}.part{i}", "w", force_zip64=remaining >= 0xFFFFFFFF) as w:
                    while remaining > 0:
                        buf = fin.read(min(CHUNK, remaining))
                        if not buf:
                            raise SystemExit("모델 파일을 끝까지 읽지 못했습니다")
                        w.write(buf)
                        remaining -= len(buf)
            paths.append(zp)
    return paths


def _add_search_models(models: Path, stage: Path) -> None:
    """검색용 모델을 models/<역할>-<확인값 앞 12자>/ 로(packages/bridge/model-paths.mjs가 찾는 이름)."""
    for role, folder in SEARCH_MODELS.items():
        src = models / folder
        m = json.loads((src / "model-manifest.json").read_text(encoding="utf-8-sig"))
        if (src / m["file"]).stat().st_size != m["size"]:
            raise SystemExit(f"모델 크기가 model-manifest.json과 다릅니다: {src}")
        dst = stage / "models" / f"{role}-{m['sha256'][:12]}"
        dst.mkdir(parents=True)
        for f in (m["file"], *MODEL_FILES):
            if not (src / f).is_file() or (src / f).stat().st_size == 0:
                raise SystemExit(f"모델 묶음에 {f}가 없습니다: {src}")
            shutil.copy2(src / f, dst / f)


def build_installer(exe: Path, name: str, out: Path, licenses: Path | None = None,
                    extra: list[Path] | None = None, models: Path | None = None) -> Path:
    stage = out / name
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    shutil.copy2(exe, stage / f"{name}.exe")
    (stage / "README.txt").write_bytes(_readme(ROOT / "docs" / "설치_안내.md"))
    for f in ("install_all.cmd", "install_model.cmd"):
        (stage / f).write_bytes(_crlf(WIN / f))
    for f in ("install_all.ps1", "install_model.ps1"):
        shutil.copy2(WIN / f, stage / f)
    shutil.copy2(WIN / "update-server.txt", stage / "update-server.txt")
    if models:
        _add_search_models(models, stage)
    if licenses:
        if not licenses.is_dir():
            raise SystemExit(f"라이선스 폴더가 없습니다: {licenses}")
        shutil.copytree(licenses, stage / "licenses")
    for p in extra or []:
        shutil.copy2(p, stage / p.name)
    zp = out / f"{name}.zip"
    with zipfile.ZipFile(zp, "w", compression=zipfile.ZIP_DEFLATED, allowZip64=True) as z:
        for p in sorted(stage.rglob("*")):
            if p.is_file():
                # 설치 파일·모델은 다시 압축해도 거의 줄지 않는다(1.03GB에서 92KB, 2026-12-21) — 담기만 해 시간을 아낀다
                z.write(p, p.relative_to(stage).as_posix(), compress_type=zipfile.ZIP_STORED if p.suffix in (".exe", ".gguf") else None)
    return zp


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("model")
    m.add_argument("--src", type=Path, required=True)
    m.add_argument("--out", type=Path, required=True)
    m.add_argument("--label", default="ax4")
    m.add_argument("--part-size", type=int, default=PART_SIZE)
    i = sub.add_parser("installer")
    i.add_argument("--exe", type=Path, required=True)
    i.add_argument("--name", required=True)
    i.add_argument("--out", type=Path, required=True)
    i.add_argument("--licenses", type=Path)
    i.add_argument("--extra", type=Path, action="append", default=[])
    i.add_argument("--models", type=Path, help="검색용 모델(e5·rerank)이 있는 models 폴더")
    a = ap.parse_args(argv)
    if a.cmd == "model":
        for p in build_model(a.src, a.out, a.label, a.part_size):
            print(p, p.stat().st_size)
    else:
        p = build_installer(a.exe, a.name, a.out, a.licenses, a.extra, a.models)
        print(p, p.stat().st_size)
    return 0


if __name__ == "__main__":
    # Windows 콘솔(cp1252 등)에서 한글 출력 오류가 나지 않게(-I는 PYTHONIOENCODING을 무시한다)
    for _s in (sys.stdout, sys.stderr):
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
