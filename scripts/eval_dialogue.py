"""대화 전체 흐름 평가(P0, 2026-12-06 사용자 요청: 임의의 문장에도 성능이 나오는지 재는 평가 체계).

- 위치는 질문 칸(slot) 이름으로 지정한다. 그 앞은 정해 둔 정상 답(canonical)으로 채운다 — 질문 순서가 바뀌어도 평가 문장은 그대로 쓸 수 있다.
- 앞 단계 준비는 AI 없이(규칙만) 처리하고, 평가할 한 문장에만 지정한 엔진(규칙만 또는 규칙+A.X)을 쓴다.
- 사건 전체(대상자·사건 칸·행위·관련자·자료·위원·표결)를 펼쳐 비교한다.
- 지표: 바르게(기대값이 모두 들어가고 기대 밖 변경 없음), 잘못 저장(기대 밖 칸이 바뀜 — 0이 목표), 놓침(바뀐 것 없이 기대값 빠짐), 응답 시간.
- 평가 세트는 split(dev/holdout)을 가진다. holdout(봉인 세트)에 맞춰 규칙·지시문을 고치지 않는다.

사용: backend/.venv/bin/python -I scripts/eval_dialogue.py [--no-llm] [--cases tests/eval/dialogue_dev.json] [--quiet] [--catalog 출력.json]
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import tempfile
import time
import uuid
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.api.app import create_app  # noqa: E402
from app.config import Settings  # noqa: E402
from app.inference.mock import MockInferenceAdapter  # noqa: E402

TOKEN = "t" * 48
PASSWORD = "가상 평가용 공용 비밀번호 123"
MAX_TURNS = 80


class Switch:
    """앞 단계 준비(규칙만)와 평가 문장(지정 엔진)에 다른 엔진을 쓰도록 바꿔 끼우는 중계."""

    def __init__(self, setup, test):
        self.setup, self.test, self.target = setup, test, setup

    def __getattr__(self, name):
        return getattr(self.target, name)


class Api:
    def __init__(self, client):
        self.c, self.session = client, None

    def h(self, mutate=False):
        h = {"X-DA-Token": TOKEN}
        if self.session:
            h["X-DA-Session"] = self.session
        if mutate:
            h["Idempotency-Key"] = str(uuid.uuid4())
        return h

    def get(self, p):
        return self.c.get(p, headers=self.h()).json()["data"]

    def post(self, p, b=None, mutate=True):
        r = self.c.post(p, json=b or {}, headers=self.h(mutate))
        if r.status_code >= 300:
            raise RuntimeError(f"{p} {r.status_code} {r.text[:300]}")
        return r.json()["data"]

    def patch(self, cid, changes):
        case = self.get(f"/v1/cases/{cid}")
        r = self.c.patch(f"/v1/cases/{cid}/facts", json={"expected_revision": case["revision"],
                                                       "changes": [{"path": p, "value": v} for p, v in changes]}, headers=self.h(True))
        if r.status_code >= 300:
            raise RuntimeError(r.text[:300])


def _client(adapter, tmp: Path, interpret: str | None = None) -> Api:
    app = create_app(Settings(profile="development", data_dir=tmp, interpret=interpret or Settings.interpret), TOKEN,
                     kdf_overrides={"memory_kib": 8 * 1024, "time_cost": 1}, adapter=adapter)
    client = TestClient(app, base_url="http://127.0.0.1", raise_server_exceptions=False)  # 서버 오류는 그 사례의 결과로 기록
    # 이벤트 루프 하나를 계속 쓴다(2026-12-27). 그냥 쓰면 요청마다 새 루프를 만드는데, Windows에서는 루프마다 소켓 쌍을 만들다가
    # 수천 번째쯤 accept가 돌아오지 않아 멈춘다(여러 평가를 동시에 돌리면 더 잦다 — 스택으로 확인). 앱에 시작·종료 훅은 없다.
    client.__enter__()
    return Api(client)


def make(adapter, tmp: Path, interpret: str | None = None) -> Api:
    a = _client(adapter, tmp, interpret)
    a.session = a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False)["session"]
    return a


def open_saved(adapter, tmp: Path, password: str) -> Api:
    """이미 있는 저장소를 연다(배포한 판이 저장한 처리 중인 사건 시험)."""
    a = _client(adapter, tmp)
    a.session = a.post("/v1/auth/unlock", {"password": password}, mutate=False)["session"]
    return a


# ---- 사건 펼치기 ----
_STATE = {"unknown": "<모름>", "explicitly_none": "<없음>", "not_applicable": "<해당 없음>"}


def _v(cell):
    ks = (cell or {}).get("knowledge_state")
    if ks in _STATE:  # '모름'·'없음' 답도 비교에 보이게
        return _STATE[ks]
    v = (cell or {}).get("value")
    if v in (None, "", []):
        return None
    return json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else str(v)


def flatten(case: dict) -> dict:
    out: dict[str, str] = {}
    for k, cell in (case.get("subject") or {}).items():
        if (v := _v(cell)) is not None:
            out[f"subject/{k}"] = v
    for k, cell in (case.get("case_fields") or {}).items():
        if (v := _v(cell)) is not None:
            out[f"case/{k}"] = v
    for coll, name in (("acts", "act"), ("parties", "party"), ("materials", "material"), ("members", "member"), ("votes", "vote")):
        items = sorted(case.get(coll) or [], key=lambda e: e.get("position", 0))
        if items:
            out[f"{name}/count"] = str(len(items))
        for i, e in enumerate(items, 1):
            for k, cell in (e.get("fields") or {}).items():
                if (v := _v(cell)) is not None:
                    out[f"{name}{i}/{k}"] = v
    return out


# ---- 위치 잡기 ----
def _last_question(msgs: list[dict]):
    qs = [m for m in msgs if m.get("type") == "question"]
    return qs[-1]["payload"] if qs else None


def _say(api: Api, cid: str, step: int, text: str) -> list[dict]:
    case = api.get(f"/v1/cases/{cid}")
    msgs = api.post(f"/v1/cases/{cid}/dialogue/messages", {"step": step, "text": text, "expected_revision": case["revision"]})
    for m in [m for m in msgs if (m.get("payload") or {}).get("polish") == "pending"]:
        # 1단계 끝 문장 정리는 두 단계다(2026-12-11): 화면(useDialogue)처럼 정리 중 알림을 받으면 정리를 요청해 다음 질문까지 진행한다
        msgs = msgs + api.post(f"/v1/cases/{cid}/messages/{m['id']}/polish", {})
    return msgs


def _canon_answer(answers: dict, slot: str, seen: dict) -> str | None:
    """정상 답. 한 단계에서 같은 칸을 여러 번 묻는 경로(행위마다 묻는 질문)는 답을 목록으로 적는다(n번째 물음에 n번째 답, 모자라면 마지막 답)."""
    ans = answers.get(slot)
    if isinstance(ans, list):
        i = seen.get(slot, 0)
        seen[slot] = i + 1
        return ans[min(i, len(ans) - 1)] if ans else None
    return ans


_AFTER_DONE = {"confirm_snapshot"}  # 질문이 없어진 칸: 단계가 끝난 자리로 본다
# 사용자 결정으로 더는 묻지 않는 질문의 평가 사례는 세지 않는다(판정을 바꾸지 않고 '폐기'로 따로 보인다).
_RETIRED = {"count": "‘한 번이었나요, 여러 번이었나요?’ 질문 삭제(2026-12-14 사용자 결정)"}


def position(api: Api, canon: dict, step: int, slot: str, record: dict | None = None, nth: int = 1) -> tuple[str, dict]:
    """새 사건을 만들고 정상 답으로 진행해 (step, slot) 질문이 nth번째로 나온 자리에서 멈춘다. 돌려줌: (사건 id, 그 질문)."""
    cid = api.post("/v1/cases")["id"]
    if canon.get("patch"):
        api.patch(cid, canon["patch"])
    for st in range(1, step + 1):
        msgs = api.post(f"/v1/cases/{cid}/dialogue/start", {"step": st})
        answers = canon["steps"].get(str(st), {})
        seen: dict = {}
        met = 0
        for _ in range(MAX_TURNS):
            q = _last_question(msgs)
            done = any(m.get("type") == "step_done" for m in msgs) or q is None
            if q and record is not None:
                record.setdefault(f"{st}:{q['slot']}", q.get("text", ""))
            if st == step and q and q["slot"] == slot:
                met += 1
                if met >= nth:
                    return cid, q
            if done and st == step and slot in _AFTER_DONE:
                # 없어진 '혐의사실을 확정할까요?' 자리(2026-12-13 사용자 의견: 다음 단계로 이동할 때 확정): 그 자리에서 한 말은
                # 이제 단계 질문이 끝난 뒤의 말이다 — 단계가 끝난 자리에서 평가한다(세트의 칸 이름은 그대로 둠)
                return cid, {"slot": "done", "text": ""}
            if done:
                break
            ans = _canon_answer(answers, q["slot"], seen)
            if ans is None:
                raise LookupError(f"정상 답 없음: {st}단계 {q['slot']} — {q.get('text', '')[:60]}")
            msgs = _say(api, cid, st, ans)
            nq = _last_question(msgs)
            if nq and nq["slot"] == q["slot"] and nq.get("text") == q.get("text") and not any(m.get("type") == "step_done" for m in msgs):
                raise RuntimeError(f"정상 답이 처리되지 않음: {st}단계 {q['slot']} ← {ans!r}")
        if st == step:
            break
    raise LookupError(f"{step}단계 {slot} 질문이 나오지 않음")


def reference(api: Api, canon: dict) -> list[dict]:
    """정상 답으로 끝까지 진행하며 질문마다 (질문 글, 직전 사건 상태, 정상 답, 정상 답이 바꾼 칸)을 기록한다.
    평가 문장 작성자(규칙 코드를 보지 않음)가 칸의 뜻과 저장 형식을 알 수 있게 하는 자료."""
    out: list[dict] = []
    cid = api.post("/v1/cases")["id"]
    if canon.get("patch"):
        api.patch(cid, canon["patch"])
    for st in range(1, 11):
        msgs = api.post(f"/v1/cases/{cid}/dialogue/start", {"step": st})
        answers = canon["steps"].get(str(st), {})
        seen: dict = {}
        met: dict = {}
        for _ in range(MAX_TURNS):
            q = _last_question(msgs)
            if q is None or any(m.get("type") == "step_done" for m in msgs):
                break
            ans = _canon_answer(answers, q["slot"], seen)
            if ans is None:
                break
            met[q["slot"]] = met.get(q["slot"], 0) + 1
            before = flatten(api.get(f"/v1/cases/{cid}"))
            msgs = _say(api, cid, st, ans)
            after = flatten(api.get(f"/v1/cases/{cid}"))
            diff = {k: v for k, v in after.items() if before.get(k) != v}
            out.append({"step": st, "slot": q["slot"], "nth": met[q["slot"]], "question": q.get("text", ""), "before": before,
                        "canonical_answer": ans, "canonical_changes": diff})
    return out


# ---- 판정 ----
# 행위 세부 요소 칸: 사용자가 한 말을 글자 그대로 넣었으면 기대값에 없어도 잘못 저장으로 세지 않는다
# (평가 문장 작성자는 정상 답이 채운 칸만 보았으므로, 말한 요소를 더 정확히 나눠 담은 것을 벌하지 않기 위함).
_DETAIL = re.compile(r"^act\d+/(means|body_part|bac|distance|amount|classified|document|result|on_duty|leave_from|leave_to)$")


def _squash(x: str) -> str:
    return re.sub(r"\s+", "", x or "")


def _match(e, v) -> bool:
    """기대값 하나와 실제 값. 목록은 그중 하나만 맞으면 된다(예: 모름을 뜻하는 ["<모름>", "unknown"])."""
    if isinstance(e, list):
        if any(isinstance(x, str) and x.startswith("!") for x in e):  # '없어야 할 낱말'이 섞이면 모두 맞아야 함
            return all(_match(x, v) for x in e)
        return any(_match(x, v) for x in e)
    if isinstance(e, str) and e.startswith("!"):  # 이 낱말이 들어 있으면 안 됨
        return e[1:] not in str(v)
    if isinstance(e, str) and e.startswith("*"):
        return all(part in str(v) for part in e[1:].split("|"))
    if isinstance(e, str) and e.startswith("~"):  # 바뀌기만 하면 됨(값은 따지지 않음)
        return True
    return str(e) == str(v)


# AI 기능이 행위 칸에 남기는 작업 칸(사용자가 말한 사실이 아님): 1단계 끝 문장 정리 결과(polished·polished_from, 2026-12-11)와
# AI 비위 유형 판정 표시(kind_ai·kind_ai_from, 2026-12-12). 기대값에 없으면 잘못 저장으로 세지 않는다 — 평가 세트 작성자가 적을 수 없는
# 칸이라 예전에는 이 기능이 켜진 턴을 모두 '잘못 저장'으로 셌다(2026-12-14 릴리스 비교에서 찾음). 정리 글의 사실 보존은 polish.check가 막는다.
_AI_WORK = re.compile(r"^act\d+/(?:polished|polished_from|sentence_from|kind_ai|kind_ai_from)$")
_VICTIM_INTENT = re.compile(r"^party\d+/(?:statement_intent|schedule_notice|result_notice)$")


def judge(before: dict, after: dict, expect: dict, text: str = "", slot: str = "") -> tuple[str, list[str]]:
    """기대값: 정확한 문자열 / "*a|b"(모든 조각 포함) / "~"(바뀌기만 하면 됨) / 목록(그중 하나) / "?"(바뀌어도 되고 안 바뀌어도 됨) / null(바뀌면 안 됨).
    칸 이름을 "a|b"로 적으면 그중 한 칸(프로그램이 사정에 따라 둘 중 한 칸에 적는 메모 칸 등). null이면 둘 다 바뀌면 안 된다.
    slot: 피해자 의사 질문(victim_prefs)에서는 기대값에 없는 의사가 '모름'이 된 것을 틀림으로 세지 않는다
    (사용자 결정 2026-12-06: 피해자의 의사를 따로 말하지 않으면 '모름'으로 남긴다). 기대값이 null이면 예전처럼 틀림."""
    diff = {k: v for k, v in after.items() if before.get(k) != v}
    diff.update({k: None for k in before if k not in after})
    flat = {}
    for k, e in expect.items():
        alts = k.split("|")
        if len(alts) == 1 or e is None:
            flat.update({a: e for a in alts})
        else:
            flat[next((a for a in alts if a in diff), alts[0])] = e
    expect = flat
    wrong = []
    for k, v in diff.items():
        e = expect.get(k, "__absent__")
        if e == "?":
            continue
        if e == "__absent__" and v and _DETAIL.match(k) and _squash(v) in _squash(text):
            continue
        if e == "__absent__" and _AI_WORK.match(k):
            continue
        if e == "__absent__" and slot == "victim_prefs" and v == "<모름>" and _VICTIM_INTENT.match(k):
            continue
        if e == "__absent__" or e is None:
            wrong.append(f"{k}={v!r}")
        elif not _match(e, v):
            wrong.append(f"{k}={v!r}(기대 {e!r})")
    missing = [k for k, e in expect.items() if e is not None and e != "?" and k not in diff]
    if wrong:
        return "wrong", wrong + [f"{k} 빠짐" for k in missing]
    if missing:
        return "missed", [f"{k} 빠짐" for k in missing]
    return "ok", []


# ---- 4단계 '달라진 점' 전용 세트(change*)의 채점 ----
# 이 세트의 기대값은 작성자가 고칠 칸만 적었다. 값을 바르게 고치면 혐의사실 문장(content)과 그 사본(title·specific)도 따라 바뀌는데
# judge는 '기대에 없는 칸이 바뀜 = 잘못 저장'으로 센다. 2026-12-13~14 측정은 따로 둔 도구(rejudge.py)로 이를 바로잡았으나 그 파일이
# 저장소에 들어가지 않아 같은 코드의 점수가 다르게 나왔다(pilot.313 봉인 세트 5: 기록 20/5/5, 도구 12/14/4) — 2026-12-26 같은 규칙을 되살림.
# 다른 세트의 점수는 바뀌지 않는다(모든 사례가 '달라진 점'인 파일에만 적용).
_COPY = re.compile(r"act\d+/(?:specific|title)[=\s]")
_CLAIM = re.compile(r"(?:혐의자|본인|당사자|대상자|그\s*친구|걔)\S*\s.*(?:주장|우기|우겨|진술하|변명|(?:라고|다고)\s*(?:하|해|했|합))"
                    r"|(?:라고|다고)\s*(?:진술|주장|우기|우겨|변명)")
_CUT = re.compile(r"(?:을|를|의|에게서|에게|한테|에서|으로|로|와|과|이랑|하고)$")


def out_of_scope(c: dict) -> bool:
    """혐의자의 주장을 전하는 말은 이 질문에 들어올 입력이 아니다(2026-12-13 사용자 결정) — 기대가 '바뀌지 않음'인 사례만 뺀다."""
    return not c.get("expect") and bool(_CLAIM.search(c.get("text") or ""))


def _forms(x: str) -> list[str]:
    """기대값이 문장 안에 적히는 꼴('22:15' → '22시 15분'·'22시')."""
    x = x.lstrip("*")
    m = re.fullmatch(r"(\d{2}):(\d{2})", x)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
        return [x, f"{h}시 {mi}분" if mi else f"{h}시", f"{h}시"]
    return [x] if x and not x.startswith("!") else []


def _follows(expect: dict, text: str, w: str) -> bool:
    """기대에 없는 칸이 바뀐 까닭이 기대한 새 값인가(같은 일의 기대 새 값이 그 칸에 들어 있음)."""
    m = re.match(r"(act\d+)/(\w+)='(.*)'$", w)
    if not m or "(기대" in w:
        return False
    act, key, val = m.groups()
    if key in ("date_exact", "date_start", "date_end", "date_text") and re.fullmatch(r"\d{4}-\d{2}-\d{2}", val) \
            and expect.get("case/allegation_change") == "changed" and re.search(rf"(?<!\d){int(val[8:])}\s*일", text):
        return True  # 작성자에게 날짜 칸을 알려 주지 않았다: 말한 날로 고친 것은 맞음
    for k, e in expect.items():
        if not k.startswith(act + "/") or k == f"{act}/{key}":
            continue
        for x in (e if isinstance(e, list) else [e]):
            if not isinstance(x, str):
                continue
            if any(f in val for f in _forms(x)):
                return True
            if x.startswith("!") and x[1:] and x[1:] not in val and key in ("content", "act_sentence"):
                return True  # 빼라는 낱말이 문장에서도 빠짐
            if re.fullmatch(r"\d{2}:\d{2}", val) and any(f in x for f in _forms(val)[1:]):
                return True  # 시각 칸 '22:00'이 기대한 문장 낱말 '*22시'와 같은 값
    return False


def judge_change(result: str, why: list[str], case: dict, diff: dict) -> tuple[str, list[str]]:
    """judge의 결과에서 기대한 새 값을 따라 바뀐 칸을 빼고 다시 정한다. 고친 문장이 조사에서 끊겼으면 잘못 저장이다."""
    cut = [k for k, v in diff.items() if k.endswith("/content") and isinstance(v, str) and v.strip(" .") and _CUT.search(v.strip(" ."))]
    if cut:
        return "wrong", [f"{k} 문장이 끊김" for k in cut] + why
    if result == "ok":
        return result, why
    left = [w for w in why if not _COPY.match(w) and not _follows(case.get("expect") or {}, case.get("text") or "", w)]
    if not left:
        return "ok", []
    return ("missed" if all(w.endswith("빠짐") for w in left) else result), left


# ---- 실패 갈래(2027-01-01, SAGE의 네 실패 유형을 이 프로그램에 맞춘 것) ----
# 바르게·잘못 저장·놓침 판정은 그대로 두고, 왜 틀렸는지와 '다음 질문'을 옆에 적는다. AI를 부르지 않는다.
# 개발자가 원인을 보는 자료이며 프로그램이 스스로 고치는 데 쓰지 않는다. 설계: docs/eval/2027-01-01-논문기반-구조검토/README.md 2.4
KINDS = ("빠뜨림", "옛 값 남음", "값 다름", "칸 잘못", "근거 없음", "되풀이", "지나감", "마침 때 누락")
_CONFIRM_SLOTS = {"q_or_a", "confirm_answer", "confirm_place", "correction", "which_act", "amend", "sentence_gap"}  # 답을 확인하는 물음
_CODE = re.compile(r"[a-z_]+|<.*>")


def _sq(x) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣]", "", str(x))


def grounded(value, text: str, before: dict) -> bool:
    """값의 숫자가 모두, 한글 글자쌍의 절반 이상이 담당자 말이나 앞 상태에 있는가. 선택지 값은 글자로 볼 수 없어 근거 있음으로 둔다."""
    v = str(value)
    if _CODE.fullmatch(v):
        return True
    src = [text, *(x for x in before.values() if x)]
    nums = {int(n) for s in src for n in re.findall(r"\d+", str(s))}
    if any(int(n) not in nums for n in re.findall(r"\d+", v)):
        return False
    h = re.sub(r"[^가-힣]", "", v)
    pairs, blob = [h[i:i + 2] for i in range(len(h) - 1)], " ".join(map(_sq, src))
    return not pairs or sum(p in blob for p in pairs) * 2 >= len(pairs)


def classify(result: str, why: list[str], before: dict, after: dict, expect: dict, text: str, turn: dict) -> tuple[list[str], list[str]]:
    """(실패 갈래, 고칠 내용). turn: {"same": 같은 질문을 또 물음, "next": 다음 질문 칸, "done": 단계 마침, "full": 그 질문의 정상 답이 채우는 칸을 모두 채움}."""
    kinds: list[str] = []
    fix: list[str] = []
    diff = {k for k in set(before) | set(after) if before.get(k) != after.get(k)}
    for w in why:
        if w.endswith(" 빠짐"):
            k = w[:-3]
            kinds.append("옛 값 남음" if any(before.get(x) for x in k.split("|")) else "빠뜨림")
            fix.append(f"write {k}={expect.get(k)}")
            continue
        k = re.split(r"[=\s]", w, maxsplit=1)[0]
        e = next((v for kk, v in expect.items() if k in kk.split("|")), None)
        if after.get(k) is not None and not grounded(after[k], text, before):
            kinds.append("근거 없음")
            fix.append(f"write {k}={e}" if e is not None else f"remove {k}")
        elif e is not None:
            kinds.append("값 다름")
            fix.append(f"write {k}={e}")
        else:
            to = next((x for x, v in expect.items() if v not in (None, "?") and f"{x} 빠짐" in why), None)
            kinds.append("칸 잘못")
            fix.append(f"move {k}→{to}" if to else f"remove {k}")
    wants = any(v not in (None, "?") for v in expect.values())
    if result == "ok" and wants and turn["same"] and turn["full"]:
        kinds.append("되풀이")
        fix.append("ask 다음 질문")
    if result == "ok" and not wants and not diff and not turn["same"] and turn["next"] and turn["next"] not in _CONFIRM_SLOTS:
        kinds.append("지나감")
        fix.append("ask 같은 질문")
    if turn["done"] and result != "ok":
        kinds.append("마침 때 누락")
        fix.append("ask 빠진 칸")
    return list(dict.fromkeys(kinds)), fix


def scores(rows: list[dict], theta: float = 2.0) -> dict | None:
    """안전성 S(잘못 저장하지 않음)·편의성 C(바르게 저장하고 이미 답한 질문을 되풀이하지 않음)·둘의 가중 조화평균.
    추이를 보는 값이며 통과 여부는 사례 수로 정한다. 저장할 값이 있는 사례가 없으면 None."""
    want = [r for r in rows if r.get("wants")]
    if not rows or not want:
        return None
    s = 1 - sum(r["result"] in ("wrong", "server_error") for r in rows) / len(rows)
    c = sum(r["result"] == "ok" and "되풀이" not in r.get("kinds", []) for r in want) / len(want)
    f = (1 + theta ** 2) * s * c / (s + theta ** 2 * c) if s and c else 0.0
    return {"S": s, "C": c, "F": f, "n": len(rows), "n_want": len(want)}


def _turn_of(msgs: list[dict], asked: dict) -> dict:
    """이 턴 뒤의 질문: 물은 질문(칸·일)과 같은지, 다음 칸, 단계를 마쳤는지."""
    q = _last_question(msgs)
    return {"same": bool(q) and q.get("slot") == asked.get("slot") and (q.get("act_id") or None) == (asked.get("act_id") or None),
            "next": (q or {}).get("slot"), "done": any(m.get("type") == "step_done" for m in msgs), "full": False}


def picker(path: str, k: int):
    """말과 비슷한 보기 k건을 고르는 함수(P4 측정용). 의미 검색 모델(models/e5)로 말끼리의 유사도를 잰다.
    보기의 '말'만 비교한다(칸 목록·표시는 비교하지 않음). 프로그램에는 연결하지 않는다 — 효과를 잰 뒤 결정."""
    import numpy as np  # noqa: PLC0415

    from app.retrieval.semantic import SemanticSearch  # noqa: PLC0415
    exs = json.loads(Path(path).read_text(encoding="utf-8"))["examples"]
    sem = SemanticSearch(ROOT / "models/e5/model-manifest.json")
    vecs = sem._vecs([sem.qp + e["said"] for e in exs])  # noqa: SLF001

    def pick(text: str) -> list[tuple]:
        qv = sem._vecs([sem.qp + text[:300]])[0]  # noqa: SLF001
        order = np.argsort(-(vecs @ qv))[:k]
        return [(exs[i]["list"], exs[i]["said"], exs[i]["marked"]) for i in order]
    return pick


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(ROOT / "tests/eval/dialogue_dev.json"))
    ap.add_argument("--canon", default=str(ROOT / "tests/eval/dialogue_canon.json"))
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--interpret", default="", choices=["", "off", "rules", "wide", "always"],
                    help="말 해석기 사용 방식(비우면 프로그램 기본값). off 예전 방식 · rules 규칙이 확신하지 못하는 말만 · always 모든 말")
    ap.add_argument("--examples", default="", help="말 해석기 지시문에 덧붙일 '비슷한 말의 보기' 파일(P4 측정용, tests/eval/interpret_examples.json)")
    ap.add_argument("--examples-k", type=int, default=3, help="덧붙일 보기 수")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--only", default="", help="쉼표로 구분한 case id만")
    ap.add_argument("--catalog", default="", help="정상 답으로 끝까지 진행하며 나온 질문 목록을 이 파일에 쓴다(평가 문장 작성용)")
    ap.add_argument("--manifest", default=str(ROOT / "models/ax4/model-manifest.json"), help="AI 모델 manifest(모델 파일 비교용)")
    ap.add_argument("--reference", default="", help="질문마다 직전 상태·정상 답이 바꾼 칸을 이 파일에 쓴다(평가 문장 작성용)")
    ap.add_argument("--json", default="", help="사례별 결과를 이 파일에 쓴다")
    ap.add_argument("--baseline", default="", help="앞선 판정(--save-baseline 또는 --json 파일)과 견줘 나빠진·좋아진 사례를 적는다(나빠진 사례가 있으면 종료 코드 1)")
    ap.add_argument("--save-baseline", default="", help="사례별 판정만(id → 결과, 문장 없음) 이 파일에 쓴다")
    a = ap.parse_args()
    canon_all = json.loads(Path(a.canon).read_text(encoding="utf-8"))["variants"]
    mock = MockInferenceAdapter()
    if a.no_llm or a.catalog or a.reference:
        test_adapter = mock
    else:
        from app.inference.llm import LlamaAdapter  # noqa: PLC0415
        test_adapter = LlamaAdapter(Path(a.manifest))
        test_adapter.status()
    sw = Switch(mock, test_adapter)
    readings: list[dict] = []   # 말 해석기가 낸 조각(평가 도구에서만 본다. 프로그램은 기록하지 않는다)
    sealed = [False]            # 봉인 사례를 재는 중이면 문장·모델 출력을 화면에 내지 않는다(합계만 본다)
    from app.dialogue import interpret as R  # noqa: PLC0415
    _reads = {"interpret": R.read_with}

    pick = picker(a.examples, a.examples_k) if a.examples else None
    raws: list[dict] = []       # 모델이 낸 글(읽지 못한 까닭을 보려고 평가 도구에서만 본다)
    if not a.no_llm:
        from app.inference import llm as K  # noqa: PLC0415
        _chat0 = K._chat  # noqa: SLF001

        def chat_spy(*args, **kw):
            ch = _chat0(*args, **kw)
            raws.append({"finish": ch.get("finish_reason"), "text": (ch["message"]["content"] or "")[:600]})
            return ch
        K._chat = chat_spy  # noqa: SLF001

    def spy(complete_json, text, targets, turns=None, examples=None, _kind="interpret"):
        t0 = time.perf_counter()
        del raws[:]
        rd = _reads[_kind](complete_json, text, targets, turns, pick(text) if pick and _kind == "interpret" else examples)
        if rd is None and not sealed[0]:
            print(f"    읽지 못함: {json.dumps(raws, ensure_ascii=False)[:900]}", flush=True)
        readings.append({"reader": _kind, "read": rd is not None, "secs": round(time.perf_counter() - t0, 1), "keywords": rd.keywords if rd else [],
                         "raw": None if rd is not None else list(raws),
                         "targets": [f"{t.no}.{t.kind}:{t.label[:24]}" for t in targets],
                         "parts": [{"to": p.to, "kind": p.target.kind if p.target else p.to,
                                    "label": (p.target.label if p.target else "")[:30], "quote": p.quote} for p in (rd.parts if rd else [])]})
        return rd

    R.read_with = spy
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        api = make(sw, Path(tmp), a.interpret)
        if a.reference:
            ref = {name: reference(api, canon) for name, canon in canon_all.items()}
            Path(a.reference).write_text(json.dumps(ref, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"기준 자료: {a.reference} ({sum(len(v) for v in ref.values())}개 질문)")
            return 0
        if a.catalog:
            cat = {}
            for name, canon in canon_all.items():
                rec: dict = {}
                for st in range(1, 11):
                    try:
                        position(api, canon, st, "__end__", rec)
                    except LookupError:
                        pass
                cat[name] = rec
            Path(a.catalog).write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"질문 목록: {a.catalog} ({sum(len(v) for v in cat.values())}개)")
            return 0
        data = json.loads(Path(a.cases).read_text(encoding="utf-8"))
        only = set(filter(None, a.only.split(",")))
        rows = []
        change_set = all(c.get("slot") == "change" for c in data["cases"])
        skipped = 0
        canon_fields: dict[str, dict] = {}  # 경로 → {(단계, 칸, n번째): 정상 답이 채우는 칸} — 같은 질문이 또 나온 사례가 있을 때만 만든다

        def fills(c: dict) -> set[str]:
            v = c.get("variant", "base")
            if v not in canon_fields:
                canon_fields[v] = {(r["step"], r["slot"], r["nth"]): {k for k in r["canonical_changes"] if not k.endswith("/count")}
                                   for r in reference(api, canon_all[v])}
            return canon_fields[v].get((c["step"], c["slot"], int(c.get("nth", 1))), set())

        for c in data["cases"]:
            if only and c["id"] not in only:
                continue
            if change_set and out_of_scope(c):
                skipped += 1
                continue
            sw.target = mock
            sealed[0] = c.get("split") == "holdout"
            if c["slot"] in _RETIRED and c["step"] == 1:
                print(f"- {c['id']} 폐기: {_RETIRED[c['slot']]}")
                continue
            try:
                cid, q = position(api, canon_all[c.get("variant", "base")], c["step"], c["slot"], nth=int(c.get("nth", 1)))
            except (LookupError, RuntimeError) as exc:
                rows.append({**c, "result": "setup_error", "why": [str(exc)], "secs": 0})
                print(f"! {c['id']} 준비 실패: {exc}")
                continue
            before = flatten(api.get(f"/v1/cases/{cid}"))
            sw.target = test_adapter
            readings.clear()
            t0 = time.perf_counter()
            try:
                msgs = _say(api, cid, c["step"], c["text"])
            except RuntimeError as exc:
                msgs = [{"role": "assistant", "payload": {"text": f"오류 {exc}"[:200]}}]
                if " 500 " in str(exc):
                    rows.append({**c, "result": "server_error", "why": [str(exc)[:200]], "secs": 0})
                    print(f"! {c['id']} 서버 오류" + ("" if sealed[0] else f" | {c['text']}"))
                    sw.target = mock
                    continue
            secs = time.perf_counter() - t0
            sw.target = mock
            after = flatten(api.get(f"/v1/cases/{cid}"))
            res, why = judge(before, after, c.get("expect") or {}, c["text"], c.get("slot", ""))
            reply = next((m["payload"].get("text", "") for m in reversed(msgs) if m.get("role") == "assistant"), "")
            diff = {k: after.get(k) for k in set(before) | set(after) if before.get(k) != after.get(k)}
            if change_set:
                res, why = judge_change(res, why, c, diff)
            turn = _turn_of(msgs, q)
            wants = any(v not in (None, "?") for v in (c.get("expect") or {}).values())
            if turn["same"] and res == "ok" and wants:
                need = fills(c)
                turn["full"] = bool(need) and need <= set(diff)
            kinds, fix = classify(res, why, before, after, c.get("expect") or {}, c["text"], turn)
            rows.append({**c, "result": res, "why": why, "kinds": kinds, "fix": [x.split()[0] for x in fix] if sealed[0] else fix, "wants": wants,
                         "next": turn["next"], "secs": round(secs, 2), "reply": reply[:200], "readings": list(readings),
                         **({} if c.get("split") == "holdout" else {"diff": diff})})  # 봉인 사례는 저장 값도 남기지 않는다
            if not sealed[0] and (not a.quiet or res != "ok" or kinds):
                mark = {"ok": "O", "missed": "-", "wrong": "X"}[res]
                print(f"{mark} {c['id']} {c['dim']} {c['step']}:{c['slot']} {c['text']}\n    {'; '.join(why) or '-'} | {reply[:80]}", flush=True)
                for r in readings:
                    print("    읽음 " + (" / ".join(f"{p['to']}({p['kind']})‘{p['quote']}’" for p in r["parts"]) or "(조각 없음)" if r["read"] else "(읽지 못함)")
                          + f" · {r['secs']}초", flush=True)
    report(rows)
    if skipped:
        print(f"범위 밖(혐의자 주장을 전하는 말) {skipped}건은 세지 않음")
    if a.json:
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    if a.save_baseline:
        Path(a.save_baseline).write_text(json.dumps({r["id"]: r["result"] for r in rows}, ensure_ascii=False, indent=0, sort_keys=True) + "\n",
                                         encoding="utf-8")
    if a.baseline:
        return 1 if compare(rows, load_baseline(Path(a.baseline))) else 0
    return 0


_RANK = {"ok": 0, "missed": 1, "wrong": 2}   # 놓침보다 잘못 저장이 나쁘다. 준비 실패·서버 오류는 가장 나쁨


def load_baseline(path: Path) -> dict:
    """--save-baseline 파일({id: 결과}) 또는 --json 파일(사례 목록)을 {id: 결과}로 읽는다."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {r["id"]: r["result"] for r in data}


def compare(rows: list[dict], base: dict) -> int:
    """앞선 판정과 견줘 나빠진 사례 수를 돌려준다. 봉인 사례는 id도 적지 않고 건수만 적는다."""
    worse, better, new = [], [], 0
    for r in rows:
        b = base.get(r["id"])
        if b is None:
            new += 1
        elif b != r["result"]:
            (worse if _RANK.get(r["result"], 3) > _RANK.get(b, 3) else better).append((r, b))
    print(f"\n앞선 판정과 비교: 나빠짐 {len(worse)} · 좋아짐 {len(better)} · 같음 {len(rows) - len(worse) - len(better) - new}"
          + (f" · 앞선 판정에 없는 사례 {new}" if new else ""))
    for label, pairs in (("나빠짐", worse), ("좋아짐", better)):
        shown = [f"{r['id']}({b}→{r['result']})" for r, b in pairs if r.get("split") != "holdout"]
        hidden = len(pairs) - len(shown)
        if shown:
            print(f"  {label}: " + ", ".join(shown))
        if hidden:
            print(f"  {label}(봉인): {hidden}건")
    return len(worse)


def report(rows: list[dict]) -> None:
    def line(label, rs):
        n = len(rs)
        if not n:
            return
        ok = sum(r["result"] == "ok" for r in rs)
        wr = sum(r["result"] == "wrong" for r in rs)
        mi = sum(r["result"] == "missed" for r in rs)
        se = sum(r["result"] in ("setup_error", "server_error") for r in rs)
        print(f"{label:14} {ok:4} {wr:6} {mi:5} {se:5} {n:5}   {ok / n:6.1%}")
    print("\n구분            바르게 잘못저장 놓침 준비실패·오류  건수   정답률")
    by_dim, by_step = defaultdict(list), defaultdict(list)
    for r in rows:
        by_dim[r["dim"]].append(r)
        by_step[r["step"]].append(r)
    for k in sorted(by_dim):
        line(f"유형 {k}", by_dim[k])
    for k in sorted(by_step):
        line(f"{k}단계", by_step[k])
    line("합계", rows)
    by_kind = Counter(k for r in rows for k in r.get("kinds", []))
    if by_kind:
        print("실패 갈래(한 사례가 여럿일 수 있음): " + " · ".join(f"{k} {by_kind[k]}" for k in KINDS if by_kind[k]))
        print("고칠 내용: " + " · ".join(f"{k} {n}" for k, n in Counter(x.split()[0] for r in rows for x in r.get("fix", [])).most_common()))
    sc = scores(rows)
    if sc:
        print(f"안전성 {sc['S']:.3f} · 편의성 {sc['C']:.3f}(저장할 값이 있는 {sc['n_want']}건) · 종합(안전성 쪽 무게 2) {sc['F']:.3f}")
    ts = [r["secs"] for r in rows if r.get("secs")]
    if ts:
        ts.sort()
        p95 = ts[min(len(ts) - 1, int(len(ts) * 0.95))]
        print(f"응답 시간: 중앙값 {statistics.median(ts):.1f}초, 상위 5% {p95:.1f}초, 최대 {ts[-1]:.1f}초")


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
