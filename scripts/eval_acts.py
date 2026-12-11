#!/usr/bin/env python3
"""1단계 행위 답의 구조 평가: 행위 나누기·행위 일자·내용 보존.

프로그램 경로 그대로(사건 만들기 → 1단계 행위 질문 → 말 한 번) 처리한 뒤 사건에 저장된 행위를 기대값과 견준다.
  규칙만:        backend/.venv/bin/python -I scripts/eval_acts.py --no-llm
  실제 모델:     backend/.venv/bin/python -I scripts/eval_acts.py            (구조 해석 켬)
  구조 해석 끔:  backend/.venv/bin/python -I scripts/eval_acts.py --no-structure
평가 세트: tests/eval/acts_dev.json(개발) · tests/eval/acts_holdout.json(봉인 — 합계만 보고 문장을 내지 않는다).
판정(사례마다): 행위 수 · 행위마다 일자 · keep 구절이 그 행위에 있음 · not 구절이 그 행위에 없음 → 모두 맞으면 '바르게'.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import eval_dialogue as E  # noqa: E402
from app.api.app import create_app  # noqa: E402
from app.config import Settings  # noqa: E402
from app.inference.mock import MockInferenceAdapter  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def squash(s: str) -> str:
    return re.sub(r"\s+", "", s or "")


def stem(k: str) -> str:
    """구절의 끝 두 글자는 견주지 않는다: 프로그램이 끝맺음을 기록체로 바꾼다('취침함' → '취침하였다')."""
    q = squash(k)
    return q[:-2] if len(q) >= 6 else q[:-1] if len(q) >= 4 else q


def month_day(v: str) -> str | None:
    """저장된 일시 값에서 '월. 일.'만(연도는 말하지 않으면 없다)."""
    v = v or ""
    m = re.search(r"(\d{1,2})\.\s*(\d{1,2})\.", re.sub(r"^\s*\d{4}\.\s*", "", v)) or re.search(r"-(\d{2})-(\d{2})", v) or \
        re.search(r"(\d{1,2})월\s*(\d{1,2})일", v)
    return f"{int(m.group(1))}. {int(m.group(2))}." if m else None


def acts_of(case: dict) -> list[dict]:
    """저장된 행위마다: 행위 일자(칸 값)와 화면·문서에 보이는 혐의사실 문장(프로그램이 만드는 그대로)."""
    from app.services import allegation  # noqa: PLC0415
    out = []
    for e in sorted(case.get("acts") or [], key=lambda e: e.get("position", 0)):
        f = {k: (c or {}).get("value") for k, c in (e.get("fields") or {}).items()}
        when = next((str(f[k]) for k in ("date_exact", "date_start", "date_text") if f.get(k)), "")
        try:
            sentence = allegation.compose_act(case, e)
        except Exception:  # noqa: BLE001
            sentence = ""
        out.append({"when": when, "text": f"{sentence} {f.get('content') or ''}", "sentence": sentence, "fields": f})
    return out


def judge(got: list[dict], want: list[dict]) -> list[str]:
    bad = []
    if len(got) != len(want):
        return [f"행위 수 {len(got)} ≠ {len(want)}"]
    for i, (g, w) in enumerate(zip(got, want), 1):
        d = month_day(g["when"])
        if (w.get("date") or None) != d:
            bad.append(f"{i}번 일자 {d} ≠ {w.get('date')}")
        body = squash(g["text"])
        for k in w.get("keep") or []:
            if stem(k) not in body:
                bad.append(f"{i}번에 ‘{k}’ 없음")
        for k in w.get("not") or []:
            if stem(k) in body:
                bad.append(f"{i}번에 ‘{k}’ 있음")
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(ROOT / "tests/eval/acts_dev.json"))
    ap.add_argument("--manifest", default=str(ROOT / "models/ax4/model-manifest.json"))
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--no-structure", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--save", default="", help="사례별 판정을 저장(id → 바르게 여부)")
    ap.add_argument("--baseline", default="", help="앞선 판정과 견줌(나빠진 사례가 있으면 종료 코드 1)")
    a = ap.parse_args()
    data = json.loads(Path(a.cases).read_text(encoding="utf-8"))
    sealed = "holdout" in Path(a.cases).name
    cases = [c for c in data["cases"] if not a.only or c["id"] in a.only.split(",")]
    canon = json.loads((ROOT / "tests/eval/dialogue_canon.json").read_text(encoding="utf-8"))["variants"]["base"]
    mock = MockInferenceAdapter()
    if a.no_llm:
        real = mock
    else:
        from app.inference.llm import LlamaAdapter  # noqa: PLC0415
        real = LlamaAdapter(Path(a.manifest))
        real.status()
    sw = E.Switch(mock, real)
    rows = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        app = create_app(Settings(profile="development", data_dir=Path(tmp), structure=not a.no_structure and not a.no_llm), E.TOKEN,
                         kdf_overrides={"memory_kib": 8 * 1024, "time_cost": 1}, adapter=sw)
        api = E.Api(TestClient(app, base_url="http://127.0.0.1", raise_server_exceptions=False))
        api.session = api.post("/v1/auth/setup", {"password": E.PASSWORD}, mutate=False)["session"]
        for c in cases:
            sw.target = sw.setup
            cid, _q = E.position(api, canon, 1, "acts")
            sw.target = sw.test
            t0 = time.perf_counter()
            try:
                msgs = E._say(api, cid, 1, c["text"])  # noqa: SLF001
                for _ in range(4):  # 연도를 말하지 않은 날짜는 프로그램이 연도를 묻는다 — 답한 뒤의 상태로 견준다
                    q = E._last_question(msgs)  # noqa: SLF001
                    if not (q and "몇 년도" in q.get("text", "")):
                        break
                    sw.target = sw.setup
                    msgs = E._say(api, cid, 1, "2026년이에요.")  # noqa: SLF001
                got = acts_of(api.get(f"/v1/cases/{cid}"))
                bad = judge(got, c["acts"])
            except Exception as e:  # noqa: BLE001
                got, bad = [], [f"오류 {type(e).__name__}"]
            secs = time.perf_counter() - t0
            rows.append({"id": c["id"], "ok": not bad, "secs": secs})
            if not sealed:
                print(f"{'○' if not bad else '×'} {c['id']} {secs:4.1f}초 {'; '.join(bad)}", flush=True)
                if bad:
                    print(f"     말: {c['text']}")
                    for i, g in enumerate(got, 1):
                        print(f"     {i}. [{g['when']}] {g['sentence'] or g['fields'].get('content')}")
    ok = sum(r["ok"] for r in rows)
    by: dict[str, list] = {}
    for r in rows:
        by.setdefault(r["id"][0], []).append(r["ok"])
    print("갈래별: " + " ".join(f"{k} {sum(v)}/{len(v)}" for k, v in sorted(by.items())))
    ts = sorted(r["secs"] for r in rows)
    print(f"합계 {ok}/{len(rows)} · 응답 시간 중앙값 {ts[len(ts) // 2]:.1f}초, 최대 {ts[-1]:.1f}초")
    if a.save:
        Path(a.save).write_text(json.dumps({r["id"]: "ok" if r["ok"] else "wrong" for r in rows}, ensure_ascii=False, indent=0,
                                           sort_keys=True) + "\n", encoding="utf-8")  # eval_dialogue 기준선과 같은 꼴
    if a.baseline:
        base = json.loads(Path(a.baseline).read_text(encoding="utf-8"))
        worse = [r["id"] for r in rows if base.get(r["id"]) == "ok" and not r["ok"]]
        better = [r["id"] for r in rows if base.get(r["id"]) == "wrong" and r["ok"]]
        print(f"앞선 판정과 비교: 나빠짐 {len(worse)} · 좋아짐 {len(better)}" + ("" if sealed else f" {worse} / {better}"))
        return 1 if worse else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
