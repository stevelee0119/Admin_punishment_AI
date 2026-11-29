"""배포 서명 키 만들기 (PRD §13.2). 발행 담당 PC(오프라인 권장)에서 한 번 실행한다.

- 개인키는 지정한 경로(저장소 밖)에 권한 600으로 저장한다. 저장소·앱에 넣지 않는다.
- 공개키(base64)와 key_id를 출력한다. 이 값을 backend/app/updates/trusted_keys.json의 keys에 추가해 앱에 내장한다.
사용: python3 -I scripts/update_keys.py --out D:/secure/da-update-2027.key --key-id prod-2027
"""
from __future__ import annotations

import argparse
import base64
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="개인키 저장 경로(저장소 밖)")
    ap.add_argument("--key-id", required=True)
    a = ap.parse_args()
    out = Path(a.out).resolve()
    if ROOT in out.parents:
        print("개인키를 저장소 안에 둘 수 없습니다.", file=sys.stderr)
        return 2
    if out.exists():
        print("이미 파일이 있습니다. 덮어쓰지 않습니다.", file=sys.stderr)
        return 2
    k = Ed25519PrivateKey.generate()
    out.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(k.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    pub = base64.b64encode(k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
    print(f'trusted_keys.json에 추가: "{a.key_id}": "{pub}"')
    return 0


if __name__ == "__main__":
    sys.exit(main())
