"""말 해석기에 보일 칸 목록: 지금 질문, 갈림길 너머 다음 질문, 앞서 답한 칸."""
from __future__ import annotations

import copy
import re
from dataclasses import dataclass

from ..domain.casefields import victims
from ..config import env_str
from ..domain.fields import FIELDS as SPEC
from ..domain.util import known
from . import cells, copy as C, place as P, plan, questions as QS
from .engine_base import _LABEL_PATH
from .engine_ctx import _act
from .engine_public import ROUTE_FIELDS
from .engine_read import _V_KEYS
from .engine_slots import _CHANGE_REQ
from .engine_text import _bare


PREV_TARGETS = env_str("DA_INTERPRET_PREV", "1") != "0"  # 평가용: 0이면 '앞서 답한 질문' 자리를 칸 목록에서 뺀다(작은 모델 비교)


@dataclass(frozen=True)
class Target:
    no: int
    kind: str           # now | asked | open | next | filled | label | prev(앞에서 이미 답한 질문 — 고쳐 말할 때만)
    label: str          # 지시문에 보이는 이름
    key: str = ""       # 칸(place.FIELDS의 key·경로) 또는 질문 칸(slot)
    hint: str = ""      # 값의 종류·현재 값·답 예시
    act_id: str | None = None
    text: str = ""      # next: 그 질문의 글(규칙으로 읽을 때 쓴다)


# ---- 미리 보기: 이 단계에서 곧 물을 질문 ----
def _mark(case: dict, items: list[dict]) -> None:
    """사건 사본에서 그 칸을 '답했음'으로 표시한다(미리 보기용. DB에는 쓰지 않는다)."""
    for it in items:
        parts = it["path"].strip("/").split("/")
        cell = {"value": it.get("value"), "knowledge_state": it.get("knowledge_state") or "unknown"}
        if len(parts) == 2 and parts[0] == "subject":
            case["subject"][parts[1]] = cell
        elif len(parts) == 2 and parts[0] == "case":
            case["case_fields"][parts[1]] = cell
        elif len(parts) == 3:
            e = next((x for x in case.get(parts[0]) or [] if x["id"] == parts[1]), None)
            if e is not None:
                e["fields"][parts[2]] = cell


def slot_items(q, case: dict, st: dict) -> tuple[list[dict], list[str]]:
    """그 질문이 채우는 칸(모른다고 답했을 때 '모름'이 되는 칸)과 단계 표시. 질문 → 칸 표를 따로 두지 않고 여기서 읽는다."""
    return QS.unknown_items(q, case, st)


def upcoming(case: dict, step: int, st: dict, cur, limit: int = 5) -> list:
    """지금 질문 다음에 이 단계에서 물을 질문들. 사건 사본에서 지금 질문의 칸을 답한 것으로 표시하고 계획(plan)을 다시 돌린다.
    다음 질문이 그 칸의 값에 달린 갈림길이면(건의: 요구 → 확인서·집행 여건 / 불요구 → 사유·서면경고 → …) 칸 정의의 선택지마다
    따라가 본다(2026-12-07: '징계의결요구로 건의합니다. 참고로 집행 여건은 …'의 뒤 질문을 미리 보지 못하던 결함).
    한쪽 갈래에서만 묻는 질문에는 q.cond = ((칸 경로, 그 선택지들), …)를 붙인다(모두 맞을 때만 쓴다). 모든 갈래에서 묻는 질문은 None."""
    c = copy.deepcopy({k: case.get(k) for k in ("subject", "case_fields", "acts", "parties", "materials", "awards", "members", "votes",
                                                "allegation_snapshot")})
    s = {"flags": list(st.get("flags", [])), "asked_acts": list(st.get("asked_acts", []))}
    out: list = []
    _walk(c, s, cur, step, {(cur.slot, cur.act_id)}, out, limit, _BRANCH_DEPTH)
    return out


_BRANCH_DEPTH = 2  # 갈림길을 몇 겹까지 따라가 볼지(건의 → 서면경고)
_BRANCH_EXTRA = 6  # 갈래마다 더 따라가 볼 수(갈래 앞쪽 질문이 길어도 두 갈래에 공통인 질문을 찾도록)


def _choices(items: list[dict]) -> tuple[str, tuple[str, ...]] | None:
    """미리 보기에서 '답했음'으로 표시한 칸 가운데 선택지가 정해진 사건·인적사항 칸 하나(경로, 선택지)."""
    for it in items:
        parts = it["path"].strip("/").split("/")
        if len(parts) == 2 and parts[0] in ("case", "subject"):
            spec = SPEC.get(f"{parts[0]}/{parts[1]}")
            if spec and spec.type == "enum" and spec.choices:
                return it["path"], spec.choices
    return None


def _reach_cond(path: str, opts, pairs: list[tuple]) -> tuple | None:
    """어떤 질문에 닿은 (선택지, 그 뒤의 조건)들 → 그 질문을 묻는 조건. 모든 선택지에서 조건 없이 닿으면 None."""
    inner = [c for _o, c in pairs]
    vals = {o for o, _c in pairs}
    deeper = inner[0] if all(c == inner[0] for c in inner) else None
    if deeper is None and None in inner:
        # 갈래마다 조건이 다르면(예: 요구 → 바로 / 불요구 → 징계권자가 의결요구로 결정했을 때만, 2026-12-13)
        # 조건 없이 닿는 선택지만 조건으로 둔다(좁게: 조건은 모두 맞을 때만 쓰므로 안전한 쪽)
        vals = {o for o, c in pairs if c is None}
    own = () if vals == set(opts) else ((path, tuple(v for v in opts if v in vals)),)
    return (own + (deeper or ())) or None


def _branches(before: tuple, items: list[dict], flags: list, ch: tuple, step: int, seen: set, out: list, limit: int,
              depth: int) -> None:
    """선택지마다 다음 질문들을 모은다. 모든 선택지에서 (더 깊은 조건 없이) 묻는 질문은 조건 없음(cond=None),
    그 밖의 질문은 cond=((칸 경로, 닿은 선택지들),) + 더 깊은 갈림길의 조건."""
    path, opts = ch
    reach: dict = {}
    order: list = []
    for o in opts:
        cb, sb = copy.deepcopy(before[0]), copy.deepcopy(before[1])
        _mark(cb, [i for i in items if i["path"] != path] + [{"path": path, "value": o, "knowledge_state": "known"}])
        sb["flags"] = sorted(set(sb["flags"]) | set(flags))
        bq = plan.next_question(cb, step, sb)
        if bq is None or (bq.slot, bq.act_id) in seen:
            continue
        sub = [bq]
        _walk(cb, sb, bq, step, seen | {(bq.slot, bq.act_id)}, sub, limit + _BRANCH_EXTRA, depth - 1)
        for x in sub:
            k = (x.slot, x.act_id)
            if k not in reach:
                reach[k] = (x, [])
                order.append(k)
            reach[k][1].append((o, getattr(x, "cond", None)))
    for k in order:
        x, pairs = reach[k]
        x.cond = _reach_cond(path, opts, pairs)
        seen.add(k)
        out.append(x)
        if len(out) >= limit:
            return


def _walk(c: dict, s: dict, q, step: int, seen: set, out: list, limit: int, depth: int) -> None:
    for _ in range(limit + 4):
        try:
            items, flags = slot_items(q, c, s)
        except Exception:  # noqa: BLE001 — 미리 보기는 실패해도 대화를 막지 않는다
            return
        if not items and not flags:
            return
        before = (copy.deepcopy(c), copy.deepcopy(s)) if depth > 0 else None
        _mark(c, items)
        s["flags"] = sorted(set(s["flags"]) | set(flags))
        nq = plan.next_question(c, step, s)
        if nq is None or (nq.slot, nq.act_id) in seen:
            ch = _choices(items) if before else None
            if ch:  # 갈림길: 선택지마다 따라가 본다
                _branches(before, items, flags, ch, step, seen, out, limit, depth)
            return
        seen.add((nq.slot, nq.act_id))
        out.append(nq)
        if len(out) >= limit:
            return
        q = nq


_ASKS = re.compile(r"\?|(?:알려|말씀해|골라|적어|정해)\s*주")


def first_sentence(text: str, limit: int = 70) -> str:
    """질문 글에서 실제로 묻는 문장(물음표나 '알려 주세요'가 있는 첫 문장, 없으면 첫 문장)."""
    sents = [x for x in re.split(r"(?<=[?.!])\s+|\n", (text or "").strip()) if x.strip()]
    t = next((x for x in sents if _ASKS.search(x)), sents[0] if sents else "")
    return t if len(t) <= limit else t[:limit].rstrip() + "…"


# ---- 이 턴의 칸 목록 ----
NEXT_MAX = 4        # 곧 물을 질문은 가까운 것만(지시문 길이)
FILLED_MAX = 6      # 고칠 수 있는 값도 가까운 것만
EXAMPLE_MAX = 40    # 답 보기는 짧은 것만 붙인다
LABEL_STEP_MAX = 2  # 인적사항·장소·상대방을 항목 이름으로 받는 단계(그 뒤 단계에서는 '…로 바꿔 줘'로 고친다)


def _show(v) -> str:
    s = " ".join(str(x) for x in v) if isinstance(v, list) else str(v)
    return s if len(s) <= 30 else s[:30] + "…"


# ---- 앞에서 이미 답한 질문(고쳐 말할 때만 보인다): 엔진 조각(engine_interp)이 여기서 가져다 쓴다 ----
_FIX_CUE = re.compile(r"아니라|아니고|말고|잘못|정정|수정|고쳐|고치|고칠|고친|고쳤|바꿔|바꾸|바꿀|바꾼|바꿨|오타|틀렸|틀린|착오|"
                      r"(?:[다라]고|으로|로)\s*(?:했|말씀드렸|말했|답했|적었|썼|불렀|넣었|알려\s*드렸)\S*?(?:는데|지만)|"
                      # 앞서 모른다고·비워 둔 칸을 채우는 말('아까 모른다고 한 사건번호는 …', '비워 둔 공문 번호가 나왔는데 …')
                      r"모른다고|모르겠다고|비워\s*(?:둔|뒀|놓은|놨)|미정이라고")
PREV_MAX = 8  # 지시문에 보일 '앞에서 답한 질문' 수(가까운 것부터)


def _slot_paths(q: cells.Question, case: dict) -> list[str]:
    """그 질문이 채우는 칸 경로(이미 답한 칸 포함). 피해자 질문은 _unknown_items가 빈 칸만 돌려주므로 칸 전체를 적는다."""
    if q.slot in ("victim_prefs", "victim_request"):
        v = next(iter(victims(case)), None)
        keys = list(_V_KEYS.values()) if q.slot == "victim_prefs" else ["schedule_request_date", "schedule_request_method"]
        return [f"/parties/{v['id']}/{k}" for k in keys] if v else []
    return [i["path"] for i in QS.unknown_items(q, case, {})[0]]


def _prev_targets(case: dict, step: int, st: dict, cur: cells.Question) -> list[tuple]:
    """말 해석기(AI)에 보일 '앞에서 이미 답한 질문'(이름표, 질문 칸, 현재 값, 일, 질문 글). 고쳐 말한 조각을 그 질문의 규칙으로 다시 읽는다."""
    acts = case.get("acts") or []
    out: list[tuple] = []
    for slot in reversed(QS.ordered("reread")):
        for act in (acts if QS.of(slot).per_act else [None]):
            if slot == cur.slot and (act["id"] if act else None) == cur.act_id:
                continue
            q = cells.Question(slot, C.ASK.get(slot, ""), None, act["id"] if act else None)
            try:
                fields = _slot_paths(q, case)
            except Exception:  # noqa: BLE001
                continue
            if not _answered(case, fields):
                continue
            labs = QS.labels(q, case, st)
            if not labs:
                continue
            lab = "·".join(labs[:2]) + (f"({C.NTH[act['position']]} 일)" if act and len(acts) > 1 and act["position"] in C.NTH else "")
            v = _path_value(case, fields[0])
            now_v = f"현재 값: {_show(v)}" if v not in (None, "") else "이미 답함"
            out.append((lab, slot, now_v, q.act_id, q.text))
            if len(out) >= PREV_MAX:
                return out
    return out


def _path_value(case: dict, path: str):
    parts = path.strip("/").split("/")
    try:
        if parts[0] == "subject":
            return cells.val(case["subject"], parts[1])
        if parts[0] == "case":
            return cells.val(case["case_fields"], parts[1])
        if parts[0] == "acts":
            return cells.val(_act(case, parts[1])["fields"], parts[2])
    except Exception:  # noqa: BLE001
        return None
    return None


def _answered(case: dict, fields: list[str]) -> bool:
    """이미 답한 질문인가: 그 질문의 칸이 모두 채워졌다(형사처벌 여부는 따로 묻지 않을 수 있어 뺀다)."""
    return bool(fields) and all(_known_path(case, pth) for pth in fields if not pth.endswith("criminal_status"))


def _known_path(case: dict, path: str) -> bool:
    """그 칸에 이미 값이 있는가(앞서 답한 칸만 고친다)."""
    try:
        parts = path.strip("/").split("/")
        if parts[0] == "subject":
            return cells.rec(case["subject"], parts[1])
        if parts[0] == "case":
            return cells.rec(case["case_fields"], parts[1])
        if parts[0] == "acts":
            a = _act(case, parts[1])
            return bool(a) and cells.rec(a["fields"], parts[2])
        if parts[0] in ("parties", "materials") and len(parts) == 3:  # 피해자 의사·자료(칸 계약 모드의 앞 질문)
            e = next((x for x in case.get(parts[0]) or [] if x["id"] == parts[1]), None)
            return bool(e) and cells.rec(e["fields"], parts[2])
    except Exception:  # noqa: BLE001
        return False
    return False


def _label_targets(case: dict, step: int, st: dict, cur) -> list[tuple[str, str, str]]:
    """1~2단계에서 항목 이름으로 받는 칸: (이름, 경로, 지금 값 또는 빈 글). 지금 질문의 칸은 뺀다."""
    acts = case.get("acts") or []
    act = _act(case, cur.act_id) if cur.act_id else (acts[0] if len(acts) == 1 else None)  # noqa: SLF001
    now_paths = {i["path"] for i in slot_items(cur, case, st)[0]} if cur.slot != "done" else set()
    out = []
    for lab in ROUTE_FIELDS:
        path = _LABEL_PATH[lab]
        if path.startswith("/"):
            cell = (case["subject"] if path.startswith("/subject/") else case["case_fields"]).get(path.rsplit("/", 1)[1]) or {}
        elif act:
            cell, path = act["fields"].get(path) or {}, f"/acts/{act['id']}/{path}"
        else:
            continue
        if path not in now_paths:
            v = known(cell)
            out.append((lab, path, f"현재 값: {_show(v)}" if v not in (None, "") else ""))
    return out


def _next_targets(case: dict, step: int, st: dict, cur, covered: set[str], shown: set[str]) -> list:
    """곧 물을 질문(이미 칸으로 보인 것은 뺀다)."""
    out = []
    for q in upcoming(case, step, st, cur, NEXT_MAX + 3):
        if getattr(q, "cond", None) is not None:  # 갈림길 너머 질문(지금 답에 달림)은 AI 자리로 보이지 않는다(예전 목록 그대로)
            continue
        paths = {i["path"] for i in slot_items(q, case, st)[0]}
        if not ((paths and paths <= shown) or (P.asked(q.slot) & covered)):
            out.append(q)
        if len(out) >= NEXT_MAX:
            break
    return out


def targets_for(case: dict, step: int, st: dict, cur, said: str | None = None) -> list[Target]:
    """이 턴에 조각을 보낼 수 있는 자리. 칸 이름·종류·질문 글은 모두 이미 있는 자료(place.FIELDS·plan·domain.fields)에서 읽는다."""
    out: list[Target] = []

    def add(kind, label, key="", hint="", act_id=None, text=""):
        out.append(Target(len(out) + 1, kind, label, key, hint, act_id, text))

    if cur.slot != "done":
        ex = C.EXAMPLE.get(cur.slot) or ""
        hint = f"답 보기: {ex}" if 0 < len(ex) <= EXAMPLE_MAX else ""
        add("now", first_sentence(cur.text), cur.slot, hint, cur.act_id, cur.text)
    mine = P.asked(cur.slot) if step >= 5 else set()
    covered: set[str] = set()  # 값 칸으로 따로 보인 칸(같은 칸을 '곧 물을 질문'으로 또 보이지 않는다)
    shown: set[str] = set()    # 항목 이름으로 보인 경로(1~2단계)
    if step >= 5:
        for k in P.open_fields(case, step):
            lab, kind, _s = P.FIELDS[k]
            add("asked" if k in mine else "open", lab, k, P._KIND_HINT.get(kind, ""))  # noqa: SLF001
            covered.add(k)
    elif step <= LABEL_STEP_MAX:
        for lab, path, now in _label_targets(case, step, st, cur):
            shown.add(path)
            add("filled" if now else "label", lab, lab, now)
    for q in _next_targets(case, step, st, cur, covered, shown):
        add("next", first_sentence(q.text), q.slot, "", q.act_id, q.text)
    # 이미 답한 자리는 고쳐 말하는 표지가 말에 있을 때만 보인다: 표지가 없으면 코드가 그 조각을 어차피 받지 않으므로
    # 목록만 길어져 작은 모델이 칸 이름을 베끼게 한다(2026-12-08 외부 검토·실측). said를 주지 않으면 예전처럼 모두 보인다.
    b = _bare(said) if said is not None else None  # noqa: SLF001
    fixing = b is None or bool(_FIX_CUE.search(b) or _CHANGE_REQ.search(b))  # noqa: SLF001
    if PREV_TARGETS and fixing and 2 <= step <= 4:  # 앞에서 이미 답한 질문(고쳐 말할 때만): 그 질문의 규칙으로 다시 읽는다
        for lab, slot, hint, act_id, text in _prev_targets(case, step, st, cur):  # noqa: SLF001
            add("prev", lab, slot, hint, act_id, text)
    if step >= 5:  # 이 단계에서 이미 입력된 값(고쳐 말할 때만)
        filled = [k for k, (_lab, _kind, s) in P.FIELDS.items() if s == step and cells.val(case["case_fields"], k) not in (None, "")]
        for k in filled[-FILLED_MAX:]:
            add("filled", P.FIELDS[k][0], k, f"현재 값: {_show(cells.val(case['case_fields'], k))}")
    return out
