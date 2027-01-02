"""SQLCipher 4 암호화 DB 연결과 마이그레이션 (PRD §5.1, §6.1).

SQLCipher를 열 수 없으면 평문 SQLite로 대체하지 않고 실패시킨다.
SQL은 항상 매개변수 바인딩을 사용한다. 키 PRAGMA만 예외이며, 키는 앱이 만든 16진 문자열이다.
"""
from __future__ import annotations

import re
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator

import sqlcipher3

from ..domain.errors import ApiError

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
_HEX = re.compile(r"^[0-9a-f]{64}$")


def is_damaged(exc: BaseException | None) -> bool:
    """저장소 파일이 깨져서 난 오류인가(쪽 확인값 불일치·형식 아님·백업 사본의 무결성 실패). 까닭의 사슬을 따라 본다.
    디스크 가득 참·잠김 같은 일시적 오류는 아니다."""
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        code = getattr(exc, "sqlite_errorcode", None)
        if isinstance(exc, sqlcipher3.DatabaseError) and code is not None and code & 0xFF in (11, 26):  # SQLITE_CORRUPT, SQLITE_NOTADB
            return True
        if isinstance(exc, ApiError) and exc.code == "BACKUP_DB_INVALID":
            return True
        exc = exc.__cause__ or exc.__context__
    return False


class Database:
    def __init__(self, path: Path, key: bytes, before_migrate: Callable[[Database, int, int], None] | None = None):
        """before_migrate(db, 지금 구조, 바꿀 구조): 이미 쓰던 저장소의 구조를 바꾸기 직전에 부른다(안전 백업). 예외를 내면 바꾸지 않고 닫는다."""
        hexkey = key.hex()
        if not _HEX.match(hexkey):
            raise ValueError("db key must be 32 bytes")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = threading.RLock()
        self._conn = sqlcipher3.connect(str(path), check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlcipher3.Row
        try:  # 실패하면 연결을 닫는다(Windows에서 열린 파일은 옮기거나 지울 수 없어 복원이 막힌다)
            # raw key 형식. hexkey는 위에서 형식을 검증했으므로 문자열 결합이 안전하다.
            self._conn.execute(f"PRAGMA key = \"x'{hexkey}'\"")
            self._conn.execute("PRAGMA cipher_memory_security = ON")
            self._conn.execute("PRAGMA temp_store = MEMORY")
            self._conn.execute("PRAGMA foreign_keys = ON")
            self._conn.execute("PRAGMA secure_delete = ON")  # 지운 행의 자리를 0으로 덮는다(키가 있어도 지운 사건을 되살리지 못하게, 2026-12-17)
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute("SELECT count(*) FROM sqlite_master").fetchone()  # 잘못된 키면 여기서 실패한다
            self._migrate(before_migrate)
        except BaseException:
            self._conn.close()
            raise

    @staticmethod
    def opens(path: Path, key: bytes) -> bool:
        """이 열쇠로 열리는 저장소인가(구조를 바꾸지 않고 읽기만 한다)."""
        if not path.exists() or not path.stat().st_size:
            return False
        conn = sqlcipher3.connect(str(path), isolation_level=None)
        try:
            conn.execute(f"PRAGMA key = \"x'{key.hex()}'\"")
            return conn.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] > 0
        except sqlcipher3.DatabaseError:
            return False
        finally:
            conn.close()

    def cipher_version(self) -> str:
        return self._conn.execute("PRAGMA cipher_version").fetchone()[0]

    def _migrate(self, before: Callable[[Database, int, int], None] | None) -> None:
        cur = self._conn.execute("PRAGMA user_version").fetchone()[0]
        files = sorted(MIGRATIONS_DIR.glob("[0-9][0-9][0-9][0-9]_*.sql"))
        latest = int(files[-1].name[:4])
        if cur > latest:  # 더 새 판이 바꾼 자료를 옛 판이 고치면 어긋난다
            raise ApiError(409, "DATA_TOO_NEW", "더 새 판의 프로그램에서 만든 자료예요. 프로그램을 업데이트해 주세요.")
        if before and 0 < cur < latest:
            before(self, cur, latest)
        for f in files:
            n = int(f.name[:4])
            if n <= cur:
                continue
            with self.tx():
                for stmt in _split_sql(f.read_text("utf-8")):
                    self._conn.execute(stmt)
                self._conn.execute(f"PRAGMA user_version = {int(n)}")

    @property
    def schema_version(self) -> int:
        return self._conn.execute("PRAGMA user_version").fetchone()[0]

    @contextmanager
    def tx(self) -> Iterator[sqlcipher3.Connection]:
        """BEGIN IMMEDIATE 트랜잭션. 중첩 호출은 바깥 트랜잭션에 합류한다."""
        with self._lock:
            if self._conn.in_transaction:
                yield self._conn
                return
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    def q(self, sql: str, params: tuple | dict = ()) -> list[sqlcipher3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    def q1(self, sql: str, params: tuple | dict = ()) -> sqlcipher3.Row | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def x(self, sql: str, params: tuple | dict = ()) -> None:
        with self._lock:
            self._conn.execute(sql, params)

    def compact(self) -> None:
        """WAL에 남은 지운 내용을 본 파일에 합치고 WAL을 비운다(사건 삭제 뒤). 실패해도 다음 정리 때 다시 된다."""
        with self._lock:
            if not self._conn.in_transaction:
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()

    def backup_to(self, dest: Path, key: bytes) -> None:
        """일관된 스냅샷을 같은 키의 SQLCipher 파일로 복제(WAL 변경분 포함)."""
        with self._lock:
            hexkey = key.hex()
            if not _HEX.match(hexkey):
                raise ValueError("bad key")
            dest_s = str(dest)
            self._conn.execute("ATTACH DATABASE ? AS bk KEY ?", (dest_s, f"x'{hexkey}'"))
            try:
                self._conn.execute("SELECT sqlcipher_export('bk')")
                ver = self.schema_version
                self._conn.execute(f"PRAGMA bk.user_version = {int(ver)}")
            finally:
                self._conn.execute("DETACH DATABASE bk")

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def _split_sql(text: str) -> list[str]:
    lines = [ln for ln in text.splitlines() if not ln.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
