"""단계별 AI 호출 비율 실측(2026-12-09) — 실제 모델을 프로그램 경로 그대로 연결해, 한 턴에 AI를 몇 번·무엇 때문에 불렀는지 센다.

사용: backend/.venv/bin/python -I scripts/measure_ai_calls.py [--canon] [--cases tests/eval/dialogue_dev.json ...] --json 결과.json
- --canon: 정상 답 경로(tests/eval/dialogue_canon.json의 모든 경로)를 1~10단계 끝까지 실제 모델로 진행한다(평범한 답).
- --cases: 평가 세트의 사례마다 앞은 규칙만으로 채우고 그 한 문장만 실제 모델로 처리한다(예측 못한 말). 봉인 세트는 받지 않는다.
- 호출 갈래는 모델을 부른 코드 위치(모듈 이름)로 가린다: 말 해석기·구조 해석·추출·의도 판별·자리 고르기·문장 다듬기 등.
- 문장·응답은 결과 파일에만 적고 화면에는 합계만 낸다. 시간은 Linux 4코어 값이다(Windows 미실시).
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import threading
import time
import traceback
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import eval_dialogue as E  # noqa: E402

KIND = {"interpret.py": "말 해석기", "structure.py": "구조 해석", "intent.py": "의도 판별", "place.py": "자리 고르기",
        "polish.py": "문장 다듬기", "conversation.py": "추출", "extract.py": "추출", "qa.py": "문장 고르기", "explainer.py": "AI 설명"}
LOG: list[tuple[str, float]] = []
ON = threading.Event()


def install() -> None:
    from app.inference import kanana as K  # noqa: PLC0415
    orig = K._chat  # noqa: SLF001

    def chat(*a, **kw):
        t0 = time.perf_counter()
        r = orig(*a, **kw)
        if ON.is_set():
            names = [Path(f.filename).name for f in traceback.extract_stack()]
            kind = next((KIND[n] for n in reversed(names) if n in KIND), "기타")
            if "start_warmup" not in {f.name for f in traceback.extract_stack()}:
                LOG.append((kind, time.perf_counter() - t0))
        return r
    K._chat = chat  # noqa: SLF001


def turn(api, cid, step, text) -> dict:
    LOG.clear()
    ON.set()
    t0 = time.perf_counter()
    try:
        E._say(api, cid, step, text)  # noqa: SLF001
        err = None
    except Exception as e:  # noqa: BLE001
        err = str(e)[:120]
    ON.clear()
    return {"secs": round(time.perf_counter() - t0, 1), "calls": [(k, round(s, 1)) for k, s in LOG], "error": err}


def run_canon(api, sw, canon_all) -> list[dict]:
    rows = []
    for name, canon in canon_all.items():
        sw.target = sw.test
        cid = api.post("/v1/cases")["id"]
        if canon.get("patch"):
            api.patch(cid, canon["patch"])
        for st in range(1, 11):
            if str(st) not in canon["steps"]:
                break
            msgs = api.post(f"/v1/cases/{cid}/dialogue/start", {"step": st})
            answers, seen = canon["steps"][str(st)], {}
            for _ in range(E.MAX_TURNS):
                q = E._last_question(msgs)  # noqa: SLF001
                if q is None or any(m.get("type") == "step_done" for m in msgs):
                    break
                ans = E._canon_answer(answers, q["slot"], seen)  # noqa: SLF001
                if ans is None:
                    break
                r = turn(api, cid, st, ans)
                rows.append({"set": "정상 답", "path": name, "step": st, "slot": q["slot"], "text": ans, **r})
                print(f"  {name} {st}단계 {q['slot']}: {len(r['calls'])}회 {r['secs']}초", flush=True)
                msgs = api.c.get(f"/v1/cases/{cid}/messages", params={"step": st}, headers=api.h()).json()["data"]
                nq = E._last_question(msgs)  # noqa: SLF001
                if (nq and nq["slot"] == q["slot"] and nq.get("text") == q.get("text") and not isinstance(answers.get(q["slot"]), list)
                        and not any(m.get("type") == "step_done" for m in msgs)):
                    rows[-1]["stuck"] = True  # 정상 답이 처리되지 않고 같은 질문이 되풀이됨: 이 경로는 여기서 멈춘다
                    print(f"  ! {name} {st}단계 {q['slot']}: 정상 답이 처리되지 않음", flush=True)
                    return_flag = True
                    break
            else:
                return_flag = False
            if return_flag:
                break
    return rows


def run_cases(api, sw, canon_all, path) -> list[dict]:
    rows = []
    cases = json.loads(Path(path).read_text("utf-8"))
    cases = cases["cases"] if isinstance(cases, dict) else cases
    for c in cases:
        sw.target = sw.setup
        try:
            cid, _q = E.position(api, canon_all[c.get("variant", "base")], c["step"], c["slot"], nth=c.get("nth", 1))
        except Exception as e:  # noqa: BLE001
            rows.append({"set": Path(path).stem, "id": c["id"], "step": c["step"], "slot": c["slot"], "skip": str(e)[:80]})
            continue
        sw.target = sw.test
        r = turn(api, cid, c["step"], c["text"])
        rows.append({"set": Path(path).stem, "id": c["id"], "step": c["step"], "slot": c["slot"], "text": c["text"], **r})
        print(f"  {c['id']} {c['step']}단계: {len(r['calls'])}회 {r['secs']}초", flush=True)
    return rows


def table(rows: list[dict], label: str) -> None:
    rs = [r for r in rows if "calls" in r]
    print(f"\n[{label}] {len(rs)}턴")
    print("단계 | 턴 | AI 부른 턴 | 0회/1회/2회+ | 턴당 호출 | 턴 시간 중앙값·최대(초) | 호출 갈래")
    for st in range(1, 11):
        g = [r for r in rs if r["step"] == st]
        if not g:
            continue
        n = [len(r["calls"]) for r in g]
        kinds = Counter(k for r in g for k, _s in r["calls"])
        ts = sorted(r["secs"] for r in g)
        print(f"{st} | {len(g)} | {sum(1 for x in n if x)} ({sum(1 for x in n if x) / len(g):.0%}) | "
              f"{n.count(0)}/{n.count(1)}/{sum(1 for x in n if x >= 2)} | {sum(n) / len(g):.2f} | {ts[len(ts) // 2]}·{ts[-1]} | "
              + ", ".join(f"{k} {v}" for k, v in kinds.most_common()))
    n = [len(r["calls"]) for r in rs]
    ts = sorted(r["secs"] for r in rs)
    print(f"합계 | {len(rs)} | {sum(1 for x in n if x)} ({sum(1 for x in n if x) / max(1, len(rs)):.0%}) | "
          f"{n.count(0)}/{n.count(1)}/{sum(1 for x in n if x >= 2)} | {sum(n) / max(1, len(rs)):.2f} | {ts[len(ts) // 2]}·{ts[-1]}")
    per = defaultdict(list)
    for r in rs:
        for k, s in r["calls"]:
            per[k].append(s)
    print("갈래별 호출 시간 중앙값(초): " + ", ".join(f"{k} {sorted(v)[len(v) // 2]}({len(v)}회)" for k, v in sorted(per.items(), key=lambda x: -len(x[1]))))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--canon", action="store_true")
    ap.add_argument("--cases", nargs="*", default=[])
    ap.add_argument("--variants", default="", help="--canon에서 진행할 경로(쉼표 구분, 비우면 모두)")
    ap.add_argument("--json", required=True)
    a = ap.parse_args()
    if any("holdout" in Path(p).name for p in a.cases):
        print("봉인 세트는 이 도구로 재지 않는다.")
        return 2
    from app.inference.kanana import KananaAdapter  # noqa: PLC0415
    from app.inference.mock import MockInferenceAdapter  # noqa: PLC0415
    install()
    real = KananaAdapter(ROOT / "models/ax4/model-manifest.json")
    print("AI:", real.status())
    real.complete_text("예열", "예열", 1)  # 첫 호출의 모델 올리기 시간을 첫 턴에 넣지 않는다
    sw = E.Switch(MockInferenceAdapter(), real)
    canon_all = json.loads((ROOT / "tests/eval/dialogue_canon.json").read_text("utf-8"))["variants"]
    rows: list[dict] = []
    with tempfile.TemporaryDirectory() as tmp:
        api = E.make(sw, Path(tmp))
        if a.canon:
            want = [v for v in a.variants.split(",") if v] or list(canon_all)
            rows += run_canon(api, sw, {k: canon_all[k] for k in want})
            Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=0), "utf-8")
        for p in a.cases:
            rows += run_cases(api, sw, canon_all, p)
            Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=0), "utf-8")
    if a.canon:
        table([r for r in rows if r["set"] == "정상 답"], "정상 답 경로")
    others = [r for r in rows if r["set"] != "정상 답"]
    if others:
        table(others, "평가 세트(예측 못한 말 포함)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
