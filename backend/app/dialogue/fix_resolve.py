"""고쳐 말한 한 마디가 어느 칸의 어떤 새 값인지 정하기."""
from __future__ import annotations

import copy as _copy
import re

from ..domain import fields as F, ranks as _ranks
from ..domain.util import ISO_DAY
from . import cells, copy as C, interpret as R, place as P, questions as QS, revise as RV, when
from .engine_ctx import _act
from .engine_public import _SHAPE_OF, _route_fits
from .engine_read import _HEAD_JOSA, _STEM_JOSA, _question_words
from .engine_slots import _CHANGE_REQ
from .engine_text import _bare, _it
from .targets import _known_path, _slot_paths
from .questions.step2 import _duty_read
from .read_base import _WORD2, _ap, _nth
from .read_common import _KIND_WORDS, _TOPIC, _word_occurs
from .revise_values import _sq
from . import revise_text
from . import revise_words


# ---- 답 속의 고쳐 말하기(2026-12-06): '한 번이요. 근데 장소가 2생활관이 아니라 3생활관이에요.' ----
# 한 문장이 'A가 아니라 B' 꼴이고 (1) 그 문장에 이미 입력된 칸의 이름표 낱말(또는 그 칸 종류를 가리키는 말)이 있으며
# (2) A가 그 칸의 지금 값(날짜·시각은 말한 부분)과 맞을 때만 그 칸을 B로 고친다. 둘 중 하나라도 아니면 건드리지 않는다(그 문장은 답으로 남는다).
_NB_SPLIT = re.compile(r"^(?P<pre>.+?)(?:이|가|은|는)?\s*(?:아니라|아니고|말고)\s*,?\s*(?P<post>.+)$")


def _acts_said(case: dict, cur: cells.Question, text: str) -> dict | None:
    """말이 가리키는 일: 'N번째'라고 했으면 그 일, 아니면 지금 묻는 일, 일이 하나면 그 일."""
    acts = case.get("acts") or []
    n = _nth(text)
    if n:
        return next((a for a in acts if a["position"] == n), None)
    return _act(case, cur.act_id) if cur.act_id else (acts[0] if len(acts) == 1 else None)


# ---- 앞 답을 고쳐 말한 마디(2026-12-07, 제안 3 '고쳐 말하기 한 경로') ----
# 지금 질문의 답과 함께 앞서 답한 칸을 고쳐 말한 꼴('1번으로 하고, 군번을 잘못 불렀어요. 09-123456이 아니라 09-123465입니다').
# 고쳐 말한 마디를 떼어 어느 칸인지 가린다 — 문장 목록이 아니라 다음 근거로만:
#  ① 옛 값: 이미 기록된 값(인적사항·사건·자료·관련자 칸)이 마디에 그대로 있다(날짜는 날짜로 견줌). 새 값은 같은 꼴의 다른 값.
#  ② 혐의사실: 행위 칸의 값을 고친 말(혐의사실 해석기 revise.read). 그 값의 종류를 가리키는 낱말('시각·금액·횟수')이 있을 때만.
#  ③ 칸 이름: 고쳤다고 밝힌 마디('…없다고 했는데', '…정정할게요') 뒤의 말을, 그 칸 이름이 든 앞 질문의 규칙으로 다시 읽는다.
# 가릴 수 없으면 떼지 않는다(예전처럼 '어떤 내용을 어떻게 고칠까요?').


_FILL_CUE = re.compile(r"모른다고|모르겠다고|없다고|비워\s*(?:둔|뒀|놓은|놨)|미정이라고")
_ADMIT = re.compile(r"(?:는데요?|지만|정정할게요|정정합니다|고칠게요|수정할게요|바로잡을게요)[.,]?\s+")
_CODE = re.compile(r"(?<![\dA-Za-z-])[\dA-Za-z]+(?:-[\dA-Za-z]+)+(?![\dA-Za-z-])")
_NEW_ANCHOR = re.compile(r"\s*(?:으로|로)\s*(?:수정|정정|고쳐|바꿔|변경|바꾸|이름이|잘못|들어가|넣어)"
                         # 부탁하는 끝맺음은 동사를 가리지 않는다('…로 표기해 주세요', '…로 적어 주십시오', '…로 올려 주시기 바랍니다')
                         r"|(?<=[가-힣A-Za-z0-9])(?:으로|로)\s+\S+(?:\s+\S+)?\s*(?:주세요|줘요?|주십시오|주시고|주시기|주시면|드립니다|부탁\S*|바랍니다|바라요)[\s.!~]*$")
_NEW_EDGE = re.compile(r"[.,!?]|(?:는데요?|지만|했고|하고|라고|이라고)\s")


def _new_text(text: str) -> str:
    """고쳐 달라는 말('…로 바꿔 주시고') 바로 앞의 새 값. 고쳐 달라는 말이 여럿이면 마지막 것."""
    ms = list(_NEW_ANCHOR.finditer(text))
    if not ms:
        return ""
    head = text[:ms[-1].start()]
    cut = max((m.end() for m in _NEW_EDGE.finditer(head)), default=0)
    seg = re.sub(r"^(?:아까|그|이름을|이름은|이름이|자료는|자료\s*이름은)\s+", "", head[cut:].strip())
    return " ".join(seg.split()[-4:]).strip()


def _prev_items(db, case: dict, st: dict, t: "R.Target", quote: str) -> list[dict]:
    """앞에서 답한 질문(prev)을 고쳐 말한 조각 → 그 질문의 규칙이 읽은 항목(읽지 못하면 넣지 않는다)."""
    q = cells.Question(t.key, t.text, None, t.act_id)
    if t.key == "duty":
        tm = _TOPIC.match(quote)
        v = _duty_read(db, case, t.act_id, tm.group("rest") if tm else quote) if t.act_id else None
        return [_it(_ap(t.act_id, "duty_basis"), v)] if v else []
    try:
        fields = _slot_paths(q, case)
        its, _c, fol, _fl = QS.answer(t.key, q, case, quote, _copy.deepcopy(st), lambda *_a, **_k: [])
    except Exception:  # noqa: BLE001
        return []
    its = [i for i in its if i["path"] in fields or i["path"].startswith(("/case/", "/subject/"))]
    if fol or not its or not all(_route_fits(_SHAPE_OF.get(i["path"].rsplit("/", 1)[-1], ""), str(i["value"])) for i in its):
        return []
    return its


def _fix_fields(case: dict) -> list[tuple[str, str, int | None]]:
    """옛 값과 견줄 기록(행위 칸 제외): (경로, 값, 자료 순번)."""
    out: list[tuple[str, str, int | None]] = []
    for scope, d in (("subject", case.get("subject") or {}), ("case", case.get("case_fields") or {})):
        for k, c in d.items():
            if isinstance(c, dict) and c.get("knowledge_state") == "known" and isinstance(c.get("value"), str) and c["value"]:
                out.append((f"/{scope}/{k}", c["value"], None))
    for n, m in enumerate(case.get("materials") or [], 1):
        for k in ("name", "made_date"):
            v = cells.val(m["fields"], k)
            if isinstance(v, str) and v:
                out.append((f"/materials/{m['id']}/{k}", v, n))
    for p in case.get("parties") or []:
        for k, c in (p.get("fields") or {}).items():
            if isinstance(c, dict) and c.get("knowledge_state") == "known" and isinstance(c.get("value"), str) and c["value"]:
                out.append((f"/parties/{p['id']}/{k}", c["value"], None))
    return out


_OLD_MARK = re.compile(r"(?:은|는|이|가|을|를|도|만|에|에서|으로|로|께|한테|에게)$")
_SAID_BEFORE = {"아까", "앞서", "방금", "원래", "처음", "분명", "분명히"}  # 앞서 한 말을 가리키는 부사(닫힌 부류) — 옛 값의 일부가 아니다


def _old_part(pre: str, v: str) -> str | None:
    """견주어 말한 옛 값이 적힌 값 v에 낱말째 그대로 있으면 그 구절. 말한 옛 값은 A쪽 끝에서 조사가 붙지 않은 낱말이 이어진
    구절 전체다('장소는 연대 회의실' → '연대 회의실'): 그 구절 전체가 v에 있어야 한다 — 끝 낱말만 같은 것('회의실')은 다른 값을
    말한 것이다(2026-12-07 감사, 2026-12-06 규칙 '고치기 전 값이 지금 값과 맞을 때만'). 마지막 낱말은 말한 꼴과 조사를 뗀 꼴을
    차례로 본다('보급과'의 '과'는 조사가 아니라 부서 이름의 끝일 수 있다). 다른 낱말의 일부('보급'과 '보급담당관')는 옛 값이 아니다."""
    words = pre.split()
    i = len(words) - 1
    while i > 0 and not _OLD_MARK.search(words[i - 1]) and words[i - 1] not in _SAID_BEFORE:
        i -= 1
    tail = words[i:]
    if not tail:
        return None
    for last in dict.fromkeys((tail[-1], revise_words._strip_josa(tail[-1])[0])):  # noqa: SLF001
        cand = " ".join([*tail[:-1], last])
        if len(_sq(cand)) >= 2 and re.search(r"(?<![가-힣A-Za-z0-9])" + re.escape(cand) + r"(?![가-힣A-Za-z0-9])", v):
            return cand
    return None


def _field_named(case: dict, path: str, clause: str) -> bool:
    """마디에 그 칸을 가리키는 말이 있는가: 칸 이름표의 낱말(프로그램 이름표에서 읽음), 사람 칸은 그 사람을 가리키는 말(관계·별칭)."""
    k = path.rsplit("/", 1)[-1]
    words = {w for lab in F.field_labels([path]) for w in _WORD2.findall(lab)}
    if path.startswith("/case/") and k in P.FIELDS:
        words |= set(P.label_grams(k)) | set(_KIND_WORDS.get(P.FIELDS[k][1], ()))
    if path.startswith("/subject/"):
        words |= {"이름"} if k == "name" else set()
        words |= {w for lab in F.field_labels([re.sub(r"_at_act$", "", path)]) for w in _WORD2.findall(lab)}
    if path.startswith("/parties/"):
        pid = path.split("/")[2]
        p = next((x for x in case.get("parties") or [] if x["id"] == pid), None)
        if p:
            words |= {w for key in ("relation", "alias") for w in _WORD2.findall(str(cells.val(p["fields"], key) or ""))}
    return any(_word_occurs(w, clause) for w in words if len(w) >= 2)


_OWN_WORDS: dict[str, set[str]] | None = None


def _label_owners() -> dict[str, set[str]]:
    """칸 이름표 낱말 → 그 낱말을 쓰는 칸들(프로그램 칸 이름표에서 읽음). 여러 칸에 두루 나오는 낱말('확인·여부·일시')은 한 칸을 가리키지 못한다."""
    global _OWN_WORDS  # noqa: PLW0603
    if _OWN_WORDS is None:
        own: dict[str, set[str]] = {}
        for key, spec in F.FIELDS.items():
            for w in _WORD2.findall(spec.label):
                own.setdefault(w, set()).add(re.sub(r"_at_act$", "", key.split("/", 1)[-1]))
        _OWN_WORDS = own
    return _OWN_WORDS


def _names_other_field(case: dict, path: str, side_a: str, old: str) -> bool:
    """견주어 고친 말의 A 쪽에서 옛 값 앞에 주제어('○○은/는/을/를/이/가')가 있고, 그 ○○이 이 칸이 아닌 다른 칸 하나의 이름인가
    ('집행 여건은 없음에서 휴가 예정으로' — 옛 값 '없음'이 우연히 같은 형사처벌 칸을 고치지 않는다, 2026-12-07 3차 점검).
    주제어가 어느 칸의 이름도 아니면(사람 이름·가리키는 말) 예전처럼 옛 값만 본다."""
    head = side_a[: side_a.rfind(old)] if old in side_a else ""
    m = re.search(r"(\S(?:.*\S)?)(?:은|는|을|를|이|가)\s*$", head.strip())
    if not m or _field_named(case, path, m.group(1)):
        return False
    own = _label_owners()
    return any(len(ks) == 1 and _word_occurs(w, m.group(1)) for w, ks in own.items())


def _new_date(bare: str, sp, v: str) -> str | None:
    """마디에 옛 날짜와 새 날짜가 하나씩 있으면 새 날짜."""
    ds = when.parse(bare, int(v[:4])).dates
    if v in ds and len(set(ds)) == 2 and (not sp or v in when.parse(sp[0], int(v[:4])).dates):
        return next(d for d in ds if d != v)
    return None


def _new_code(bare: str, sp, v: str) -> str | None:
    """마디에 옛 번호(군번 등)와 같은 꼴의 다른 번호가 하나 있으면 그 번호."""
    codes = _CODE.findall(bare)
    new = {c for c in codes if c != v and c.count("-") == v.count("-")}
    return new.pop() if v in codes and (not sp or v in _CODE.findall(sp[0])) and len(new) == 1 else None


def _new_rank(bare: str, sp, v: str) -> str | None:
    """마디에 옛 계급과 다른 계급이 하나 있으면 그 계급(줄임말과 정식 명칭은 같은 값: '상병' = '상등병', 2026-12-07 감사)."""
    now = _ranks.canonical(v)
    ranks = lambda t: [r for r in (_ranks.canonical(m.group(0)) for m in re.finditer(_ranks.ALT, t)) if r]  # noqa: E731
    said = ranks(bare)
    new = {r for r in said if r != now}
    return new.pop() if now in said and len(new) == 1 and (not sp or now in ranks(sp[0])) else None


def _new_words(case: dict, path: str, v: str, a: str, sp) -> str | None:
    """적힌 값 v에서 옛 낱말 a만 새 말로 바꾼 값."""
    if _names_other_field(case, path, sp[0], a):
        return None
    b = _new_text(sp[1]) or revise_words.new_value(sp[1])  # '…로 바꿔 주세요'·'…로 잘못 들어갔어요'면 그 앞, 아니면 서술어를 뗀 값
    return v.replace(a, b, 1) if b and _sq(b) != _sq(a) and len(b) <= 40 and _sq(b) not in _sq(v) else None


def _new_whole(bare: str, v: str) -> str | None:
    """마디에 적힌 값 v가 통째로 들어 있으면 새 값."""
    if len(_sq(v)) < 4 or _sq(v) not in _sq(bare):
        return None
    new = _new_text(bare)
    return new if new and _sq(new) != _sq(v) and len(new) <= 40 else None


def _one_fact(hits: list[tuple[str, str]]) -> bool:
    """고칠 칸이 한 사실인가. 같은 사실을 두 칸에 적은 것(지금 소속과 비위 당시 소속이 같았던 경우)은 함께 고친다."""
    paths = {p for p, _n in hits}
    return len({re.sub(r"_at_act$", "", p) for p in paths}) == 1 and len({n for _p, n in hits}) == 1 and len(paths) == len(hits)


def _fix_by_old_value(case: dict, unit: str) -> list[dict] | None:
    """① 옛 값이 마디에 그대로 있는 칸 하나 → 새 값."""
    nth = _nth(unit)
    bare = _bare(unit)
    sp = revise_text._split_contrast(bare)  # noqa: SLF001
    # 견주어 말했으면('A가 아니라 B', 'A라고 했는데 B') 옛 값은 A 쪽에 있어야 한다: 새 값 B가 우연히 다른 칸의 값과 같다고
    # 그 칸을 A로 되돌리지 않는다(날짜·번호·계급 공통, 2026-12-07 2차 점검).
    # 'A가 아니라 B'는 지금 답 안의 설명일 수도 있다('대대 본부 회의실이 아니라 그 옆이에요'): 그 칸을 가리키는 말이 있을 때만 고친다.
    # 앞서 한 말을 가리킨 꼴('A라고 했는데 B')은 옛 값이 맞으면 된다(2026-12-06 규칙의 두 근거, 2026-12-07 감사)
    named = (lambda path: _field_named(case, path, bare)) if revise_text.contrast_kind(bare) == "nb" else (lambda _path: True)
    hits: list[tuple[str, str]] = []
    act_days = {cells.val(a["fields"], k) for a in case.get("acts") or [] for k in ("date_exact", "date_start", "date_end")}
    for path, v, pos in _fix_fields(case):
        if ISO_DAY.fullmatch(v):
            new = None if v in act_days and not revise_words.OTHER_DT.search(bare) else _new_date(bare, sp, v)
        elif re.fullmatch(r"[\dA-Za-z]+(?:-[\dA-Za-z]+)+", v):
            new = _new_code(bare, sp, v)
        elif _ranks.is_rank(v):
            new = _new_rank(bare, sp, v)
            new = new if new and named(path) else None
        else:
            # 견주어 말한 고침('소속을 보급과라고 했는데 정비과예요', '두 번째 자료는 진술서가 아니라 진술조서예요'):
            # 옛 값 A가 적힌 값의 낱말(전체 또는 일부)이면 그 낱말만 B로 바꾼다(2026-12-07 감사 — 값 전체를 다시 말하지 않아도 됨)
            other = pos is not None and nth is not None and pos != nth  # 다른 번째를 가리켰다
            a = _old_part(sp[0], v) if sp and not other and named(path) else None
            new = _new_words(case, path, v, a, sp) if a else _new_whole(bare, v)
        if new:
            hits.append((path, new))
    return [_it(p, n) for p, n in hits] if _one_fact(hits) else None


def _fix_halves(unit: str) -> tuple[str, str] | None:
    """고쳤다고 밝힌 말 → (칸을 가리킨 앞말, 새 값을 말한 뒷말)."""
    parts = _ADMIT.split(unit)
    if len(parts) >= 2 and parts[-1].strip():
        return " ".join(parts[:-1]), parts[-1].strip()
    # '(앞에서 고른) 의무 조항은 제26조 말고 제27조로 바꿔 주세요': 주제어가 칸 이름, 나머지가 새 값
    m = _TOPIC.match(unit.strip())
    if not m or not (_CHANGE_REQ.search(m.group("rest")) or _FILL_CUE.search(m.group("topic"))):
        return None
    head, tail = m.group("topic"), m.group("rest").strip()
    nb = _NB_SPLIT.match(tail)  # 'A 말고 B로' — 새 값은 B
    moved = None if nb or revise_text.contrast_kind(tail) != "moved" else revise_text._split_contrast(tail)  # noqa: SLF001 — 'A에서 B로 바꿔' — 새 값은 B
    tail = nb.group("post") if nb else (moved[1] if moved else tail)
    tail = tail[:_CHANGE_REQ.search(tail).start()].strip() if _CHANGE_REQ.search(tail) else tail
    return head, tail


def _named_before(case: dict, st: dict, cur: cells.Question, act: dict | None, head: str) -> list:
    """앞말에 칸 이름 낱말이 든, 이미 답한 앞 질문: ((맞은 낱말 수, 글자 수), 질문, 칸 경로)."""
    found = []
    for slot in QS.ordered("reread"):
        if slot == cur.slot:
            continue
        q = cells.Question(slot, C.ASK.get(slot, ""), None, act["id"] if act and QS.of(slot).per_act else None)
        if QS.of(slot).per_act and not q.act_id:
            continue
        try:
            fields = [i["path"] for i in QS.unknown_early(q, case)[0]]
        except Exception:  # noqa: BLE001
            continue
        if not fields or not all(_known_path(case, pth) for pth in fields if not pth.endswith("criminal_status")):
            continue
        words = {w for lab in QS.labels(q, case, st) for w in _WORD2.findall(lab)} | _question_words(q.text)
        # 붙여 쓴 이름표 낱말은 띄어 말해도 같은 낱말이다('비위유형' ↔ '비위 유형'). 더 길게 맞은 이름이 더 구체적인 단서다
        got = [w for w in words if len(w) >= 2 and (_word_occurs(w, head) or _compound_head(w, head)
                                                    or (len(w) >= 4 and w in re.sub(r"\s+", "", head)))]
        if got:
            found.append(((len(got), sum(map(len, got))), q, fields))
    return found


def _reread_as(db, case: dict, st: dict, q: cells.Question, fields: list[str], tail: str) -> list[dict]:
    """뒷말을 그 질문의 규칙으로 읽는다. 읽히지 않거나 되물어야 하면 빈 목록."""
    if q.slot == "duty":  # 의무 조항은 추천 번호·조문 번호로 고른다(문장을 그대로 적지 않음)
        v = _duty_read(db, case, q.act_id, tail)
        return [_it(_ap(q.act_id, "duty_basis"), v)] if v else []
    try:
        its, _cands, fol, _fl = QS.answer(q.slot, q, case, tail, _copy.deepcopy(st), lambda *_a, **_k: [])
    except Exception:  # noqa: BLE001
        return []
    # 그 질문의 규칙이 함께 정하는 사건 칸(건의 → 서면경고 여부)도 받는다. 행위 칸은 그 질문의 칸만
    its = [i for i in its if i["path"] in fields or i["path"].startswith(("/case/", "/subject/")) or any(
        i["path"].startswith(f.rsplit("/", 1)[0] + "/") and i["path"].endswith(f.rsplit("/", 1)[1]) for f in fields)]
    # 항목 꼴이 아닌 값(소속에 '갑질로 넣어 주세')은 그 칸을 고친 말이 아니다
    fits = all(_route_fits(_SHAPE_OF.get(i["path"].rsplit("/", 1)[-1], ""), str(i["value"])) for i in its)
    return its if its and not fol and fits else []


def _fix_reread(case: dict, step: int, st: dict, cur: cells.Question, unit: str, db=None) -> list[dict] | None:
    """③ 고쳤다고 밝힌 뒤의 말을, 그 칸 이름이 든 앞 질문 하나의 규칙으로 다시 읽는다."""
    halves = _fix_halves(unit)
    if halves is None:
        return None
    head, tail = halves
    found = _named_before(case, st, cur, _acts_said(case, cur, unit), head)
    # 칸 이름이 든 앞 질문 가운데 그 질문의 규칙이 뒤의 말을 읽어 내는 것만(여럿이면 칸 이름 낱말이 가장 많이 겹친 하나)
    read = [(hits, its) for hits, q, fields in found if (its := _reread_as(db, case, st, q, fields, tail))]
    if not read:
        return None
    best = max(h for h, _i in read)
    top = [its for h, its in read if h == best]
    return top[0] if len(top) == 1 else None


def _compound_head(w: str, text: str) -> bool:
    """붙여 쓴 합성 명사의 앞 낱말('의무조항'의 '의무', '건명번호'의 '건명'): 낱말 첫머리에 있고 뒤에 두 글자 이상 이어진다
    ('의무대'처럼 한 글자가 붙은 말은 다른 낱말이라 보지 않는다)."""
    for t in _WORD2.findall(text):
        t = _HEAD_JOSA.sub("", _STEM_JOSA.sub("", t))
        if t.startswith(w) and len(t) - len(w) >= 2:
            return True
    return False


def _fix_resolve(case: dict, step: int, st: dict, cur: cells.Question, unit: str, fields_only: bool = False, db=None) -> list[dict] | None:
    got = _fix_by_old_value(case, unit)
    if fields_only:
        return got
    # ② 행위 칸: 그 값의 종류를 가리키는 낱말이 있거나, 견주어 말한 옛 값이 행위 칸의 값일 때만.
    # ①에서 사람 칸(피해자 계급 등)을 고쳤어도 같은 사실이 혐의사실 글에 적혀 있으면 함께 고친다('피해자가 일병이 아니라 이병')
    if revise_words._CUE_RX.search(_bare(unit)) or revise_text.old_in_acts(case, _bare(unit)):  # noqa: SLF001
        rv = RV.read(case, unit, _nth(unit))
        if rv.items and not rv.ask:
            have = {i["path"] for i in got or []}
            return (got or []) + [i for i in rv.items if i["path"] not in have] + (
                [_it("/case/allegation_change", "changed")] if step == 4 and cells.rec(case["case_fields"], "allegation_change") else [])
    return got or _fix_reread(case, step, st, cur, unit, db)
