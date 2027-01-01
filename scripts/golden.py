"""골든 기록: 구조 정리(동작을 바꾸지 않는 리팩터링)의 회귀 기준(2026-12-15 사용자 요청 '구조 부채 해소').

같은 입력이면 같은 출력이 나와야 한다. 이 도구는 프로그램 경로 그대로(API → 대화 엔진 → 저장 → 문서) 돌려
턴마다 나온 메시지 전체와 사건 정보, 단계 끝의 문서 미리보기를 기록하고, 나중에 같은 것을 다시 돌려 한 글자라도 다른 곳을 찾는다.

대상
- canon: 정상 답 경로(tests/eval/dialogue_canon.json)마다 1~10단계 전체 흐름(턴별 메시지·사건 정보 + 단계 끝 문서 26종 미리보기).
- 평가 세트(step·slot·text 꼴 대화 세트 전부): 사례마다 그 자리까지 정상 답으로 간 뒤 평가 문장 한 번 → 메시지·사건 정보 변화.
  봉인 세트(파일 이름에 holdout)는 문장·응답을 저장하지 않고 해시만 남긴다(내용을 보지 않는다).

AI 엔진
- rules: 개발 Mock(AI 없음, 규칙만).
- record: 실제 A.X로 돌리며 모델 입력(지시문·말) → 출력을 파일에 기록한다(평가 문장 턴만 실제 모델, 준비 단계는 규칙만 — eval_dialogue와 같음).
- replay: 기록한 모델 출력을 되돌려 준다(모델 없이 수 분). 기록에 없는 입력이 오면 그 사실을 센다 — 지시문이나 AI에 보내는 말이 바뀌었다는 뜻이다.

쓰는 법
  python -I scripts/golden.py rules  <출력.jsonl>              # 기록
  python -I scripts/golden.py replay <출력.jsonl> --tape <테이프.json>
  python -I scripts/golden.py record <출력.jsonl> --tape <테이프.json>
  python -I scripts/golden.py diff <앞.jsonl> <뒤.jsonl>       # 다른 사례(봉인은 id만)

오늘 날짜에 따라 달라지는 안내(기한까지 남은 날 등)가 있어 기준 기록과 비교 기록은 같은 날 만든다
(날이 바뀌면 바꾸기 전 커밋으로 기준을 다시 기록한다).
"""
from __future__ import annotations

import argparse
import faulthandler
import hashlib
import json
import re
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "backend"))

import eval_dialogue as EV  # noqa: E402
from app.inference.mock import MockInferenceAdapter  # noqa: E402

EVAL = ROOT / "tests/eval"
CANON_EXTRA = EVAL / "golden_canon_extra.json"  # 평가 세트의 정상 경로가 묻지 않는 질문을 지나가는 경로(골든 전용, scripts/golden_extra.py)
DOC_IDS = sorted(set(re.findall(r'"(D\d{2}[A-Z]?)"', (ROOT / "packages/content/form-sets/mnd-hunryeong-3084/formset.json").read_text("utf-8"))))
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[+-]\d{2}:\d{2}|Z)?")
_NOW = re.compile(r"지금\(\d{4}\. \d{1,2}\. \d{1,2}\. \d{1,2}:\d{2}\)")  # '지금(2026. 12. 15. 21:39) 기준' — 분 단위 현재 시각
_ID_LIST = re.compile(r'\[(?:"<id\d+>"(?:, )?)+\]')
_DROP = {"created_at", "updated_at", "request_id", "expect_seconds", "secs", "elapsed", "evaluated_at"}


def sets() -> list[Path]:
    """step·slot·text 꼴 대화 평가 세트(대화 엔진 한 턴을 재는 세트)."""
    out = []
    for p in sorted(EVAL.glob("*.json")):
        try:
            d = json.loads(p.read_text("utf-8"))
        except ValueError:
            continue
        cs = d.get("cases") if isinstance(d, dict) else None
        if cs and all(isinstance(c, dict) and {"step", "slot", "text"} <= set(c) for c in cs):
            out.append(p)
    return out


def norm(x, ids: dict):
    """기록 비교용: 날 때마다 바뀌는 값(id·시각·대기 시간)을 같은 꼴로 바꾼다. id는 나온 순서대로 번호를 매겨 서로의 관계는 남긴다."""
    if isinstance(x, dict):
        return {k: norm(v, ids) for k, v in sorted(x.items()) if k not in _DROP}
    if isinstance(x, list):
        return [norm(v, ids) for v in x]
    if isinstance(x, str):
        x = _UUID.sub(lambda m: ids.setdefault(m.group(0), f"<id{len(ids)}>"), x)
        x = _NOW.sub("지금(<현재>)", _STAMP.sub("<시각>", x))
        if _ID_LIST.fullmatch(x):  # 연결 행위 목록 등은 id 글자 순으로 저장된다(id가 날마다 달라 순서에 뜻이 없음): 순서 없이 견준다
            x = json.dumps(sorted(json.loads(x)), ensure_ascii=False)
        return x
    return x


def digest(x) -> str:
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


# ---- AI 기록·되돌리기 ----
class Tape:
    """모델 입력(메시지 목록·출력 한도) → 모델 출력. 토큰 수 세기도 함께."""

    def __init__(self, path: Path | None, real=None):
        self.path, self.real = path, real
        self.data = json.loads(path.read_text("utf-8")) if path and path.exists() and real is None else {"chat": {}, "tok": {}}
        self.miss = 0  # 테이프에 없는 입력(지시문이나 AI에 보내는 말이 바뀌었다는 뜻)
        self.hits = 0  # 되돌린 호출 수(0이면 AI 경로가 돌지 않은 실행)
        self.lock = threading.Lock()

    @staticmethod
    def key(messages, max_tokens) -> str:
        return digest([messages, max_tokens])

    def _keep(self, k: str, content: str, finish) -> None:
        with self.lock:
            self.data["chat"][k] = {"choices": [{"message": {"content": content}, "finish_reason": finish}]}

    def create_chat_completion(self, messages, temperature=0, max_tokens=None, stream=False, **kw):
        """한 덩어리 응답과 토막 단위 전송(stream=True — 멈출 수 있는 턴 안의 호출, 2026-12-26) 둘 다 기록·되돌린다.
        온도 0이라 전송 방식이 달라도 같은 답이므로 테이프 열쇠에는 전송 방식을 넣지 않는다."""
        k = self.key(messages, max_tokens)
        if self.real is not None:
            if not stream:
                out = self.real.create_chat_completion(messages=messages, temperature=temperature, max_tokens=max_tokens, **kw)
                self._keep(k, out["choices"][0]["message"]["content"], out["choices"][0].get("finish_reason"))
                return out
            return self._record_stream(k, self.real.create_chat_completion(
                messages=messages, temperature=temperature, max_tokens=max_tokens, stream=True, **kw))
        got = self.data["chat"].get(k)
        if got is None:
            with self.lock:
                self.miss += 1
            raise RuntimeError("golden tape miss")
        with self.lock:
            self.hits += 1
        if not stream:
            return got
        ch = got["choices"][0]
        return iter([{"choices": [{"delta": {"content": ch["message"]["content"]}, "finish_reason": ch.get("finish_reason")}]}])

    def _record_stream(self, k: str, it):
        parts, finish = [], None
        try:
            for chunk in it:
                ch = chunk["choices"][0]
                parts.append((ch.get("delta") or {}).get("content") or "")
                finish = ch.get("finish_reason") or finish
                yield chunk
        finally:
            close = getattr(it, "close", None)
            if close is not None:
                close()
        self._keep(k, "".join(parts), finish)  # 끝까지 받은 응답만 남긴다(중간에 끊긴 것은 기록하지 않음)

    def tokenize(self, b: bytes, add_bos=False, **kw):
        k = digest([b.decode("utf-8", "replace"), add_bos])
        if self.real is not None:
            out = self.real.tokenize(b, add_bos=add_bos, **kw)
            with self.lock:
                self.data["tok"][k] = len(out)
            return out
        return [0] * int(self.data["tok"].get(k, len(b) // 2))

    def n_ctx(self):
        return self.real.n_ctx() if self.real is not None else int(self.data.get("n_ctx", 4096))

    def set_cache(self, *_a, **_k):
        return None

    def save(self):
        if self.real is not None:
            self.data["n_ctx"] = self.real.n_ctx()
        self.path.write_text(json.dumps(self.data, ensure_ascii=False), encoding="utf-8")


def ai_adapter(mode: str, tape_path: Path | None, manifest: Path):
    from app.api import models as _app  # noqa: PLC0415
    from app.inference.llm import AdapterStatus, LlamaAdapter  # noqa: PLC0415
    _app._start_warmup = lambda _a: None  # noqa: SLF001 — 미리 읽기는 속도만 바꾼다. 되돌리기에서 테이프에 없는 입력으로 세지 않게 끈다
    from app.dialogue import ahead as _AH  # noqa: PLC0415
    # 추천 기다림 알림은 잰 호출 시간으로 정해진다(기록·되돌리기에서 달라짐): 골든에서는 늘 바로 묻는 쪽으로 고정한다
    _AH.Ahead.estimate = lambda self, *a, **k: 0.0
    if mode == "record":
        a = LlamaAdapter(manifest)
        assert a.status().available, a.status().reason
        tape = Tape(tape_path, real=a._llm)  # noqa: SLF001
        a._llm = tape  # noqa: SLF001
        return a, tape
    a = LlamaAdapter(None)
    tape = Tape(tape_path)
    a._llm = tape  # noqa: SLF001
    a._status = AdapterStatus(True, "golden-replay", "llm", None)  # noqa: SLF001
    return a, tape


def load_canon() -> dict:
    """정상 답 경로: 평가 세트의 것(dialogue_canon.json)에 골든 전용 경로(이름이 x_로 시작)를 더한다."""
    out = dict(json.loads((EVAL / "dialogue_canon.json").read_text("utf-8"))["variants"])
    if CANON_EXTRA.exists():
        extra = json.loads(CANON_EXTRA.read_text("utf-8"))["variants"]
        assert all(k.startswith("x_") and k not in out for k in extra), "골든 전용 경로 이름은 x_로 시작해야 한다"
        out.update(extra)
    return out


def tape_verdict(mode: str, tape) -> int:
    """되돌리기의 판정: 테이프에 없는 입력이 있거나 되돌린 AI 호출이 하나도 없으면 실패(1).
    AI 호출이 실패하면 엔진은 규칙으로 계속하므로, 이 검사가 없으면 AI 경로가 돌지 않아도 '다름 0'이 나온다."""
    if mode != "replay" or tape is None:
        return 0
    return 1 if tape.miss or not tape.hits else 0


def sealed_view(row: dict) -> dict:
    """봉인 사례에서 남기는 것: 칸 경로별 값 해시와 메시지 종류별 개수. 값·문장은 남기지 않는다(달라졌을 때 어느 칸인지만 알 수 있게)."""
    def hashes(d):
        return {k: digest(v)[:12] for k, v in sorted((d or {}).items())} if isinstance(d, dict) else {}
    kinds: dict[str, int] = {}
    for m in row.get("msgs") or []:
        kinds[m.get("type") or "?"] = kinds.get(m.get("type") or "?", 0) + 1
    return {"asked": row.get("asked"), "before": hashes(row.get("before")), "case": hashes(row.get("case")), "msgs": dict(sorted(kinds.items())),
            **({"error": True} if row.get("error") or row.get("setup_error") else {})}


def sealed_changes(a: dict, b: dict) -> list[str]:
    out = []
    for part in ("before", "case"):
        x, y = a.get(part) or {}, b.get(part) or {}
        out += [f"{part}:{k}" for k in sorted(set(x) | set(y)) if x.get(k) != y.get(k)]
    if a.get("msgs") != b.get("msgs"):
        out.append(f"msgs:{a.get('msgs')}→{b.get('msgs')}")
    if a.get("asked") != b.get("asked"):
        out.append("asked")
    return out


def pin_now(iso: str):
    """오늘 날짜에 따라 달라지는 안내(위원회 개최 3일 전 경고 등)를 고정한다: 기준 기록과 비교 기록을 다른 날 만들어도 같게.
    제품 코드는 그대로 두고 이 도구에서만 시계를 바꿔 끼운다. 돌려주는 함수를 부르면 원래대로."""
    from datetime import datetime  # noqa: PLC0415
    from app.dialogue import late_when  # noqa: PLC0415
    at, old = datetime.fromisoformat(iso), late_when._now  # noqa: SLF001
    late_when._now = lambda: at  # noqa: SLF001

    def undo():
        late_when._now = old  # noqa: SLF001
    return undo


# ---- 실행 ----
def _turn(api, cid: str, step: int, text: str, ids: dict) -> dict:
    msgs = EV._say(api, cid, step, text)  # noqa: SLF001
    return {"msgs": norm(msgs, ids), "case": norm(EV.flatten(api.get(f"/v1/cases/{cid}")), ids)}


def _docs(api, cid: str, ids: dict) -> dict:
    out = {}
    for t in DOC_IDS:
        r = api.c.get(f"/v1/cases/{cid}/documents/{t}/layout", headers=api.h())
        out[t] = digest(norm(r.json(), ids)) if r.status_code == 200 else r.status_code
    return out


def run_canon(api, sw, test, name: str, canon: dict) -> dict:
    """정상 답으로 1~10단계를 끝까지(모든 턴을 지정 엔진으로)."""
    sw.target = test
    ids: dict = {}
    cid = api.post("/v1/cases")["id"]
    if canon.get("patch"):
        api.patch(cid, canon["patch"])
    turns, docs = [], {}
    for st in range(1, 11):
        msgs = api.post(f"/v1/cases/{cid}/dialogue/start", {"step": st})
        turns.append({"start": st, "msgs": norm(msgs, ids)})
        answers, seen = canon["steps"].get(str(st), {}), {}
        for _ in range(EV.MAX_TURNS):
            q = EV._last_question(msgs)  # noqa: SLF001
            if q is None or any(m.get("type") == "step_done" for m in msgs):
                break
            ans = EV._canon_answer(answers, q["slot"], seen)  # noqa: SLF001
            if ans is None:
                break
            t = _turn(api, cid, st, ans, ids)
            msgs = t["msgs"]
            turns.append({"step": st, "slot": q["slot"], **t})
        docs[st] = _docs(api, cid, ids)
    sw.target = sw.setup
    return {"id": f"canon:{name}", "turns": turns, "docs": docs}


def run_case(api, sw, test, canon_all: dict, c: dict) -> dict:
    sw.target = sw.setup
    try:
        cid, q = EV.position(api, canon_all[c.get("variant", "base")], c["step"], c["slot"], nth=int(c.get("nth", 1)))
    except (LookupError, RuntimeError) as exc:
        return {"setup_error": str(exc)}
    ids: dict = {}
    try:  # 'pre': 평가 문장 앞에 같은 자리에서 먼저 하는 말(되묻기 대기 상태를 만든다 — 골든 전용 사례)
        for t0 in c.get("pre") or []:
            EV._say(api, cid, c["step"], t0)  # noqa: SLF001
    except RuntimeError as exc:
        return {"setup_error": str(exc)[:200]}
    before = norm(EV.flatten(api.get(f"/v1/cases/{cid}")), ids)
    sw.target = test
    try:
        t = _turn(api, cid, c["step"], c["text"], ids)
    except RuntimeError as exc:
        t = {"error": str(exc)[:200]}
    finally:
        sw.target = sw.setup
    return {"asked": q.get("slot"), "before": before, **t}


def record(mode: str, out: Path, tape_path: Path | None, manifest: Path, only: set[str], canon_only: bool, pick: str = "",
           want_trace: bool = False, now: str = "", stall: float = 0, resume: bool = False) -> int:
    if now:
        pin_now(now)

    def beat() -> None:
        """사례 하나가 stall초 넘게 끝나지 않으면 모든 스레드의 위치를 stderr에 남기고 끝낸다(종료 코드 1).
        Windows에서 시험용 클라이언트가 가끔 멈춘다 — 멈춘 채 두지 않고, 다시 돌릴 때 --resume으로 이어 간다."""
        if stall:
            faulthandler.dump_traceback_later(stall, exit=True)
    done: set[str] = set()
    if resume and out.exists():  # 앞 실행이 남긴 줄은 두고 그 뒤부터(마지막 줄이 잘렸으면 버린다)
        kept = []
        for ln in out.read_text("utf-8").splitlines():
            try:
                done.add(json.loads(ln)["id"])
                kept.append(ln)
            except (ValueError, KeyError):
                break
        out.write_text("".join(k + "\n" for k in kept), "utf-8")
    beat()
    mock = MockInferenceAdapter()
    sink: list = []
    if want_trace:  # 결정 기록(갈림길·AI 호출, 사건 내용 없음): 비교 대상(digest)에는 넣지 않는다
        from app.dialogue import trace as TR  # noqa: PLC0415
        TR.enable(sink)

    def traced() -> dict:
        if not want_trace:
            return {}
        got = [{"exits": t.exits, "ai": t.ai} for t in sink]
        sink.clear()
        return {"trace": got}
    test, tape = (mock, None) if mode == "rules" else ai_adapter(mode, tape_path, manifest)
    sw = EV.Switch(mock, test)
    canon_all = load_canon()
    n = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, out.open("a" if resume else "w", encoding="utf-8") as f:
        api = None
        for name, canon in canon_all.items():
            if (only and f"canon:{name}" not in only) or (pick and not re.search(pick, "canon")) or f"canon:{name}" in done:
                continue
            api = api or EV.make(sw, Path(tmp))
            sink.clear()
            row = run_canon(api, sw, test, name, canon)
            f.write(json.dumps({"id": row["id"], "set": "canon", "digest": digest(row), "row": row, **traced()}, ensure_ascii=False) + "\n")
            f.flush()
            n += 1
            beat()
            print(f"canon:{name}", flush=True)
        if not canon_only:
            for p in sets():
                if pick and not re.search(pick, p.stem):
                    continue
                api = EV.make(sw, Path(tmp) / p.stem)  # 세트마다 새 데이터 폴더(eval_dialogue와 같음)
                sealed = "holdout" in p.name
                for c in json.loads(p.read_text("utf-8"))["cases"]:
                    rid = f"{p.stem}:{c['id']}"
                    if (only and rid not in only) or rid in done:
                        continue
                    sink.clear()
                    row = run_case(api, sw, test, canon_all, c)
                    f.write(json.dumps({"id": rid, "set": p.stem, "digest": digest(row),
                                        **({"sealed": sealed_view(row)} if sealed else {"row": row}), **traced()},
                                       ensure_ascii=False) + "\n")
                    f.flush()
                    n += 1
                    beat()
                print(f"{p.stem} 완료", flush=True)
    faulthandler.cancel_dump_traceback_later()
    if tape is not None:
        if mode == "record":
            tape.save()
        print(f"테이프: 기록 {len(tape.data['chat'])}건, 되돌린 호출 {tape.hits}건, 없는 입력 {tape.miss}건", flush=True)
    print(f"GOLDEN {mode} {n}건 → {out}", flush=True)
    bad = tape_verdict(mode, tape)
    if bad:
        print("실패: 테이프에 없는 입력이 있거나 AI 호출이 하나도 되돌려지지 않았습니다(AI 경로를 확인하지 못함)", flush=True)
    return bad


def diff(a: Path, b: Path, show: int) -> int:
    def load(p):
        return {r["id"]: r for r in (json.loads(x) for x in p.read_text("utf-8").splitlines() if x.strip())}
    A, B = load(a), load(b)
    changed = [k for k in A if k in B and A[k]["digest"] != B[k]["digest"]]
    gone, new = [k for k in A if k not in B], [k for k in B if k not in A]
    print(f"같음 {sum(1 for k in A if k in B) - len(changed)} · 다름 {len(changed)} · 없어짐 {len(gone)} · 새로 {len(new)}")
    for k in changed[:show]:
        ra, rb = A[k].get("row"), B[k].get("row")
        if ra is None or rb is None:
            sa, sb = A[k].get("sealed"), B[k].get("sealed")
            where = ", ".join(sealed_changes(sa, sb)) if sa and sb else "칸 정보 없음"
            print(f"- {k} (봉인: 달라진 칸만) {where}")
            continue
        print(f"- {k}")
        _show_diff(ra, rb)
    return 1 if changed or gone else 0


def _show_diff(x, y, path="", out=None, limit=8):
    out = out if out is not None else [0]
    if out[0] >= limit:
        return
    if isinstance(x, dict) and isinstance(y, dict):
        for k in sorted(set(x) | set(y), key=str):
            _show_diff(x.get(k), y.get(k), f"{path}.{k}", out, limit)
    elif isinstance(x, list) and isinstance(y, list) and len(x) == len(y):
        for i, (u, v) in enumerate(zip(x, y)):
            _show_diff(u, v, f"{path}[{i}]", out, limit)
    elif x != y:
        out[0] += 1
        print(f"    {path}: {json.dumps(x, ensure_ascii=False)[:160]} → {json.dumps(y, ensure_ascii=False)[:160]}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["rules", "record", "replay", "diff"])
    ap.add_argument("out", type=Path)
    ap.add_argument("other", type=Path, nargs="?")
    ap.add_argument("--tape", type=Path)
    ap.add_argument("--manifest", type=Path, default=ROOT / "models/ax4/model-manifest.json")
    ap.add_argument("--only", default="")
    ap.add_argument("--canon-only", action="store_true")
    ap.add_argument("--show", type=int, default=20)
    ap.add_argument("--trace", action="store_true", help="사례마다 결정 기록(갈림길·AI 호출)도 남긴다(비교 대상 아님)")
    ap.add_argument("--sets", default="", help="평가 세트 파일 이름(정규식)만, 예: 'holdout$'. 정상 경로는 'canon'")
    ap.add_argument("--stall", type=float, default=0, help="사례 하나가 이 초를 넘기면 스레드 위치를 남기고 끝낸다(0: 끔)")
    ap.add_argument("--resume", action="store_true", help="결과 파일에 이미 있는 사례는 건너뛰고 이어서(멈춘 실행을 다시 돌릴 때)")
    ap.add_argument("--now", default="", help="현재 시각 고정(ISO, 예: 2026-12-27T10:00): 날짜에 따라 달라지는 안내를 같게")
    a = ap.parse_args()
    if a.mode == "diff":
        return diff(a.out, a.other, a.show)
    return record(a.mode, a.out, a.tape, a.manifest, set(filter(None, a.only.split(","))), a.canon_only, a.sets, a.trace, a.now, a.stall, a.resume)


if __name__ == "__main__":
    raise SystemExit(main())
