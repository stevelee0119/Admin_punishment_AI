"""답 읽기 공통 조각: 조사, 'N번째 일', 경로 이름, 말 다듬기, 묻는 문장 떼기."""
from __future__ import annotations

import re
import unicodedata

from ..domain.hangul import closed
from . import intent as I, shape as SH
from .engine_base import _HYPO, _HYPO_TAIL, _ORD, _QUESTION, _REQUEST, _UNKNOWN, _UNKNOWN_MAX, _WHICH
from .engine_text import _SAID_AFTER, _bare
from . import polarity
from ..inference import extract_dates


def _is_unknown(text: str) -> bool:
    b = _bare(text).strip()
    return len(b) <= _UNKNOWN_MAX and bool(_UNKNOWN.search(b))


def _undecided_all(step: int, one_field: bool, text: str, reads=None) -> bool:
    """2~4단계의 한 칸 질문: 모든 문장이 '아직 모른다·정하지 못했다'거나 나중에 답하겠다는 꼴이고, 그중 하나는 모른다는 꼴(2026-12-06).
    이어 말한 마디 가운데 그 칸의 값을 말한 마디가 있으면 아니다('진술서는 받았는데 CCTV는 아직 못 받았어요', 2026-12-07 감사).
    값을 말했는지는 그 칸의 규칙(reads)으로 본다: 이미 아는 사실을 받는 마디('신청한 건 맞는데 언제 했는지는 모르겠어요')는
    값이 아니다. 알아보는 동작의 마디('확인해 봤는데 아직 모르겠어요')도 값이 아니다."""
    if not (2 <= step <= 4) or not one_field:
        return False
    ss = SH.sentences(_bare(text))
    if not (ss and any(SH.undecided(x) for x in ss) and all(SH.undecided(x) or SH.defers(x) for x in ss)):
        return False
    cls = [c for x in ss for c in SH.clauses(x)]
    if cls and SH.undecided(cls[-1]) and not SH.own_topic(cls[-1]):
        return True     # 제 주제어 없이 맺은 '(까닭)이라 아직 모르겠다'는 앞 마디의 말까지 모른다는 뜻이다(3차 점검)
    # 알아보는 동작의 마디('확인해 봤는데')는 값이 아니다. 제 주제어가 있는 마디('고지는 마쳤는데')는 그 칸의 규칙으로 본다
    return all(SH.undecided(c) or SH.defers(c) or (SH.inquires(c) and not SH.own_topic(c)) or (reads is not None and not reads(c))
               for c in cls)


def _defers_all(step: int, text: str) -> bool:
    """모든 문장이 나중에 답하겠다는 말('좀 더 볼게요', '담당자한테 물어보고 적을게요'): 저장하지 않고 기다린다.
    5~10단계도 같다(2027-01-01: 이 단계만 빠져 '…적을게요함'이 문서 값으로 저장됨). 다만 '나중에 알려 드릴게요'처럼
    '모름'으로 읽는 말은 1·5~10단계에서 예전 결정대로 '모름'으로 두고 넘어간다(2026-12-14)."""
    if step < 2 or (step > 4 and _is_unknown(text)):
        return False
    ss = SH.sentences(_bare(text))
    return bool(ss) and all(SH.defers(x) for x in ss)


def _batchim(word: str) -> bool:
    return closed((word or "").rstrip(" .,!?~…'\"’”"))


def _eun(word: str) -> str:
    return "은" if _batchim(word) else "는"


def _eul(word: str) -> str:
    return "을" if _batchim(word) else "를"


def _short(text: str) -> str:
    t = (text or "").strip()
    return t if len(t) <= 40 else t[:38] + "…"


def _iga(word: str) -> str:
    return "이" if _batchim(word) else "가"


def normalize_input(text: str) -> str:
    """해석 전 입력 정규화(참고: ACASia_LAW adversarial_engine/normalize, 2026-12-05 도입).
    복사·붙여넣기로 섞인 폭 0 문자·서식 문자(Unicode Cf)를 지우고 전각 문자를 NFKC로 바꾼다('２０２６' → '2026').
    한글 호환 자모(ㅋ 등)는 NFKC에서 빼서 그대로 둔다."""
    t = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    return "".join(ch if "ㄱ" <= ch <= "ㆎ" else unicodedata.normalize("NFKC", ch) for ch in t)


# 기록체·과거 서술로 끝나는 말('…괴로웠다면 진심으로 사죄한다고 진술함.')은 문장 중간의 '~다면'이 있어도 가정 질문이 아니다(2026-12-06 점검)
_DECL_END = re.compile(r"(?:함|했음|하였음|였음|었음|았음|했다|하였다|했어요?|했습니다|하였습니다|했대요?)\s*[.]?\s*$")
# 묻는 끝맺음 뒤에 덧붙인 혼잣말('…왜 그러셨을까요 참')은 떼고 본다(2026-12-06)
_TRAIL_INTERJ = re.compile(r"(?:\s+(?:참|거참|허참|진짜|정말|에휴|하|허|흠|ㅠ+|ㅜ+|ㅋ+|ㅎ+))+[\s.!~…]*$")


def _split_question(text: str) -> tuple[str | None, str]:
    if _HYPO.match(text) or (_HYPO_TAIL.search(text) and not _DECL_END.search(text)):
        return text, ""
    # 날짜로 읽힌 구절 속 마침표('2026. 11. 5. 이렇게 하는 게 맞나')는 문장 끝이 아니다(2026-12-12 물음꼴 세트).
    # 날짜가 아닌 숫자 뒤 마침표는 예전처럼 나눈다(봉인 세트에서 모든 숫자 점을 묶었을 때 한 건이 달라짐 — 범위를 날짜로 좁힘)
    t0 = text.strip()
    dates = [(h.start, h.end) for h in extract_dates.find_dates(t0, known_only=False)]
    parts, last = [], 0
    # 인용한 말 끝('…안 해? 라고', '…안 해? ”라고')에서는 나누지 않는다(물음표 뒤가 '라고'·닫는 따옴표, 2026-12-13)
    for m in re.finditer(r"(?<=[.?!])\s+(?![”\"’']|" + _SAID_AFTER + r")|(?<=는데)\s+|(?<=지만)\s+|(?<=고요)\s+", t0):
        if any(a < m.start() <= b for a, b in dates):
            continue
        parts.append(t0[last:m.start()])
        last = m.end()
    parts.append(t0[last:])
    # 따옴표 안 물음표(실제로 한 말 인용)는 질문이 아니다
    # '…해야 하는 건지 모르겠네'처럼 스스로 묻는 말도 질문이다('모름' 답으로 저장하지 않는다, intent.wonders)
    # 의문사 + 현재형 끝맺음('장소는 어디에 적는 거예요')·격식체 물음('…합니까')도 묻는 말이다(intent.asks_now, 2026-12-06)
    isq = [bool(_QUESTION.search(_bare(p)) or _REQUEST.search(_bare(p)) or I.wonders(_bare(p))
                or I.asks_now(_bare(p)) or I.formal_question(_bare(p)) or I.tag_question(_bare(p))
                or (_TRAIL_INTERJ.search(_bare(p)) and _QUESTION.search(_TRAIL_INTERJ.sub("", _bare(p))))) for p in parts]
    qs = [p for p, q in zip(parts, isq) if q]
    fs = [p for p, q in zip(parts, isq) if not q]
    return (" ".join(qs) or None), " ".join(fs)


def _nth(text: str) -> int | None:
    """말이 가리킨 일의 번호. 뺐거나('두 번째 일 말고 첫 번째 일') 그대로라고 한 일('첫 번째는 그대로고 두 번째 …')은 건너뛴다(2026-12-07 감사)."""
    for m in _WHICH.finditer(text or ""):
        if polarity.rejected_after(text, m.end()) or polarity.unchanged_after(text, m.end()):
            continue
        return _ORD.get(m.group(1) or "") or int(m.group(2) or m.group(3))
    return None


def _ap(act_id: str, key: str) -> str:
    return f"/acts/{act_id}/{key}"


# 고쳐 말하는 표지('A가 아니라 B', '잘못 말했네요', '…로 바꿔 주세요')
_CORRECTS = re.compile(r"아니라|아니고|말고|잘못\s*(?:말|적|입력|알)|정정|바꿔|바꾸어|고쳐|수정해|변경해")
_WORD2 = re.compile(r"[가-힣]{2,}")
