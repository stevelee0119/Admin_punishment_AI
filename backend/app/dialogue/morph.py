"""형태소 분석(Kiwi) 기반 말 꼴 판정과 그에 기대는 대화 요소(2026-12-25 사용자 결정: 「대화 엔진 개선 보고서(v8)」 4장 요소 채택).

요소(스위치 글자):
  k  절 단위 분리(연결어미 '-고·-며·-는데·-지만' 뒤에서도 마디를 나눔)와 항목 배정(칸 이름·값의 형태·이 단계의 빈 칸),
     '같은 날·그날'의 날짜 승계, 금지 표현('-여서는 아니 된다') 제외
  q  발화 유형 판정(진술·질문·판단 유보): AI의 '질문' 표시 확인, 규칙 경로에서 의문 부호 없는 질문은 질문으로,
     보류·유보 발화('확인하고 알려 드리겠습니다')는 저장하지 않고 기다림
  g  AI 호출 전 사전 판단: 진술 종결이고 지금 질문의 규칙이 값을 읽었고 다른 칸·정정 단서가 없으면 AI를 부르지 않음
  n  말 해석기 지시문에서 칸을 번호가 아니라 이름으로 가리킴(형태소 분석기 없이도 켜짐)

형태소 분석기(kiwipiepy)를 불러오지 못하면 k·q·g는 꺼지고 예전 동작 그대로다(AI가 없을 때와 같은 원칙: 없다고 나빠지지 않게).
끄기: 환경 변수 DA_MORPH=0(모두), 또는 DA_MORPH=k,q처럼 켤 요소만 적는다(실측용).
즉시 정정·일시 일부 정정·장소 값 떼기·제척 부정 답은 형태소 분석 없이 꼴로 처리한다(shape.retract, engine_interp._dt_part_fix, late).
실측 기록: docs/eval/2026-12-25-v8-실측/
"""
from __future__ import annotations

import logging
import os
import re
import threading
from functools import lru_cache

_ENV = os.environ.get("DA_MORPH", "").replace(" ", "")
_OFF = _ENV.lower() in ("0", "off", "false", "no")
_ONLY = None if (not _ENV or _OFF or _ENV.lower() in ("1", "on", "all", "true")) else {x for x in _ENV.split(",") if x}
_NEEDS_KIWI = {"k", "q", "g"}

_KIWI = None
_FAILED = False
_LOCK = threading.Lock()
_log = logging.getLogger(__name__)


def _kiwi():
    """형태소 분석기(한 번만 연다). 불러오지 못하면 None."""
    global _KIWI, _FAILED  # noqa: PLW0603
    if _KIWI is None and not _FAILED:
        with _LOCK:
            if _KIWI is None and not _FAILED:
                try:
                    from kiwipiepy import Kiwi  # noqa: PLC0415
                    kw: dict = {}
                    # 실측(2026-12-26): max_rss 555.9→374.4MB(−181.5MB), 로딩+첫 분석 7.08→2.81s,
                    # 개발 세트 743문장 토큰열·morph 5종 판정 100.00% 일치. DA_MORPH_NO_MULTI=0으로 원래 사전 복원 가능.
                    if os.environ.get("DA_MORPH_NO_MULTI", "1").strip().lower() not in ("0", "false", "no", "off"):
                        kw["load_multi_dict"] = False
                    nw = os.environ.get("DA_MORPH_WORKERS", "").strip()
                    if nw.isdigit():
                        kw["num_workers"] = int(nw)
                    _KIWI = Kiwi(**kw)
                except Exception as e:  # noqa: BLE001
                    _FAILED = True
                    _log.warning("morph analyzer unavailable: %s", type(e).__name__)
    return _KIWI


def available() -> bool:
    return _kiwi() is not None


def on(f: str) -> bool:
    if _OFF or (_ONLY is not None and f not in _ONLY):
        return False
    return f not in _NEEDS_KIWI or available()


def prepare() -> None:
    """분석기와 분석 모델을 미리 올린다(첫 턴이 약 1.6초 기다리지 않게). 시작 직후 뒤 스레드에서 부른다."""
    if any(on(f) for f in _NEEDS_KIWI):
        toks("미리 올리기")


@lru_cache(maxsize=512)
def _tok(text: str) -> tuple:
    with _LOCK:  # 분석기 한 개를 여러 요청 스레드가 함께 쓴다
        return tuple(_KIWI.tokenize(text))


def toks(text: str):
    if _kiwi() is None:
        return ()
    return _tok(text or "")



_SENT = re.compile(r"(?<=[.!?…])\s+|\n+")


def last_sentence(text: str) -> str:
    parts = [p for p in _SENT.split((text or "").strip()) if p.strip()]
    return parts[-1].strip() if parts else ""


# ---- 발화 유형 판정 표(종결어미·선어말어미) ----
# 의문형으로만 쓰이는 종결 꼴
_Q_EF = {"나요", "ᆫ가", "ᆫ가요", "는가", "는가요", "은가", "은가요", "ᆯ까", "ᆯ까요", "을까", "을까요", "니", "냐", "느냐", "으냐",
         "ᆸ니까", "습니까", "나", "는지", "ᆫ지", "은지", "ᆯ지", "을지", "는지요", "ᆫ지요", "은지요", "ᆯ지요", "을지요", "ᆯ래", "ᆯ래요", "을래요"}
# 양쪽으로 쓰이는 종결 꼴(판단 유보)
_H_EF = {"는데요", "ᆫ데요", "은데요", "는데", "ᆫ데", "은데", "죠", "지요", "지", "ᆯ게요", "ᆯ게", "을게요", "을게", "ᆯ걸요", "거든요", "잖아요"}
# 진술로만 쓰이는 종결 꼴
_S_EF = {"음", "ᆷ", "습니다", "ᆸ니다", "다", "ᆫ다", "는다", "네요", "네", "군요", "구나", "더라고요", "더라구요", "대요", "래요", "답니다", "랍니다"}
_INDIRECT = {"는지", "ᆫ지", "은지", "ᆯ지", "을지"}
_ASK_PRED = {"궁금하", "알", "여쭈", "여쭙", "묻"}  # '-는지 궁금하다·알고 싶다·여쭤보다'


def utype(text: str) -> str:
    """'S'(진술) | 'Q'(질문) | 'H'(판단 유보). 마지막 문장의 종결 표현으로 정한다."""
    s = last_sentence(text)
    if not s:
        return "H"
    if s.rstrip().endswith("?"):
        return "Q"
    tk = [t for t in toks(s) if not t.tag.startswith("S") or t.tag in ("SN", "SL")]
    if len(tk) >= 2 and tk[-1].tag == "JX" and tk[-1].form == "요" and tk[-2].tag in ("EF", "EC"):
        tk = tk[:-1]  # 종결어미 뒤에 따로 나뉜 보조사 '요'('…인가 + 요'): 종결 꼴은 그 앞 어미다
    if not tk:
        return "H"
    last = tk[-1]
    forms = [t.form for t in tk]
    tags = [t.tag for t in tk]
    # 간접 의문 + 궁금하다·알고 싶다·여쭤보다: 묻는 서술어가 간접 의문절 뒤(안은 문장의 서술어)에 있을 때만
    # ('권리는 알렸는데 … 진술할지 모르겠답니다'의 '알리다'는 앞 마디의 서술어다). '알다'는 '알고 싶다' 꼴만('알 수 없다'는 모른다는 진술)
    ind = [i for i, t in enumerate(tk[:-1]) if t.tag in ("EC", "EF") and t.form in _INDIRECT]
    if ind:
        rest = tk[ind[-1] + 1:]
        for i, t in enumerate(rest):
            if t.tag not in ("VA", "VV", "VA-I", "VV-I", "XR", "NNG"):
                continue
            if t.form == "알":
                if any(x.form == "싶" for x in rest[i + 1:i + 3]):
                    return "Q"
            elif t.form in _ASK_PRED or t.form == "궁금":
                return "Q"
    if last.tag in ("EF", "EC"):
        f = last.form
        past = any(t.tag == "EP" and t.form in ("었", "았", "였", "엇", "앗") for t in tk[-4:])
        cop = any(t.tag in ("VCP", "VCN") for t in tk[-3:])
        seem = "같" in forms[-3:] and "것" in forms[-4:] or "거" in forms[-4:] and "같" in forms[-3:]
        if f in _Q_EF:
            return "Q"
        if any(t.tag in ("EC",) and t.form in _INDIRECT for t in tk[:-1]):
            return "H"  # '-는지 모르겠어요': 미상 진술과 꼴이 같다
        if seem:
            return "H"
        if f in _H_EF:
            return "H"
        if f in _S_EF:
            return "S"
        if f in ("어요", "아요", "여요", "에요", "예요", "어", "아", "야", "이야", "요"):
            if past or cop:
                return "S"
            if tags[-2:-1] and tags[-2] in ("VA", "VA-I") and forms[-2] in ("없", "있", "아니", "같", "맞"):
                return "S"  # '없어요·있어요·맞아요'
            return "H"  # 현재형 '해요/돼요': 답일 수도 물음일 수도
        return "H"
    if last.tag.startswith("N") or last.tag in ("SN", "XSN", "JX", "NR", "SL", "ETN"):
        return "S"  # 명사·수로 끝난 말('15시', '인사과요')
    if last.tag.startswith("J"):
        return "H"
    return "H"


# ---- 절 단위 분리 ----
_SPLIT_EC = {"고", "며", "으며", "는데", "ᆫ데", "은데", "지만", "고요", "구요"}


# 금지 표현('…하여서는 아니 된다'): 규범 문장이다 — 절 분리·정정 판정에서 뺀다
PROHIBIT = re.compile(r"(?:여서는|어서는|아서는|해서는|면)\s*(?:아니|안)\s*(?:된다|됩니다|되며|되고|됨)")


def clause_cuts(sent: str) -> list[int]:
    """문장에서 연결어미 '-고·-며·-는데·-지만' 바로 뒤의 글자 위치(그 뒤에 말이 더 있을 때만). 인용 구간은 자르지 않는다.
    분석기가 '2시고·5명이고'의 '고'를 다른 품사로 읽는 일이 있어, 체언 뒤 어절 끝의 '(이)고'와 '-는 데'도 연결어미로 본다."""
    out: list[int] = []
    if PROHIBIT.search(sent):
        return out
    spans = [(m.start(), m.end()) for m in re.finditer(r"[‘'\"“][^’'\"”]*[’'\"”]", sent)]
    tk = list(toks(sent))
    body = sent.rstrip()
    for i, t in enumerate(tk):
        end = t.start + t.len
        prev = tk[i - 1] if i else None
        glued = prev is not None and prev.start + prev.len == t.start  # 앞 형태소와 붙어 있다(같은 어절)
        at_word_end = end >= len(sent) or sent[end] in " \t,"
        hit = t.tag == "EC" and t.form in _SPLIT_EC
        if not hit and t.form == "고" and glued and at_word_end and prev is not None and (
                prev.tag.startswith("N") or prev.tag == "SN" or prev.form == "이"):
            hit = True
        if not hit and t.form == "데" and t.tag == "NNB" and glued and at_word_end and prev is not None and prev.tag == "ETM":
            hit = True
        if not hit:
            continue
        if end >= len(body) - 1 or any(a <= t.start < b for a, b in spans):
            continue
        if i + 1 < len(tk) and tk[i + 1].tag == "VX":
            continue  # '-고 싶다·-고 있다'의 '-고'는 보조 용언을 잇는 꼴이지 마디의 경계가 아니다
        while end < len(sent) and sent[end] not in " \t":  # 낱말 끝까지('…이고요,' → 쉼표 뒤)
            end += 1
        if sent[end:].strip():
            out.append(end)
    return sorted(set(out))


def lead_clause(sent: str) -> bool:
    """묻는 마디 앞에 제 서술을 가진 다른 마디가 있는가('피해자가 일병인데 진술권이 있는지 궁금해요').
    'A 말고 B'의 '말고'는 '대신'이라는 뜻의 이음이지 서술 마디가 아니다."""
    if not clause_cuts(sent):
        return False
    tk = list(toks(sent))
    for c in clause_cuts(sent):
        before = [t for t in tk if t.start + t.len <= c]
        stem = next((t for t in reversed(before) if t.tag[:2] in ("VV", "VA", "VX", "VC") or t.tag.startswith("N")), None)
        if stem is not None and not (stem.form == "말" and stem.tag[:2] in ("VV", "VX")):
            return True
    return False


def split_clauses(sent: str) -> list[str]:
    cuts = clause_cuts(sent)
    if not cuts:
        return [sent]
    out, prev = [], 0
    for c in cuts:
        piece = sent[prev:c].strip()
        if piece:
            out.append(piece)
        prev = c
    tail = sent[prev:].strip()
    if tail:
        out.append(tail)
    return out


_PAST_EP = {"었", "았", "였", "엇", "앗"}
_DOUBT = re.compile(r"확신이?\s*(?:없|안\s*서|서지\s*않)|자신이?\s*없|헷갈리|헛갈리|궁금|의문이|애매하")


def question_form(text: str) -> bool:
    """의문 표현이 있는가: 의문 종결(유형 Q)이거나 간접 의문절('-는지·-ㄹ지')이 있다.
    간접 의문절 뒤가 지난 일 서술이면('어느 조항으로 할지 … 아직 못 정했어요') 제 사정을 말한 것이지 프로그램에 묻는 말이 아니다."""
    if utype(text) == "Q":
        return True
    s = last_sentence(text)
    tk = list(toks(s))
    if any(t.tag.startswith("V") and t.form in ("모르", "몰르") for t in tk):
        return False  # '-는지 모른다'는 미상 진술과 꼴이 같다: 질문으로 확정하지 않는다
    at = [i for i, t in enumerate(tk) if t.tag in ("EC", "EF") and t.form in _INDIRECT]
    if not at:
        return False
    if any(t.tag == "EP" and t.form in _PAST_EP for t in tk[at[-1] + 1:]) and not _DOUBT.search(s):
        return False
    return True


# ---- 규칙 경로의 비응답 판정 ----


def asks(text: str) -> bool:
    """의문 부호 없는 질문(규칙 경로용): 의문 종결(유형 Q)이거나, 간접 의문절('-는지·-ㄹ지')에 의심을 말하는 서술어가 붙었다
    ('…가 맞는지 확신이 없네'). '-는지 모른다'는 미상 진술과 꼴이 같아 뺀다."""
    s = last_sentence(text)
    if not s:
        return False
    if utype(s) == "Q":
        return True
    tk = list(toks(s))
    if any(t.tag.startswith("V") and t.form in ("모르", "몰르") for t in tk):
        return False
    return any(t.tag in ("EC", "EF") and t.form in _INDIRECT for t in tk) and bool(_DOUBT.search(s))


_TELL = re.compile(r"(?:알려\s*[드주줄]|말씀\s*드|답변?\s*드|답(?:변)?[하할]|연락\s*드|다시\s*말)\S*\s*[.!~…]*$")
_PROMISE_EF = {"ᆯ게요", "ᆯ게", "을게요", "을게", "ᆯ께요", "을께요"}


def defers(text: str) -> bool:
    """보류·유보 발화: 나중에 알려 주겠다는 약속으로 끝난 문장('확인하고 알려 드리겠습니다', '일정표 보고 알려 드릴게요').
    알리는 상대가 프로그램이 아닌 말('인사과로 알려 드리겠습니다' — 받는 곳이 있음)은 답이다."""
    s = last_sentence(text)
    if not s or not _TELL.search(s):
        return False
    tk = [t for t in toks(s) if not t.tag.startswith("S")]
    if not tk:
        return False
    promise = (tk[-1].tag == "EF" and tk[-1].form in _PROMISE_EF) or any(t.tag == "EP" and t.form == "겠" for t in tk[-4:])
    to_whom = any(t.tag == "JKB" and t.form in ("로", "으로", "에게", "께", "한테") for t in tk)
    if not promise or to_whom:
        return False
    cuts = clause_cuts(s)
    if cuts:
        # 앞 마디가 값을 말한 서술('2026-12이고 …')이거나 뒤 마디가 제 주제어를 가졌으면('… 통보는 내일 알려 드릴게요')
        # 미룬 것은 그 주제뿐이다 — 말 전체를 보류로 보지 않는다(앞 마디의 답을 버리지 않는다)
        raw = list(toks(s))
        if any(t.tag == "JX" and t.form in ("은", "는", "ᆫ") and t.start >= cuts[0] for t in raw):
            return False
        for i, t in enumerate(raw):
            if t.start + t.len > cuts[0]:
                break
            nxt = raw[i + 1] if i + 1 < len(raw) else None
            if nxt is not None and nxt.start + nxt.len <= cuts[0] and nxt.form in ("고", "며", "고요", "구요") and (
                    t.tag == "VCP" or t.tag.startswith("N") or t.tag == "SN"):
                return False
    return True
