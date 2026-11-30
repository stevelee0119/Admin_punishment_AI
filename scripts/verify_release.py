"""설치본 반입 목록 검증(계획 4 Task 2). 반입 PC 또는 정보보호 담당 PC에서 실행한다(인터넷 불필요).

서명 키는 앱에 내장된 신뢰 공개키(backend/app/updates/trusted_keys.json, 자료 업데이트와 같은 키 체계)를 쓴다.
사용: python3 -I scripts/verify_release.py --signed release.json --dir <설치 파일이 있는 폴더>
문제가 없으면 '검증 통과'와 종료 코드 0, 있으면 문제 목록과 종료 코드 1.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _canonical(manifest: dict) -> bytes:
    return json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode("utf-8")


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def verify(signed: dict, public_keys: dict[str, bytes], files_dir: Path) -> list[str]:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    problems: list[str] = []
    m = signed.get("manifest") or {}
    kid, sig = signed.get("signing_key_id"), signed.get("signature")
    if not sig or not kid:
        problems.append("서명이 없어요(서명 전 목록).")
    elif kid not in public_keys:
        problems.append(f"알 수 없는 서명 키예요: {kid}")
    else:
        try:
            Ed25519PublicKey.from_public_bytes(public_keys[kid]).verify(base64.b64decode(sig), _canonical(m))
        except (InvalidSignature, ValueError):
            problems.append("서명이 목록 내용과 맞지 않아요(목록이 바뀌었거나 다른 키로 서명됨).")
    if m.get("type") != "app-release":
        problems.append("설치본 반입 목록이 아니에요.")
    for f in m.get("files", []):
        name = str(f.get("name", ""))
        if not name or "/" in name or "\\" in name or name in (".", ".."):
            problems.append(f"파일 이름이 올바르지 않아요: {name!r}")
            continue
        p = files_dir / name
        if not p.is_file():
            problems.append(f"파일이 없어요: {name}")
        elif p.stat().st_size != f.get("size"):
            problems.append(f"크기가 달라요(해시 확인 전): {name}")
        elif _sha256(p) != f.get("sha256"):
            problems.append(f"해시가 달라요: {name}")
    return problems


def trusted_keys() -> dict[str, bytes]:
    raw = json.loads((ROOT / "backend/app/updates/trusted_keys.json").read_text(encoding="utf-8"))
    keys = raw.get("keys", raw) if isinstance(raw, dict) else {}
    return {k: base64.b64decode(v) for k, v in keys.items() if isinstance(v, str)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--signed", required=True)
    ap.add_argument("--dir", required=True)
    a = ap.parse_args()
    problems = verify(json.loads(Path(a.signed).read_text(encoding="utf-8")), trusted_keys(), Path(a.dir))
    if problems:
        print("검증 실패:\n- " + "\n- ".join(problems))
        return 1
    print("검증 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
