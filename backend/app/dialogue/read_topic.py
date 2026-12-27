"""다른 질문·다른 일을 가리킨 말 읽기: 주제어로 가리킨 문장, 'N번째 일은 …', 조각을 그 자리의 규칙으로 읽어 넣을 값으로 만들기."""
from __future__ import annotations

import copy as _copy
import re

from ..domain import ranks as _ranks
from ..services.evidence import _valid_candidate
from . import intent as I, interpret as R, morph as MO, place as P, questions as QS
from .engine_base import Extractor
from .questions.step2 import _duty_statement
from .engine_public import _label_items
from .engine_read import _HEAD_JOSA, _STEM_JOSA, _question_words
from .read_base import _CORRECTS, _WORD2, _ap, _nth
from .engine_text import _bare, _it
from .engine_slots import _CHANGE_REQ, _SERVICE_NO
from .targets import _FIX_CUE
from .questions.step2 import _duty_read
from .read_common import _TOPIC, _cued, _place_label, _reads_nothing, _word_occurs
from .read_fix import _fix_items
from .fix_resolve import _prev_items
from . import cells
from . import late_when
from . import targets

_ACT_WORD_KEYS = ("title", "content", "specific", "location")  # 그 일을 가리킬 때 쓰는 낱말이 적힌 칸


_TOPIC_AHEAD = 8  # 이 단계에서 곧 물을 질문 가운데 살펴볼 수
# 뜻이 가벼운 중심어: 앞 낱말이 실제로 가리키는 것이다('확인서 항목은', '확인서 쪽 먼저' → '확인서')
_LIGHT_HEAD = {"항목", "쪽", "부분", "내용", "관련", "사항", "건", "것", "거"}
# 관형사(지시·순서)와 의존 명사 '건'(…한 일): 닫힌 품사라 목록으로 둔다('이 건 징계건명은', '이번 건 자료는')
_DETERMINER = {"이", "그", "저", "이번", "그번", "해당", "본", "위", "각", "건", "이건", "그건"}


def _fact_words(case: dict) -> set[str]:
    """이 사건 행위 기록에 나온 낱말(조사 뗌, 두 글자 이상) — '이 위병소 건 …'의 '위병소'처럼 사건을 가리키는 꾸밈말."""
    out: set[str] = set()
    for a in case.get("acts") or []:
        for k in _ACT_WORD_KEYS:
            v = cells.val(a["fields"], k)
            if isinstance(v, str):
                out |= {_HEAD_JOSA.sub("", _STEM_JOSA.sub("", w)) for w in _WORD2.findall(v)}
    return out


def _np_mods(mods: list[str], words: set[str], qwords: set[str], facts: set[str] | frozenset = frozenset()) -> bool:
    """주제어 중심어 앞 낱말들이 명사구의 꾸밈말인가: 그 질문의 이름표·질문 글 낱말(조사 뗌), 관형사·의존 명사('이 건'),
    이 사건 행위 기록의 낱말('위병소'), 끝 글자 받침이 ㄴ·ㄹ인 관형형('넣을', '들어갈', '정리한' — 받침이 ㄴ·ㄹ인 명사 '진술'도
    꾸밈말로 쓰일 수 있다). 조사 '로·를' 따위로 끝나거나 이음 어미('하고')로 끝난 낱말은 뒤에 서술어가 오는 절이므로 꾸밈말이 아니다."""
    for t in mods:
        stem = _HEAD_JOSA.sub("", _STEM_JOSA.sub("", t))
        if t in _DETERMINER or stem in qwords or (len(t) >= 2 and t in facts) or any(_same_head(stem, w) for w in words):
            continue
        last = t[-1]
        if "가" <= last <= "힣" and (ord(last) - 0xAC00) % 28 in (4, 8) and len(t) >= 2:  # 받침 ㄴ(4)·ㄹ(8)
            continue
        return False
    return True


def _same_head(a: str, b: str) -> bool:
    """같은 것을 가리키는 낱말인가: 같거나, 한쪽이 다른 쪽으로 끝난다(우리말 합성어는 뒤 낱말이 중심 — '징계위원회'와 '위원회')."""
    return a == b or a.endswith(b) or b.endswith(a)


def _ahead_questions(case: dict, step: int, st: dict, cur: cells.Question) -> list:
    """곧 물을 질문: (질문, 칸 경로, 칸 이름, 이름 낱말, 질문 글 낱말)."""
    ahead = []
    for nq in targets.upcoming(case, step, st, cur, _TOPIC_AHEAD):
        try:
            paths = [i["path"] for i in targets.slot_items(nq, case, st)[0]]
        except Exception:  # noqa: BLE001
            continue
        labs = QS.labels(nq, case, st)
        words = {w for lab in labs for w in _WORD2.findall(lab)}
        # 질문 글(묻는 문장)의 낱말: 칸 이름표에 없는 말로 가리킨 경우('증거요지에는 …' — 질문이 '증거요지에 포함할 핵심 자료')
        qwords = _question_words(nq.text)
        if words:
            ahead.append((nq, paths, labs, words, qwords))
    return ahead


def _named_by_topic(case: dict, st: dict, cur: cells.Question, x: str, ahead: list, by_text: bool) -> list:
    """문장 첫머리 주제어가 가리킨 곧 물을 질문. by_text: 칸 이름표에 없으면 질문 글의 낱말로도 찾는다."""
    m = _TOPIC.match(x)
    mine = QS.labels(cur, case, st)
    own = cur.text + " " + " ".join(mine)
    mine_words = {w for lab in mine for w in _WORD2.findall(lab)}
    # 뒤따르는 말에 지금 칸 이름의 낱말이 있으면 지금 질문의 답도 섞인 문장이다: 나누지 않는다.
    # 단, 지금 질문의 규칙이 그 말에서 아무것도 읽지 못하면 낱말이 다른 낱말 속에 든 것뿐이다('진술 의사'의 '진술'과 '진술서', 2026-12-07)
    if not m or (any(_word_occurs(w, m.group("rest")) for w in mine_words) and not _reads_nothing(case, st, cur, m.group("rest"))):
        return []
    toks = m.group("topic").split()
    # 주제어는 중심어(마지막 낱말)로 견준다: 우리말 명사구는 뒤가 중심이고 앞은 꾸밈말이다
    # ('증거요지에 넣을 자료는', '핵심 자료로는' → '자료', 2026-12-07). 중심어에 붙은 조사('…로는'의 '로')는 떼고 본다.
    # 중심어 앞 낱말은 그 명사구의 꾸밈말이어야 한다: 이름표·질문 낱말이거나 관형형('넣을', '정리한').
    # '인사과로 통보하고 명령은'처럼 절을 이루는 말이 앞에 있으면 주제어가 아니다(2026-12-07).
    if len(toks) >= 2 and _HEAD_JOSA.sub("", toks[-1]) in _LIGHT_HEAD:
        toks = toks[:-1]
    head = _HEAD_JOSA.sub("", _STEM_JOSA.sub("", toks[-1])) if toks else ""
    if not head or not any(t not in own for t in toks):
        return []
    facts = _fact_words(case)
    pick = lambda keys: [(nq, paths, labs) for nq, paths, labs, words, qwords in ahead  # noqa: E731
                         if any(_same_head(head, w) for w in (words if keys else qwords)) and _np_mods(toks[:-1], words, qwords, facts)]
    named = pick(True)
    if not named and by_text:  # '건명은' — 질문이 '이 일의 징계건명을 정해 볼게요'
        named = pick(False)
    return named


def _next_part(x: str, quote: str, named: tuple) -> tuple:
    """(문장, 곧 물을 질문으로 보낼 조각)."""
    nq, paths, labs = named
    return x.strip(), R.Part("0", quote, targets.Target(0, "next", _place_label(paths) or (labs[0] if labs else ""), nq.slot, "", nq.act_id, nq.text))


def _narrow(named: list, cur: cells.Question) -> list:
    """가리킨 질문이 여럿이면 앞 질문·지금 묻는 일의 질문으로 좁힌다."""
    if len(named) > 1:  # 갈림길 너머 질문('서면경고(경고장) 건의')과 그 앞 질문('건의')을 함께 가리키면 앞 질문 — 너머 질문은 앞 질문을 답해야 묻는다
        named = [n for n in named if getattr(n[0], "cond", None) is None] or named
    if len(named) > 1 and len({nq.slot for nq, _p, _l in named}) == 1:
        # 같은 질문이 일마다 있으면(일이 둘인 사건의 징계건명) 지금 묻는 일의 것만 — 다른 일의 질문은 고르지 않는다
        named = [n for n in named if n[0].act_id and n[0].act_id == cur.act_id] or named
    return named


def _topic_parts(case: dict, step: int, st: dict, cur: cells.Question, ftext: str, _allow_ec: bool = True) -> "list[tuple[str, R.Part | None]]":
    """문장마다 (문장, 주제어가 가리킨 곧 물을 질문의 조각 | None). 가리킨 문장이 하나도 없으면 빈 목록."""
    if QS.of(cur.slot).free or cur.slot == "done" or not ftext:
        return []
    born: list[int] = []
    sents = _topic_clauses(ftext, born if _allow_ec else None)
    if not born and not any(_TOPIC.match(x) or (k and _REASON_SENT.search(x)) for k, x in enumerate(sents)):
        return []
    ahead = _ahead_questions(case, step, st, cur)
    if not ahead:
        return []
    out: list = []
    for k, x in enumerate(sents):
        named = _named_by_topic(case, st, cur, x, ahead, by_text=k not in born)  # 연결어미에서 나눈 마디는 이름표로만
        m = _TOPIC.match(x)
        shaped = False
        if not named and k in born and m is None:
            named = _shape_named(case, step, cur, x, ahead)  # v8 4.1 나: 표지어가 없으면 값의 형태와 미입력 항목으로
            shaped = bool(named)
        if not named and k in born:
            # v8 적용 범위 축소: 연결어미에서 나눈 마디가 다른 질문을 가리키지 않으면 그 나눔은 쓰지 않는다(쉼표·문장 나눔만으로 다시 읽음)
            return _topic_parts(case, step, st, cur, ftext, _allow_ec=False)
        if not named and k and _REASON_SENT.search(x):
            # 주제어로 가리킨 질문이 없고 이유로 끝맺은 뒤 문장('…화해했고 선도를 원하고 있어서요'):
            # 칸 이름에 '사유·이유'가 든 곧 물을 질문이 하나면 그 질문의 답(문장 전체)
            named = [(nq, paths, labs) for nq, paths, labs, words, _qw in ahead if words & _REASON_WORDS]
            out.append(_next_part(x, x.strip(), named[0]) if len(named) == 1 else (x.strip(), None))
            continue
        named = _narrow(named, cur)
        if k in born and (len(named) != 1 or (out and out[-1][1] is not None and out[-1][1].target is not None
                                              and out[-1][1].target.key == named[0][0].slot)):
            # 가리킨 질문이 하나가 아니거나 앞 마디와 같은 질문이면(한 질문의 두 칸을 이어 말함) 연결어미 나눔을 쓰지 않는다
            return _topic_parts(case, step, st, cur, ftext, _allow_ec=False)
        if len(named) == 1:  # 가리킨 질문이 하나일 때만(둘 이상이면 짐작하지 않는다)
            quote = x.strip() if shaped or m is None else m.group("rest").strip()
            if MO.on("k") and k:
                quote = _inherit_day(quote, " ".join(sents[:k]))
            out.append(_next_part(x, quote, named[0]))
        else:
            out.append((x.strip(), None))
    return out if any(p for _x, p in out) else []


def _shape_named(case: dict, step: int, cur: cells.Question, clause: str, ahead: list) -> list:
    """v8 4.1 나: 주제어 없는 절을 값의 형태(일시 / 그 칸다운 모양)와 이 단계의 미입력 항목으로 견줘 곧 물을 질문 하나를 고른다.
    지금 질문도 같은 형태를 받으면 고르지 않는다(지금 답의 일부). 여럿이면 그 칸 이름표에만 있는 낱말이 절에 있는 것, 그래도 여럿이면 고르지 않는다."""
    c = _bare(clause)
    mine = [k for k in P.asked(cur.slot) if k in P.FIELDS]
    dt = P.has_dt(c)
    if dt and any(P._vtype(k) != "text" for k in mine):  # noqa: SLF001
        return []
    hits = []
    for nq, paths, labs, _words, _qw in ahead:
        keys = [k for k in P.asked(nq.slot) if k in P.FIELDS and not P._known(case, k)]  # noqa: SLF001
        if dt:
            ok = [k for k in keys if P._vtype(k) != "text"]  # noqa: SLF001
        else:
            ok = [k for k in keys if P.shape(k, c) and not any(P.shape(m_, c) for m_ in mine)]
        if ok:
            hits.append(((nq, paths, labs), ok))
    if len(hits) > 1:
        hits = [h for h in hits if any(P.cue(k, c, step) for k in h[1])]
    return [hits[0][0]] if len(hits) == 1 else []


def _inherit_day(quote: str, before: str) -> str:
    """v8 4.1 나: '같은 날·그날'은 앞 절의 날짜를 이어받는다(이 절에 날짜가 없고 앞 절에 날짜가 하나 있을 때)."""
    if not P._SAME_DAY.search(quote) or late_when.dt_parts(P._SAME_DAY.sub(" ", quote))["md"]:  # noqa: SLF001
        return quote
    d = late_when.dt_parts(before)
    if not d["md"]:
        return quote
    mm, dd = d["md"].split("-")
    day = (f"{d['y']}년 " if d["y"] else "") + f"{int(mm)}월 {int(dd)}일"
    return P._SAME_DAY.sub(day, quote, count=1)  # noqa: SLF001


_REASON_SENT = re.compile(r"(?:[아어여]서|해서|라서|이라서|니까|으니까)(?:요|예요|이에요|입니다)?\s*[.!]?\s*$|때문(?:입니다|이에요|이고요|이죠|이야|에요)\s*[.!]?\s*$")
_REASON_WORDS = {"사유", "이유"}


def _topic_clauses(text: str, born: "list[int] | None" = None) -> list[str]:
    """문장으로 나누고, 문장 안에서는 쉼표 뒤 마디가 주제어로 시작할 때만 나눈다
    ('의무 근거는 1번으로 하고요, 징계건명도 …' → 두 마디). 목록의 쉼표('진술서, 진료기록')는 나누지 않는다."""
    out: list[str] = []
    for sent in I._SENT.split((text or "").strip()):  # noqa: SLF001
        if not sent.strip():
            continue
        cur = ""
        pieces = [(piece, False) for piece in re.split(r"(?<=,)\s+", sent)]
        if MO.on("k") and born is not None:  # v8: 연결어미('-고·-며·-는데') 뒤에서도 마디를 나눈다(형태소 분석)
            pieces = [(c, bool(j)) for piece, _b in pieces for j, c in enumerate(MO.split_clauses(piece))]
        for piece, by_ec in pieces:
            if cur and (_TOPIC.match(piece) or by_ec):  # v8: 연결어미 뒤 마디는 주제어가 없어도 나눠 본다(값의 형태로 배정, 안 되면 되돌림)
                out.append(cur.strip())
                if by_ec:
                    born.append(len(out))  # 연결어미에서 나뉜 마디의 순번
                cur = piece
            else:
                cur = f"{cur} {piece}" if cur else piece
        if cur.strip():
            out.append(cur.strip())
    return out


# ---- 일을 가리키는 말(2026-12-07): 일이 둘 이상인 사건에서 '두 번째 (도박) 건은 …', '도박 건부터 말하면 …' ----
_NTH_ACT = re.compile(r"(?<![가-힣0-9])(첫|둘|두|셋|세|넷|네|다섯|[1-9])\s*(?:번\s*)?째(?P<tail>[가-힣]*)")
_NTH_NUM = {"첫": 1, "1": 1, "둘": 2, "두": 2, "2": 2, "셋": 3, "세": 3, "3": 3, "넷": 4, "네": 4, "4": 4, "다섯": 5, "5": 5}
# 일을 가리키는 말 뒤의 풀이 괄호('두 번째 일(도박) …', '두 번째 건(온라인 도박)은')는 건너뛴다(2026-12-09)
_GEON = re.compile(r"^(?:건|일|행위)(?:\([^()]*\))?(?:은|는|도|이|을|를|만|부터|의|에|에서|으로|로|이요|요)?[,.]?$")


def _act_words(case: dict) -> dict[int, set[str]]:
    """일마다 그 일에만 나오는 낱말(행위 기록, 조사 뗌) — '도박 건', '위병소 건'처럼 일을 가리킬 때 쓰는 말."""
    per: dict[int, set[str]] = {}
    for a in case.get("acts") or []:
        ws: set[str] = set()
        for k in _ACT_WORD_KEYS:
            v = cells.val(a["fields"], k)
            if isinstance(v, str):
                ws |= {_HEAD_JOSA.sub("", _STEM_JOSA.sub("", w)) for w in _WORD2.findall(v)}
        per[a["position"]] = ws
    return {p: ws - set().union(*(o for q, o in per.items() if q != p)) for p, ws in per.items()}


def _act_mentions(case: dict, text: str) -> list[tuple[int, int]]:
    """말 속에서 일을 가리키는 곳(글자 위치, 일 번호). 서수는 뒤에 '건·일'이나 그 일의 낱말이 오거나, 서수가 둘 이상
    나란히 나올 때('첫 번째는 1번, 두 번째 …')만 일로 본다 — '두 번째 걸로'는 추천 목록의 번호다."""
    positions = {a["position"] for a in case.get("acts") or []}
    words = _act_words(case)
    # 풀이 괄호는 같은 길이의 빈칸으로 가리고 본다(글자 위치는 그대로): '두 번째 건(온라인 도박)은'의 '건'·'은'이 이어지게
    text = re.sub(r"\([^()]*\)", lambda g: " " * len(g.group()), text)
    toks = [(m.start(), m.group()) for m in re.finditer(r"\S+", text)]
    nth = list(_NTH_ACT.finditer(text))
    out: list[tuple[int, int]] = []
    for m in nth:
        n = _NTH_NUM.get(m.group(1))
        if n not in positions:
            continue
        after = [t for st_, t in toks if st_ >= m.end()][:3]
        tail = m.group("tail")
        joined = [tail] + after if tail else after
        near = any(_GEON.match(t) for t in joined[:3]) or any(
            _HEAD_JOSA.sub("", _STEM_JOSA.sub("", t)) in ws for t in joined[:3] for ws in words.values())
        contrast = tail[:1] in ("는", "은", "도") and len(nth) >= 2
        if near or contrast:
            out.append((m.start(), n))
    for i, (st_, t) in enumerate(toks):
        stem = _HEAD_JOSA.sub("", _STEM_JOSA.sub("", t))
        for n, ws in words.items():
            if stem in ws and any(_GEON.match(x) for _s, x in toks[i + 1:i + 3]):
                out.append((st_, n))
    out.sort()
    merged: list[tuple[int, int]] = []
    for st_, n in out:  # 같은 일을 잇달아 가리키면('두 번째 도박 건') 한 번으로
        if merged and merged[-1][1] == n:
            continue
        merged.append((st_, n))
    return merged


def _act_parts(case: dict, step: int, st: dict, cur: cells.Question, ftext: str) -> "list[tuple[str, R.Part | None, bool]] | None":
    """일이 둘 이상인 사건에서 지금 질문(어느 한 일에 대한 질문)의 답에 다른 일을 가리킨 마디가 있으면
    (마디, 그 일의 같은 질문 조각 | None, 다른 일인가). 다른 일을 가리킨 마디가 없으면 None.
    다른 일의 같은 질문이 곧 물을 질문에 없으면 조각은 None이고 그 마디는 넣지 않는다(지금 일에 넣지 않는다)."""
    acts = case.get("acts") or []
    if len(acts) < 2 or not cur.act_id or QS.of(cur.slot).free or not ftext:
        return None
    by_pos = {a["position"]: a["id"] for a in acts}
    ms = _act_mentions(case, ftext)
    if not any(by_pos.get(n) != cur.act_id for _s, n in ms):
        return None
    segs: list[tuple[int | None, str]] = []
    start, who = 0, None
    for at, n in ms:
        if at > start:
            segs.append((who, ftext[start:at]))
        start, who = at, n
    segs.append((who, ftext[start:]))
    ups = targets.upcoming(case, step, st, cur, _TOPIC_AHEAD)
    out: list = []
    for n, seg in segs:
        seg = seg.strip()
        if not seg:
            continue
        aid = by_pos.get(n) if n is not None else cur.act_id
        if aid == cur.act_id:
            out.append((seg, None, False))
            continue
        nq = next((q for q in ups if q.slot == cur.slot and q.act_id == aid), None)
        part = None
        if nq is not None:
            try:
                paths = [i["path"] for i in targets.slot_items(nq, case, st)[0]]
            except Exception:  # noqa: BLE001
                paths = []
            labs = QS.labels(nq, case, st)
            part = R.Part("0", seg, targets.Target(0, "next", _place_label(paths) or (labs[0] if labs else ""), nq.slot, "", nq.act_id, nq.text))
        out.append((seg, part, True))
    return out


def _cond_holds(case: dict, st: dict, cur: cells.Question, text: str, cond: tuple) -> bool:
    """갈림길 너머 질문(어떤 칸이 어떤 값일 때만 묻는 질문)을 받아도 되는가. 조건마다:
    그 칸이 이미 정해졌으면 그 값일 때만 / 이 말에서 지금 질문의 규칙이 그 칸을 읽으면 그 값일 때만 /
    정해지지 않았으면 그 칸이 지금 질문의 칸일 때만(지금 갈림길 질문을 미루고 뒤 질문에 먼저 답한 말: '건의는 잠시만요. 확인서 쪽은 …').
    갈림길이 아직 묻지 않은 앞 질문에 있으면 받지 않는다('달라진 점' 질문에서 '이유는 …'을 불요구 사유로 넣지 않음)."""
    its = None
    own = None
    for path, values in cond:
        parts = path.strip("/").split("/")
        now = cells.val(case["subject" if parts[0] == "subject" else "case_fields"], parts[1]) if len(parts) == 2 else None
        if now is not None:
            if now not in values:
                return False
            continue
        if its is None:
            try:
                its = QS.answer(cur.slot, cur, case, text, _copy.deepcopy(st), lambda *_a, **_k: [])[0] if text.strip() else []
            except Exception:  # noqa: BLE001
                its = []
        said = [i.get("value") for i in its if i["path"] == path and i.get("value") not in (None, "")]
        if said:
            if not all(v in values for v in said):
                return False
            continue
        if own is None:
            try:
                own = {i["path"] for i in targets.slot_items(cur, case, st)[0]}
            except Exception:  # noqa: BLE001
                own = set()
        if path not in own:
            return False
    return True


def _topic_reading(case: dict, step: int, st: dict, cur: cells.Question, ftext: str) -> "R.Reading | None":
    """주제어 규칙의 표시를 말 해석기의 읽기(Reading)와 같은 모양으로: 가리킨 문장은 '곧 물을 질문', 나머지는 '지금 질문'."""
    pairs = _topic_parts(case, step, st, cur, ftext)
    if not pairs:
        return None
    now = targets.Target(0, "now", targets.first_sentence(cur.text), cur.slot, "", cur.act_id, cur.text)
    return R.Reading([p or R.Part("0", x, now) for x, p in pairs], [])


class _Loose(Exception):
    """이 조각은 넣을 근거가 없다(버린 조각으로 센다)."""


def _next_items(db, case: dict, st: dict, t: "R.Target", quote: str, own: str, said: str, extractor: Extractor, cued: bool) -> tuple[list[dict], str]:
    """곧 물을 질문으로 간 조각을 그 질문의 읽기로 읽는다. 돌려줌: (항목, 알림에 쓸 칸 이름)."""
    st2 = _copy.deepcopy(st)
    q2 = cells.Question(t.key, t.text, None, t.act_id)
    part = quote
    try:
        v = None
        if t.key == "duty" and t.act_id:
            # 의무 조항은 지금 질문일 때와 같은 차례로 읽는다(번호·조문 번호로 고름, 문장을 그대로 적지 않음, 2026-12-07 감사).
            # 일을 가리킨 주제어('두 번째 도박 건은')는 떼고 읽는다('두'를 2번으로 읽지 않게)
            tm = _TOPIC.match(part)
            part = tm.group("rest") if tm and _nth(tm.group("topic")) else part
            v = _duty_read(db, case, t.act_id, part)
            if not v and not _duty_statement(part):
                raise _Loose
        its, cands, fol, fl = ([_it(_ap(t.act_id, "duty_basis"), v)], [], None, []) if v else QS.answer(t.key, q2, case, part, st2, extractor)
    except Exception as e:  # noqa: BLE001 — 미리 읽기는 실패해도 대화를 막지 않는다
        raise _Loose from e
    if cands:  # 그 질문이 추출 후보로 읽는 칸(통보 등): 원문 근거가 확인된 후보만
        have = {i["path"] for i in its}
        its = its + [_it(c.path, c.value) for c in cands if c.path not in have and _valid_candidate(quote, c)]
    if QS.of(t.key).late:
        its, bad = P.drop_misfits(its, False, quote)
        its = [] if bad else its
    if not its or fol or st2.get("pending") != st.get("pending") or st2.get("after") != st.get("after"):
        raise _Loose
    if not cued and not _cued(QS.labels(q2, case, st), said, own):  # 주제어 규칙은 주제어가 곧 단서(cued)
        raise _Loose
    st["flags"] = sorted(set(st.get("flags", [])) | set(fl))
    return its, _place_label([i["path"] for i in its]) or t.label  # 알림에는 질문 글이 아니라 넣은 칸의 이름을 쓴다


def _label_part(case: dict, st: dict, cur: cells.Question, t: "R.Target", quote: str, own: str, said: str) -> list[dict]:
    """항목 이름으로 받는 칸(소속·계급·군번 등)으로 간 조각."""
    if not (_cued([t.label], said, own) or (t.label == "군번" and _SERVICE_NO.search(quote))
            or (t.label == "계급" and _ranks.canonical(quote.strip()) in _ranks.ALL)):
        raise _Loose
    its, fol, _s = _label_items(case, cur, said, t.label, quote, _copy.deepcopy(st))
    return [] if fol else its


def _prev_part(db, case: dict, st: dict, p, parts: list, said: str) -> list[dict]:
    """앞 답 고치기로 간 조각: 고쳐 말하는 표지가 말에 있고, 같은 조각을 다른 자리에도 배정하지 않았을 때만(AI 표시를 꼴로 확인)."""
    dup = any(o is not p and o.quote == p.quote for o in parts)
    cue = _FIX_CUE.search(_bare(said)) or _CHANGE_REQ.search(_bare(said))
    its = [] if dup or not cue else _prev_items(db, case, st, p.target, p.quote)
    if not its:
        raise _Loose
    return its


def _part_items(db, case: dict, step: int, st: dict, cur: cells.Question, p, parts: list, own: str, said: str, extractor: Extractor, cued: bool) -> tuple[list[dict], str]:
    """조각 하나를 그 자리의 갈래(곧 물을 질문·항목 이름·앞 답·이미 입력된 값)에 맞게 읽는다. 근거가 없으면 _Loose."""
    t = p.target
    if t.kind == "next":
        return _next_items(db, case, st, t, p.quote, own, said, extractor, cued)
    if t.kind == "label":
        return _label_part(case, st, cur, t, p.quote, own, said), t.label
    if t.kind == "prev":
        return _prev_part(db, case, st, p, parts, said), t.label
    if t.kind == "filled":
        if not (_CORRECTS.search(said) and _cued([t.label], said, own)):
            raise _Loose
        return _fix_items(case, step, st, t, p.quote, extractor), t.label
    return [], t.label


def _extra_items(db, case: dict, step: int, st: dict, cur: cells.Question, parts: list, said: str, extractor: Extractor,
                 cued: bool = False):
    """말 해석기가 지금 질문 밖의 자리로 고른 조각을 반영할 항목으로 만든다. 판정·검증은 코드가 한다.
    - 이 단계의 다른 빈 칸(open): 원문·날짜 재해석·모양 검사(place.verify) + 근거 검사(place.sift)
    - 곧 물을 질문(next): 그 질문의 읽기(questions.answer)로 읽는다. 다 읽히지 않으면 넣지 않는다(곧 묻는다)
    - 항목 이름으로 받는 칸(label)·이미 입력된 값(filled): 말에 그 이름표 낱말이 있어야 하고, 고칠 때는 고쳐 말하는 표지도 있어야 한다
    cued: 주제어 규칙이 가리킨 조각 — 주제어가 곧 그 질문을 가리킨 단서라 이름표 낱말 검사(_cued)를 다시 하지 않는다.
    반환: (항목, 알림에 쓸 (자리 이름, 구절), 근거가 없어 되물을 배정 | None, 근거가 없어 버린 조각 수)"""
    items: list[dict] = []
    placed: list[tuple[str, str]] = []
    held = None
    loose = 0
    own = cur.text + " " + " ".join(QS.labels(cur, case, st))
    opens = [p for p in parts if p.target.kind == "open"]
    if opens:
        pl = P.verify({"values": [{"field": p.target.label, "quote": p.quote} for p in opens]}, said, [p.target.key for p in opens])
        keep, held0 = P.sift(pl, said, step, P.asked(cur.slot))
        items += [_it(f"/case/{k}", v) for k, v in keep.items]
        placed += list(keep.placed)
        held = held0 if held0.items else None
        loose += len(opens) - len(keep.placed) - len(held0.placed)  # 검증(날짜 해석·모양)에서 빠진 조각
    for p in parts:
        try:
            its, lab = _part_items(db, case, step, st, cur, p, parts, own, said, extractor, cued)
        except _Loose:
            loose += 1
            continue
        have = {i["path"] for i in items}
        its = [i for i in its if i["path"] not in have]
        if its:
            items += its
            placed.append((lab if len(lab) <= 30 else lab[:30] + "…", p.quote))
    return items, placed, held, loose
