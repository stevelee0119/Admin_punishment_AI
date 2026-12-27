"""답변 근거 검색(계획 5 Task 1, RAG의 검색 단계).

질문에서 핵심 낱말을 뽑아 법령·훈령(군인 장) 조문을 점수로 고르고, 조문마다 질문과 맞는 항을 발췌한다.
- 근거 자료: 군인사법·군인 징계령·시행규칙·징계업무처리 훈령(제4장 군무원징계 제외)·군인복무기본법(의무 규정)·도로교통법 제44조,
  훈령·시행규칙 별표(양정기준 등, 표를 행 단위 글자로 바꾼 것. 군무원 별표 13 제외). 예규·통계·서식 원문은 쓰지 않는다.
- 참고자료(2026-12-02 사용자 의견): 인사혁신처 「2022 징계업무편람」(국가공무원 대상, 근거 법령 아님)은 근거 조문을 찾은 경우에만
  관련 발췌 하나를 근거 목록 맨 뒤에 '참고자료'로 덧붙인다(reference=True). 법령 근거를 밀어내지 않고, 편람만으로 답하지 않는다.
- 교재(2026-12-09): scripts/build_guide_package.py로 넣은 징계업무 교재(REF_…)는 retrieval/guide.py가 찾고, 근거 조문이 없어도
  참고자료로 보인다(근거 법령 아님 표시, AI 강조·설명 없이 원문 발췌만).
- 점수: 낱말별 IDF 가중. 제목 일치 3배, 본문은 등장 횟수(최대 3). 제목에 그대로 없으면 앞부분(2글자까지)으로 다시 맞춘다.
- 의미 검색(개선안 C, 2026-12-01 실측 뒤 도입): semantic 함수가 주어지면 낱말 상위 2개 + 의미 상위 1개로 합친다(retrieval/semantic.py).
"""
from __future__ import annotations

import math
import re
from datetime import date

from .. import logs
from ..repositories.db import Database
from . import ranges
from .synonyms import expand

LEGAL_DOCS = ("LAW_MPA", "DEC_MDD", "RUL_MDD", "ADM_3084", "LAW_MSB", "LAW_RTA")  # 군인복무기본법(의무)·도로교통법 제44조(2026-12-01 추가)
EXCLUDED_CHAPTERS = ("제4장 군무원징계",)
REFERENCE_DOC = "REF_MPM2022"  # 징계업무편람(참고자료)
REFERENCE_LABEL = "참고자료 · 징계업무편람(국가공무원 대상, 근거 법령 아님)"
QUOTE_MAX = 600  # 항 하나(각 호 목록 포함)까지. 목록을 자르면 '10년만 있는 것처럼' 읽힌다(계획 5 실측)
TOTAL_MAX = 1800

_STOP = {"언제", "어떻게", "얼마나", "몇", "무엇", "뭐", "뭘", "어디", "어디서", "왜", "누가", "누구", "있나요", "있어요", "없나요", "해야", "하면", "하는", "할", "한", "것",
         "수", "등", "경우", "때", "며칠", "안", "안에", "이내", "정도", "보통", "그냥", "좀", "혹시", "지금", "이번", "제가", "저는", "우리", "알려", "주세요", "줘야", "줄",
         "않고", "않으면", "있는", "되는", "좋을까요", "좋나요", "되나요", "하나요", "건가요", "인가요", "가요", "나요", "명", "명으로", "어느", "무슨", "어떤", "음", "네", "예",
         "해요", "돼요", "누구예요", "뭐예요", "뭔가요", "오늘", "내일", "어제", "내용", "정리", "요약", "담당자", "사람", "날짜", "시간", "부분", "이거", "그거", "저거"}
_ENDINGS = sorted(["이에요", "예요", "해요", "어요", "아요", "세요", "하나요", "되나요", "인가요", "할까요", "될까요", "습니까", "합니까", "하려면", "하려고", "에서는", "에게서", "으로는", "이라는", "이라고", "라는", "라고",
                   "에서", "에게", "까지", "부터", "으로", "로는", "이나", "라도", "하지", "하여", "하고", "하는", "받은", "받는", "되는", "되어", "된", "할", "한", "해",
                   "은", "는", "이", "가", "을", "를", "에", "의", "와", "과", "도", "만", "로", "요"], key=len, reverse=True)
_VERBISH = re.compile(r"(?:야|면|려|줘|을까요|ㄹ까요|까요|지만|는데)$")
# 질문 의도 → 그 의도에 답하는 항의 표현(발췌 고르기 가중치)
_INTENT = ((re.compile(r"언제|기한|며칠|기간|까지|이내|얼마나"), re.compile(r"\d+\s*일|이내|전에|전까지|지체\s*없이|기간|년")),
           (re.compile(r"몇\s*명|인원|구성"), re.compile(r"\d+\s*명|명\s*이상|명\s*이하|위원")),
           (re.compile(r"어떻게|방법|절차|처리"), re.compile(r"하여야|해야|한다|할\s*수\s*있다")))
# 질문 의도 → 그 의도를 다루는 조문 제목(조문 고르기 가중치)
_TITLE_INTENT = ((re.compile(r"언제|기한|며칠|기간|까지|이내|얼마나"), re.compile(r"기간|기한|시효")),
                 (re.compile(r"몇\s*명|인원"), re.compile(r"구성")),
                 (re.compile(r"어떻게|방법|절차"), re.compile(r"방법|절차|제기|집행|처리")))
_AMEND = re.compile(r"\s*<(?:개정|신설|전문개정|본조신설|제목개정)[^>]*>")


def _strip(tok: str) -> str:
    changed = True
    while changed and len(tok) > 2:
        changed = False
        for e in _ENDINGS:
            if tok.endswith(e) and len(tok) - len(e) >= 2:
                tok, changed = tok[: -len(e)], True
                break
    return tok


def keywords(question: str) -> list[str]:
    toks = re.findall(r"[가-힣A-Za-z0-9]+", question or "")
    out: list[str] = []
    for t in toks:
        if t in _STOP or _VERBISH.search(t):
            continue
        s = _strip(t)
        if len(s) < 2 or s in _STOP or s in out:
            continue
        out.append(s)
    return out[:8]


def _prefix_hit(kw: str, hay: str) -> float:
    """kw가 그대로 있으면 1, 앞부분(2글자 이상)만 있으면 그 비율, 없으면 0."""
    for n in range(len(kw), 1, -1):
        if kw[:n] in hay:
            return n / len(kw)
    return 0.0


def _count(kw: str, hay: str) -> float:
    c = hay.count(kw)
    if c:
        return min(c, 3)
    r = _prefix_hit(kw, hay)
    return r * min(hay.count(kw[: max(2, round(r * len(kw)))]), 3) if r else 0.0


_HANG = re.compile(r"(?=[①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮])")
_HO = re.compile(r"^\d+\.\s*")
_MOK = re.compile(r"^[가-하]\.\s*")


def _paragraphs(text: str) -> list[str]:
    """항(①②…) 단위로 묶는다. 항에 딸린 각 호(1. 2. 3.)는 함께 두고(값·조건이 호에 나뉘어 있음), 목(가. 나.)은 길면 뺀다."""
    out = []
    for block in _HANG.split(_AMEND.sub("", text or "")):
        lines = [x.strip() for x in block.split("\n") if x.strip()]
        if not lines:
            continue
        full = " ".join(lines)
        if len(full) <= QUOTE_MAX:
            out.append(full)
            continue
        lead = [x for x in lines if not _HO.match(x) and not _MOK.match(x)]
        hos = [x if len(x) <= 120 else x[:119] + "…" for x in lines if _HO.match(x)]
        compact = " ".join(lead[:1] + hos)
        if hos and len(compact) <= QUOTE_MAX:
            out.append(compact)
        else:  # 목록이 없는 긴 항은 문장 단위로
            out += [x.strip() for x in re.split(r"(?<=다\.)\s+", full) if x.strip()]
    return out


def _clip(p: str) -> str:
    return p if len(p) <= QUOTE_MAX else p[: QUOTE_MAX - 1].rstrip() + "…"


_FIRST_REF = re.compile(r"제\s*1\s*항")
_ARTICLE_BEFORE = re.compile(r"조(?:의\s*\d+)?$")


def cites_first(quote: str) -> bool:
    """이 발췌가 같은 조의 제1항을 가리키는가('제1항에 따라 …'). 앞에 조 번호가 붙은 것('제20조제1항', '같은 조 제1항')은 다른 조문이다."""
    q = quote or ""
    return any(not _ARTICLE_BEFORE.search(q[: m.start()].rstrip()) for m in _FIRST_REF.finditer(q))


def _first_lines(text: str) -> list[str] | None:
    """제1항(①) 줄들. 항 번호가 없는 조문은 None."""
    for block in _HANG.split(_AMEND.sub("", text or "")):
        lines = [x.strip() for x in block.split("\n") if x.strip()]
        if lines and lines[0].startswith("①"):
            return lines
    return None


def first_paragraph(text: str) -> str | None:
    """제1항 본문(원칙과 단서를 함께). 각 호·목 목록은 빼고 뺀 자리를 '…'로 표시한다(단서를 말없이 자르지 않는다)."""
    lines = _first_lines(text)
    if not lines:
        return None
    body = []
    for x in lines:
        if _HO.match(x) or _MOK.match(x):
            break
        body.append(x)
    t = _clip(" ".join(body))
    return t if len(body) == len(lines) or t.endswith("…") else t + " …"


def legal_rows(db: Database, on_date: str | None = None) -> list:
    """on_date(기본: 오늘)에 시행 중인 조문만. 시행 전·실효된 판(같은 조문의 다른 시행일 판)은 근거로 쓰지 않는다."""
    day = on_date or date.today().isoformat()
    return [r for r in db.q(f"SELECT * FROM source_articles WHERE doc_id IN ({','.join('?' * len(LEGAL_DOCS))})", LEGAL_DOCS)
            if (r["chapter"] or "") not in EXCLUDED_CHAPTERS
            and (not r["effective_from"] or r["effective_from"] <= day) and (not r["effective_to"] or r["effective_to"] >= day)]


def lexical_scores(question: str, rows: list) -> tuple[list[str], dict, list]:
    """낱말 점수(IDF·제목 가중·의도). 반환: (검색 낱말, 낱말별 IDF, [(점수, 조문)] 점수순). 관련성 문턱을 넘지 못한 조문은 뺀다."""
    q200 = (question or "")[:200]
    kws = keywords(q200)
    kws += [t for t in expand(q200) if t not in kws]  # 업무 동의어(개선안 B): 입말을 규정 낱말로 넓힌다
    if not kws or not rows:
        return kws, {}, []
    n = len(rows)
    idf = {}
    for kw in kws:
        df = sum(1 for r in rows if kw in r["title"] or kw in r["text"])
        idf[kw] = math.log((n + 1) / (df + 1)) + 0.1
    scored = []
    t_intents = [want for ask, want in _TITLE_INTENT if ask.search(question or "")]
    sizing = "양정" in kws or bool(re.search(r"기준|처리기준|가중|감경|수위|얼마|퍼센트|금액", question or ""))
    specific = {kw for kw in kws if idf[kw] >= math.log((n + 1) / (0.03 * n + 1))}  # 조문 3% 이하에만 나오는 낱말
    for r in rows:
        # 관련성 문턱: 제목에 낱말(앞부분 2/3 이상)이 있거나, 드물게 쓰이는 낱말이 본문에 있어야 한다. 아니면 근거로 쓰지 않는다(보류).
        if not any(_prefix_hit(kw, r["title"]) >= 0.66 for kw in kws) and not any(kw in r["text"] for kw in specific):
            continue
        s = sum(idf[kw] * (3 * _prefix_hit(kw, r["title"]) + _count(kw, r["text"])) for kw in kws)
        if r["doc_id"] == "LAW_MPA" and not (r["chapter"] or "").startswith("제10장"):
            s *= 0.5  # 군인사법의 징계 장(제10장) 밖(임용·진급·전역 등)은 징계 업무 질문에서 뒤로
        if r["chapter"] == "별표" and not sizing:
            s *= 0.4  # 별표(양정기준 표)는 처분 수준을 묻는 질문이 아니면 조문 뒤로(표에는 의무 이름이 두루 나온다)
        if s > 0 and any(w.search(r["title"]) for w in t_intents):
            s *= 1.5  # 낱말이 맞는 조문 중 질문 의도(기간·구성·절차)를 다루는 조문을 앞으로
        if s > 0:
            scored.append((s, r))
    order = {d: i for i, d in enumerate(LEGAL_DOCS)}
    scored.sort(key=lambda x: (-x[0], order.get(x[1]["doc_id"], len(order)), x[1]["article_locator"] or ""))
    return kws, idf, scored


def _ranked(question: str, rows: list[dict], semantic, rerank) -> tuple[list[str], dict, list]:
    """조문 순위: 낱말 → 의미 유사도 합치기 → 재정렬. 돌려줌: (검색 낱말, 낱말 무게, [(점수, 조문)])."""
    kws, idf, scored = lexical_scores(question, rows)
    if semantic is not None and rows and kws:  # 검색 낱말이 하나도 없는 말(음…?)은 의미 검색도 하지 않는다
        try:
            scored = _fuse(scored, semantic(question, rows), rows,
                           getattr(semantic, "sem_min", SEM_MIN), getattr(semantic, "sem_only_min", SEM_ONLY_MIN))
        except Exception as exc:  # noqa: BLE001 — 의미 검색이 실패해도 낱말 검색 결과로 답한다
            logs.once("의미 검색 실패(낱말 검색으로 답함)", exc)
    if rerank is not None and scored and kws:
        try:
            scored = rerank(question, scored)
        except Exception as exc:  # noqa: BLE001 — 재정렬이 실패해도 원래 순서로 답한다
            logs.once("근거 재정렬 실패(원래 순서로 답함)", exc)
    return kws, idf, scored


def _paras_of(r: dict) -> list[str]:
    """발췌할 단위: 조문은 문단, 별표(표를 글자로 바꾼 것, 개선안 A)는 한 줄이 표의 한 행이다(제목 줄은 따로 보이므로 뺀다)."""
    if r["chapter"] != "별표":
        return _paragraphs(r["text"])
    return [x.strip() for x in (r["text"] or "").split("\n") if x.strip() and not re.search(r"[【\[]\s*별표|^■", x)]


def _best_paras(r: dict, question: str, kws: list[str], idf: dict) -> list[str]:
    """질문에 맞는 문단(별표는 행)을 두 개까지, 글의 순서대로."""
    table = r["chapter"] == "별표"
    paras = _paras_of(r)
    top = max(idf.values()) if idf else 1.0
    intents = [want for ask, want in _INTENT if ask.search(question or "")]

    # 별표: 표 제목에 든 낱말은 모든 행에 해당하므로 행 고르기에서 빼고, 값이 있는 행(— 뒤 처리기준)을 앞세운다
    row_kws = [kw for kw in kws if kw not in (r["title"] or "")] or kws if table else kws

    # 별표의 값 행(— 뒤 처리기준): 질문의 숫자가 행의 범위에 드는지(2026-12-06 사용자 결정). 드는 행을 앞에, 들지 않는 행은 발췌하지 않는다.
    fit = {p: ranges.fits(p, question) for p in paras if " — " in p} if table else {}

    def pscore(p: str) -> float:
        base = sum(idf[kw] * (1 if kw in p else _prefix_hit(kw, p) * 0.5) for kw in row_kws)
        return base + (top * sum(1 for w in intents if w.search(p)) if base > 0 else 0) + (0.01 if table and " — " in p else 0)
    # 점수가 같으면 앞쪽 항(대개 원칙 조항)을 고른다
    ps = sorted(((bool(fit.get(p)), pscore(p), -i, p) for i, p in enumerate(paras) if fit.get(p) is not False), reverse=True)
    first = ([(i, p) for i, p in enumerate(paras) if " — " in p and fit.get(p) is not False][:2] if table else []) or ([(0, paras[0])] if paras else [])
    pick = sorted([(-ni, p) for hit, sc, ni, p in ps[:2] if hit or sc >= 0.05]) or first
    return [p for _i, p in pick]


def _add_leads(out: list[dict], texts: dict, used: int) -> None:
    """함께 보는 제1항(2026-12-06): 고른 항이 같은 조 제1항을 가리키는데('제1항에 따라 …') 제1항이 발췌에 없으면 제1항 본문을 덧붙인다.
    발췌를 모두 정한 뒤 남은 한도 안에서만 붙인다(고른 항·뒤 순위 조문이 밀리지 않게). 발췌(quotes)와 따로 두어 AI 입력에는 넣지 않는다."""
    for src in out:
        text = texts.get(src["id"])
        if text is None or not any(cites_first(q) for q in src["quotes"]):
            continue
        lead = first_paragraph(text)
        full = " ".join(_first_lines(text) or [])
        if not lead or any(q.lstrip().startswith("①") or q.rstrip("…").strip() in full for q in src["quotes"]):
            continue  # 제1항이 이미 발췌에 있다
        if used + len(lead) <= TOTAL_MAX:
            src["lead"] = lead
            used += len(lead)


def find_sources(db: Database, question: str, k: int = 3, on_date: str | None = None, semantic=None, reference: bool = True,
                 rerank=None) -> list[dict]:
    """근거 조문 상위 k개와 발췌. semantic(질문, 조문들) → {조문 id: 유사도}가 있으면 낱말 순위와 합친다(혼합 검색, 개선안 C).
    rerank(질문, 순위) → 순위가 있으면 상위 후보 조문을 다시 줄 세운다(retrieval/rerank.py, 2026-12-20). 순서만 바뀌고 발췌는 그대로.
    reference: 참고자료(교재·편람) 발췌를 맨 뒤에 덧붙인다(근거 조문 k개와 별도, 근거 조문이 없으면 참고자료만 — reference=True 표시)."""
    rows = legal_rows(db, on_date)
    kws, idf, scored = _ranked(question, rows, semantic, rerank)
    if not scored:
        return _references(db, question, semantic, alone=True) if reference else []
    if not idf:
        idf = {kw: 1.0 for kw in kws} or {"": 1.0}
    out, used, seen, texts = [], 0, set(), {}
    for s, r in scored:
        if len(out) >= k:
            break
        if (r["doc_id"], r["article_locator"]) in seen:  # 같은 조문은 한 번만
            continue
        seen.add((r["doc_id"], r["article_locator"]))
        quotes = []
        for p in _best_paras(r, question, kws, idf):
            q = _clip(p)
            if used + len(q) > TOTAL_MAX:
                break
            quotes.append(q)
            used += len(q)
        if not quotes:
            continue
        if r["chapter"] != "별표":
            texts[r["id"]] = r["text"]
        out.append({"id": r["id"], "doc_id": r["doc_id"], "document_name": r["document_name"], "document_kind": r["document_kind"],
                    "article_locator": r["article_locator"], "title": r["title"], "chapter": r["chapter"], "review_state": r["review_state"],
                    "quotes": quotes, "score": round(s, 3)})
    _add_leads(out, texts, used)
    if reference:
        out.extend(_references(db, question, semantic, alone=not out))
    return out


def _references(db: Database, question: str, semantic, alone: bool) -> list[dict]:
    """참고자료(교재·편람) 발췌 — retrieval/guide.py. 법령 근거가 없어도 찾는다(2026-12-09). 근거 조문 뒤에 따로 붙는다."""
    from . import guide  # noqa: PLC0415 — guide가 이 모듈을 쓴다
    return guide.find(db, question, semantic, k=guide.K_ALONE if alone else guide.K_WITH_LAW, alone=alone)


def _ref_paragraphs(text: str) -> list[str]:
    """편람 본문: '(1)' 번호 단락·'판례' 머리로 나누고(● 목록은 단락 안에 둠), PDF 줄바꿈은 붙인다. 판례 단락은 쓰지 않는다."""
    t = (text or "").replace("\x07", "")
    parts = re.split(r"\n(?=\(\d+\)|판례\n|참고\n)", t)
    out = []
    for p in parts:
        p = re.sub(r"\s*\n\s*", " ", p).strip()
        if len(p) >= 15 and not p.startswith("판례"):
            out.append(p)
    return out


_FOLLOW = re.compile(r"^\s*(?:그럼|그러면|그렇다면|그건|그거는?|그때는?|거기(?:서|는)?|또|그리고|만약|반대로|그\s*경우)")


# 이어 묻기에서 '대상만 바꾸는' 말(사람·계급·징계 종류·신분). 이런 낱말만 있는 짧은 질문("병사는요?")은 앞 질문의 주제를 이어받는다.
# 그 밖의 낱말(음주운전·출석통지서 등)이 있으면 스스로 주제가 있는 새 질문으로 본다(2026-12-02 점검: '징계위원회 몇 명' 뒤 '음주운전은?'을 합치던 문제).
_SUBJECT_ONLY = re.compile(r"^(?:병사?|간부|장교|부사관|준사관|군무원|장성|장군|사관생도|후보생|이병|일병|상병|병장|하사|중사|상사|원사|준위|소위|중위|대위|"
                           r"소령|중령|대령|준장|소장|중장|대장|현역|예비역|피해자|대상자|심의대상자|상관|하급자|선임|후임|"
                           r"견책|근신|감봉|정직|강등|해임|파면|휴가단축|군기교육|경징계|중징계|징계부가금|"
                           r"남자|여자|남성|여성|민간인|공무원|병역|본인|부모|가족|유족|대리인)$")


def follow_up(prev_question: str | None, question: str) -> str | None:
    """이어 묻기(개선안 D): 짧은 후속 질문("그럼 병사는요?")이면 앞 질문과 합친 검색어를, 아니면 None.
    - 이어 말하는 말(그럼·그건…)로 시작하면 합친다.
    - 아니면 짧고(핵심 낱말 1개 이하·10글자 이하) 그 낱말이 대상만 바꾸는 말(병사·간부·감봉 등)이거나 낱말이 없을 때만 합친다.
      스스로 주제가 있는 짧은 질문('음주운전은?')은 새 질문으로 찾는다."""
    if not prev_question or not question:
        return None
    q = question.strip()
    if not _FOLLOW.match(q):
        kws = keywords(q)
        if len(kws) >= 2 or len(q.replace(" ", "")) > 10:
            return None
        if any(not _SUBJECT_ONLY.match(k) for k in kws):
            return None
    return f"{prev_question.strip()} {_FOLLOW.sub('', q).strip()}"



SEM_MIN = 0.80       # 의미 검색으로 근거를 더하는 최소 유사도(e5-base 실측: 업무 질문 최상위 최소 0.804, 무관한 질문 0.77~0.79)
SEM_ONLY_MIN = 0.83  # 낱말 검색이 아무것도 못 찾았을 때 의미 검색만으로 답할 최소 유사도(군 생활 잡담 0.81~0.82를 거름)
LEX_KEEP = 2         # 혼합: 낱말 상위 2개 + 의미 상위 중 아직 없는 조문 1개
LEX_STRONG = 0.9     # 낱말 3위 점수가 1위의 이 비율 이상이면 낱말 상위 3개를 그대로 둔다(의미 근거는 4위로 밀림)


def _fuse(scored: list, sims: dict, rows: list, sem_min: float = SEM_MIN, sem_only_min: float = SEM_ONLY_MIN) -> list:
    """혼합 검색(개선안 C): 낱말 상위 2개를 지키고, 의미 유사도 1위 중 아직 없는 조문 1개를 더한다.
    점수를 섞는 RRF는 낱말 검색이 맞히던 질문을 떨어뜨려(실측 70→66) 쓰지 않는다. 반환 점수는 정렬용."""
    by_id = {r["id"]: r for r in rows}
    key = lambda r: (r["doc_id"], r["article_locator"])  # noqa: E731
    lex = [r for _s, r in scored]
    # 낱말 3위가 1위만큼 강하면(LEX_STRONG 이상) 낱말 상위 3개를 지킨다(2026-12-02: 의미 검색이 강한 낱말 3위를 밀어내 70→69).
    keep = LEX_KEEP + 1 if len(scored) > LEX_KEEP and scored[0][0] > 0 and scored[LEX_KEEP][0] >= LEX_STRONG * scored[0][0] else LEX_KEEP
    top = lex[:keep]
    have = {key(r) for r in top}
    floor = sem_min if lex else sem_only_min  # 문턱은 모델마다 다르다(유사도 범위가 다름, manifest의 sem_min·sem_only_min)
    for rid, v in sorted(sims.items(), key=lambda x: -x[1]):
        if v < floor:
            break
        if rid in by_id and key(by_id[rid]) not in have:
            top.append(by_id[rid])
            have.add(key(by_id[rid]))
            break
    out = top + [r for r in lex[keep:] if key(r) not in have]
    return [(len(out) - i, r) for i, r in enumerate(out)]
