"""자료 묶음(법령·참고자료·판례·해석)의 번호·확인값·서명 파일 만들기(bump_content.py·sign_update.py·publish_update.py 공용).

자료 폴더: packages/content. 번호는 bundle.json에 적는다 — YYYY.MMDD.n(예: 2027.110.1 = 2027년 1월 10일 첫 번째).
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import zipfile
from pathlib import Path

CONTENT = Path(__file__).resolve().parents[1] / "packages/content"
PART_FILES = ("package.json", "articles.json", "attachments.json")
DOCS = {"precedents.json": "precedents/precedents.json", "notes.json": "interpretations/notes.json"}


def read_info(root: Path) -> dict:
    p = root / "bundle.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def packages(root: Path) -> dict[str, str]:
    """{패키지 id: 폴더}. 적어 둔 차례를 지키고 새로 생긴 폴더는 뒤에 붙인다."""
    found = {json.loads((p / "package.json").read_text(encoding="utf-8"))["package_id"]: p.name
             for p in sorted(root.iterdir()) if (p / "articles.json").is_file()}
    kept = {k: v for k, v in read_info(root).get("packages", {}).items() if found.get(k) == v}
    return {**kept, **found}


def files(root: Path) -> dict[str, bytes]:
    """묶음 안 이름 → 내용. 줄바꿈은 LF로 맞춘다(Windows에서 받은 저장소도 같은 확인값)."""
    at = {f"{pid}/{n}": root / d / n for pid, d in packages(root).items() for n in PART_FILES}
    at |= {n: root / rel for n, rel in DOCS.items()}
    return {n: p.read_bytes().replace(b"\r\n", b"\n") for n, p in at.items()}


def digest(root: Path) -> str:
    h = hashlib.sha256()
    for n, d in sorted(files(root).items()):
        h.update(f"{n}\0{hashlib.sha256(d).hexdigest()}\n".encode("utf-8"))
    return h.hexdigest()


def write_info(root: Path, version: str, min_app_version: str) -> None:
    info = {"version": version, "min_app_version": min_app_version, "packages": packages(root), "sha256": digest(root)}
    (root / "bundle.json").write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def package(contents: dict[str, bytes], manifest: dict, key, key_id: str) -> bytes:
    """서명한 업데이트 파일(.daup)."""
    m = {**manifest, "signing_key_id": key_id,
         "files": [{"name": n, "size": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in contents.items()]}
    mb = json.dumps(m, ensure_ascii=False, sort_keys=True).encode("utf-8")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", mb)
        zf.writestr("manifest.sig", base64.b64encode(key.sign(mb)))
        for n, d in contents.items():
            zf.writestr("files/" + n, d)
    return buf.getvalue()


def signed(root: Path, key, key_id: str) -> bytes:
    """자료 폴더 전체를 묶어 서명한다. 번호를 올리지 않고 내용을 바꿨으면 멈춘다."""
    info = read_info(root)
    if info.get("sha256") != digest(root):
        raise SystemExit("자료가 바뀌었는데 번호를 올리지 않았습니다. 먼저 scripts/bump_content.py를 실행해 주세요.")
    return package(files(root), {"type": "bundle", "version": info["version"], "min_app_version": info["min_app_version"]}, key, key_id)
