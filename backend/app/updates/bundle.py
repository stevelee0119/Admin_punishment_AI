"""자료 묶음: 법령·참고자료 원문, 판례 정리, 검토된 해석을 번호 하나(예: 2027.110.1)로 바꾼다(2027-01-03 자동 업데이트 설계 10절).

- 프로그램에 든 묶음(packages/content/bundle.json)과 서버에서 받아 둔 서명된 묶음 가운데 번호가 가장 높은 것을 쓴다.
  늘 전체 묶음이라 몇 번을 건너뛰었어도 한 번에 최신이 된다.
- 한 거래로 바꾼다. 도중에 실패하면 앞 자료가 그대로 남는다.
- 사용자가 저장한 해석 메모와 파일로 직접 넣은 자료 패키지는 지우지 않는다.
"""
from __future__ import annotations

import json
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .. import logs
from . import package as P
from ..domain.errors import ApiError
from ..domain.util import dumps, now_utc
from ..repositories.db import Database
from ..resources import content_root
from ..retrieval import knowledge
from ..retrieval.content_docs import FILES
from ..version import APP_VERSION, parts

PART_FILES = ("package.json", "articles.json", "attachments.json")
OWN = ("development", "bundle")  # 프로그램과 묶음이 넣은 자료의 발행자 표시. 파일로 직접 넣은 것은 서명 키 이름이 적힌다


@dataclass(frozen=True)
class Bundle:
    version: str
    min_app_version: str
    packages: tuple[str, ...]
    read: Callable[[str], bytes]  # '<패키지>/articles.json', 'precedents.json', 'notes.json'
    received: bool


def builtin() -> Bundle:
    root = content_root()
    info = json.loads((root / "bundle.json").read_text("utf-8"))

    def read(name: str) -> bytes:
        pid, _, rest = name.partition("/")
        return (root / info["packages"][pid] / rest if rest else root / FILES[name.removesuffix(".json")]).read_bytes()
    return Bundle(info["version"], info["min_app_version"], tuple(info["packages"]), read, False)


def _allowed(name: str) -> bool:
    pid, _, rest = name.partition("/")
    return bool(pid) and rest in PART_FILES if rest else name.removesuffix(".json") in FILES


def from_package(zf: zipfile.ZipFile, names: list[str], m: dict) -> Bundle:
    """서명을 확인한 manifest로 묶음을 읽는다."""
    if m.get("type") != "bundle":
        raise ApiError(422, "UPDATE_TYPE", "자료 묶음 파일이 아닙니다.")
    got = P.check_files(zf, names, m, _allowed)
    pids = tuple(dict.fromkeys(f["name"].split("/")[0] for f in m["files"] if "/" in f["name"]))
    if got != {f"{p}/{n}" for p in pids for n in PART_FILES} | {f"{n}.json" for n in FILES}:
        raise ApiError(422, "UPDATE_FILE_LIST", "자료 묶음에 빠진 파일이 있습니다.")
    return Bundle(str(m["version"]), str(m.get("min_app_version", "0")), pids, lambda n: zf.read("files/" + n), True)


def received(path: Path, development: bool) -> Bundle:
    zf, names = P.open_package(path.read_bytes())
    return from_package(zf, names, P.signed_manifest(zf, names, development))


def applied_version(db: Database) -> str | None:
    """지금 쓰는 자료 묶음의 번호. 번호가 없던 판(pilot.524까지)에서 만든 저장소는 None."""
    row = db.q1("SELECT version FROM content_documents WHERE name = 'bundle'")
    return row["version"] if row else None


def _packages(db: Database, b: Bundle) -> list[knowledge.Package]:
    out = []
    for pid in b.packages:
        p = knowledge.parse_package([b.read(f"{pid}/{n}") for n in PART_FILES])
        if p.meta.get("package_id") != pid:
            raise ApiError(422, "UPDATE_MISMATCH", "패키지 정보가 manifest와 다릅니다.")
        P.check_content(p.meta, p.articles)
        if b.received:
            P.check_downgrade(db.q1("SELECT review_state FROM content_packages WHERE id = ?", (pid,)), p.meta)
        out.append(p)
    return out


def preview(db: Database, b: Bundle) -> dict:
    """바뀔 조문 수: {"added", "changed", "removed", "article_count"}"""
    packs = _packages(db, b)
    sums = {"added": 0, "changed": 0, "removed": sum(db.q1("SELECT count(*) AS n FROM source_articles WHERE package_id = ?", (i,))["n"] for i in _gone(db, b))}
    for p in packs:
        for k, v in P.diff(db, p.meta["package_id"], p.articles).items():
            sums[k] += v
    return {**sums, "article_count": sum(len(p.articles) for p in packs)}


def _gone(db: Database, b: Bundle) -> list[str]:
    """새 묶음에 없어 지울 패키지(프로그램이나 앞 묶음이 넣은 것만)."""
    return [r["id"] for r in db.q("SELECT id FROM content_packages WHERE issuer IN (?, ?)", OWN) if r["id"] not in b.packages]


def apply(db: Database, b: Bundle) -> dict:
    """묶음 전체를 한 거래로 바꾼다. 처음 만든 저장소가 아니면 결과를 설정 'updates.last_applied'에 남긴다(화면 알림)."""
    fresh = not db.q1("SELECT 1 FROM content_packages LIMIT 1")
    changes = preview(db, b)
    changes.pop("article_count")
    res = {"version": b.version, "previous": applied_version(db), **changes}
    with db.tx():
        for pid in _gone(db, b):
            knowledge.remove_package(db, pid)
        for p in _packages(db, b):
            knowledge.replace_package(db, p, "bundle")
        for name, body in [("bundle", "{}")] + [(n, b.read(f"{n}.json").decode("utf-8-sig")) for n in FILES]:
            json.loads(body)  # 깨진 파일이면 여기서 멈추고 모두 되돌린다
            db.x("INSERT INTO content_documents(name, version, body_json) VALUES (?, ?, ?) "
                 "ON CONFLICT(name) DO UPDATE SET version = excluded.version, body_json = excluded.body_json", (name, b.version, body))
        if not fresh:
            db.x("INSERT INTO settings(key, value_json) VALUES ('updates.last_applied', ?) ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json",
                 (dumps({**res, "at": now_utc()}),))
    return res


def _ready(ready_dir: Path, development: bool) -> list[tuple[Path, Bundle]]:
    """받아 둔 묶음. 서명이나 파일이 틀린 것은 지우고, 더 새 프로그램이 필요한 것은 남겨 두고 건너뛴다."""
    out = []
    for f in sorted(ready_dir.glob("*.daup")):
        try:
            b = received(f, development)
        except OSError as exc:  # 백신 등이 잠시 잡고 있음: 남겨 두고 다음에 쓴다
            logs.once("받은 자료 묶음을 읽지 못함", exc)
            continue
        except Exception as exc:  # noqa: BLE001 — 서명·내용이 틀렸거나 깨진 파일(압축 오류 등)
            logs.once(f"받은 자료 묶음을 쓰지 않음({getattr(exc, 'code', type(exc).__name__)})")
            f.unlink(missing_ok=True)
            continue
        if parts(b.min_app_version) <= parts(APP_VERSION):
            out.append((f, b))
    return out


def apply_best(db: Database, ready_dir: Path, safety: Callable[[], dict], development: bool = False) -> dict | None:
    """가장 높은 번호의 묶음을 적용한다. 받은 묶음은 안전 백업을 만든 뒤에만. 안 되면 다음으로 높은 것을 쓰고, 바꾼 것이 없으면 None."""
    ready = _ready(ready_dir, development)
    now = applied_version(db)
    res = None
    for b in sorted([builtin(), *(b for _, b in ready)], key=lambda b: parts(b.version), reverse=True):
        if now and parts(b.version) <= parts(now):
            break
        try:
            if b.received:
                safety()
            res = apply(db, b)
            break
        except Exception as exc:  # noqa: BLE001 — 자료를 바꾸지 못해도 앞 자료로 계속 쓴다
            logs.once("자료 묶음을 적용하지 못함", exc)
    done = applied_version(db)
    for f, b in ready:
        if done and parts(b.version) <= parts(done):
            f.unlink(missing_ok=True)
    if done:  # 프로그램 본체는 DB를 열 수 없으므로 지금 번호를 파일로 알린다(서버에서 받을 것을 정하는 데 씀)
        ready_dir.parent.mkdir(parents=True, exist_ok=True)
        (ready_dir.parent / "content.json").write_text(json.dumps({"version": done}), "utf-8")
    return res
