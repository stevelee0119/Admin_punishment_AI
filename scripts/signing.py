"""서명 개인키 읽기(발행 도구 공용). 암호는 그 자리에서 물어보고, 명령줄 인수나 환경 변수로는 받지 않는다(기록에 남지 않게)."""
from __future__ import annotations

import getpass
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key

ROOT = Path(__file__).resolve().parents[1]


def stop(text: str) -> SystemExit:
    """할 일을 알리고 종료 코드 2로 끝낸다."""
    print(text, file=sys.stderr)
    return SystemExit(2)


def load_private(path: Path) -> Ed25519PrivateKey:
    path = Path(path).resolve()
    if ROOT in path.parents:
        raise stop("개인키를 저장소 안에 둘 수 없습니다.")
    if not path.is_file():
        raise stop(f"개인키 파일이 없습니다: {path}")
    pem = path.read_bytes()
    try:
        key = load_pem_private_key(pem, password=None)
    except TypeError:  # 암호가 걸린 키
        try:
            key = load_pem_private_key(pem, password=getpass.getpass("서명 키 암호: ").encode("utf-8") or b"\0")
        except ValueError:
            raise stop("서명 키를 열지 못했습니다. 암호가 맞는지 확인하고 다시 실행해 주세요.") from None
    except ValueError:
        raise stop("서명 키 파일을 읽을 수 없습니다.") from None
    if not isinstance(key, Ed25519PrivateKey):
        raise stop("Ed25519 서명 키가 아닙니다.")
    return key
