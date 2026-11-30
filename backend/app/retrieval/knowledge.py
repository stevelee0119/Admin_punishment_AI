"""KnowledgeService (PRD §9.4, §11).

- 자료 패키지(조문·서식 목록)를 암호화 DB에 설치하고 FTS5 trigram으로 검색한다.
- 사용자 입력을 FTS 쿼리 문법으로 직접 넣지 않는다: 큰따옴표 구문으로 감싸 리터럴 검색만 한다.
- 3글자 미만 검색어(trigram 색인이 처리하지 못함)는 별도 LIKE 경로로 처리한다.
- 원문 수집 패키지는 review_state='under_review'이며 화면에 '검토 전 원문'으로 표시한다.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from ..domain.errors import ApiError, not_found
from ..domain.util import dumps, loads, now_utc
from ..repositories.db import Database

from ..resources import content_root  # noqa: E402

_CONTENT = content_root()
# development 프로필에서 설치하는 패키지: 공개 법령 원문, 인사혁신처 편람(참고), 사용자 제공 통계(참고)
DEV_PACKAGE_DIRS = [_CONTENT / "dev-package", _CONTENT / "dev-package-forms", _CONTENT / "dev-package-yegyu",
                    _CONTENT / "dev-package-manual", _CONTENT / "dev-package-stats"]
FORM_CANDIDATES = _CONTENT / "form-candidates.json"
_LOCATOR = re.compile(r"제\s*(\d+)\s*조(?:\s*의\s*(\d+))?")


def package_files(pkg_dir: Path) -> tuple[dict, list[dict], list[dict], str]:
    raw = [(pkg_dir / n).read_bytes() for n in ("package.json", "articles.json", "attachments.json")]
    digest = hashlib.sha256(b"".join(raw)).hexdigest()
    return json.loads(raw[0]), json.loads(raw[1]), json.loads(raw[2]), digest


def _vt(v: str) -> tuple:
    try:
        return tuple(int(x) for x in str(v).split("-")[0].split("."))
    except ValueError:
        return (0,)


def install_package(db: Database, pkg_dir: Path, issuer: str = "development") -> dict:
    pkg, articles, attachments, digest = package_files(pkg_dir)
    existing = db.q1("SELECT * FROM content_packages WHERE id = ?", (pkg["package_id"],))
    if existing and existing["digest"] == digest:
        return {"package_id": pkg["package_id"], "installed": False}
    if existing and _vt(existing["version"]) > _vt(pkg["version"]):
        return {"package_id": pkg["package_id"], "installed": False, "reason": "newer_installed"}  # 하위 버전으로 덮어쓰지 않음
    with db.tx():
        if existing:
            # 같은 ID의 내용이 바뀌었으면 교체한다(개발 패키지 한정). 운영 패키지는 새 버전 ID로 설치한다.
            db.x("DELETE FROM source_articles_fts WHERE article_id IN (SELECT id FROM source_articles WHERE package_id = ?)", (pkg["package_id"],))
            db.x("DELETE FROM source_articles WHERE package_id = ?", (pkg["package_id"],))
            db.x("DELETE FROM source_attachments WHERE package_id = ?", (pkg["package_id"],))
            db.x("DELETE FROM content_packages WHERE id = ?", (pkg["package_id"],))
        db.x("INSERT INTO content_packages(id, version, digest, issuer, installed_at, review_state, effective_metadata_json) "
             "VALUES (?, ?, ?, ?, ?, ?, ?)",
             (pkg["package_id"], pkg["version"], digest, issuer, now_utc(), pkg["review_state"], dumps(pkg)))
        for a in articles:
            db.x("INSERT INTO source_articles(id, package_id, doc_id, document_name, document_kind, article_locator, title, chapter, "
                 "text, effective_from, effective_to, source_url, source_origin, retrieved_at, review_state) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (a["id"], pkg["package_id"], a["doc_id"], a["document_name"], a["document_kind"], a["article_locator"],
                  a["title"], a["chapter"], a["text"], a["effective_from"], a["effective_to"], a["source_url"],
                  a["source_origin"], a["retrieved_at"], a["review_state"]))
            db.x("INSERT INTO source_articles_fts(article_id, document_name, title, text) VALUES (?, ?, ?, ?)",
                 (a["id"], a["document_name"], a["title"], a["text"]))
        for t in attachments:
            db.x("INSERT INTO source_attachments(id, package_id, doc_id, document_name, kind, number, title, files_json, review_state) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (t["id"], pkg["package_id"], t["doc_id"], t["document_name"], t["kind"], t["number"], t["title"],
                  dumps(t["files"]), t["review_state"]))
    return {"package_id": pkg["package_id"], "installed": True, "articles": len(articles), "attachments": len(attachments)}


def _article_dto(r, snippet: str | None = None) -> dict:
    return {"id": r["id"], "doc_id": r["doc_id"], "document_name": r["document_name"], "document_kind": r["document_kind"],
            "article_locator": r["article_locator"], "title": r["title"], "chapter": r["chapter"],
            "effective_from": r["effective_from"], "effective_to": r["effective_to"], "source_url": r["source_url"],
            "retrieved_at": r["retrieved_at"], "review_state": r["review_state"],
            **({"snippet": snippet} if snippet is not None else {"text": r["text"]})}


def _snippet(text: str, q: str, width: int = 70) -> str:
    i = text.find(q)
    if i < 0:
        return text[: width * 2]
    s = max(0, i - width)
    return ("…" if s else "") + text[s : i + len(q) + width] + ("…" if i + len(q) + width < len(text) else "")


def search(db: Database, q: str, doc_id: str | None = None, on_date: str | None = None, limit: int = 20) -> list[dict]:
    q = (q or "").strip()
    if not q:
        return []
    if len(q) > 100:
        raise ApiError(422, "QUERY_TOO_LONG", "검색어는 100자 이내로 입력해 주세요.")
    results: list[dict] = []
    seen: set[str] = set()
    # 1) 조문 번호 정확 검색 (예: "제60조의3", "징계령 제9조")
    m = _LOCATOR.search(q)
    if m:
        loc = f"제{m.group(1)}조" + (f"의{m.group(2)}" if m.group(2) else "")
        for r in db.q("SELECT * FROM source_articles WHERE article_locator = ? ORDER BY doc_id", (loc,)):
            if doc_id and r["doc_id"] != doc_id:
                continue
            results.append(_article_dto(r, r["text"][:160]))
            seen.add(r["id"])
    # 2) 본문 검색: 3글자 이상은 FTS5 trigram(리터럴 구문), 미만은 LIKE
    terms = [t for t in re.split(r"\s+", _LOCATOR.sub(" ", q)) if t]
    if terms:
        long_terms = [t for t in terms if len(t) >= 3]
        short_terms = [t for t in terms if len(t) < 3]
        if long_terms:
            match = " AND ".join('"' + t.replace('"', '""') + '"' for t in long_terms)
            rows = db.q("SELECT a.* FROM source_articles_fts f JOIN source_articles a ON a.id = f.article_id "
                        "WHERE source_articles_fts MATCH ? ORDER BY bm25(source_articles_fts) LIMIT 200", (match,))
        else:
            rows = db.q("SELECT * FROM source_articles WHERE (text LIKE ? ESCAPE '\\' OR title LIKE ? ESCAPE '\\') LIMIT 200",
                        (_like(short_terms[0]), _like(short_terms[0])))
        for r in rows:
            if r["id"] in seen or (doc_id and r["doc_id"] != doc_id):
                continue
            hay = r["title"] + "\n" + r["text"]
            if not all(t in hay for t in short_terms):
                continue
            results.append(_article_dto(r, _snippet(r["text"], terms[0])))
            seen.add(r["id"])
    if on_date:
        results = [r for r in results if (not r["effective_from"] or r["effective_from"] <= on_date)
                   and (not r["effective_to"] or r["effective_to"] >= on_date)]
    return results[:limit]


def _like(t: str) -> str:
    return "%" + t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def list_articles(db: Database, doc_id: str) -> list[dict]:
    """자료 한 건의 조문·서식 목차(원문 제외). 화면에서 자료를 고르면 이 목록을 보여 주고, 항목을 누르면 원문을 연다."""
    rows = db.q("SELECT id, doc_id, article_locator, title, chapter FROM source_articles WHERE doc_id = ? ORDER BY rowid", (doc_id,))
    if not rows and db.q1("SELECT 1 AS x FROM source_articles LIMIT 1") is not None and not any(d["doc_id"] == doc_id for d in list_documents(db)):
        raise not_found("자료")
    return [{k: r[k] for k in ("id", "doc_id", "article_locator", "title", "chapter")} for r in rows]


def get_article(db: Database, article_id: str) -> dict:
    r = db.q1("SELECT * FROM source_articles WHERE id = ?", (article_id,))
    if r is None:
        raise not_found("조문")
    return _article_dto(r)


def list_documents(db: Database) -> list[dict]:
    out = []
    for p in db.q("SELECT * FROM content_packages ORDER BY installed_at"):
        meta = loads(p["effective_metadata_json"])
        for d in meta["documents"]:
            out.append({**d, "package_id": p["id"], "package_version": p["version"], "review_state": p["review_state"],
                        "notice": meta.get("notice")})
    return out


def list_attachments(db: Database, kind: str | None = None) -> list[dict]:
    rows = db.q("SELECT * FROM source_attachments ORDER BY doc_id, kind, rowid")
    return [{"id": r["id"], "doc_id": r["doc_id"], "document_name": r["document_name"], "kind": r["kind"], "number": r["number"],
             "title": r["title"], "files": loads(r["files_json"]), "review_state": r["review_state"]}
            for r in rows if not kind or r["kind"] == kind]


def get_articles(db: Database, ids: list[str]) -> list[dict]:
    out = []
    for i in ids:
        r = db.q1("SELECT * FROM source_articles WHERE id = ?", (i,))
        if r:
            out.append(_article_dto(r, r["text"][:200]))
    return out
