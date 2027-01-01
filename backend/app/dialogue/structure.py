"""행위 답의 구조 해석(2026-12-07 사용자 결정 'AI 적극 활용').

담당자가 말한 비위사실을 AI가 읽고 ① 어느 날짜에서 새 행위가 시작되는지 ② 각 행위의 끝을 어떻게 맺을지를 정한다.
본문은 AI가 쓰지 않는다 — 코드가 원문을 그 자리에서 잘라 쓰고, AI가 낸 끝맺음은 원문의 마지막 한두 낱말을 바꾼 것인지 검사한다.
AI가 없거나 답이 검사에 걸리면 None(부른 쪽이 규칙 결과를 쓴다).

규칙으로 바로 처리하는 말은 겉모양이 뚜렷이 단순한 것뿐이다(simple): 날짜가 하나 이하이고 지난 일을 서술한 끝맺음 하나로 끝난 한 문장.
그 밖은 규칙이 어떻게 읽었든 AI가 본다(규칙의 확신으로 AI를 부를지 정하지 않는다).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable

from ..domain.hangul import jong
from . import when as W
from . import trace as TR
from ..inference import extract_dates

Asker = Callable[[str], "dict | None"]

SYSTEM = (
    "너는 군 징계업무 담당자가 말한 비위사실을 읽고 구조만 정리한다. 문장을 새로 쓰지 않는다.\n"
    "입력에는 날짜마다 <1>, <2>처럼 번호가 붙어 있다. 날짜마다 역할을 하나 고른다.\n"
    '- "행위": 그 날 새로운 비위행위를 하였다.\n'
    '- "내용": 지시·부탁·강요·협박·약속한 말 속에 나오는 날, 기한, 예정일이다(그 날 한 행위가 아니다).\n'
    '- "이어짐": 앞 행위가 계속되거나 되풀이된 날, \'…부터 …까지\'의 끝 날, 행위 뒤에 적발·신고·발견·복귀한 날이다.\n'
    "그리고 \"행위\"마다(날짜가 없으면 한 건) 그 행위의 마지막 서술어를 '끝'에 적는다. "
    "그 행위의 맨 끝 한두 낱말만 '…하였다/…였다' 꼴로 바꾼 것이고 원문에 없는 낱말을 더하지 않는다. "
    "예: '부적절한 부탁' → '부탁을 하였다', '때리고' → '때렸다', '때린 사실' → '때렸다'\n"
    "비위사실을 말한 것이 아니라 프로그램에 묻는 말·딴말이면 {\"비위\":false}만 답한다.\n"
    'JSON 한 줄로만 답한다. 형식: {"비위":true,"날짜":["행위","내용","행위"],"끝":["…","…"]}\n'
    "보기 1\n"
    "입력: <1>3. 2. 당직실에서 박가상 하사에게 <2>3. 9. 당직을 대신 서라고 강요, <3>3. 4. 식당에서 이가상 일병의 식판을 엎음\n"
    '답: {"비위":true,"날짜":["행위","내용","행위"],"끝":["강요하였다","엎었다"]}\n'
    "보기 2\n"
    "입력: <1>5. 6. 밤에 허가 없이 부대를 나갔다가 <2>5. 7. 새벽에 돌아온 사실\n"
    '답: {"비위":true,"날짜":["행위","이어짐"],"끝":["돌아왔다"]}\n'
    "보기 3\n"
    "입력: <1>7. 1. 창고에서 담배를 피우고 <2>7. 3. 같은 곳에서 술을 마셨어요\n"
    '답: {"비위":true,"날짜":["행위","행위"],"끝":["피웠다","마셨다"]}\n'
    "보기 4\n"
    "입력: 이가상 중사 <1>4. 2., <2>4. 9. 두 차례 회의에 무단 불참\n"
    '답: {"비위":true,"날짜":["행위","이어짐"],"끝":["불참하였다"]}\n'
    "보기 5\n"
    "입력: <1>8. 2. 무단으로 외출함. <2>8. 4. 김가상 일병에게 <3>8. 10.까지 돈을 가져오라고 협박함\n"
    '답: {"비위":true,"날짜":["행위","행위","내용"],"끝":["외출하였다","협박하였다"]}\n'
    "보기 6\n"
    "입력: 날짜를 모르면 어떻게 적어요\n"
    '답: {"비위":false}'
)

_SENT_BREAK = re.compile(r"[.!?]\s+\S")
_DATE_DOT = re.compile(r"\d\s*\.\s*$")




def _past_end(word: str) -> bool:
    """지난 일을 서술하고 끝난 낱말인가: 받침 ㅆ 글자 뒤에 맺는 끝('때렸어·했습니다·갔대요·했음')만 온다.
    잇는 끝('했고·했는데·했다가')은 아니다."""
    w = word.rstrip(".!~ ")
    for i, ch in enumerate(w):
        if jong(ch) == 20:
            return bool(re.fullmatch(r"(?:어요?|다|습니다|음|대요?|네요?|죠|지요|어서요)?", w[i + 1:]))
    return False


def simple(text: str) -> bool:
    """겉모양이 뚜렷이 단순한 말: 날짜가 하나 이하이고, 한 문장이며, 지난 일을 서술한 끝맺음으로 끝난다.
    이런 말만 AI 없이 규칙으로 처리한다."""
    t = (text or "").strip()
    if not t or len(extract_dates.find_dates(t, known_only=False)) > 1:
        return False
    inner = t[:-1]
    if any(not _DATE_DOT.search(inner[: m.start() + 1]) for m in _SENT_BREAK.finditer(inner)):
        return False  # 문장이 둘 이상(날짜 표기 '12. 1. '의 점은 문장 끝이 아니다)
    words = t.split()
    if not _past_end(words[-1]):
        return False
    # 가운데에 지난 일을 서술한 마디가 또 있으면('때렸고 … 욕했어') 여러 일일 수 있다
    return not any(any(jong(c) == 20 for c in w) for w in words[:-1])


def marked(text: str) -> tuple[str, list]:
    """날짜마다 <번호>를 붙인 글과 날짜 목록."""
    hits = extract_dates.find_dates(text, known_only=False)
    out, off = text, 0
    for i, h in enumerate(hits, start=1):
        tag = f"<{i}>"
        out = out[: h.start + off] + tag + out[h.start + off:]
        off += len(tag)
    return out, hits


def ask_with(complete_json: Callable[..., dict], text: str, review: str | None = None) -> dict | None:
    """review: 앞 답이 문장 꼴과 맞지 않아 다시 물을 때의 검토 글(hint)."""
    try:
        return complete_json(SYSTEM, "입력: " + marked(text)[0] + ("\n" + review if review else "") + "\n답:", {"required": ["비위"]}, 200)
    except Exception:  # noqa: BLE001 — 실패하면 규칙 결과를 쓴다
        TR.dropped("structure", "호출 실패")
        return None


@dataclass
class Part:
    text: str            # 원문 조각(끝맺음을 바꿨으면 바꾼 글)
    closed: bool = False  # AI 끝맺음을 반영했는가
    roles: tuple = ()     # 이 조각에 든 날짜들의 역할(첫 날짜는 '행위')


# 끝맺음에만 쓰이는 글자(조사·어미). 그 밖의 글자는 바꾸는 원문 낱말에 있던 것이어야 한다.
_STYLE = set("하였다했았었을를이가되됐였음함은는도고")
_END_SYL = set("음함됨임요며고서해돼대래죠지다")  # 어미로 끝난 낱말의 끝 글자(바꿔 써도 되는 것)


def _closes_two(adn: str, noun: str, e: str) -> bool:
    """끝맺음 e가 마지막 두 낱말('때린 사실' → '때렸다')을 바꾼 것인가. 앞 낱말을 그대로 둔 끝맺음('무단 취침' → '무단 취쳤다')은
    마지막 낱말만 바꾼 것이라 한 낱말 규칙으로 본다."""
    if not (jong(adn[-1]) == 4 and len(adn) >= 2 and e.startswith(adn[:-1]) and len(noun) <= 2):
        return False
    return not e.startswith(adn + " ") or e.startswith(f"{adn} {noun}")


def close_with(clause: str, end: str) -> str | None:
    """AI가 낸 끝맺음을 조각의 마지막 낱말과 바꾼다. 원문 낱말을 바꾼 것으로 볼 수 없으면 None.
    - 끝맺음은 '…다'로 끝나고 지난 일 서술이다(받침 ㅆ 글자가 있음).
    - 마지막 한 낱말을 바꿀 때: 끝맺음의 첫 글자가 그 낱말의 첫 글자와 같다('요청' → '요청하였다').
    - 마지막 두 낱말을 바꿀 때('때린 사실' → '때렸다'): 앞 낱말이 꾸미는 꼴(받침 ㄴ으로 끝남)이고 끝맺음이 그 낱말의 줄기로 시작한다.
      ('…라고 말하며 협박했음' → '말하였다'처럼 뒤 낱말의 내용을 버리는 끝맺음은 받지 않는다.)
    - 새 글자는 활용으로 생긴 한 글자(받침 ㅆ)까지만. 원문에 없는 낱말·숫자가 들어오면 버린다."""
    e = re.sub(r"\s+", " ", str(end or "")).strip().rstrip(".")
    words = clause.rstrip(" .,!~").split()
    if not e or not words or not e.endswith("다") or not any(jong(c) == 20 for c in e) or len(e) > 30:
        return None
    for k in (1, 2):
        if len(words) < k or words[-k][:1] != e[:1] or (k == 2 and not _closes_two(words[-2], words[-1], e)):
            continue
        last = words[-1]
        # 낱말 끝 글자를 바꿔 쓰는 것은 그 글자가 어미임이 꼴로 뚜렷할 때만('협박했음', '요구함', '때렸어요').
        # 'ㅁ' 받침 끝('취침·수면·때림')은 명사인지 명사형인지 꼴로 가를 수 없다 — 규칙(style.bare_predicate)과 같이 건드리지 않는다
        # ('무단 취침' → '무단 취쳤다', 2026-12-12 블라인드 판정). 덧붙이기('요청' → '요청하였다')는 그대로 받는다.
        if k == 1 and not e.startswith(last) and not (last[-1] in _END_SYL or jong(last[-1]) == 20):
            continue
        src = set("".join(words[-k:]))
        novel = [c for c in e if "가" <= c <= "힣" and c not in src and c not in _STYLE]
        if len(novel) > 1 or any(jong(c) != 20 for c in novel):
            continue
        if re.search(r"\d", e) and not set(re.findall(r"\d+", e)) <= set(re.findall(r"\d+", " ".join(words[-k:]))):
            continue
        return " ".join(words[:-k] + [e])
    return None


ROLES = ("행위", "내용", "이어짐")


def is_act(raw: dict | None) -> bool | None:
    """AI가 이 말을 비위사실로 읽었는가. 답을 읽지 못했으면 None."""
    v = (raw or {}).get("비위")
    return v if isinstance(v, bool) else None


def conflicts(text: str, hits: list, roles: list) -> list[str]:
    """AI가 정한 날짜 역할 가운데 문장 꼴과 맞지 않는 것(코드 검사, 2026-12-14 사용자 점검). 까닭 문장 목록 — 비면 맞음.
    - 앞 마디가 끝난 자리('…했고,')에 오는, 앞 행위보다 앞선 날을 '이어짐·내용'으로 둠: 되풀이·적발·복귀는 뒤의 날이다.
    - 앞 마디가 끝나지 않은 자리('…에게 지난 12. 3. …')에 오는, 앞 행위보다 앞선 날을 '행위'로 둠: 그 마디 속에서 되짚는 날이다.
    '…까지'가 붙은 날짜(기한)는 보지 않는다."""
    out, last, prev = [], None, None
    for i, (h, r) in enumerate(zip(hits, roles), start=1):
        if last is None:
            last = prev = h
            continue
        if re.match(r"\s*까지", text[h.end:]):
            prev = h
            continue
        between = text[last.end:h.start]
        a, b = W._day_no(last.quote), W._day_no(h.quote)
        earlier = a is not None and b is not None and 0 < a - b < 186
        near = text[prev.end:h.start]  # 바로 앞 날짜(역할과 상관없이) 뒤의 말
        tail = " ".join(near.split()[-2:])
        if r != "행위" and earlier and W.clause_closed(between):
            out.append(f"<{i}>는 앞 마디가 ‘{tail}’로 끝난 뒤에 오는, 앞 행위보다 앞선 날이라 새 행위가 시작된 날입니다.")
        elif r == "행위" and W.refers_back(prev.quote, near, h.quote):
            out.append(f"<{i}>는 ‘{tail}’에 바로 이어지는(마디가 끝나지 않은) 앞 날짜보다 앞선 날이라 그 마디 속에서 가리키는 날입니다.")
        if r == "행위":
            last = h
        prev = h
    return out


def reconcile(text: str, raw: dict | None) -> dict | None:
    """AI 답의 날짜 역할이 꼴과 맞지 않을 때, AI가 낸 행위 수(끝맺음 수)는 그대로 믿고 행위가 시작된 날짜만 꼴로 다시 고른다
    (2026-12-14: A.X는 행위를 둘로 보고 끝맺음도 맞게 냈으나 날짜 역할을 한 칸씩 밀어 적음). 새 행위 후보는 첫 날짜와,
    앞 마디가 끝난 자리('…지르고,')에 오고 '…까지'가 붙지 않은 날짜. 후보 수가 AI의 행위 수와 같을 때만 그 날짜들을 '행위'로 하고,
    나머지는 되짚는 날(refers_back)이면 '내용', 아니면 '이어짐'. 맞출 수 없으면 None."""
    hits = extract_dates.find_dates(text, known_only=False)
    ends = (raw or {}).get("끝") or []
    if is_act(raw) is not True or not hits or not isinstance(ends, list) or not ends:
        return None
    starts = [0] + [i for i in range(1, len(hits)) if not re.match(r"\s*까지", text[hits[i].end:])
                    and W.clause_closed(text[hits[i - 1].end:hits[i].start])
                    and not W.refers_back(hits[i - 1].quote, text[hits[i - 1].end:hits[i].start], hits[i].quote)]
    if len(starts) != len(ends):
        return None
    roles = []
    for i, h in enumerate(hits):
        if i in starts:
            roles.append("행위")
        else:
            back = W.refers_back(hits[i - 1].quote, text[hits[i - 1].end:h.start], h.quote)
            roles.append("내용" if back else "이어짐")
    fixed = {**raw, "날짜": roles}
    return fixed if not conflicts(text, hits, roles) else None


def hint(text: str, raw: dict | None) -> str | None:
    """AI 답이 꼴과 맞지 않을 때 다시 물을 때 덧붙일 검토 글(맞지 않는 까닭 + 날짜마다 앞 마디가 끝났는지). 맞으면 None."""
    hits = extract_dates.find_dates(text, known_only=False)
    roles = (raw or {}).get("날짜") or []
    if not isinstance(roles, list) or len(roles) != len(hits):
        return None
    why = conflicts(text, hits, roles)
    if not why:
        return None
    facts = []
    for i, (p, h) in enumerate(zip(hits, hits[1:]), start=2):
        tail = " ".join(text[p.end:h.start].split()[-2:])
        facts.append(f"<{i}> 바로 앞 ‘{tail}’: " + ("마디가 끝남" if W.clause_closed(text[p.end:h.start]) else "마디가 끝나지 않음"))
    return "검토: " + " ".join(why) + " (" + ", ".join(facts) + ") 이것을 보고 날짜 역할을 다시 정해 같은 형식으로 답하라."


def _roles_fit(text: str, hits: list, roles) -> bool:
    """AI가 낸 날짜 역할이 원문의 날짜와 맞는가. 첫 날짜 앞의 말을 버리지 않도록 첫 날짜는 행위여야 한다."""
    if not isinstance(roles, list) or len(roles) != len(hits) or any(r not in ROLES for r in roles):
        return False
    return (not hits or roles[0] == "행위") and not conflicts(text, hits, roles)


def _only_dates(text: str, a: int, b: int, hits: list) -> bool:
    """text[a:b]에서 날짜를 빼면 남는 내용이 없는가."""
    body = text[a:b]
    for h in reversed([h for h in hits if a <= h.start < b]):
        body = body[: h.start - a] + body[h.end - a:]
    return len(re.findall(r"[가-힣]", body)) < 2


def apply(text: str, raw: dict | None) -> list[Part] | None:
    """AI 답을 검사해 원문을 행위 조각으로 나눈다. 꼴이 틀리면 None(부른 쪽이 규칙 결과를 쓴다)."""
    parts = _apply(text, raw)
    if parts is None and is_act(raw) is True:
        TR.dropped("structure", "검사에 걸림")
    return parts


def _apply(text: str, raw: dict | None) -> list[Part] | None:
    if is_act(raw) is not True:
        return None
    hits = extract_dates.find_dates(text, known_only=False)
    roles = raw.get("날짜") or []
    ends = raw.get("끝") or []
    if not isinstance(ends, list) or not _roles_fit(text, hits, roles):
        return None
    starts = [h for h, r in zip(hits[1:], roles[1:]) if r == "행위"]
    if len(starts) > 7:
        return None
    if any(re.match(r"\s*까지", text[h.end:]) for h in starts):
        return None  # '…부터 (날짜)까지'의 끝 날은 새 행위가 시작된 날이 아니다
    bounds = [0, *[h.start for h in starts], len(text)]
    spans = list(zip(bounds, bounds[1:]))
    pieces = [text[a:b].strip(" ,.") for a, b in spans]
    if any(_only_dates(text, a, b, hits) for a, b in spans):
        return None  # 날짜를 뺀 내용이 없는 조각('11월 9일,')은 행위가 아니다(날짜 나열을 여러 행위로 읽은 것)
    if any(W.unfinished(" ".join(p.split()[-2:])) for p in pieces[:-1]):
        return None  # 받는 사람·목적어에서 끊긴 조각('…이가상 일병에게')은 한 행위의 가운데를 자른 것이다
    groups: list[list[str]] = []
    for r in roles:
        if r == "행위" or not groups:
            groups.append([])
        groups[-1].append(r)
    parts = []
    for i, piece in enumerate(pieces):
        done = close_with(piece, ends[i]) if len(ends) == len(pieces) and isinstance(ends[i], str) else None
        parts.append(Part(done or piece, bool(done), tuple(groups[i]) if i < len(groups) else ()))
    return parts
