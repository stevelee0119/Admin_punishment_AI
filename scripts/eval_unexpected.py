"""예측하지 못한 말 평가(2026-12-05 사용자 요청: 예측 못한 질문·답변에 AI가 대응).

5~10단계 각 질문 자리에서 유형별 말을 넣고, 실제 API(대화 엔진·규칙·AI 의도 판별·AI 자리 고르기)로 처리한 뒤
사건 정보가 어떻게 바뀌었는지를 기대값과 비교한다.
- A 질문, B 다른 빈 칸의 답, C 딴말, D 일부만(연도 없음 등), E 정상 답(통제군), F 모름
- 잘못 저장: 기대에 없는 칸이 바뀌었거나 다른 값으로 바뀜(가장 중요한 지표, 0이 목표)
- 바르게 처리: 잘못 저장이 없고 기대한 값이 모두 들어감

사용: backend/.venv/bin/python -I scripts/eval_unexpected.py [--no-llm] [--cases tests/eval/unexpected_cases.json] [--quiet]
"""
from __future__ import annotations

import os
import argparse
import json
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi.testclient import TestClient  # noqa: E402

from app.api.app import create_app  # noqa: E402
from app.config import Settings  # noqa: E402
from app.inference.mock import MockInferenceAdapter  # noqa: E402

TOKEN = "t" * 48
PASSWORD = "가상 평가용 공용 비밀번호 123"


class Api:
    def __init__(self, client):
        self.c, self.session = client, None

    def h(self, mutate=False):
        import uuid  # noqa: PLC0415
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


def make(adapter, tmp: Path, interpret: str | None = None) -> Api:
    app = create_app(Settings(profile="development", data_dir=tmp, interpret=interpret or Settings.interpret), TOKEN,
                     kdf_overrides={"memory_kib": 8 * 1024, "time_cost": 1}, adapter=adapter)
    a = Api(TestClient(app, base_url="http://127.0.0.1"))
    a.session = a.post("/v1/auth/setup", {"password": PASSWORD}, mutate=False)["session"]
    return a


def fields(case: dict) -> dict:
    return {k: v.get("value") for k, v in case["case_fields"].items() if v.get("value") not in (None, "")}


def say(api: Api, cid: str, step: int, text: str) -> list[dict]:
    case = api.get(f"/v1/cases/{cid}")
    return api.post(f"/v1/cases/{cid}/dialogue/messages", {"step": step, "text": text, "expected_revision": case["revision"]})


def prepare(api: Api, setup: list, step: int) -> str:
    cid = api.post("/v1/cases")["id"]
    started = set()
    for s in setup:
        if isinstance(s, dict):
            case = api.get(f"/v1/cases/{cid}")
            r = api.c.patch(f"/v1/cases/{cid}/facts", json={"expected_revision": case["revision"],
                                                       "changes": [{"path": p, "value": v} for p, v in s["patch"]]},
                            headers=api.h(True))
            if r.status_code >= 300:
                raise RuntimeError(r.text[:300])
            continue
        st, text = s
        if st not in started:
            api.post(f"/v1/cases/{cid}/dialogue/start", {"step": st})
            started.add(st)
        say(api, cid, st, text)
    if step not in started:
        api.post(f"/v1/cases/{cid}/dialogue/start", {"step": step})
    return cid


def judge(before: dict, after: dict, expect: dict) -> tuple[bool, list[str]]:
    diff = {k: v for k, v in after.items() if before.get(k) != v}
    wrong = []
    for k, v in diff.items():
        e = expect.get(k, "__absent__")
        if e == "__absent__" or e is None:
            wrong.append(f"{k}={v!r}")
        elif isinstance(e, str) and e.startswith("*"):
            if e[1:] not in str(v):
                wrong.append(f"{k}={v!r}")
        elif str(e) != str(v):
            wrong.append(f"{k}={v!r}(기대 {e!r})")
    missing = [k for k, e in expect.items() if e is not None and k not in diff]
    return (not wrong and not missing), wrong + [f"{k} 빠짐" for k in missing]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(ROOT / "tests/eval/unexpected_cases.json"))
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--interpret", default="", choices=["", "off", "rules", "wide", "always"],
                    help="말 해석기 사용 방식(비우면 프로그램 기본값). off 예전 방식 · rules 규칙이 확신하지 못하는 말만 · always 모든 말")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    data = json.loads(Path(a.cases).read_text(encoding="utf-8"))
    if a.no_llm:
        adapter = MockInferenceAdapter()
    else:
        from app.inference.llm import LlamaAdapter  # noqa: PLC0415
        adapter = LlamaAdapter(Path(os.environ.get("DA_EVAL_MANIFEST") or ROOT / "models/ax4/model-manifest.json"))  # 모델 파일 비교용
        adapter.status()
    # 봉인 세트(파일 이름에 holdout)는 문장·저장된 값·응답을 화면에 내지 않는다(판정과 칸 이름만) — 봉인 문장에 맞춰 고치지 않기 위해
    sealed = "holdout" in Path(a.cases).name
    by_type: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])  # 바르게, 잘못 저장, 건수
    times = []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        api = make(adapter, Path(tmp), a.interpret)
        for c in data["cases"]:
            cid = prepare(api, data["setups"][c["setup"]], c["step"])
            before = fields(api.get(f"/v1/cases/{cid}"))
            t0 = time.perf_counter()
            msgs = say(api, cid, c["step"], c["text"])
            times.append(time.perf_counter() - t0)
            after = fields(api.get(f"/v1/cases/{cid}"))
            ok, why = judge(before, after, c["expect"])
            wrong = any("빠짐" not in w for w in why)
            t = by_type[c["type"]]
            t[0] += ok
            t[1] += wrong
            t[2] += 1
            if sealed:
                if not ok:
                    print(f"X {c['id']} {c['type']} [{c['setup']}] (봉인) {'잘못 저장' if wrong else '놓침'}: "
                          f"{', '.join(sorted({w.split('=')[0].split()[0] for w in why}))}")
            elif not a.quiet or not ok:
                last = next((m["payload"].get("text", "") for m in reversed(msgs) if m["role"] == "assistant"), "")
                print(f"{'O' if ok else 'X'} {c['id']} {c['type']} [{c['setup']}] {c['text']}\n    {'; '.join(why) or '-'} | {last[:70]}")
    n = sum(t[2] for t in by_type.values())
    print("\n유형  바르게  잘못저장  건수")
    for k in sorted(by_type):
        t = by_type[k]
        print(f"{k:4}  {t[0]:6}  {t[1]:8}  {t[2]:4}")
    print(f"합계  {sum(t[0] for t in by_type.values()):6}  {sum(t[1] for t in by_type.values()):8}  {n:4}"
          f"   평균 {sum(times) / len(times):.1f}초, 최대 {max(times):.1f}초")
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
