"""앞서 답한 칸을 고쳐 말한 말 읽기('A가 아니라 B', '…라고 했는데', '…정정할게요', 일시의 일부만 고치기)."""
from __future__ import annotations

import copy as _copy
import dataclasses
import re

from ..domain import fields as F, ranks as _ranks
from . import copy as C, early as EY, intent as I, interpret as R, late, place as P, questions as QS, revise as RV, shape as SH, when
from .engine_base import Extractor, _LABEL_PATH
from .engine_ctx import _act
from .engine_public import _SHAPE_OF, _label_items, _route_fits
from .engine_read import _HEAD_JOSA, _STEM_JOSA, _question_words
from .read_base import _WORD2, _ap, _nth
from .engine_text import _bare, _it
from .engine_slots import _CHANGE_REQ
from .interpret import _FIX_CUE, _known_path, _slot_paths
from .questions.step2 import _duty_read
from .read_common import _KIND_WORDS, _TOPIC, _word_occurs
from .revise import _sq
from ..domain.util import ISO_DAY
from . import cells

_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+|\n")


def _fix_items(case: dict, step: int, st: dict, t: "R.Target", quote: str, extractor: Extractor) -> list[dict]:
    """이미 입력된 값을 고쳐 말한 조각 → 반영할 항목. 말로 고치기(edit)와 같은 길로 읽는다. 일시는 말한 부분만 바꾼다."""
    if t.key in P.FIELDS:  # 5~10단계 값 칸
        kind = P.FIELDS[t.key][1]
        if kind in ("date", "datetime", "delivery"):
            old = late.dt_parts(str(cells.val(case["case_fields"], t.key) or ""))
            new = late.dt_parts(quote)
            pp = {k: new[k] or old[k] for k in old}
            if not any(new.values()) or not pp["y"] or not pp["md"] or (kind != "date" and not pp["hm"]):
                return []
            return [_it(f"/case/{t.key}", f"{pp['y']:04d}-{pp['md']}" + (f" {pp['hm']}" if kind != "date" else ""))]
        pl = P.verify({"values": [{"field": t.label, "quote": quote}]}, quote, [t.key])
        return [_it(f"/case/{k}", v) for k, v in pl.items]
    if t.key in _LABEL_PATH:  # 인적사항·장소·상대방
        more, fol, _s = _label_items(case, cells.Question("done", ""), quote, t.key, quote, _copy.deepcopy(st))
        return [] if fol else more
    return []


# ---- 답 속의 고쳐 말하기(2026-12-06): '한 번이요. 근데 장소가 2생활관이 아니라 3생활관이에요.' ----
# 한 문장이 'A가 아니라 B' 꼴이고 (1) 그 문장에 이미 입력된 칸의 이름표 낱말(또는 그 칸 종류를 가리키는 말)이 있으며
# (2) A가 그 칸의 지금 값(날짜·시각은 말한 부분)과 맞을 때만 그 칸을 B로 고친다. 둘 중 하나라도 아니면 건드리지 않는다(그 문장은 답으로 남는다).
_NB_SPLIT = re.compile(r"^(?P<pre>.+?)(?:이|가|은|는)?\s*(?:아니라|아니고|말고)\s*,?\s*(?P<post>.+)$")
_LEAD_IN = re.compile(r"^(?:(?:아|어|음|참|근데|그런데|그리고|그리구|참고로|다만|그리고요)[\s,]+)+")
_NEW_END = re.compile(r"\s*(?:(?:으)?로\s*(?:바뀌|변경|정정|수정|고쳐|바꿔)\S*(?:\s+주\S*)?|(?:이)?(?:었|였)(?:네요|군요|어요|습니다|음|다|대요|답니다|" + SH.RECALL + r"요|구요|고요|네|어)"
                      r"|이에요|예요|이야|입니다|이래요|이요|요|임|야)\s*[.!~…]*$")
_DAY_ONLY = re.compile(r"(?<![\d월])\s*(\d{1,2})\s*일(?![\d가-힣]*\s*(?:전|후|뒤|간|동안))")
_TEXT_KINDS = ("text", "place", "short", "authority", "committee")


def _dt_old_matches(value: str, pre: str) -> bool:
    """고치기 전 값으로 말한 날짜·시각이 지금 값과 맞는가(말한 부분은 모두 같아야 한다)."""
    p = late.dt_parts(pre)
    day = None if p["md"] else next((int(m.group(1)) for m in _DAY_ONLY.finditer(pre)), None)
    said_any = bool(p["md"] or p["hm"] or day)
    return (said_any and (not p["y"] or value[:4] == f"{p['y']:04d}") and (not p["md"] or value[5:10] == p["md"])
            and (not p["hm"] or value[11:16] == p["hm"]) and (day is None or value[8:10] == f"{day:02d}"))


def _dt_merge(value: str, post: str, with_time: bool) -> str | None:
    """새로 말한 부분만 바꾼 날짜(·시각). 새로 말한 것이 없거나 시각이 필요한데 없으면 None."""
    n = late.dt_parts(post)
    day = None if n["md"] else next((int(m.group(1)) for m in _DAY_ONLY.finditer(post)), None)
    if not (n["y"] or n["md"] or n["hm"] or day):
        return None
    y = f"{n['y']:04d}" if n["y"] else value[:4]
    md = n["md"] or (value[5:8] + f"{day:02d}" if day else value[5:10])
    hm = n["hm"] or value[11:16]
    if len(y) != 4 or len(md) != 5 or (with_time and len(hm) != 5):
        return None
    return f"{y}-{md}" + (f" {hm}" if with_time else "")


def _acts_said(case: dict, cur: cells.Question, text: str) -> dict | None:
    """말이 가리키는 일: 'N번째'라고 했으면 그 일, 아니면 지금 묻는 일, 일이 하나면 그 일."""
    acts = case.get("acts") or []
    n = _nth(text)
    if n:
        return next((a for a in acts if a["position"] == n), None)
    return _act(case, cur.act_id) if cur.act_id else (acts[0] if len(acts) == 1 else None)


def _fixable(case: dict, step: int, act: dict | None) -> list[tuple[str, str, object, set]]:
    """고쳐 말할 수 있는 지금 값: (종류, 열쇠, 지금 값, 그 칸을 가리키는 낱말)."""
    cands: list[tuple[str, str, object, set]] = []  # (종류, 열쇠, 지금 값, 단서 낱말)
    for lab in ("소속", "계급", "성명", "직책", "군번"):
        v = cells.val(case["subject"], _LABEL_PATH[lab].rsplit("/", 1)[1])
        if v not in (None, ""):
            cands.append(("rank" if lab == "계급" else "subject", lab, v, {lab} | ({"이름"} if lab == "성명" else set())))
    for k, (_lab, kind, s_) in P.FIELDS.items():
        v = cells.val(case["case_fields"], k)
        if s_ == step and isinstance(v, str) and v:
            cands.append((kind, k, v, P.label_grams(k) | set(_KIND_WORDS.get(kind, ()))))
    if act:
        loc = cells.val(act["fields"], "location")
        if loc:
            cands.append(("location", act["id"], loc, set(_KIND_WORDS["location"])))
        if cells.val(act["fields"], "date_mode") == "exact" and cells.val(act["fields"], "date_exact"):
            tt = cells.val(act["fields"], "time_text") or ""
            cands.append(("when", act["id"], cells.val(act["fields"], "date_exact") + (f" {tt}" if re.fullmatch(r"\d{2}:\d{2}", tt) else ""),
                          set(_KIND_WORDS["when"])))
    return cands


def _old_said(kind: str, v: object, pre: str) -> bool:
    """'A가 아니라 B'의 A가 지금 값과 맞는가."""
    if kind in ("date", "datetime", "delivery", "when"):
        return _dt_old_matches(str(v), pre)
    if kind == "rank":
        return any(_ranks.canonical(t) == v for t in re.findall(r"[가-힣()<>]+", pre))
    return len(_sq(v)) >= 2 and _sq(v) in _sq(pre)


def _fixed_items(case: dict, st: dict, kind: str, key: str, v: object, post: str) -> list[dict]:
    """'A가 아니라 B'의 B로 그 칸을 고칠 항목. 새 값으로 읽을 수 없으면 빈 목록."""
    if kind in ("date", "datetime", "delivery"):
        nv = _dt_merge(str(v), post, kind != "date")
        return [_it(f"/case/{key}", nv)] if nv and nv != v else []
    if kind == "when":
        nv = _dt_merge(str(v), post, False)
        nt = late.dt_parts(post)["hm"]
        return ([_it(_ap(key, "date_exact"), nv)] if nv and nv != str(v)[:10] else []) + (
            [_it(_ap(key, "time_text"), nt)] if nt and nt != str(v)[11:16] else [])
    new = _NEW_END.sub("", re.split(r"(?<=[.!?])\s+", post.strip())[0]).strip(" .!~,")
    if not new or len(new) > 40 or _sq(new) == _sq(v):
        return []
    if kind in ("subject", "rank"):
        more, fol, _s = _label_items(case, cells.Question("done", ""), new, key, new, _copy.deepcopy(st))
        return [] if fol else more
    if kind == "location":
        a = _act(case, key)
        return [_it(_ap(key, k), c["value"].replace(str(v), new)) for k, c in a["fields"].items()
                if isinstance(c, dict) and c.get("knowledge_state") == "known" and isinstance(c.get("value"), str) and str(v) in c["value"]]
    if kind in _TEXT_KINDS:
        pl = P.verify({"values": [{"field": P.FIELDS[key][0], "quote": new}]}, new, [key])
        return [_it(f"/case/{k}", x) for k, x in pl.items]
    return []


def _inline_fixes(case: dict, step: int, st: dict, cur: cells.Question, ftext: str) -> tuple[str, list[dict]]:
    """답에 섞인 고쳐 말하기 문장을 떼어 반영할 항목으로 만든다. 반환: (남은 말, 항목)."""
    sents = [x for x in _SENT_SPLIT.split(ftext.strip()) if x.strip()]
    keep: list[str] = []
    items: list[dict] = []
    for sent in sents:
        m = _NB_SPLIT.match(_LEAD_IN.sub("", _bare(sent).strip()))
        got: list[dict] = []
        if m:
            pre = m.group("pre")
            hit = [(kind, key, v) for kind, key, v, cues in _fixable(case, step, _acts_said(case, cur, pre))
                   if any(c in pre for c in cues) and _old_said(kind, v, pre)]
            if len(hit) == 1:
                got = _fixed_items(case, st, *hit[0], m.group("post"))
        have = {i["path"] for i in items}
        got = [i for i in got if i["path"] not in have]
        if got:
            items += got
        else:
            keep.append(sent)
    return " ".join(keep), items


# ---- 앞 답을 고쳐 말한 마디(2026-12-07, 제안 3 '고쳐 말하기 한 경로') ----
# 지금 질문의 답과 함께 앞서 답한 칸을 고쳐 말한 꼴('1번으로 하고, 군번을 잘못 불렀어요. 09-123456이 아니라 09-123465입니다').
# 고쳐 말한 마디를 떼어 어느 칸인지 가린다 — 문장 목록이 아니라 다음 근거로만:
#  ① 옛 값: 이미 기록된 값(인적사항·사건·자료·관련자 칸)이 마디에 그대로 있다(날짜는 날짜로 견줌). 새 값은 같은 꼴의 다른 값.
#  ② 혐의사실: 행위 칸의 값을 고친 말(혐의사실 해석기 revise.read). 그 값의 종류를 가리키는 낱말('시각·금액·횟수')이 있을 때만.
#  ③ 칸 이름: 고쳤다고 밝힌 마디('…없다고 했는데', '…정정할게요') 뒤의 말을, 그 칸 이름이 든 앞 질문의 규칙으로 다시 읽는다.
# 가릴 수 없으면 떼지 않는다(예전처럼 '어떤 내용을 어떻게 고칠까요?').


_FILL_CUE = re.compile(r"모른다고|모르겠다고|없다고|비워\s*(?:둔|뒀|놓은|놨)|미정이라고")
_FIX_REQ_END = re.compile(r"(?:고쳐|수정|정정|바꿔|변경)\s*(?:을\s*)?(?:해\s*)?(?:주시고|주고|부탁드리고|부탁하고|하시고|드리고|하고)(?:요)?(?=[\s,]|$)")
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


def _fix_split(text: str) -> list[str]:
    """문장 → 마디. 고쳐 달라는 말 뒤에 이어진 말('…고쳐 주시고 의무 조항은 …')과 쉼표 뒤는 따로."""
    out: list[str] = []
    for sent in _SENT_SPLIT.split((text or "").strip()):
        rest = sent.strip()
        while rest:
            m = _FIX_REQ_END.search(rest)
            if not m or not rest[m.end():].strip(" ,."):
                break
            out.append(rest[:m.end()].strip())
            rest = rest[m.end():].lstrip(" ,")
        out += [x.strip() for x in re.split(r"(?<=,)\s+", rest) if x.strip()]
    return out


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
    for last in dict.fromkeys((tail[-1], RV._strip_josa(tail[-1])[0])):  # noqa: SLF001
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
    b = _new_text(sp[1]) or RV.new_value(sp[1])  # '…로 바꿔 주세요'·'…로 잘못 들어갔어요'면 그 앞, 아니면 서술어를 뗀 값
    return v.replace(a, b, 1) if b and _sq(b) != _sq(a) and len(b) <= 40 and _sq(b) not in _sq(v) else None


def _new_whole(bare: str, v: str) -> str | None:
    """마디에 적힌 값 v가 통째로 들어 있으면 새 값."""
    if len(_sq(v)) < 4 or _sq(v) not in _sq(bare):
        return None
    new = _new_text(bare)
    return new if new and _sq(new) != _sq(v) and len(new) <= 40 else None


def _fix_by_old_value(case: dict, unit: str) -> list[dict] | None:
    """① 옛 값이 마디에 그대로 있는 칸 하나 → 새 값."""
    nth = _nth(unit)
    bare = _bare(unit)
    sp = RV._split_contrast(bare)  # noqa: SLF001
    # 견주어 말했으면('A가 아니라 B', 'A라고 했는데 B') 옛 값은 A 쪽에 있어야 한다: 새 값 B가 우연히 다른 칸의 값과 같다고
    # 그 칸을 A로 되돌리지 않는다(날짜·번호·계급 공통, 2026-12-07 2차 점검).
    # 'A가 아니라 B'는 지금 답 안의 설명일 수도 있다('대대 본부 회의실이 아니라 그 옆이에요'): 그 칸을 가리키는 말이 있을 때만 고친다.
    # 앞서 한 말을 가리킨 꼴('A라고 했는데 B')은 옛 값이 맞으면 된다(2026-12-06 규칙의 두 근거, 2026-12-07 감사)
    named = (lambda path: _field_named(case, path, bare)) if RV.contrast_kind(bare) == "nb" else (lambda _path: True)
    hits: list[tuple[str, str]] = []
    act_days = {cells.val(a["fields"], k) for a in case.get("acts") or [] for k in ("date_exact", "date_start", "date_end")}
    for path, v, pos in _fix_fields(case):
        if ISO_DAY.fullmatch(v):
            new = None if v in act_days and not RV.OTHER_DT.search(bare) else _new_date(bare, sp, v)
        elif re.fullmatch(r"[\dA-Za-z]+(?:-[\dA-Za-z]+)+", v):
            new = _new_code(bare, sp, v)
        elif _ranks.is_rank(v):
            new = _new_rank(bare, sp, v)
            new = new if new and named(path) else None
        else:
            # 견주어 말한 고침('소속을 보급과라고 했는데 정비과예요', '두 번째 자료는 진술서가 아니라 진술조서예요'):
            # 옛 값 A가 적힌 값의 낱말(전체 또는 일부)이면 그 낱말만 B로 바꾼다(2026-12-07 감사 — 값 전체를 다시 말하지 않아도 됨)
            a = _old_part(sp[0], v) if sp and named(path) and not (pos is not None and nth is not None and pos != nth) else None
            new = _new_words(case, path, v, a, sp) if a else _new_whole(bare, v)
        if new:
            hits.append((path, new))
    # 같은 사실을 두 칸에 적은 것(지금 소속과 비위 당시 소속이 같았던 경우)은 함께 고친다
    groups = {re.sub(r"_at_act$", "", p) for p, _n in hits}
    if len(groups) == 1 and len({n for _p, n in hits}) == 1 and len({p for p, _n in hits}) == len(hits):
        return [_it(p, n) for p, n in hits]
    return None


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
    moved = None if nb or RV.contrast_kind(tail) != "moved" else RV._split_contrast(tail)  # noqa: SLF001 — 'A에서 B로 바꿔' — 새 값은 B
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
    if RV._CUE_RX.search(_bare(unit)) or RV.old_in_acts(case, _bare(unit)):  # noqa: SLF001
        rv = RV.read(case, unit, _nth(unit))
        if rv.items and not rv.ask:
            have = {i["path"] for i in got or []}
            return (got or []) + [i for i in rv.items if i["path"] not in have] + (
                [_it("/case/allegation_change", "changed")] if step == 4 and cells.rec(case["case_fields"], "allegation_change") else [])
    return got or _fix_reread(case, step, st, cur, unit, db)


_FIX_VERB = re.compile(r"수정|고치|고칠|고쳐|고친|바꾸|바꿀|바꿔|정정|변경")


def _no_fix(clause: str) -> bool:
    """고칠 것이 없다는 마디('진술서는 수정할 게 없고요', '바꿀 필요 없어요'): 고치는 동사가 있어도 마디의 서술어가 부정이고
    견주어 말한 꼴('A가 아니라 B')이 아니면 앞 답을 고친 말이 아니다(2026-12-07 감사)."""
    b = _bare(clause)
    return bool(_FIX_VERB.search(b)) and EY.neg_end(b) and RV._split_contrast(b) is None  # noqa: SLF001


_ADMIT_ONLY = re.compile(r"잘못|틀렸|틀린|착오|오타|실수")
_HAS_VALUE = re.compile(r"\d|[일이삼사오육칠팔구십]\s*(?:번|회|월|일|시)")
_NOT_SO = re.compile(r"(?:^|\s)(?:아닌|아니|아닙|아니에|아니예|아녜|아녔|아니었)\S*[\s.!~]*$")


def _admits_only(piece: str) -> bool:
    """앞 답이 틀렸다·고쳐야 한다고만 한 말(새 값 없음): '제가 잘못 적었네요', '고쳐야 할 것 같아요', '아닌 것 같아요'.
    꼴: 값(숫자)·'…로 (고쳐)'의 새 값·견준 꼴('A가 아니라 B')이 없고, 서술어가 잘못을 밝힌 말·고치는 동사·'아니다'다."""
    b = _bare(piece).strip()
    if not b or _HAS_VALUE.search(b) or _new_text(b) or RV._split_contrast(b) is not None:  # noqa: SLF001
        return False
    core = SH.unhedge(b)
    return bool(_ADMIT_ONLY.search(core) or _FIX_VERB.search(core) or _NOT_SO.search(core))


def _guessed_fix(clause: str) -> bool:
    """고쳐 넣을 값을 가능성으로만 말한 마디인가('09-123465일 수도 있어요', '22시일지도 몰라요'). 넣지 않고 알린다.
    누그러뜨린 끝맺음('…로 고쳐야 할 것 같아요', '70만원인 것 같습니다')은 단정을 부드럽게 한 말이라 고친다(2026-12-07 3차 점검)."""
    return SH.conjecture(clause)


def _value_fixes(case: dict, step: int, st: dict, cur: cells.Question, ftext: str, fields_only: bool = False,
                 prior: bool = False, db=None) -> tuple[str, list[dict]]:
    """앞 답을 고쳐 말한 마디를 떼어 반영할 항목으로 만든다. 반환: (지금 질문의 답으로 남은 말, 항목).
    fields_only: 옛 값으로만 가린다(달라진 점 질문 — 행위 칸 고치기는 그 질문의 해석기가 한다).
    prior: 이 말의 다른 문장에서 이미 고칠 곳을 찾았다(값 없이 고친다고만 한 마디는 그 고침을 가리킨다)."""
    res = lambda u: _fix_resolve(case, step, st, cur, u, fields_only, db)  # noqa: E731
    clauses = _fix_split(ftext)
    keep: list[str] = []
    items: list[dict] = []
    i = 0
    fixing = lambda c: bool(_FIX_CUE.search(_bare(c))) and not _no_fix(c)  # noqa: E731
    while i < len(clauses):
        if not fixing(clauses[i]):
            keep.append(clauses[i])
            i += 1
            continue
        j = i + 1
        while j < len(clauses) and fixing(clauses[j]):
            j += 1
        if any(_guessed_fix(c) for c in clauses[i:j]):
            # 짐작·가능성으로 말한 고침('09-123465일 수도 있어요', '22시일지도 몰라요')은 넣지 않고, 지금 질문의 답으로도 읽지 않는다.
            # 말없이 버리지 않는다: 넣지 않았다고 알린다(handle이 st["guessed_fix"]를 꺼내 안내)
            st.setdefault("guessed_fix", []).append(" ".join(clauses[i:j]).strip())
            i = j
            continue
        if (keep and keep[-1] == clauses[i - 1] and not any(_HAS_VALUE.search(c) for c in clauses[i:j])
                and _HAS_VALUE.search(clauses[i - 1]) and res(" ".join(clauses[i:j])) is None):
            # 값 없이 고쳐 달라고만 한 말('그거 고쳐 주시고')은 바로 앞 마디를 가리킨다('…21시 30분으로 적었는데 22시 15분이었어요. 그거 고쳐 주시고').
            # 그 마디만으로 고칠 곳을 가릴 수 있으면('두 번째 자료는 진술서가 아니라 진술조서예요') 앞 마디(지금 질문의 답)를 끌어오지 않는다
            back = res(" ".join(clauses[i - 1:j]))
            if back:
                keep.pop()
                have = {x["path"] for x in items}
                items += [x for x in back if x["path"] not in have]
                i = j
                continue
        got = None
        admit = _ADMIT.split(" ".join(clauses[i:j]))[-1]
        if j < len(clauses) and _admits_only(admit) and SH.conjecture(clauses[j]):
            # 고쳐야 한다고만 하고 새 값은 짐작으로 말했다('…고쳐야 할 것 같아요. 12월 22일부터 휴가일 수도 있어요'): 넣지 않는다
            st.setdefault("guessed_fix", []).append(clauses[j].strip())
            i = j + 1
            continue
        if j < len(clauses) and _admits_only(admit):
            # '장소를 2생활관이라고 했는데 제가 잘못 적었네요, 2생활관 앞 복도입니다' — 잘못을 밝힌 말 뒤 마디가 새 값.
            # 잘못을 밝힌 말('제가 잘못 적었네요')은 값이 아니라 빼고 읽는다
            grp = " ".join(clauses[i:j])
            ms = list(_ADMIT.finditer(grp))
            got = res((grp[:ms[-1].end()] if ms else "") + clauses[j]) if ms else res(" ".join(clauses[i:j + 1]))
            j += 1 if got else 0
        got = got or res(" ".join(clauses[i:j]))
        if got is None and j < len(clauses):  # 고친다고만 하고 새 값은 다음 마디에('…없다고 한 거 정정할게요. 어제 … 기소했답니다')
            got = res(" ".join(clauses[i:j + 1]))
            j += 1 if got else 0
        left: list[str] = []
        if got is None and j - i > 1:  # 여러 마디를 한꺼번에 가릴 수 없으면 마디마다
            got = []
            for c in clauses[i:j]:
                g = res(c)
                if g:
                    got += g
                else:
                    left.append(c)
            # 가린 마디가 있으면, 값 없이 고친다고만 한 마디('그거 수정해 주시고', '…잘못 답했네요')는 버린다
            left = [c for c in left if _HAS_VALUE.search(c)] if got or prior or items else clauses[i:j]
            got = got or None
        if got:
            have = {x["path"] for x in items}
            items += [x for x in got if x["path"] not in have]
            keep += left
        elif (prior or items) and not any(_HAS_VALUE.search(c) for c in clauses[i:j]):
            pass  # 앞 문장에서 찾은 고침을 가리키는 말('그거 수정해 주시고', '…잘못 답했네요', '고쳐 주세요')
        else:
            keep += clauses[i:j]
        i = j
    return " ".join(keep), items


# 앞서 답한 일시의 일부만 고쳐 말하기(2026-12-25): '시간은 15시로 바뀌었습니다', '위원회 날짜는 12월 16일로 변경됐어요'
_DT_PART_FIX = re.compile(r"^\s*(?P<lab>[가-힣 ]{0,14}?)\s*(?P<what>시간|시각|날짜|일자|일시)(?:은|는|이|가|만)\s+(?P<post>.+?)\s*(?:으로|로)\s*"
                          r"(?:바뀌|바꼈|바뀐|변경|정정|수정|옮기|옮겼|옮겨|고쳐|고쳤|조정)")


def _dt_part_fix(case: dict, step: int, cur: cells.Question, text: str) -> list[dict] | None:
    """이 단계에 이미 적힌 일시 칸 하나의 말한 부분만 바꾼다(나머지는 그대로). 지금 질문의 칸은 대상이 아니다.
    대상을 하나로 가릴 수 없으면 None(저장하지 않고 예전 흐름에 맡긴다 — 짐작하지 않음)."""
    b = _bare(text).strip()
    if len([x for x in I._SENT.split(b) if x.strip()]) != 1:  # noqa: SLF001
        return None
    m = _DT_PART_FIX.match(b)
    if not m:
        return None
    timed = m.group("what") in ("시간", "시각")
    mine = P.asked(cur.slot)
    cands = []
    for k, (_label, _kind, st_) in P.FIELDS.items():
        v = cells.val(case.get("case_fields") or {}, k)
        if st_ != step or k in mine or P._vtype(k) == "text" or not isinstance(v, str) or len(v) < 10:  # noqa: SLF001
            continue
        if timed and len(v) < 16:
            continue
        cands.append((k, v))
    lab = m.group("lab").strip()
    if len(cands) > 1 and lab:
        cands = [(k, v) for k, v in cands if any(g in lab for g in P.label_grams(k))]
    if len(cands) != 1:
        return None
    k, v = cands[0]
    new = _dt_merge(v, m.group("post"), with_time=len(v) >= 16)
    if not new or new == v:
        return None
    return [_it(f"/case/{k}", new)]


_FROM_OLD = re.compile(r"^(?P<a>.+?)에서\s+(?P<b>\S.*)$")


def _without_old_side(case: dict, act: dict | None, cmd):
    """'장소는 2생활관에서 흡연장으로 바꿔 줘': 'A에서 B'의 A가 그 칸에 지금 적힌 값이면 새 값은 B다(A가 지금 값이 아니면 그대로 —
    '본부에서 떨어진 창고'는 한 값이다). 옛 값은 `_old_part`로 견준다(값 전체 또는 낱말, 2026-12-07 3차 점검)."""
    m = _FROM_OLD.match(cmd.value.strip())
    if not m:
        return cmd
    box = act["fields"] if act else (case.get("subject") if cmd.scope == "subject" else case.get("case_fields")) or {}
    cur = cells.val(box, cmd.key)
    if cmd.key == "act_sentence" or not isinstance(cur, str) or not cur or len(cur) > 40:
        return cmd                       # 문장을 통째로 고치는 말의 '…에서'는 옛 값이 아니다
    a = m.group("a").strip()
    same_rank = _ranks.is_rank(cur) and _ranks.canonical(a) == _ranks.canonical(cur)   # '상병' = '상등병'
    if same_rank or _sq(a) == _sq(cur) or _old_part(a, cur):
        return dataclasses.replace(cmd, value=m.group("b"))
    return cmd
