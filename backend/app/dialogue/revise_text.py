"""달라진 점 읽기의 글 칸: 'A가 아니라 B'·칸 이름으로 말한 장소·도구·이유·상대방."""
from __future__ import annotations

import re

from ..domain import ranks as _ranks
from . import frames as FR, shape as SH
from .revise_acts import _KIND_OF_KEY, _vals, spots
from .revise_values import _NB, _NOT_A_VALUE, _SAME_WORD, _sq, tokens
from .revise_words import SENT_KEYS, _CAUSE_END, _FROM_TO, _JOSA_ALL, _NO_SWAP, _SAID_END, _WAS_BUT, _closed, _strip_josa, new_value, swap


_CONTRAST_END = re.compile(r"(?:" + _NB.pattern + "|" + _WAS_BUT.pattern + r")\s*$")
_TOPIC_HEAD = re.compile(r"^[가-힣]{1,6}(?:은|는|도)\s")


def _topic_split(parts: list[str]) -> list[str]:
    """쉼표 뒤가 새 주제어로 시작하면('금액은 70만원, 장소는 노래방이었습니다') 그 쉼표에서도 나눈다(날짜·숫자 속 쉼표는 아님)."""
    out: list[str] = []
    for p in parts:
        bits = re.split(r"(?<![\d]),\s+", p)
        cur = bits[0]
        for b in bits[1:]:
            if _TOPIC_HEAD.match(b):
                out.append(cur)
                cur = b
            else:
                cur = f"{cur}, {b}"
        out.append(cur)
    return out


def _units(sent: str) -> list[str]:
    """한 문장을 마디로 나눈다('횟수는 한 번이었고 장소도 화장실이었답니다' → 두 마디). 견주는 말로 끝난 마디
    ('3회라고 했는데', '2회가 아니고')는 다음 마디와 붙여 둔다."""
    out: list[str] = []
    carry = ""
    for c in _topic_split(SH.clauses(sent) or [sent]):
        cur = f"{carry} {c}".strip() if carry else c
        if _CONTRAST_END.search(cur):
            carry = cur
            continue
        out.append(cur)
        carry = ""
    if carry:
        out[-1:] = [f"{out[-1]} {carry}".strip()] if out else [carry]
    return out


# 'A 말고 B도 (같이) 맞았대요'처럼 B 뒤에 보탬 조사 '도'가 붙으면 바꾸는 말이 아니라 더하는 말이다(2026-12-13 실측:
# 상대방이 '피해자 B도 같'으로 저장됨). 더하는 말은 꼴로 바꿀 자리를 정할 수 없어 다시 묻는다.
_ADDS_RX = re.compile(r"^\s*((?:\S+\s+){0,2}?)\S*[가-힣0-9A-Za-z)]도(?:\s|$)(?!\s*아니)")
_CLAUSE_END = re.compile(r"[,.!?~]|(?:이고|이며|이고요|에요|예요|이에요|입니다|이었|였|고|며|요|다)$")


class _Adds:
    """B 말 안(앞 낱말이 마디를 끝내지 않은 채)에서 '도'가 붙었을 때만 더하는 말(다음 마디의 '장소도'는 아님)."""
    @staticmethod
    def search(post: str):
        m = _ADDS_RX.search(post)
        if not m:
            return None
        if any(_CLAUSE_END.search(w) for w in m.group(1).split()):
            return None
        return m


_ADDS = _Adds()


def _split_contrast(sent: str) -> tuple[str, str, int] | None:
    """'A가 아니라 B' / 'A라고 했는데 B' / 'A에서 B로 바뀌었다' → (A쪽, B쪽, B가 시작하는 위치)."""
    for rx in (_NB, _WAS_BUT, _FROM_TO):
        m = rx.search(sent)
        if m and sent[: m.start()].strip() and sent[m.end():].strip():
            if rx is _NB and _ADDS.search(sent[m.end():]):
                return None
            return sent[: m.start()], sent[m.end():], m.end()
    return None


def contrast_kind(sent: str) -> str | None:
    """견주어 말한 꼴의 종류: 'nb'('A가 아니라 B' — 지금 답 안의 설명일 수도 있다), 'was'('A라고 했는데 B' — 앞서 한 말을 가리킨다),
    'moved'('A에서 B로 바뀌었다')."""
    for name, rx in (("nb", _NB), ("was", _WAS_BUT), ("moved", _FROM_TO)):
        m = rx.search(sent or "")
        if m and sent[: m.start()].strip() and sent[m.end():].strip():
            if rx is _NB and _ADDS.search(sent[m.end():]):
                return None
            return name
    return None


def _whole_word(cand: str, texts: list[str]) -> str:
    """말한 옛 값이 적힌 글에서 낱말의 일부로만 나오면('생활관' ↔ '2생활관에서') 그 낱말 전체(조사 뺀 것)가 옛 값이다.
    낱말로 나오는 자리가 있거나, 일부로 나오는 낱말이 여럿이면 말한 그대로(2026-12-07 감사: '2생활관' → '2흡연장')."""
    edge = r"(?<![가-힣A-Za-z0-9])" + re.escape(cand) + r"(?:" + "|".join(_JOSA_ALL) + r")?(?![가-힣A-Za-z0-9])"
    if any(re.search(edge, t) for t in texts):
        return cand
    wider = {_strip_josa(m.group(0))[0] for t in texts for m in re.finditer(r"[가-힣A-Za-z0-9]*" + re.escape(cand) + r"[가-힣A-Za-z0-9]*", t)}
    wider = {w for w in wider if cand in w and w != cand}
    return next(iter(wider)) if len(wider) == 1 else cand


def _find_old(pre: str, vals: dict[str, str]) -> str | None:
    """A쪽 말의 끝에서부터, 그 일에 적힌 글에 들어 있는 가장 긴 구절."""
    words = pre.split()
    if not words:
        return None
    words[-1] = _strip_josa(words[-1])[0]
    texts = [v for k, v in vals.items() if k not in _NO_SWAP]
    for i in range(len(words)):
        cand = " ".join(words[i:])
        if len(_sq(cand)) >= 2 and any(cand in t for t in texts):
            return _whole_word(cand, texts)
    last = words[-1]
    if len(last) == 1 and any(re.search(r"(?<![가-힣A-Za-z0-9])" + re.escape(last) + r"(?:" + "|".join(_JOSA_ALL) + r")?(?=[\s,.]|$)", t) for t in texts):
        return last
    return None


def old_in_acts(case: dict, text: str) -> bool:
    """고쳐 말한 꼴('A라고 했는데 B', 'A가 아니라 B')의 옛 값 A(두 글자 이상)가 어느 일의 값 칸(장소·금액·수단·상대방 등)에
    적힌 값인가. 앞서 한 말을 가리킨 꼴('A라고 했는데 B', 'A에서 B로')이면 값의 종류를 가리키는 낱말('장소·시각')이 없어도
    옛 값이 그 일의 값일 때 혐의사실을 고친 말이다(2026-12-07 감사).
    행위를 적은 글(SENT_KEYS) 속에만 있는 낱말('도박이 아니라 음주')은 값이 아니다: 그 낱말만 바꾸면 글의 뜻이 어긋날 수 있어
    칸 이름을 말했을 때나 달라진 점 질문에서만 바꾼다."""
    sp = _split_contrast(SH.norm(text or ""))
    if not sp or contrast_kind(SH.norm(text or "")) == "nb":
        # 'A가 아니라 B'만으로는 지금 답 안의 설명과 가릴 수 없다: 칸 이름을 함께 말했을 때만 고친다(2026-12-06 규칙, _CUE_RX가 본다)
        return False
    for a in case.get("acts") or []:
        work = _vals(a)
        vals = {k: v for k, v in work.items() if k not in SENT_KEYS}
        old = _find_old(sp[0].strip(), vals) if vals else None
        if old and len(_sq(old)) >= 2:
            return True
        # 꼴로 알 수 있는 값(금액·횟수·시각)은 글 속에 적혀 있어도 값이다('현금 50만원을 받았음'의 50만원)
        for kind in ("amount", "count", "time"):
            said = {t.canon for t in tokens(sp[0], kind) if not t.weak}
            if said and said & {v for _k, v, _t in spots(work, kind)}:
                return True
    return False


def _josa_after(old: str, vals: dict[str, str]) -> str | None:
    for k in SENT_KEYS:
        m = re.search(re.escape(old) + r"(" + "|".join(_JOSA_ALL) + r")(?=[\s,.]|$)", vals.get(k, ""))
        if m:
            return m.group(1)
    return None


def _trim_overlap(new: str, old: str, vals: dict[str, str]) -> str:
    """새 값 끝의 말이 지금 글에서 옛 값 바로 뒤에 이미 있으면 뗀다('탄약고 근무 중' + 지금 글 '위병소 근무 중에' → '탄약고')."""
    ws = new.split()
    for i in range(1, len(ws)):
        tail = " ".join(ws[i:])
        if any(re.search(re.escape(old) + r"\s*" + re.escape(tail), v) for k, v in vals.items() if k not in _NO_SWAP):
            return " ".join(ws[:i])
    return new


def _lead_trim(new: str, old: str, text: str) -> str:
    """새 값 앞머리의 말이 이 글에서 옛 값 바로 앞에 이미 있으면 뗀다('부대 인근 식당'에서 '인근 식당' → '부대 앞 카페' = '부대 앞 카페')."""
    ws = new.split()
    for i in range(len(ws) - 1, 0, -1):
        head = " ".join(ws[:i])
        if re.search(r"(?<![가-힣A-Za-z0-9])" + re.escape(head) + r"\s+" + re.escape(old), text):
            return " ".join(ws[i:])
    return new


def _extend_left(text: str, old: str, new: str) -> str:
    """새 값이 옛 값 앞쪽 낱말부터 다시 말한 꼴이면('부대 인근 식당'의 '식당' → '부대 앞 카페') 옛 값을 그 낱말부터로 넓힌다
    (그대로 바꾸면 '부대 인근 부대 앞 카페'가 된다). 앞 낱말 셋 안에서만."""
    ws = new.split()
    i = text.find(old)
    if len(ws) < 2 or i <= 0:
        return old
    before = text[:i].split()
    for j in range(len(before) - 1, max(len(before) - 4, -1), -1):
        if before[j] == ws[0]:
            start = text.rfind(" ".join(before[j:]), 0, i) if j < len(before) else i
            return text[start:i + len(old)] if start >= 0 else old
    return old


_SIDE = r"(?:(?:왼|오른|양|좌|우|앞|뒤|위|아래|윗|아랫)[가-힣]{0,2}\s+)?"


def _in_sentence(work: dict[str, str], key: str) -> list[str]:
    """값 칸이 비어 있을 때, 행위 글에 적힌 그 요소(부위·수단). 1단계가 '이미 말했는지' 볼 때 쓰는 판별(plan)을 그대로 쓴다."""
    text = work.get("specific") or work.get("content") or ""
    if key == "body_part":
        return list(dict.fromkeys(m.group(0).rstrip("을를") if len(m.group(0)) > 1 else m.group(0)
                                  for m in re.finditer(_SIDE + "(?:" + FR._HAS_BODY.pattern + ")", text)))  # noqa: SLF001
    if key == "means":
        out = []
        for w in text.split():
            base, j = _strip_josa(w.strip(",."))
            if j in ("으로", "로") and FR._HAS_FORCE.search(w):  # noqa: SLF001
                out.append(base)
        return list(dict.fromkeys(out))
    return []


def _set_field(work: dict[str, str], key: str, new: str) -> bool | None:
    """값 칸을 새 값으로. 옛 값이 행위 글에도 적혀 있으면 그 글자도 바꾼다. None: 어느 것을 바꿀지 가릴 수 없다."""
    old = work.get(key)
    if not new or _sq(new) == _sq(old):
        return False
    if key == "circumstance":
        work[key] = new
        return True
    if not old and key in ("body_part", "means"):
        found = _in_sentence(work, key)
        if len(found) > 1:
            return None
        if found:
            if _sq(found[0]) == _sq(new):
                return False
            for k in SENT_KEYS:
                if found[0] in work.get(k, ""):
                    work[k] = swap(work[k], found[0], new)
            return True
    if old:
        for k in list(work):
            if k not in _NO_SWAP and k != key and old in work[k]:
                work[k] = swap(work[k], old, new)
    work[key] = new
    return True


def _np_like(value: str, key: str) -> bool:
    """칸에 넣을 값의 꼴: 짧은 이름 구절(목적어·서술이 딸린 말은 값이 아니다). 동기는 마디라 제한하지 않는다."""
    if _SAME_WORD.match(_sq(value)):  # '장소도 그대로입니다'의 '그대로'는 값이 아니라 바뀌지 않았다는 말
        return False
    if key == "circumstance":
        return 2 <= len(_sq(value)) <= 80
    if not value or len(value) > 40 or len(_sq(value)) < (1 if key == "body_part" else 2):
        return False
    ws = value.split()
    return not any(_strip_josa(w)[1] in ("을", "를", "에게", "한테") or (i < len(ws) - 1 and _strip_josa(w)[1] in ("이", "가", "은", "는"))
                   for i, w in enumerate(ws))


def _person_like(value: str) -> bool:
    """사람을 가리키는 값의 꼴: 계급이 들었거나('박가상 일병') 비식별 표기('피해자 B')."""
    return any(_ranks.is_rank(w) for w in value.split()) or bool(re.fullmatch(r"(?:피해자|목격자|참고인)\s*[A-Z가-힣]", value.strip()))


def _cue_value(rest: str, key: str) -> str | None:
    """칸 이름 뒤의 말에서 새 값: '…는 ○○였습니다', '…가 ○○(으)로 확인됐습니다' 꼴일 때만."""
    rest = re.sub(r"^(?:사실은|실제로는|실제는|알고\s*보니|확인해\s*보니|조사해\s*보니)\s*", "", rest.strip())
    m = _SAID_END.search(rest)
    if not m:
        return None
    seg = m.group(0).lstrip()
    if seg.startswith("였") and (not rest[: m.start()] or _closed(rest[: m.start()].rstrip()[-1:]) or rest[: m.start()].rstrip().endswith(("하", "되"))):
        return None                                  # 받침 뒤의 '였'·'하였'·'되였'은 이름+이다가 아니라 용언의 과거('붙였습니다')
    val = rest[: m.start()].strip(" .,!~…")
    if key == "circumstance":
        val = re.sub(r"(?:가|는|도|요)$", "", val) if _CAUSE_END.search(val) and not val.endswith(("니까", "려고")) else val
    return val if _np_like(val, key) else None


def _swap_everywhere(work: dict[str, str], old: str, new: str) -> bool:
    """옛 값이 적힌 모든 칸에서 그 글자를 새 값으로 바꾼다."""
    changed = False
    for k in list(work):
        if k not in _NO_SWAP and old in work[k]:
            o_k = _extend_left(work[k], old, new)
            nv = swap(work[k], o_k, new if o_k != old else _lead_trim(new, old, work[k]))
            changed = changed or nv != work[k]
            work[k] = nv
    return changed


def _cause_claim(post: str, work: dict[str, str]) -> bool | None:
    """이유를 고쳐 말한 꼴('말을 안 들어서가 아니라 청소를 안 해서')의 뒤쪽을 동기로."""
    ws = post.split()
    cut = next((i for i, w in enumerate(ws) if _CAUSE_END.search(w.strip(" .,!~"))), None)
    if cut is not None:
        reason = " ".join(ws[: cut + 1]).strip(" .,!~")
        return _set_field(work, "circumstance", reason if reason.endswith(("니까", "려고")) else re.sub(r"(?:가|는|도|요)$", "", reason))
    new = new_value(post, clause=True)
    return _set_field(work, "circumstance", new) if _CAUSE_END.search(new) else None


def _contrast_claim(sp, work: dict[str, str], key: str | None, cue_end: int, weak: bool) -> bool | None:
    """'A가 아니라 B' 꼴의 글 값."""
    pre, post, _pos = sp
    whole_pre = pre
    if key and cue_end <= len(pre):
        pre = pre[cue_end:]
    post = (SH.clauses(post) or [post])[0]
    old = _find_old(pre.strip(), work)
    wide = _find_old(whole_pre.strip(), work)   # 칸 이름이 옛 값의 일부일 때('피해자가 피해자 A가 아니라')
    if wide and len(wide) > len(old or ""):
        old = wide
    if old:
        new = _trim_overlap(new_value(post, _josa_after(old, work)), old, work)
        if not new or len(new) > 60 or _sq(new) == _sq(old):
            return False
        if _NOT_A_VALUE.search(new):  # '…라고 돼 있는데 누가 줬는지는 특정이 안 돼요': 새 값이 아니라 확인되지 않았다는 말
            return None
        return _swap_everywhere(work, old, new)
    if key and key not in _KIND_OF_KEY:
        new = new_value(post, clause=key == "circumstance")
        if any(tokens(new, k, "2000-01-01" if k == "date" else None) for k in ("date", "time")):
            return None                         # 글 칸에 날짜·시각을 넣지 않는다
        if weak and not (key == "target" and _person_like(new)):
            return None
        return _set_field(work, key, new) if _np_like(new, key) else None
    return _cause_claim(post, work) if _CAUSE_END.search(pre.strip()) else None


def _text_claim(sent: str, work: dict[str, str], cue: tuple[str, int, bool] | None) -> bool | None:
    """글로 된 값(장소·부위·수단·상대방·동기·낱말): 옛 값을 말했으면 그 글자를, 칸 이름을 말했으면 그 칸을 고친다.
    None: 고쳐 말한 꼴인데 어디를 고칠지 가릴 수 없다."""
    key, cue_end, weak = cue if cue else (None, 0, False)
    sp = _split_contrast(sent)
    if sp:
        return _contrast_claim(sp, work, key, cue_end, weak)
    if key and key not in _KIND_OF_KEY:
        new = _cue_value(sent[cue_end:], key)
        if new and weak and not (key == "target" and _person_like(new)):
            return False
        return _set_field(work, key, new) if new else False
    return False
