"""백업 형식 2(2027-01-02): 자료가 커져도 메모리를 조금만 쓰고, 고쳐지거나 잘린 파일은 열리지 않으며, 형식 1 백업도 계속 복원한다."""
from __future__ import annotations

import hashlib
import io
import json
import os
import struct
import tracemalloc
import zipfile

import pytest
from cryptography.exceptions import InvalidTag

from app.backup import container as K
from app.backup import service as B
from app.domain.errors import ApiError
from app.security import crypto
from app.security.vault import VaultHeader
from tests.conftest import PASSWORD, make_api

KEY = b"k" * 32


def _file(tmp_path, size, name="a.bin"):
    p = tmp_path / name
    p.write_bytes(os.urandom(size))
    return p


@pytest.mark.parametrize("size", [0, 1, K.CHUNK - 1, K.CHUNK, K.CHUNK * 3 + 5])
def test_round_trip(tmp_path, size):
    src, out = _file(tmp_path, size), tmp_path / "o.dabk"
    K.write(out, {"backup_id": "b"}, KEY, [("vault/a.bin", src)])
    zf = K.open_payload(out, K.read_header(out), KEY, io.BytesIO())
    assert zf.read("vault/a.bin") == src.read_bytes() and zf.testzip() is None


def _broken(data: bytes, start: int, how: str) -> bytes:
    body, step = data[start + 7:], K.CHUNK + 16
    parts = [body[i:i + step] for i in range(0, len(body), step)]
    if how == "last chunk gone":
        parts = parts[:-1]
    elif how == "swapped":
        parts[0], parts[1] = parts[1], parts[0]
    elif how == "bit flipped":
        parts[1] = parts[1][:9] + bytes([parts[1][9] ^ 1]) + parts[1][10:]
    elif how == "extra":
        parts.append(b"x" * 20)
    elif how == "empty":
        parts = []
    return data[:start + 7] + b"".join(parts)


@pytest.mark.parametrize("how", ["last chunk gone", "swapped", "bit flipped", "extra", "empty"])
def test_changed_file_does_not_open(tmp_path, how):
    out = tmp_path / "o.dabk"
    K.write(out, {"backup_id": "b"}, KEY, [("vault/a.bin", _file(tmp_path, K.CHUNK * 2 + 9))])
    head = K.read_header(out)
    out.write_bytes(_broken(out.read_bytes(), head.start, how))
    with pytest.raises(InvalidTag):
        K.open_payload(out, head, KEY, io.BytesIO())


def test_changed_header_does_not_open(tmp_path):
    out = tmp_path / "o.dabk"
    K.write(out, {"backup_id": "b", "kind": "auto"}, KEY, [("vault/a.bin", _file(tmp_path, 10))])
    out.write_bytes(out.read_bytes().replace(b'"auto"', b'"exit"'))
    with pytest.raises(InvalidTag):
        K.open_payload(out, K.read_header(out), KEY, io.BytesIO())


def test_memory_does_not_grow_with_the_data(tmp_path):
    src, out = _file(tmp_path, 64 * 1024 * 1024), tmp_path / "o.dabk"
    tracemalloc.start()
    K.write(out, {"backup_id": "b"}, KEY, [("vault/a.bin", src)])
    with open(tmp_path / "z", "w+b") as tmp:
        K.open_payload(out, K.read_header(out), KEY, tmp)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert peak < 16 * 1024 * 1024  # 자료 64MB


def _as_format_1(path, keys) -> None:
    """형식 2 백업을 pilot.524가 쓰던 형식 1로 다시 쓴다."""
    info = dict(K.read_header(path).info)
    with B._opened(path, keys) as (_h, zf):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as old:
            for n in zf.namelist():
                old.writestr(n, zf.read(n))
    raw = json.dumps({**info, "format_version": 1}, ensure_ascii=False, sort_keys=True).encode()
    key = crypto.open_sealed(keys["backup_wrap"], info["wrapped_backup_key"], b"da-backup-key|" + info["backup_id"].encode())
    path.write_bytes(K.MAGIC + struct.pack(">I", len(raw)) + raw + crypto.seal_bytes(key, buf.getvalue(), b"da-backup-v1|" + hashlib.sha256(raw).digest()))


@pytest.mark.parametrize("old", [False, True])
def test_backup_restores_in_both_formats(tmp_path, old):
    a = make_api(tmp_path)
    a.session = a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False).json()["data"]["session"]
    a.post("/v1/cases")
    ov = a.c.app.state.da.require(a.session)
    out = tmp_path / "backups"
    r = B.create_backup(ov.db, VaultHeader(tmp_path / "vault-header.json"), ov.keys, tmp_path / "vault/blobs", out, "manual")
    path = out / r["file_name"]
    if old:
        _as_format_1(path, ov.keys)
    staged = B.stage_restore(path, tmp_path / "staging", password=PASSWORD)
    assert staged["case_count"] == 1 and set(staged["inventory"]) >= {"vault/cases.db"}
    with pytest.raises(ApiError) as e:
        B.stage_restore(path, tmp_path / "staging", password="틀린 비밀번호 1234")
    assert e.value.code == "BACKUP_SECRET_WRONG"
