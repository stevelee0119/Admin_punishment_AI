#!/usr/bin/env python3
"""혐의사실 문장 다듬기 평가(AI + 원문 대조 검사, dialogue/polish).

프로그램 경로 그대로: 사건 만들기 → 1단계 행위 질문 → 말 한 번(→ 연도 질문에 답) → 저장된 행위마다 규칙이 엮은 문장을
실제 모델(A.X 4.0 Light, models/ax4)이 다듬고 코드가 대조한다. 행위 입력은 규칙만으로 처리한다(다듬기만 잰다).
  backend/.venv/bin/python -I scripts/eval_polish.py [--cases tests/eval/acts_dev.json] [--json out.json]
판정(문장마다): 그대로(AI가 고치지 않음) · 다듬음(검사 통과) · 걸림(검사에 걸려 규칙 문장 사용, 까닭) · 응답 없음.
다듬은 문장은 평가 세트의 keep 구절(그 행위에 있어야 하는 말)이 남아 있는지도 본다(사실 보존, 검사와 따로).
봉인 세트(파일 이름에 holdout)는 문장을 내지 않고 합계만 낸다.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import eval_acts as A  # noqa: E402
import eval_dialogue as E  # noqa: E402
from app.api.app import create_app  # noqa: E402
from app.config import Settings  # noqa: E402
from app.dialogue import polish as PL  # noqa: E402
from app.inference.mock import MockInferenceAdapter  # noqa: E402
from app.services import allegation as AL  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


_DEFECTS = {
    "날짜 겹침": r"\d{4}\.\s\d{1,2}\.\s\d{1,2}\.\s\d{1,2}\.(?!\d)",
    "같은 말 반복": r"(?<![가-힣])([가-힣]{2,}\S*) \1(?![가-힣])",
    "이음 어미+하였다": r"(?:다가|하고|했고|었고|으며|면서)하였다",
    "날짜 뒤 '에'": r"\d{1,2}\.에\s",
    "때 낱말이 장소에": r"(?:저녁|아침|오전|오후|밤|새벽|점심)에\s\S+에서",
    "끝맺음 없음": r"(?<!다)\.$|[^.]$",
}


def defects(sentence: str) -> list[str]:
    """평가용 문장 결함 꼴(2026-12-12 Windows 실측에서 찾은 것). 판정 기준이 아니라 개수를 견주는 지표."""
    import re  # noqa: PLC0415
    t = (sentence or "").strip()
    return [k for k, rx in _DEFECTS.items() if re.search(rx, t)]


def act_line(sentence: str) -> str:
    return next((x for x in sentence.split("\n") if PL.LEAD in x), "")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(ROOT / "tests/eval/acts_dev.json"))
    ap.add_argument("--manifest", default=str(ROOT / "models/ax4/model-manifest.json"))
    ap.add_argument("--only", default="")
    ap.add_argument("--json", default="")
    ap.add_argument("--blind-out", default="", help="블라인드 판정용으로 문장(규칙·최종)을 이 파일에만 쓴다(봉인 세트도 화면에는 내지 않음)")
    ap.add_argument("--structure", action="store_true", help="행위 나누기에 AI 구조 해석도 쓴다(실제 프로그램 기본값과 같음)")
    a = ap.parse_args()
    data = json.loads(Path(a.cases).read_text(encoding="utf-8"))
    sealed = "holdout" in Path(a.cases).name
    cases = [c for c in data["cases"] if not a.only or c["id"] in a.only.split(",")]
    canon = json.loads((ROOT / "tests/eval/dialogue_canon.json").read_text(encoding="utf-8"))["variants"]["base"]
    from app.inference.llm import LlamaAdapter  # noqa: PLC0415
    real = LlamaAdapter(Path(a.manifest))
    real.status()
    asker = lambda s: PL.ask_with(real.complete_json, s)  # noqa: E731
    mock = MockInferenceAdapter()
    rows, tally, secs_all, blind = [], Counter(), [], []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        app = create_app(Settings(profile="development", data_dir=Path(tmp), structure=a.structure, polish=False), E.TOKEN,
                         kdf_overrides={"memory_kib": 8 * 1024, "time_cost": 1}, adapter=real if a.structure else mock)
        api = E.Api(TestClient(app, base_url="http://127.0.0.1", raise_server_exceptions=False))
        api.session = api.post("/v1/auth/setup", {"password": E.PASSWORD}, mutate=False)["session"]
        for c in cases:
            cid, _q = E.position(api, canon, 1, "acts")
            msgs = E._say(api, cid, 1, c["text"])  # noqa: SLF001
            for _ in range(4):
                q = E._last_question(msgs)  # noqa: SLF001
                if not (q and "몇 년도" in q.get("text", "")):
                    break
                msgs = E._say(api, cid, 1, "2026년이에요.")  # noqa: SLF001
            got = A.acts_of(api.get(f"/v1/cases/{cid}"))
            for i, g in enumerate(got):
                rule = act_line(g["sentence"])
                if not rule:
                    continue
                t0 = time.perf_counter()
                cand = asker(rule)
                secs = time.perf_counter() - t0
                secs_all.append(secs)
                if cand is None:
                    kind, why, out = "응답 없음", "", rule
                elif cand.strip() == rule.strip():
                    kind, why, out = "그대로", "", rule
                else:
                    why = PL.check(rule, cand, AL.STYLE_TEXT) or ""
                    kind, out = ("걸림", rule) if why else ("다듬음", cand.strip())
                want = c["acts"][i] if len(got) == len(c["acts"]) else {}
                lost = [k for k in want.get("keep") or [] if A.stem(k) in A.squash(rule) and A.stem(k) not in A.squash(out)]
                if lost:
                    tally["다듬은 문장에서 keep 구절 사라짐"] += 1
                tally[kind] += 1
                for name in defects(rule):
                    tally["결함(규칙) " + name] += 1
                for name in defects(out):
                    tally["결함(최종) " + name] += 1
                blind.append({"id": c["id"], "act": i + 1, "rule": rule, "out": out})
                rows.append({"id": c["id"], "act": i + 1, "kind": kind, "why": why, "secs": round(secs, 1),
                             **({} if sealed else {"rule": rule, "ai": cand, "lost": lost})})
                if not sealed:
                    print(f"[{kind}{' · ' + why if why else ''}] {c['id']}-{i + 1} {secs:.1f}초\n   규칙: {rule}"
                          + (f"\n   AI  : {cand}" if cand and kind != "그대로" else "") + (f"\n   !! keep 사라짐 {lost}" if lost else ""), flush=True)
    n = sum(v for k, v in tally.items() if k in ("그대로", "다듬음", "걸림", "응답 없음"))
    secs_all.sort()
    print(f"\n문장 {n}개: " + " · ".join(f"{k} {tally[k]}" for k in ("다듬음", "그대로", "걸림", "응답 없음"))
          + f" · keep 사라짐 {tally['다듬은 문장에서 keep 구절 사라짐']}")
    if secs_all:
        print(f"응답 중앙값 {secs_all[len(secs_all) // 2]:.1f}초 · 최대 {secs_all[-1]:.1f}초 (Linux 4코어, Windows 미실시)")
    print("결함 꼴(규칙 문장 → 최종 문장): " + " · ".join(
        f"{k} {tally['결함(규칙) ' + k]}→{tally['결함(최종) ' + k]}" for k in _DEFECTS))
    why = Counter(r["why"].split("(")[0] for r in rows if r["kind"] == "걸림")
    if why:
        print("걸린 까닭: " + " · ".join(f"{k} {v}" for k, v in why.most_common()))
    if a.blind_out:
        Path(a.blind_out).write_text(json.dumps(blind, ensure_ascii=False), encoding="utf-8")
    if a.json:
        Path(a.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
