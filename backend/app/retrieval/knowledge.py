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
# 별지·별표 번호: '별지 제1호서식', '별지1', '별지 16의2' — DB 위치값은 '별지 1'과 '별지 제1호서식' 두 형식이 섞여 있다.
_ATTACH = re.compile(r"(별지|별표)\s*(?:제\s*)?(\d+)\s*(?:호)?(?:\s*의\s*(\d+))?(?:\s*서식)?")


def _compact(t: str) -> str:
    return re.sub(r"\s+", "", t or "")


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
            db.x("DELETE FROM source_articles_compact_fts WHERE article_id IN (SELECT id FROM source_articles WHERE package_id = ?)", (pkg["package_id"],))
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
            db.x("INSERT INTO source_articles_compact_fts(article_id, body) VALUES (?, ?)", (a["id"], _compact(a["title"] + a["text"])))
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


def _phrase(t: str) -> str:
    return '"' + t.replace('"', '""') + '"'  # FTS 문법을 쓰지 않는 리터럴 구문


def search(db: Database, q: str, doc_id: str | None = None, on_date: str | None = None, limit: int = 20) -> list[dict]:
    q = (q or "").strip()
    if len(q) > 100:
        raise ApiError(422, "QUERY_TOO_LONG", "검색어는 100자 이내로 입력해 주세요.")
    return _search_core(db, q, doc_id, on_date, limit, expand=True)


def _search_core(db: Database, q: str, doc_id: str | None, on_date: str | None, limit: int, expand: bool) -> list[dict]:
    """근거 검색(계획 4 Task 3). 순위: 번호 직행 > 띄어쓰기 무시 구문 일치 > 낱말 모두 포함.
    결과를 미리 자르지 않는다(거른 뒤 limit). 2글자 이하 낱말은 instr로 정확히 거른다."""
    if not q:
        return []
    ranked: list[tuple[tuple, dict]] = []
    seen: set[str] = set()

    def keep(r, tier: int, score: float, snippet_term: str):
        if r["id"] in seen or (doc_id and r["doc_id"] != doc_id):
            return
        seen.add(r["id"])
        ranked.append(((tier, score, len(ranked)), _article_dto(r, _snippet(r["text"], snippet_term) if tier else r["text"][:160])))

    # 1) 번호 직행: 조문(제9조의2), 별지·별표(별지 제1호서식 / 별지 1)
    rest = q
    m = _LOCATOR.search(q)
    if m:
        loc = f"제{m.group(1)}조" + (f"의{m.group(2)}" if m.group(2) else "")
        for r in db.q("SELECT * FROM source_articles WHERE article_locator = ? ORDER BY doc_id", (loc,)):
            keep(r, 0, 0, "")
        rest = _LOCATOR.sub(" ", rest)
    a = _ATTACH.search(rest)
    if a:
        kind, n, sub = a.group(1), a.group(2), a.group(3)
        tail = f"의{sub}" if sub else ""
        for i, loc in enumerate((f"{kind} {n}{tail}", f"{kind} 제{n}호{tail}서식", f"{kind} 제{n}호{tail}")):
            for r in db.q("SELECT * FROM source_articles WHERE article_locator = ? ORDER BY doc_id", (loc,)):
                keep(r, 0, i, "")
        rest = _ATTACH.sub(" ", rest)
    terms = [t for t in re.split(r"\s+", rest) if t]
    if terms:
        # 2) 띄어쓰기 무시 구문: '징계 의결 요구'와 본문의 '징계의결 요구'를 같게 본다
        whole = _compact(rest)
        if len(whole) >= 3:
            for r in db.q("SELECT a.*, bm25(source_articles_compact_fts) AS sc FROM source_articles_compact_fts f "
                          "JOIN source_articles a ON a.id = f.article_id WHERE source_articles_compact_fts MATCH ? "
                          "ORDER BY sc", (_phrase(whole),)):
                keep(r, 1, r["sc"], terms[0])
        # 3) 낱말 모두 포함: 3글자 이상은 FTS, 2글자 이하는 instr(거른 뒤에만 자름)
        long_terms = [t for t in terms if len(t) >= 3]
        short_terms = [t for t in terms if len(t) < 3]
        cond = " AND ".join(["instr(a.title || char(10) || a.text, ?) > 0"] * len(short_terms))
        if long_terms:
            sql = ("SELECT a.*, bm25(source_articles_fts) AS sc FROM source_articles_fts f JOIN source_articles a ON a.id = f.article_id "
                   "WHERE source_articles_fts MATCH ?" + (" AND " + cond if cond else "") + " ORDER BY sc")
            rows = db.q(sql, (" AND ".join(_phrase(t) for t in long_terms), *short_terms))
            for r in rows:
                keep(r, 2, r["sc"], terms[0])
        else:
            rows = db.q("SELECT a.* FROM source_articles a WHERE " + cond, tuple(short_terms))
            # 순위: 제목에 든 것 먼저, 그다음 본문 등장 횟수가 많은 순
            def score(r):
                return (0 if all(t in r["title"] for t in short_terms) else 1, -sum(r["text"].count(t) for t in short_terms))
            for r in sorted(rows, key=lambda r: (score(r), r["doc_id"], r["article_locator"] or "")):
                keep(r, 2, score(r)[0] * 1e6 + score(r)[1], terms[0])
    results = [d for _k, d in sorted(ranked, key=lambda x: x[0])]
    # 4) 검토를 마친 구법 용어 대응만 현행 용어 결과를 덧붙인다(검토 전에는 안내만, retrieval/terms.py)
    from . import terms  # noqa: PLC0415
    for old, cur in (terms.reviewed_expansions(q) if expand else []):
        q2 = re.sub(r"\s*".join(map(re.escape, old)), cur, q)  # 띄어 쓴 구법 용어('영 창')도 바꾼다
        if q2 == q:
            continue
        for d in _search_core(db, q2, doc_id, None, 100000, expand=False):  # 한 번만 확장, 길이 검사 없음
            if d["id"] not in seen:
                seen.add(d["id"])
                results.append({**d, "matched_via": "구법 용어 대응"})
    if on_date:
        results = [r for r in results if (not r["effective_from"] or r["effective_from"] <= on_date)
                   and (not r["effective_to"] or r["effective_to"] >= on_date)]
    return results[:limit]


def list_articles(db: Database, doc_id: str, full: bool = False) -> list[dict]:
    """자료 한 건의 조문·서식 목차. full이면 원문·시행 기간까지 담아 자료 전체를 한 번에 보여 줄 수 있게 한다(2026-12-02, 법령·서식 화면)."""
    rows = db.q("SELECT * FROM source_articles WHERE doc_id = ? ORDER BY rowid", (doc_id,))
    if not rows and db.q1("SELECT 1 AS x FROM source_articles LIMIT 1") is not None and not any(d["doc_id"] == doc_id for d in list_documents(db)):
        raise not_found("자료")
    if full:
        return [_article_dto(r) for r in rows]
    return [{k: r[k] for k in ("id", "doc_id", "article_locator", "title", "chapter")} for r in rows]


def form_layout(form_id: str) -> dict:
    """공개 원본 서식(빈 양식)을 화면에 그대로 그리기 위한 배치. HWPX 원본이 있을 때만 그린다(HWP만 있으면 그리지 않고 이유를 돌려줌)."""
    from ..documents import hwpx, layout  # noqa: PLC0415
    man = content_root() / "raw" / "forms" / "manifest.json"
    forms = json.loads(man.read_text("utf-8")).get("forms", []) if man.is_file() else []
    f = next((x for x in forms if x.get("id") == form_id), None)
    if f is None:
        raise not_found("서식")
    info = (f.get("files") or {}).get("hwpx")
    if not info:
        return {"id": form_id, "layout": None, "reason": "이 서식은 HWPX 원본이 없어(HWP·PDF만 있음) 화면에 그대로 그릴 수 없습니다."}
    rel = str(info["path"]).split("packages/content/", 1)[-1]
    path = (content_root() / rel).resolve()
    if content_root().resolve() not in path.parents or not path.is_file():
        raise ApiError(404, "FORM_FILE_MISSING", "원본 서식 파일이 자료 패키지에 없습니다.")
    data = path.read_bytes()
    if info.get("sha256") and hashlib.sha256(data).hexdigest() != info["sha256"]:
        raise ApiError(409, "FORM_FILE_CHANGED", "원본 서식 파일의 확인값이 자료 목록과 다릅니다.")
    hwpx.read_package(data)  # 안전 검사
    return {"id": form_id, "layout": layout.extract(data), "reason": None}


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
