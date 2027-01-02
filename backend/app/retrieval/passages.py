"""질문 낱말 뽑기와 조문·참고자료 본문을 발췌 단위로 나누기(법령 검색과 교재 검색이 함께 쓴다)."""
from __future__ import annotations

import re
from datetime import date


ARTICLE_NO = re.compile(r"제\s*(\d+)\s*조(?:\s*의\s*(\d+))?")  # 조문 번호
REFERENCE_DOC = "REF_MPM2022"  # 징계업무편람(참고자료)
REFERENCE_LABEL = "참고자료 · 징계업무편람(국가공무원 대상, 근거 법령 아님)"
QUOTE_MAX = 600  # 항 하나(각 호 목록 포함)까지. 목록을 자르면 '10년만 있는 것처럼' 읽힌다(계획 5 실측)
_STOP = {"언제", "어떻게", "얼마나", "몇", "무엇", "뭐", "뭘", "어디", "어디서", "왜", "누가", "누구", "있나요", "있어요", "없나요", "해야", "하면", "하는", "할", "한", "것",
         "수", "등", "경우", "때", "며칠", "안", "안에", "이내", "정도", "보통", "그냥", "좀", "혹시", "지금", "이번", "제가", "저는", "우리", "알려", "주세요", "줘야", "줄",
         "않고", "않으면", "있는", "되는", "좋을까요", "좋나요", "되나요", "하나요", "건가요", "인가요", "가요", "나요", "명", "명으로", "어느", "무슨", "어떤", "음", "네", "예",
         "해요", "돼요", "누구예요", "뭐예요", "뭔가요", "오늘", "내일", "어제", "내용", "정리", "요약", "담당자", "사람", "날짜", "시간", "부분", "이거", "그거", "저거"}
_ENDINGS = sorted(["이에요", "예요", "해요", "어요", "아요", "세요", "하나요", "되나요", "인가요", "할까요", "될까요", "습니까", "합니까", "하려면", "하려고", "에서는", "에게서", "으로는", "이라는", "이라고", "라는", "라고",
                   "에서", "에게", "까지", "부터", "으로", "로는", "이나", "라도", "하지", "하여", "하고", "하는", "받은", "받는", "되는", "되어", "된", "할", "한", "해",
                   "은", "는", "이", "가", "을", "를", "에", "의", "와", "과", "도", "만", "로", "요"], key=len, reverse=True)
_VERBISH = re.compile(r"(?:야|면|려|줘|을까요|ㄹ까요|까요|지만|는데)$")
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


def in_force(r, day: str) -> bool:
    """그날 시행 중인 조문인가(시행일이 적히지 않은 쪽은 제한이 없는 것으로 본다)."""
    return (not r["effective_from"] or r["effective_from"] <= day) and (not r["effective_to"] or r["effective_to"] >= day)


def ended(r) -> bool:
    """이미 바뀌어 더는 시행되지 않는 옛 판인가. 법령 목록·검색에서는 빼고, 행위 당시 글을 볼 때만 쓴다."""
    return bool(r["effective_to"]) and r["effective_to"] < date.today().isoformat()


def locator(number, sub=None) -> str:
    """조 번호 → '제9조의2'."""
    return f"제{number}조" + (f"의{sub}" if sub else "")


def doc_frequency(word: str, rows: list) -> int:
    """그 낱말이 제목이나 글에 나오는 조문 수."""
    return sum(1 for r in rows if word in r["title"] or word in r["text"])


def article_head(r) -> str:
    """검색 모델에 보이는 글의 머리: 문서 이름 · 조 · 제목."""
    return f'{r["document_name"]} {r["article_locator"]} {r["title"] or ""}'.strip()
