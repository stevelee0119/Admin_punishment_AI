"""백업 파일의 겉 형식: 'DABK' + 머리글(JSON, 암호화하지 않음) + 암호화한 묶음(zip).

형식 2(2027-01-02)는 묶음을 1MiB 조각으로 나누어 쓰고 읽는다. 형식 1은 묶음 전체를 메모리에서 한 번에 암호화해 자료가 늘수록 메모리를
몇 배로 썼다(가장 낮은 사양은 16GB이고 AI 모델이 그 절반을 쓴다). 형식 1로 만든 백업도 계속 읽는다.

조각마다 AES-256-GCM이고 nonce는 파일마다 새로 뽑은 앞부분 + 조각 번호 + 마지막 조각 표시다(순서 바꿈·빼먹기·뒤 자르기를 알아낸다).
인증 자료(AAD)는 머리글의 해시라 머리글을 고쳐도 열리지 않는다. 열쇠는 백업마다 새로 뽑으므로 nonce가 겹치지 않는다.
묶음 안의 저장소와 문서는 이미 암호화되어 있어 줄어들지 않는다 — 압축하지 않고 담는다.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import struct
import zipfile
from pathlib import Path
from typing import BinaryIO, Iterable, NamedTuple

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..domain.errors import ApiError
from ..security import crypto

MAGIC = b"DABK"
VERSION = 2
READABLE = (1, 2)
CHUNK = 1024 * 1024
_TAG, _PREFIX = 16, 7
_MAX_HEADER = 1_000_000


class Header(NamedTuple):
    info: dict
    aad: bytes
    start: int  # 암호화한 묶음이 시작하는 자리


def _damaged() -> ApiError:
    return ApiError(422, "BACKUP_FORMAT", "백업 파일이 손상되었습니다.")


def digest(path: Path) -> str:
    with open(path, "rb") as fh:
        return hashlib.file_digest(fh, "sha256").hexdigest()


def _aad(raw: bytes) -> bytes:
    return b"da-backup-v1|" + hashlib.sha256(raw).digest()


def _nonce(prefix: bytes, n: int, last: bool) -> bytes:
    return prefix + struct.pack(">IB", n, last)


class _Sealer(io.RawIOBase):
    """쓰는 대로 조각내어 암호화하는 파일. zipfile이 앞으로 되돌아가지 않고 쓴다(seek 없음)."""

    def __init__(self, out: BinaryIO, key: bytes, aad: bytes):
        self.out, self.box, self.aad, self.prefix = out, AESGCM(key), aad, os.urandom(_PREFIX)
        self.buf, self.n = bytearray(), 0
        out.write(self.prefix)

    def writable(self) -> bool:
        return True

    def write(self, data) -> int:
        self.buf += data
        while len(self.buf) > CHUNK:  # 꼭 한 조각이 남으면 마지막일 수 있어 기다린다
            self._put(bytes(self.buf[:CHUNK]), last=False)
            del self.buf[:CHUNK]
        return len(data)

    def _put(self, plain: bytes, last: bool) -> None:
        self.out.write(self.box.encrypt(_nonce(self.prefix, self.n, last), plain, self.aad))
        self.n += 1

    def finish(self) -> None:
        self._put(bytes(self.buf), last=True)


def write(path: Path, info: dict, key: bytes, members: Iterable[tuple[str, Path]]) -> None:
    """묶음에 담을 (이름, 파일)들을 path에 쓰고 디스크에 내려간 것까지 확인한다."""
    raw = json.dumps({"format_version": VERSION, **info}, ensure_ascii=False, sort_keys=True).encode("utf-8")
    with open(path, "wb") as fh:
        fh.write(MAGIC + struct.pack(">I", len(raw)) + raw)
        sealer = _Sealer(fh, key, _aad(raw))
        with zipfile.ZipFile(sealer, "w", zipfile.ZIP_STORED) as zf:
            for name, file in members:
                zf.write(file, name)
        sealer.finish()
        fh.flush()
        os.fsync(fh.fileno())


def read_header(path: Path) -> Header:
    with open(path, "rb") as fh:
        head = fh.read(8)
        if head[:4] != MAGIC or len(head) < 8:
            raise ApiError(422, "BACKUP_FORMAT", "백업 파일 형식이 아닙니다.")
        (size,) = struct.unpack(">I", head[4:])
        raw = fh.read(size) if size <= _MAX_HEADER else b""
    if len(raw) != size:
        raise _damaged()
    try:
        info = json.loads(raw)
    except ValueError as exc:
        raise _damaged() from exc
    if not isinstance(info, dict) or info.get("format_version") not in READABLE:
        raise ApiError(422, "BACKUP_UNSUPPORTED", "지원하지 않는 백업 형식입니다.")
    return Header(info, _aad(raw), 8 + size)


def open_payload(path: Path, head: Header, key: bytes, out: BinaryIO) -> zipfile.ZipFile:
    """묶음을 풀어 out(읽고 쓰는 임시 파일)에 쓰고 zip으로 연다. 고쳐졌거나 잘렸으면 InvalidTag.
    풀린 묶음 안의 저장소·문서는 여전히 저장소 열쇠로 암호화된 상태라 사건 내용이 디스크에 풀리지 않는다."""
    with open(path, "rb") as fh:
        fh.seek(head.start)
        if head.info["format_version"] == 1:
            out.write(crypto.open_bytes(key, fh.read(), head.aad))
        else:
            _unseal(fh, key, head.aad, out)
    return zipfile.ZipFile(out)


def _unseal(fh: BinaryIO, key: bytes, aad: bytes, out: BinaryIO) -> None:
    prefix, box = fh.read(_PREFIX), AESGCM(key)
    part, n = fh.read(CHUNK + _TAG), 0
    while True:
        after = fh.read(CHUNK + _TAG)
        if len(part) < _TAG or len(prefix) < _PREFIX:
            raise InvalidTag
        out.write(box.decrypt(_nonce(prefix, n, last=not after), part, aad))
        if not after:
            return
        part, n = after, n + 1
