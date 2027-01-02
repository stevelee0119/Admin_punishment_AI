"""KnowledgeService (PRD §9.4, §11).

- 자료 패키지(조문·서식 목록)를 암호화 DB에 설치하고 FTS5 trigram으로 검색한다.
- 사용자 입력을 FTS 쿼리 문법으로 직접 넣지 않는다: 큰따옴표 구문으로 감싸 리터럴 검색만 한다.
- 3글자 미만 검색어(trigram 색인이 처리하지 못함)는 별도 LIKE 경로로 처리한다.
- 법률·대통령령·국방부령·훈령은 공포된 원문이므로 화면에 '검토 전' 표시 없이 자료 종류(법률 등)만 보인다(2026-12-02 사용자 의견).
  편람·예규·통계는 '참고자료'로 표시한다.
- 법령·서식 목록에는 징계 업무의 근거 법령·규정만 보인다. 편람·통계·도로교통법은 참고 자료라 목록에서 숨긴다
  (도로교통법 제44조는 음주운전 의무 문장에, 편람은 규정 질문의 참고 발췌에 계속 쓴다).
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path
from typing import NamedTuple

from .passages import ended, in_force, locator
from ..domain.errors import ApiError, not_found
from ..domain.util import dumps, loads, now_utc
from ..repositories.db import Database

from ..resources import content_root
from . import terms as old_terms
from ..documents import layout
import base64
from .passages import ARTICLE_NO as _LOCATOR
from ..documents import package

_CONTENT = content_root()
FORM_CANDIDATES = _CONTENT / "form-candidates.json"
# 별지·별표 번호: '별지 제1호서식', '별지1', '별지 16의2' — DB 위치값은 '별지 1'과 '별지 제1호서식' 두 형식이 섞여 있다.
# 법령·서식 목록·검색에서 숨기는 자료(근거 법령이 아닌 참고 자료, 2026-12-02 사용자 의견). 자료 자체는 설치·사용한다.
LIST_HIDDEN = ("REF_MPM2022", "STAT_DISMISSAL", "LAW_RTA", "LAW_APA", "FORM_TEXT")  # LAW_APA: 행정절차법 일부 조문만(2026-12-13)
SEARCH_HIDDEN = tuple(d for d in LIST_HIDDEN if d != "FORM_TEXT")  # 화면 검색은 서식 글자(출석통지서 등)는 찾는다
_ATTACH = re.compile(r"(별지|별표)\s*(?:제\s*)?(\d+)\s*(?:호)?(?:\s*의\s*(\d+))?(?:\s*서식)?")


def _compact(t: str) -> str:
    return re.sub(r"\s+", "", t or "")


class Package(NamedTuple):
    meta: dict
    articles: list[dict]
    attachments: list[dict]
    digest: str


def parse_package(raw: list[bytes]) -> Package:
    """raw: package.json·articles.json·attachments.json의 내용."""
    return Package(json.loads(raw[0]), json.loads(raw[1]), json.loads(raw[2]), hashlib.sha256(b"".join(raw)).hexdigest())


def _vt(v: str) -> tuple:
    try:
        return tuple(int(x) for x in str(v).split("-")[0].split("."))
    except ValueError:
        return (0,)


def install_package(db: Database, pkg_dir: Path, issuer: str = "development") -> dict:
    """자료 패키지 하나를 넣는다. 같은 내용이거나 이미 더 높은 버전이 있으면 그대로 둔다."""
    p = parse_package([(pkg_dir / n).read_bytes() for n in ("package.json", "articles.json", "attachments.json")])
    existing = db.q1("SELECT version FROM content_packages WHERE id = ?", (p.meta["package_id"],))
    if existing and _vt(existing["version"]) > _vt(p.meta["version"]):
        return {"package_id": p.meta["package_id"], "installed": False, "reason": "newer_installed"}  # 하위 버전으로 덮어쓰지 않음
    return replace_package(db, p, issuer)


def remove_package(db: Database, package_id: str) -> None:
    for sql in ("DELETE FROM source_articles_fts WHERE article_id IN (SELECT id FROM source_articles WHERE package_id = ?)",
                "DELETE FROM source_articles_compact_fts WHERE article_id IN (SELECT id FROM source_articles WHERE package_id = ?)",
                "DELETE FROM source_articles WHERE package_id = ?",
                "DELETE FROM source_attachments WHERE package_id = ?",
                "DELETE FROM content_packages WHERE id = ?"):
        db.x(sql, (package_id,))


def replace_package(db: Database, p: Package, issuer: str) -> dict:
    """버전을 보지 않고 이 내용으로 바꾼다(번호는 부르는 쪽이 견줌). 같은 내용이면 그대로 둔다."""
    pkg, articles, attachments, digest = p
    pid = pkg["package_id"]
    if db.q1("SELECT 1 FROM content_packages WHERE id = ? AND digest = ?", (pid, digest)):
        return {"package_id": pid, "installed": False}
    with db.tx():
        remove_package(db, pid)
        db.x("INSERT INTO content_packages(id, version, digest, issuer, installed_at, review_state, effective_metadata_json) "
             "VALUES (?, ?, ?, ?, ?, ?, ?)",
             (pkg["package_id"], pkg["version"], digest, issuer, now_utc(), pkg["review_state"], dumps(pkg)))
        for a in articles:
            db.x("INSERT INTO source_articles(id, package_id, doc_id, document_name, document_kind, article_locator, title, chapter, "
                 "text, effective_from, effective_to, source_url, source_origin, retrieved_at, review_state, history_json) "
                 "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                 (a["id"], pkg["package_id"], a["doc_id"], a["document_name"], a["document_kind"], a["article_locator"],
                  a["title"], a["chapter"], a["text"], a["effective_from"], a["effective_to"], a["source_url"],
                  a["source_origin"], a["retrieved_at"], a["review_state"], dumps(a["history"]) if a.get("history") else None))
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


def search(db: Database, q: str, doc_id: str | None = None, on_date: str | None = None, limit: int = 20,
           exclude: tuple[str, ...] = ()) -> list[dict]:
    """exclude: 결과에서 뺄 자료(법령·서식 화면은 LIST_HIDDEN 중 서식 글자(FORM_TEXT)를 뺀 참고 자료를 뺀다)."""
    q = (q or "").strip()
    if len(q) > 100:
        raise ApiError(422, "QUERY_TOO_LONG", "검색어는 100자 이내로 입력해 주세요.")
    if not exclude:
        return _search_core(db, q, doc_id, on_date, limit, expand=True)
    return [r for r in _search_core(db, q, doc_id, on_date, 100000, expand=True) if r["doc_id"] not in exclude][:limit]


class _Hits:
    """찾은 조문을 순위와 함께 모은다(같은 조문은 먼저 찾은 것만)."""

    def __init__(self, doc_id: str | None):
        self.doc_id, self.seen = doc_id, set()
        self.ranked: list[tuple[tuple, dict]] = []

    def keep(self, r, tier: int, score: float, snippet_term: str) -> None:
        if r["id"] in self.seen or (self.doc_id and r["doc_id"] != self.doc_id):
            return
        self.seen.add(r["id"])
        self.ranked.append(((tier, score, len(self.ranked)), _article_dto(r, _snippet(r["text"], snippet_term) if tier else r["text"][:160])))

    def results(self) -> list[dict]:
        return [d for _k, d in sorted(self.ranked, key=lambda x: x[0])]


def _by_number(db: Database, q: str, hits: _Hits) -> str:
    """1) 번호 직행: 조문(제9조의2), 별지·별표(별지 제1호서식 / 별지 1). 돌려줌: 번호를 뗀 남은 말."""
    rest = q
    m = _LOCATOR.search(q)
    if m:
        loc = locator(m.group(1), m.group(2))
        for r in db.q("SELECT * FROM source_articles WHERE article_locator = ? ORDER BY doc_id", (loc,)):
            hits.keep(r, 0, 0, "")
        rest = _LOCATOR.sub(" ", rest)
    a = _ATTACH.search(rest)
    if a:
        kind, n, sub = a.group(1), a.group(2), a.group(3)
        tail = f"의{sub}" if sub else ""
        for i, loc in enumerate((f"{kind} {n}{tail}", f"{kind} 제{n}호{tail}서식", f"{kind} 제{n}호{tail}")):
            for r in db.q("SELECT * FROM source_articles WHERE article_locator = ? ORDER BY doc_id", (loc,)):
                hits.keep(r, 0, i, "")
        rest = _ATTACH.sub(" ", rest)
    return rest


def _by_phrase(db: Database, rest: str, terms: list[str], hits: _Hits) -> None:
    """2) 띄어쓰기 무시 구문: '징계 의결 요구'와 본문의 '징계의결 요구'를 같게 본다."""
    whole = _compact(rest)
    if len(whole) >= 3:
        for r in db.q("SELECT a.*, bm25(source_articles_compact_fts) AS sc FROM source_articles_compact_fts f "
                      "JOIN source_articles a ON a.id = f.article_id WHERE source_articles_compact_fts MATCH ? "
                      "ORDER BY sc", (_phrase(whole),)):
            hits.keep(r, 1, r["sc"], terms[0])


def _by_words(db: Database, terms: list[str], hits: _Hits) -> None:
    """3) 낱말 모두 포함: 3글자 이상은 FTS, 2글자 이하는 instr(거른 뒤에만 자름)."""
    long_terms = [t for t in terms if len(t) >= 3]
    short_terms = [t for t in terms if len(t) < 3]
    cond = " AND ".join(["instr(a.title || char(10) || a.text, ?) > 0"] * len(short_terms))
    if long_terms:
        sql = ("SELECT a.*, bm25(source_articles_fts) AS sc FROM source_articles_fts f JOIN source_articles a ON a.id = f.article_id "
               "WHERE source_articles_fts MATCH ?" + (" AND " + cond if cond else "") + " ORDER BY sc")
        rows = db.q(sql, (" AND ".join(_phrase(t) for t in long_terms), *short_terms))
        for r in rows:
            hits.keep(r, 2, r["sc"], terms[0])
    else:
        rows = db.q("SELECT a.* FROM source_articles a WHERE " + cond, tuple(short_terms))
        # 순위: 제목에 든 것 먼저, 그다음 본문 등장 횟수가 많은 순
        def score(r):
            return (0 if all(t in r["title"] for t in short_terms) else 1, -sum(r["text"].count(t) for t in short_terms))
        for r in sorted(rows, key=lambda r: (score(r), r["doc_id"], r["article_locator"] or "")):
            hits.keep(r, 2, score(r)[0] * 1e6 + score(r)[1], terms[0])


def _by_old_terms(db: Database, q: str, doc_id: str | None, seen: set) -> list[dict]:
    """4) 검토를 마친 구법 용어 대응만 현행 용어 결과를 덧붙인다(검토 전에는 안내만, retrieval/terms.py)."""
    more = []
    for old, cur in old_terms.reviewed_expansions(q):
        q2 = re.sub(r"\s*".join(map(re.escape, old)), cur, q)  # 띄어 쓴 구법 용어('영 창')도 바꾼다
        if q2 == q:
            continue
        for d in _search_core(db, q2, doc_id, None, 100000, expand=False):  # 한 번만 확장, 길이 검사 없음
            if d["id"] not in seen:
                seen.add(d["id"])
                more.append({**d, "matched_via": "구법 용어 대응"})
    return more


def _search_core(db: Database, q: str, doc_id: str | None, on_date: str | None, limit: int, expand: bool) -> list[dict]:
    """근거 검색(계획 4 Task 3). 순위: 번호 직행 > 띄어쓰기 무시 구문 일치 > 낱말 모두 포함.
    결과를 미리 자르지 않는다(거른 뒤 limit). 2글자 이하 낱말은 instr로 정확히 거른다."""
    if not q:
        return []
    hits = _Hits(doc_id)
    rest = _by_number(db, q, hits)
    terms = [t for t in re.split(r"\s+", rest) if t]
    if terms:
        _by_phrase(db, rest, terms, hits)
        _by_words(db, terms, hits)
    results = hits.results()
    if expand:
        results += _by_old_terms(db, q, doc_id, hits.seen)
    # 날을 정하지 않았으면 이미 끝난 옛 판만 뺀다(시행 예정인 판은 보인다)
    results = [r for r in results if (in_force(r, on_date) if on_date else not ended(r))]
    return results[:limit]


def list_articles(db: Database, doc_id: str, full: bool = False) -> list[dict]:
    """자료 한 건의 조문·서식 목차. full이면 원문·시행 기간까지 담아 자료 전체를 한 번에 보여 줄 수 있게 한다(2026-12-02, 법령·서식 화면)."""
    rows = db.q("SELECT * FROM source_articles WHERE doc_id = ? ORDER BY rowid", (doc_id,))
    if not rows and db.q1("SELECT 1 AS x FROM source_articles LIMIT 1") is not None and not any(d["doc_id"] == doc_id for d in list_documents(db)):
        raise not_found("자료")
    rows = [r for r in rows if not ended(r)]
    if full:
        return [_article_dto(r) for r in rows]
    return [{k: r[k] for k in ("id", "doc_id", "article_locator", "title", "chapter")} for r in rows]


def _form_manifest() -> list[dict]:
    man = content_root() / "raw" / "forms" / "manifest.json"
    return json.loads(man.read_text("utf-8")).get("forms", []) if man.is_file() else []


def _form_entry(form_id: str) -> dict:
    f = next((x for x in _form_manifest() if x.get("id") == form_id), None)
    if f is None:
        raise not_found("서식")
    return f


def _original_bytes(info: dict) -> bytes:
    """자료 패키지에 든 원본 파일(서식·별표). 경로는 자료 폴더 안이어야 하고 확인값(sha256)이 목록과 같아야 한다."""
    root = content_root().resolve()
    rel = str(info.get("path") or "").split("packages/content/", 1)[-1]
    path = (root / rel).resolve()
    if not rel or root not in path.parents or not path.is_file():
        raise ApiError(404, "FORM_FILE_MISSING", "원본 서식 파일이 자료 패키지에 없습니다.")
    data = path.read_bytes()
    if not info.get("sha256") or hashlib.sha256(data).hexdigest() != info["sha256"]:
        raise ApiError(409, "FORM_FILE_CHANGED", "원본 서식 파일의 확인값이 자료 목록과 다릅니다.")
    return data


def form_layout(form_id: str) -> dict:
    """공개 원본 서식(빈 양식)을 화면에 그대로 그리기 위한 배치. HWPX 원본이 있을 때만 그린다.
    HWPX가 없으면 layout 없이 돌려주고, PDF 원본이 있으면(has_pdf) 화면은 PDF 쪽을 그대로 그린다(form_pdf)."""
    f = _form_entry(form_id)
    files = f.get("files") or {}
    has_pdf = bool((files.get("pdf") or {}).get("path"))
    info = files.get("hwpx")
    if not info:
        reason = ("이 서식은 HWPX 원본이 없어 공포된 PDF 원본을 그대로 보여 줍니다." if has_pdf
                  else "이 서식은 원본 파일(HWPX·PDF)이 자료 패키지에 없어 화면에 그대로 그릴 수 없습니다.")
        return {"id": form_id, "layout": None, "reason": reason, "has_pdf": has_pdf}
    data = _original_bytes(info)
    package.read_package(data)  # 안전 검사
    return {"id": form_id, "layout": layout.extract(data), "reason": None, "has_pdf": has_pdf}


PDF_MAX = 8 * 1024 * 1024


def form_pdf(form_id: str) -> dict:
    """서식·별표의 PDF 원본(국가법령정보센터 공개 파일, 자료 패키지에 동봉). 중계가 JSON만 다루므로 base64로 담아 보낸다.
    확인값(sha256)이 자료 목록과 다르거나 PDF가 아니면 오류."""
    info = (_form_entry(form_id).get("files") or {}).get("pdf")
    if not info:
        raise ApiError(404, "FORM_PDF_MISSING", "이 서식은 PDF 원본이 없습니다.")
    data = _original_bytes(info)
    if len(data) > PDF_MAX or not data.startswith(b"%PDF-"):
        raise ApiError(409, "FORM_FILE_CHANGED", "원본 PDF 파일 형식이 올바르지 않습니다.")
    return {"id": form_id, "file_name": Path(str(info["path"])).name, "sha256": info["sha256"], "size": len(data),
            "data_base64": base64.b64encode(data).decode("ascii")}


def get_article(db: Database, article_id: str) -> dict:
    r = db.q1("SELECT * FROM source_articles WHERE id = ?", (article_id,))
    if r is None:
        raise not_found("조문")
    return _article_dto(r)


def is_reference(kind: str | None) -> bool:
    """편람·예규·통계 등 참고 자료(근거 법령 아님)."""
    return bool(re.search(r"참고|통계", kind or ""))


def kind_label(kind: str | None) -> str:
    """화면 표시용 자료 종류: 공포된 법령·훈령은 종류 그대로(법률·대통령령·국방부령·국방부훈령), 참고 자료는 '참고자료'."""
    if is_reference(kind):
        return "참고자료"
    return re.sub(r"\s*\(.*\)\s*$", "", kind or "").strip() or "원문"


def list_documents(db: Database) -> list[dict]:
    """listed: 법령·서식 목록에 보이는 자료인지(LIST_HIDDEN이 아님), label: 화면 표시용 종류."""
    out = []
    for p in db.q("SELECT * FROM content_packages ORDER BY installed_at"):
        meta = loads(p["effective_metadata_json"])
        for d in meta["documents"]:
            out.append({**d, "package_id": p["id"], "package_version": p["version"], "review_state": p["review_state"],
                        "notice": meta.get("notice"), "listed": d["doc_id"] not in LIST_HIDDEN, "label": kind_label(d.get("kind")),
                        "reference": is_reference(d.get("kind"))})
    return out


def list_attachments(db: Database, kind: str | None = None) -> list[dict]:
    """originals: 자료 패키지에 든 원본 파일 종류(hwpx·pdf). 없으면 추출 글자만 볼 수 있다."""
    local = {f.get("id"): [k for k in ("hwpx", "pdf") if ((f.get("files") or {}).get(k) or {}).get("path")] for f in _form_manifest()}
    rows = db.q("SELECT * FROM source_attachments ORDER BY doc_id, kind, rowid")
    return [{"id": r["id"], "doc_id": r["doc_id"], "document_name": r["document_name"], "kind": r["kind"], "number": r["number"],
             "title": r["title"], "files": loads(r["files_json"]), "review_state": r["review_state"], "originals": local.get(r["id"], [])}
            for r in rows if not kind or r["kind"] == kind]


def _today() -> str:
    return date.today().isoformat()


def current_id(db: Database, article_id: str, day: str | None = None) -> str:
    """조문 이름(id)이 가리키는 조의 그날(기본: 오늘) 시행 중인 판. 개정으로 같은 조가 두 판 있을 때만 바뀌고, 없으면 그대로."""
    r = db.q1("SELECT doc_id, article_locator, effective_from, effective_to FROM source_articles WHERE id = ?", (article_id,))
    day = day or _today()
    ok = lambda x: (not x["effective_from"] or x["effective_from"] <= day) and (not x["effective_to"] or day <= x["effective_to"])  # noqa: E731
    if r is None or ok(r):
        return article_id
    return next((x["id"] for x in db.q("SELECT id, effective_from, effective_to FROM source_articles WHERE doc_id = ? AND article_locator = ?",
                                       (r["doc_id"], r["article_locator"])) if ok(x)), article_id)


def get_articles(db: Database, ids: list[str], exact: bool = False) -> list[dict]:
    """조문 목록. 안내·규칙이 이름으로 부른 조문은 지금 시행 중인 판을, exact면 그 판 그대로(행위일에 맞춰 고른 의무 조항)."""
    out = []
    for i in ids if exact else dict.fromkeys(current_id(db, x) for x in ids):
        r = db.q1("SELECT * FROM source_articles WHERE id = ?", (i,))
        if r:
            out.append(_article_dto(r, r["text"][:200]))
    return out
