#!/usr/bin/env python3
"""④ 조사 정보가 혐의사실 문장에 들어가는가(감사 6.2-④, 2026-12-12): 프로그램 경로 그대로(구조 해석 켬, 실제 A.X) →
1단계 끝 AI 문장 정리(dialogue/polish, 검사 통과한 글만) 뒤의 행위 문장을 남긴다.

사용: backend/.venv/Scripts/python.exe -I scripts/eval_investigation.py <세트.json …> --out 결과.json [--sealed]
- 세트: 작성 지시문 2판 형식(id·text·other_info). other_info가 있는 글만 잰다.
- 다른 코드와 견줄 때는 DA_ROOT=<그 코드의 작업본>으로 같은 세트를 한 번 더 돌린다(작업본에는 models를 연결해야 함).
- 판정(조사 정보가 남았는가·행위가 빠졌는가)은 이 도구가 하지 않는다. 결과 파일로 블라인드 판정을 받는다
  (원문 구절 대조는 AI가 표현을 바꾸면 놓쳐 쓰지 않음, 2026-12-12 실측).
- --sealed(또는 파일 이름에 holdout): 문장을 화면에 내지 않고 건수만 낸다.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(os.environ.get("DA_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import eval_acts as A  # noqa: E402
import eval_dialogue as E  # noqa: E402
from app.api.app import create_app  # noqa: E402
from app.config import Settings  # noqa: E402
from app.dialogue import polish as PL  # noqa: E402
from app.inference.llm import LlamaAdapter  # noqa: E402
from app.services import allegation as AL  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def main() -> int:
    for _s in (sys.stdout, sys.stderr):
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("sets", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--sealed", action="store_true")
    a = ap.parse_args()
    sealed = a.sealed or any("holdout" in s for s in a.sets)
    items = [it for s in a.sets for it in json.loads(Path(s).read_text("utf-8")) if it.get("other_info")]
    real = LlamaAdapter(ROOT / "models/ax4/model-manifest.json")
    assert real.status().available, real.status().reason
    canon = json.loads((ROOT / "tests/eval/dialogue_canon.json").read_text(encoding="utf-8"))["variants"]["base"]
    recs, outcome = [], {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        app = create_app(Settings(profile="development", data_dir=Path(tmp), structure=True, polish=False), E.TOKEN,
                         kdf_overrides={"memory_kib": 8 * 1024, "time_cost": 1}, adapter=real)
        api = E.Api(TestClient(app, base_url="http://127.0.0.1", raise_server_exceptions=False))
        api.session = api.post("/v1/auth/setup", {"password": E.PASSWORD}, mutate=False)["session"]
        for it in items:
            cid, _ = E.position(api, canon, 1, "acts")
            msgs = E._say(api, cid, 1, it["text"])  # noqa: SLF001
            for _ in range(4):
                q = E._last_question(msgs)  # noqa: SLF001
                if not (q and "몇 년도" in q.get("text", "")):
                    break
                msgs = E._say(api, cid, 1, "2026년이에요.")  # noqa: SLF001
            finals = []
            for g in A.acts_of(api.get(f"/v1/cases/{cid}")):
                rule = next((x for x in g["sentence"].split("\n") if PL.LEAD in x), "")
                if not rule:
                    continue
                new, why = PL.polish(rule, lambda s: PL.ask_with(real.complete_json, s), AL.STYLE_TEXT)
                outcome[why or "다듬음"] = outcome.get(why or "다듬음", 0) + 1
                finals.append(new)
            recs.append({"id": it["id"], "text": it["text"], "other_info": it["other_info"], "finals": finals})
            if not sealed:
                print(it["id"], " / ".join(finals), flush=True)
    Path(a.out).write_text(json.dumps(recs, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"조사 정보가 든 글 {len(recs)}건 · 행위 문장 결과 " + " · ".join(f"{k} {v}" for k, v in sorted(outcome.items(), key=lambda x: -x[1])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
