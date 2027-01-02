"""배포 서명 키 만들기 (PRD §13.2). 발행 담당 PC(오프라인 권장)에서 한 번 실행한다.

- 개인키는 지정한 경로(저장소 밖)에 권한 600으로 저장한다. 저장소·앱에 넣지 않는다.
- 개인키는 암호로 잠근다. 암호를 두 번 묻고, 비어 있거나 서로 다르면 만들지 않는다. 암호를 잊으면 그 키는 쓸 수 없다.
- 공개키(base64)와 key_id를 출력한다. 이 값을 packages/content/trusted_keys.json의 keys에 추가해 앱에 내장한다.
- 두 개를 만든다: 평소 키와 예비 키(--spare). 예비 키는 다른 곳에 따로 보관하고, 평소 키가 새어 나갔을 때만 쓴다.
사용: python3 -I scripts/update_keys.py --out D:/secure/da-update-2027.key --key-id prod-2027
      python3 -I scripts/update_keys.py --out E:/spare/da-update-spare.key --key-id spare-2027 --spare
"""
from __future__ import annotations

import argparse
import base64
import getpass
import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, Encoding, PrivateFormat, PublicFormat

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="개인키 저장 경로(저장소 밖)")
    ap.add_argument("--key-id", required=True)
    ap.add_argument("--spare", action="store_true", help="예비 키로 만든다")
    a = ap.parse_args()
    out = Path(a.out).resolve()
    if ROOT in out.parents:
        print("개인키를 저장소 안에 둘 수 없습니다.", file=sys.stderr)
        return 2
    if out.exists():
        print("이미 파일이 있습니다. 덮어쓰지 않습니다.", file=sys.stderr)
        return 2
    pw = getpass.getpass("새 서명 키에 걸 암호: ")
    if not pw.strip():
        print("암호가 비어 있어 키를 만들지 않았습니다.", file=sys.stderr)
        return 2
    if pw != getpass.getpass("암호 한 번 더: "):
        print("두 암호가 서로 달라 키를 만들지 않았습니다.", file=sys.stderr)
        return 2
    k = Ed25519PrivateKey.generate()
    out.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(k.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, BestAvailableEncryption(pw.encode("utf-8"))))
    pub = base64.b64encode(k.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
    print(f'trusted_keys.json의 keys에 추가: "{a.key_id}": "{pub}"')
    if a.spare:
        print(f'trusted_keys.json의 spare에도 이름 추가: "{a.key_id}"')
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):  # Windows 콘솔(cp1252 등)에서도 한글을 낸다
        _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
