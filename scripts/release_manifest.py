"""설치본 반입 목록(release.json) 만들기·서명(계획 4 Task 2, docs/배포_반입_정책.md).

목록에는 설치 파일의 이름·크기·SHA-256과 구성 요소 버전(앱·Electron·Chromium·Node·백엔드)을 적는다.
서명은 자료 업데이트와 같은 Ed25519 키 체계(ADR 0003)로 발행 담당 PC에서 한다. CI는 서명 전 목록만 만든다.
사용:
  python3 -I scripts/release_manifest.py --files <설치파일.exe> --out release.json [--electron 45.6.1 --chromium … --node …]
  python3 -I scripts/release_manifest.py --files <설치파일.exe> --out release.json --key D:/secure/da-release-2027.key --key-id prod-2027
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def canonical(manifest: dict) -> bytes:
    return json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode("utf-8")


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build(files: list[Path], versions: dict) -> dict:
    return {"type": "app-release", **{k: versions.get(k) for k in ("app_version", "electron", "chromium", "node", "backend")},
            "files": [{"name": p.name, "size": p.stat().st_size, "sha256": _sha256(p)} for p in files],
            "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def sign(manifest: dict, key, key_id: str) -> dict:
    """key는 열어 둔 Ed25519 개인키 또는 암호 없는 PEM 글."""
    if isinstance(key, bytes):
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
        key = load_pem_private_key(key, password=None)
    return {"manifest": manifest, "signing_key_id": key_id, "signature": base64.b64encode(key.sign(canonical(manifest))).decode()}


def default_versions() -> dict:
    desk = json.loads((ROOT / "apps/desktop/package.json").read_text(encoding="utf-8"))
    return {"app_version": desk.get("version"), "electron": desk["devDependencies"]["electron"], "backend": desk.get("version")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--files", nargs="+", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--key")
    ap.add_argument("--key-id")
    ap.add_argument("--chromium")
    ap.add_argument("--node")
    a = ap.parse_args()
    v = {**default_versions(), **({"chromium": a.chromium} if a.chromium else {}), **({"node": a.node} if a.node else {})}
    m = build([Path(f) for f in a.files], v)
    if a.key:
        if not a.key_id:
            print("--key-id가 필요합니다.", file=sys.stderr)
            return 2
        sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I로 실행해도 옆의 signing.py를 찾게
        from signing import load_private
        out = sign(m, load_private(Path(a.key)), a.key_id)
    else:
        out = {"manifest": m, "signing_key_id": None, "signature": None, "note": "서명 전 목록입니다. 발행 담당 PC에서 서명해야 반입할 수 있어요."}
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{a.out} 작성({'서명됨' if a.key else '서명 전'})")
    return 0


if __name__ == "__main__":
    # Windows 콘솔(cp1252 등)에서 한글 출력 오류가 나지 않게(-I는 PYTHONIOENCODING을 무시한다)
    for _s in (sys.stdout, sys.stderr):
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
