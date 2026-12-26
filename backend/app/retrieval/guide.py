"""참고자료(교재·편람) 검색 — 법령 검색과 따로 도는 둘째 길(2026-12-09 사용자 요청: 500쪽 교재를 RAG로).

- 대상: 문서 id가 'REF_GUIDE'로 시작하는 교재(scripts/build_guide_package.py가 만든다)와 기존 징계업무편람(REF_MPM2022).
- 법령 조문이 먼저 잡히지 않아도 교재는 찾는다(국가공무원 대상 편람은 예전처럼 조문이 있을 때만 붙인다).
- 단위: 절 조각(source_articles 한 줄) 안의 문단 묶음. 검색 글에는 목차 경로를 앞에 붙인다('이 경우 …'로 시작하는 문단도
  어느 절의 말인지 알 수 있게).
- 낱말 점수(IDF)와 의미 유사도(e5, 색인은 미리 계산)를 함께 쓴다. 둘 다 문턱을 넘지 못하면 아무것도 돌려주지 않는다
  (교재에 답이 없는 질문에 엉뚱한 대목을 보이지 않게).
- 발췌는 고른 문단에서 시작해 같은 절 조각의 뒤 문단을 한도까지 잇는다(요건 뒤의 단서·예외가 잘리지 않게). 글은 원문 그대로다.
- 결과는 `reference: True`와 이름표를 달아 법령 근거와 구분한다(근거 법령 아님).
"""
from __future__ import annotations

import math
import re

from ..repositories.db import Database
from . import answer as A

PREFIX = "REF_GUIDE"  # scripts/build_guide_package.py가 만드는 교재의 문서 id 머리(여러 권이면 REF_GUIDE2 …)
UNIT_MIN = 80        # 이보다 짧은 줄(목록 한 줄)은 다음 줄과 묶어 한 단위로 본다
UNIT_MAX = 400       # 검색 단위 글자 한도(의미 색인 조각 한도와 같다)
QUOTE_MAX = 700      # 발췌 하나의 글자 한도
K_WITH_LAW = 1       # 법령 근거가 있을 때 덧붙이는 발췌 수
K_ALONE = 2          # 법령 근거가 없을 때 보이는 발췌 수
LEX_MIN = 0.1        # 의미 검색이 있을 때: 질문 낱말을 이만큼도 담지 않은 단위는 보이지 않는다(뜻만 비슷한 엉뚱한 대목)
LEX_ALONE = 0.5      # 의미 검색이 없을 때: 질문 낱말(드문 낱말에 무게)의 절반은 담아야 보인다
SEM_GATE = 0.81      # 의미 검색이 있을 때: 이 유사도에 못 미치는 단위는 보이지 않는다(개발 세트 실측, docs/eval/2026-12-09-교재검색)
LEX_BONUS = 0.05     # 유사도에 더하는 낱말 일치 가산점의 최댓값(질문 낱말을 모두 담은 단위)
_PAGE = re.compile(r"\s*\((?:PDF\s*)?([\d~]+)쪽\)\s*$")


def rows(db: Database) -> list:
    """검색 대상: 교재(REF_GUIDE…). 교재가 없으면 징계업무편람. 다른 참고자료(국가공무원 예규·통계)는 예전처럼 쓰지 않는다."""
    got = db.q("SELECT * FROM source_articles WHERE doc_id LIKE ? ORDER BY id", (PREFIX + "%",))
    # 교재가 들어오면 국가공무원 편람은 검색 대상에서 뺀다(2026-12-09 사용자 결정). 교재가 없을 때만 편람을 쓴다.
    return got or db.q("SELECT * FROM source_articles WHERE doc_id = ? ORDER BY id", (A.REFERENCE_DOC,))


def path_of(r) -> str:
    return _PAGE.sub("", r["article_locator"] or "")


def paragraphs(r) -> list[str]:
    """절 조각 → 문단. 변환기가 만든 교재는 한 줄이 한 문단(표는 행)이다. 편람(PDF에서 온 것)은 예전 규칙으로 나눈다."""
    ps = A._ref_paragraphs(r["text"]) if r["doc_id"] == A.REFERENCE_DOC else [x.strip() for x in (r["text"] or "").split("\n") if x.strip()]  # noqa: SLF001
    return [x for p in ps for x in _split_long(p)]


_BREAK = re.compile(r"(?<=[다요음함임됨][.。])\s+|\s+(?=[●○▶▷■□※◦•])")  # 문장 끝 뒤, 글머리표 앞


def _split_long(p: str) -> list[str]:
    """한도를 넘는 문단은 문장 끝·글머리표에서 나눈다(글자는 그대로, 나눈 자리의 빈칸만 사라진다)."""
    if len(p) <= UNIT_MAX:
        return [p]
    out, buf = [], ""
    pieces = []
    for piece in _BREAK.split(p):  # 문장 끝이 없는 긴 덩어리(표를 옮긴 글 등)는 빈칸에서 자른다
        while len(piece) > UNIT_MAX:
            cut = piece.rfind(" ", UNIT_MAX // 2, UNIT_MAX)
            cut = cut if cut > 0 else UNIT_MAX
            pieces.append(piece[:cut].strip())
            piece = piece[cut:].strip()
        if piece:
            pieces.append(piece)
    for piece in pieces:
        if buf and len(buf) + 1 + len(piece) > UNIT_MAX:
            out.append(buf)
            buf = piece
        else:
            buf = f"{buf} {piece}" if buf else piece
    if buf:
        out.append(buf)
    return out


def units(r) -> list[tuple[int, int, str]]:
    """[(첫 문단 번호, 끝 문단 번호(포함 안 함), 글)] — 짧은 줄은 뒤 줄과 묶는다."""
    ps = paragraphs(r)
    out, i = [], 0
    while i < len(ps):
        j, text = i + 1, ps[i]
        while j < len(ps) and len(text) < UNIT_MIN and len(text) + 1 + len(ps[j]) <= UNIT_MAX:
            text += " " + ps[j]
            j += 1
        out.append((i, j, text))
        i = j
    return out


def chunk_text(r, text: str) -> str:
    """의미 검색에 쓰는 글(색인과 질문 때가 같아야 한다): 자료 이름 + 목차 경로 + 문단."""
    return f'{r["document_name"]} {path_of(r)}: {text[:UNIT_MAX]}'


def all_units(rs: list) -> list[tuple[object, int, int, str]]:
    return [(r, a, b, t) for r in rs for a, b, t in units(r)]


def label_of(r) -> str:
    return A.REFERENCE_LABEL if r["doc_id"] == A.REFERENCE_DOC else f'참고자료 · {r["document_name"]}(근거 법령 아님)'


def _excerpt(r, a: int) -> str:
    ps = paragraphs(r)
    out = ps[a]
    for p in ps[a + 1:]:
        if len(out) + 1 + len(p) > QUOTE_MAX:
            break
        out += "\n" + p
    return out if len(out) <= QUOTE_MAX else out[: QUOTE_MAX - 1].rstrip() + "…"


def lexical(question: str, us: list) -> tuple[list[float], list[int]]:
    """단위마다 (질문 낱말을 담은 정도 0~1, 담은 낱말 수). 드문 낱말일수록 무겁고 목차 경로에만 있으면 절반."""
    q = (question or "")[:200]
    kws = A.keywords(q)
    kws += [t for t in A.expand(q) if t not in kws]
    n = len(us)
    if not kws or not n:
        return [], []
    hay = [(t, path_of(r)) for r, _a, _b, t in us]
    idf = {}
    for kw in kws:
        df = sum(1 for t, p in hay if kw in t or kw in p)
        idf[kw] = (math.log((n + 1) / (df + 1)) + 0.1) if df else 0.0
    total = sum(idf.values())
    if not total:
        return [0.0] * n, [0] * n
    present = [kw for kw in kws if idf[kw] > 0]
    scores, hits = [], []
    for t, p in hay:
        body = [kw for kw in present if kw in t]
        side = [kw for kw in present if kw in p and kw not in body]
        scores.append((sum(idf[kw] for kw in body) + 0.5 * sum(idf[kw] for kw in side)) / total if body else 0.0)
        hits.append(len(body) + len(side) if body else 0)
    return scores, hits


def rank(question: str, us: list, semantic=None, gate: float | None = None, bonus: float = LEX_BONUS,
         lex_min: float = LEX_MIN, lex_alone: float = LEX_ALONE) -> list[tuple[float, int]]:
    """단위들의 순위 [(점수, us의 번호)] — 문턱을 넘은 것만. semantic.score_texts(질문, 글들) → 유사도 목록.

    의미 검색이 있으면 유사도가 주 점수이고 낱말 일치는 가산점이다. 유사도 문턱과 낱말 최소값을 둘 다 넘어야 보인다.
    의미 검색이 없으면 낱말만으로 고르되 문턱을 높인다(찾는 힘이 크게 떨어진다 — 실측 기록 참고).
    """
    lex, _hits = lexical(question, us)
    if not lex:
        return []  # 검색 낱말이 하나도 없는 말(음…?)은 의미 검색도 하지 않는다
    sims: list[float] = []
    if semantic is not None and hasattr(semantic, "score_texts"):
        try:
            sims = list(semantic.score_texts(question, [chunk_text(r, t) for r, _a, _b, t in us]))
        except Exception:  # noqa: BLE001 — 의미 검색이 실패해도 낱말 결과로 답한다
            sims = []
    if sims and max(sims) > 0:
        g = gate if gate is not None else float(getattr(semantic, "guide_gate", SEM_GATE))
        out = [(s + bonus * lex[i], i) for i, s in enumerate(sims) if s >= g and lex[i] >= lex_min]
    else:
        out = [(lex[i], i) for i in range(len(us)) if lex[i] >= lex_alone]
    out.sort(key=lambda x: (-x[0], x[1]))
    return out


def _rerank_candidates(question: str, items: list[dict], rerank, min_rerank: float | None = None) -> list[dict]:
    """교재 후보를 기탑재 Cross-Encoder(rerank._precise 등)로 다시 줄 세운다.
    실패하거나 점수가 이상하면 원래 순서 그대로 반환한다(재정렬이 없을 때보다 나빠지지 않게)."""
    if len(items) < 2 and min_rerank is None:
        return items
    scorer = getattr(rerank, "_precise", None)
    if scorer is None:
        return items
    from .rerank import DOC_CHARS, QUESTION_CHARS, _valid, doc_text  # noqa: PLC0415
    q = (question or "")[:QUESTION_CHARS].replace("</s>", "")
    docs = [doc_text({"document_name": it["document_name"], "article_locator": it["article_locator"],
                      "title": it.get("title") or "", "text": "\n".join(it.get("quotes") or [])},
                     int(getattr(rerank, "doc_chars", DOC_CHARS))) for it in items]
    try:
        scores = scorer(q, docs)
    except Exception:  # noqa: BLE001 — 재정렬 실패는 원래 순서로 폴백
        return items
    if not _valid(scores, len(items)):
        return items
    paired = [(float(sc), it) for sc, it in zip(scores, items)]
    if min_rerank is not None:
        paired = [(sc, it) for sc, it in paired if sc >= min_rerank]
    paired.sort(key=lambda x: -x[0])
    return [{**it, "rerank_score": round(sc, 3)} for sc, it in paired]


def find(db: Database, question: str, semantic=None, k: int = K_ALONE, alone: bool = False,
         rerank=None, min_rerank: float | None = None) -> list[dict]:
    """질문에 맞는 참고자료 발췌 상위 k개(절 조각마다 하나). 없으면 빈 목록.

    alone: 법령 근거 없이 참고자료만 보일 때. 국가공무원 대상 편람은 단독으로 답하지 않는다(2026-12-02 사용자 의견) — 교재만 찾는다.
    rerank: 선택적 Cross-Encoder 재정렬기(retrieval/rerank.Reranker). 주어지면 상위 후보(최대 rerank.top_n)를 다시 줄 세운다.
    min_rerank: 재정렬 점수 하한(미만 후보는 제외 — 무답 질문 차단 실험용).
    """
    rs = [r for r in rows(db) if not (alone and r["doc_id"] == A.REFERENCE_DOC)]
    if not rs or k <= 0:
        return []
    us = all_units(rs)
    limit = max(k, int(getattr(rerank, "top_n", k))) if rerank is not None else k
    out, seen = [], set()
    for score, i in rank(question, us, semantic):
        r, a, _b, _t = us[i]
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        page = _PAGE.search(r["article_locator"] or "")
        out.append({"id": r["id"], "doc_id": r["doc_id"], "document_name": r["document_name"], "document_kind": r["document_kind"],
                    "article_locator": path_of(r), "title": "", "chapter": r["chapter"], "review_state": r["review_state"],
                    "quotes": [_excerpt(r, a)], "score": round(score, 3), "reference": True, "reference_label": label_of(r),
                    "page": page.group(1) if page else None,
                    "page_estimated": r["doc_id"].startswith(PREFIX)})  # HWPX 교재의 쪽 번호는 추정값이다(scripts/guide_hwpx.py)
        if len(out) >= limit:
            break
    if rerank is not None and out:
        out = _rerank_candidates(question, out, rerank, min_rerank=min_rerank)
    return out[:k]
