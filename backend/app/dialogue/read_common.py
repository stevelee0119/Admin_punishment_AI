"""말 읽기 공통: 문장 첫머리 주제어 꼴, 낱말이 글에 있는지, 칸 이름 단서, 지금 질문의 규칙이 읽는 말인지."""
from __future__ import annotations

import copy as _copy
import re

from ..domain import fields as F
from . import place as P, questions as QS
from .engine_text import _bare
from .engine_text import _PAST_SYL
from . import cells


def _cued(labels: list[str], text: str, own: str) -> bool:
    """말에 그 자리 이름표의 낱말(두 글자 이상)이 있는가. 지금 질문·지금 칸 이름에 나온 낱말은 단서가 아니다."""
    return any(g in text and g not in own for lab in labels for g in P._grams(lab))  # noqa: SLF001


_LAST_WORD = re.compile(r"(\S+?)[\s.!~…?]*$")


def _verbatim_items(items: list[dict], text: str) -> bool:
    """규칙이 말을 풀어 읽지 않고 그대로 값으로 받았는가: 글 값이 말 속에 글자 그대로 있고 말의 마지막 서술어까지 들어 있다.
    조문 번호·선택지·날짜처럼 풀어 읽은 값, 말의 일부만 떼어 낸 값(이름·장소)은 아니다."""
    sq = lambda x: re.sub(r"[\s.,!~…?‘’'\"“”]", "", x)  # noqa: E731
    m = _LAST_WORD.search(_bare(text).strip())
    tail = sq(m.group(1)) if m else ""
    stem = tail[: max(2, len(tail) - 2)] if len(tail) >= 3 else ""
    past = re.match(rf"(.*?[{_PAST_SYL}])", tail)
    if past and len(past.group(1)) >= 2 and len(past.group(1)) < len(stem):
        stem = past.group(1)  # '들었습니다' → '들었'(기록 끝맺음 '들었음'으로 바뀐 값도 말 그대로 받은 값, 2026-12-15)
    if not stem:
        return False
    whole = sq(text)
    for i in items:
        v = i.get("value")
        if not (i.get("knowledge_state", "known") == "known" and isinstance(v, str)):
            continue
        core = re.sub(rf"(?<=[{_PAST_SYL}])음$", "", sq(v))  # 기록 끝맺음으로 바꾼 값('…들었습니다' → '…들었음')도 말 그대로 받은 값
        if len(core) >= 4 and core in whole and stem in core:
            return True
    return False


def _rule_reads(case: dict, st: dict, cur: cells.Question, text: str) -> bool:
    """해석기(AI)가 딴말로 표시한 말을 지금 질문의 규칙이 답으로 읽는가(2026-12-06, 'AI 표시보다 규칙이 읽은 답이 먼저').
    '요구로 갈게요'처럼 스스로 할 일을 말하는 끝맺음은 딴말일 수도, 결정을 말한 답일 수도 있다. 규칙이 그 말에서 값을 읽고
    그 값에 말의 끝맺음(마지막 어절)이 들어 있지 않을 때만 답으로 본다 — 말을 그대로 받는 칸은 무엇이든 '읽어' 값에 끝맺음이 남는다.
    미리 읽기에는 AI 추출을 쓰지 않는다(규칙만). 기다려 달라는 꼴·딴말 꼴이 뚜렷한 말은 답으로 보지 않는다."""
    b = _bare(text)
    if cur.slot == "done" or QS.of(cur.slot).free or P.asks_wait(b) or P.is_chatter(b):
        return False
    try:
        its, _c, fol, _fl = QS.answer(cur.slot, cur, case, text, _copy.deepcopy(st), lambda *_a, **_k: [])
    except Exception:  # noqa: BLE001 — 미리 읽기는 실패해도 대화를 막지 않는다
        return False
    if QS.of(cur.slot).late:
        its, bad = P.drop_misfits(its, False, text)
        if bad:
            return False
    its = [i for i in its if i.get("knowledge_state", "known") == "known" and i.get("value") not in (None, "")]
    if fol or not its:
        return False
    m = _LAST_WORD.search(b.strip())
    tail = m.group(1) if m else ""
    # 말을 그대로 받는 칸은 끝의 '요'를 떼고 적기도 한다('적을게요' → '적을게'): 마지막 어절이 그대로 남았는지만 보면
    # 그대로 받은 값을 '풀어 읽은 값'으로 잘못 본다. 어간까지 견주는 검사(_verbatim_items)도 함께 본다(2026-12-09)
    return bool(tail) and not any(isinstance(i["value"], str) and tail in i["value"] for i in its) and not _verbatim_items(its, text)


_KIND_WORDS = {"date": ("날짜", "일자", "일시"), "datetime": ("날짜", "일자", "일시", "시각", "시간"), "delivery": ("날짜", "일자", "일시", "시각", "시간"),
               "place": ("장소", "위치"), "when": ("날짜", "일자", "일시", "시각", "시간"), "location": ("장소", "위치")}
# 주제어로 다른 질문을 가리킨 말('처분서는 12월 18일 9시에 줬어요'): 문장 첫머리 '○○은/는'의 ○○이 곧 물을 질문 하나의
# 칸 이름 낱말로만 되어 있고 지금 질문·지금 칸 이름에는 없는 낱말이 있을 때, 그 문장을 그 질문의 답으로 '표시'한다
# (AI 없이, 2026-12-06 P3 빠른 길). 표시일 뿐이다: 넣을지는 _extra_items가 그 질문의 규칙으로 남김없이 읽히는지 보고 정한다.
# 주제어 표지: '은·는·도'와 '○○부터·먼저 말하면(말씀드리면)', '○○도 미리 말씀드리면'(이야기의 차례를 정하는 굳은 꼴, 2026-12-07).
# 첫머리 접속 부사('참고로·추가로·아울러·또')는 닫힌 품사라 목록으로 둔다.
_TOPIC_SAY = r"(?:말하면|말씀드리면|말씀드리자면|말하자면|얘기하면|이야기하면|말씀드릴게요|말할게요)"
_TOPIC = re.compile(r"^\s*(?:(?:아|참|음|그리고|그리고요|근데|그런데|참고로|추가로|덧붙여|아울러|또|또한|다음으로|그다음)[,\s]+)*"
                    r"(?P<topic>[가-힣A-Za-z0-9·\s]{2,24}?)"
                    r"(?:\s*(?:쪽\s*)?(?:부터|먼저)\s*(?:미리\s*)?" + _TOPIC_SAY + r"|도\s*(?:미리|먼저)\s*" + _TOPIC_SAY + r"|은|는|도)"
                    r"[,\s]+(?P<rest>\S.*)$", re.S)
_AFTER_STEM = "하한해했할되된돼됐이가을를은는도만의에와과랑"


def _word_occurs(w: str, text: str) -> bool:
    """이름표 낱말 w가 말에 그 뜻으로 나왔는가: 말 속 낱말과 같거나, 그 낱말의 중심(끝)이거나, 낱말 첫머리에 조사·용언 어미가
    바로 붙은 꼴('진술이랑', '진술했대요'). 합성어 앞쪽의 일부('진술서'의 '진술', '청렴의무위반'의 '의무')는 다른 낱말이다(2026-12-07)."""
    for t in re.findall(r"[가-힣]+", text or ""):
        if t == w or t.endswith(w) or (t.startswith(w) and len(t) > len(w) and t[len(w)] in _AFTER_STEM):
            return True
    return False


def _place_label(paths: list[str]) -> str:
    """알림에 쓸 자리 이름: AI에게 보이는 이름표(place.FIELDS)가 있으면 그것, 없으면 항목 이름(domain.fields)."""
    labs = []
    for path, lab in zip(paths, F.field_labels(paths), strict=False):
        k = path.rsplit("/", 1)[-1]
        labs.append(P.FIELDS[k][0] if path.startswith("/case/") and k in P.FIELDS else lab)
    labs = list(dict.fromkeys(x for x in labs if x))
    return "" if not labs else "·".join(labs) if len("·".join(labs)) <= 30 else labs[0]


def _reads_nothing(case: dict, st: dict, cur: cells.Question, text: str) -> bool:
    """지금 질문의 규칙(AI 없이)이 그 말에서 아무 항목도 읽지 못하는가. 미리 읽기는 실패해도 대화를 막지 않는다(그때는 '읽는다'로 본다)."""
    try:
        its, cands, _fol, _fl = QS.answer(cur.slot, cur, case, text, _copy.deepcopy(st), lambda *_a, **_k: [])
    except Exception:  # noqa: BLE001
        return False
    return not its and not cands
