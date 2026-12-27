#!/usr/bin/env python3
"""의무 조항·징계건명 추천 평가(2026-12-11): 행위 문장 하나 → 추천된 조문·건명을 정답(허용 목록)과 견준다.

  기준 자료(평가 문장 작성자용): backend/.venv/bin/python -I scripts/eval_recommend.py --reference <파일>
  규칙만(현행):                 backend/.venv/bin/python -I scripts/eval_recommend.py --no-llm
  AI 추천(실제 모델):           backend/.venv/bin/python -I scripts/eval_recommend.py
평가 세트: tests/eval/recommend_dev.json(개발) · tests/eval/recommend_holdout.json(봉인 — 합계만, 문장을 내지 않는다).
사례: {"id", "cls": "officer"|"enlisted", "act": 행위 문장, "duty": [허용 조문 '제27조'…], "charges": [허용 공식 건명…]}
판정: 의무 조항 — 추천(최대 2~3개) 중 하나라도 허용 조문이면 '적중', 추천이 없으면 '없음', 있는데 모두 허용 밖이면 '무관'.
      건명 — 추천 첫째가 허용이면 '첫째 적중', 3개 안에 있으면 '3개 안 적중', 없으면 '무관'.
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
from app.dialogue import charges as CH, duty as DU, recommend as RC  # noqa: E402
from app.inference.mock import MockInferenceAdapter  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

ACT_DATE = "2026-11-10"
_ART = re.compile(r"제\d+조(?:의\d+)?")


def open_db(tmp: str, adapter):
    app = create_app(Settings(profile="development", data_dir=Path(tmp)), E.TOKEN, kdf_overrides={"memory_kib": 8 * 1024, "time_cost": 1},
                     adapter=adapter)
    api = E.Api(TestClient(app, base_url="http://127.0.0.1", raise_server_exceptions=False))
    api.session = api.post("/v1/auth/setup", {"password": E.PASSWORD}, mutate=False)["session"]
    return app.state.da.require(api.session).db


def reference(db) -> str:
    out = ["# 기준 자료: 의무 조항과 공식 징계건명", "",
           "## 1. 군인의 지위 및 복무에 관한 기본법 제20조~제34조의2 (원문)", ""]
    for a in DU.reference_articles(db, ACT_DATE):
        r = db.q("SELECT text FROM source_articles WHERE id = ?", (a["id"],))[0]
        out += [f"### {a['article_locator']}({a['title']})", "", r["text"].strip(), ""]
    out += ["## 2. 음주운전", "", "음주운전의 의무 조항은 '도로교통법 제44조'로 적는다(이 프로그램의 정해진 규칙).", ""]
    for cls, name in (("officer", "별표 7 — 장교·준사관·부사관"), ("enlisted", "별표 8 — 병")):
        out += [f"## 공식 징계건명: {name} (cls = \"{cls}\")", ""] + [f"- {n}" for n in CH.official_names(cls)] + [""]
    return "\n".join(out)


def act_of(text: str) -> dict:
    return {"fields": {"content": {"value": text, "knowledge_state": "known"}}}


def _merge(ai_list: list[str], rule_list: list[str], limit: int) -> list[str]:
    """AI가 고른 순서를 따르되 규칙도 고른 것을 앞에 둔다. 남는 자리는 규칙 결과로.
    규칙의 첫째 후보는 반드시 남긴다(AI가 있을 때가 없을 때보다 나빠지지 않게 — 자리가 없으면 마지막 후보와 바꾼다)."""
    both = [x for x in ai_list if x in rule_list]
    rest = [x for x in ai_list if x not in both]
    out = (both + rest + [x for x in rule_list if x not in ai_list])[:limit]
    if rule_list and rule_list[0] not in out:
        out[-1] = rule_list[0]
    return out


def rule_duty(db, act_text: str, act_date: str | None) -> list[str]:
    recs = DU.recommend(db, None, act_date, act_text)
    return list(dict.fromkeys(RC.RTA if "도로교통법" in r["label"] else m for r in recs
                              for m in (RC._ART_NO.findall(r["label"]) or [r["label"]])))


def with_fallback(picked: list[str]) -> list[str]:
    """사용자 결정(2026-12-11): 특정한 행위 유형에 해당하지 않는 부적절한 행위는 제27조 제1항 제4호로 추천한다.
    AI 지시문에 넣으면 다른 유형(음주운전 등)의 판단이 흔들려(실측: 적중 83 → 78) 코드가 마지막 후보로 덧붙인다."""
    return picked if RC.FALLBACK_DUTY in picked else picked + [RC.FALLBACK_DUTY]


def rule_charges(act: dict, cls: str | None, duty_text: str | None) -> list[str]:
    return [o["category"] for o in CH.recommend(act, cls, duty_text)]


def duty_articles(db, act_text: str, act_date: str | None, ai, mode: str = "merge") -> list[str]:
    rule = rule_duty(db, act_text, act_date)
    got = RC.ai_duty(db, act_text, act_date, ai) if ai is not None else None
    if not got:
        return with_fallback(rule)
    return got if mode == "ai" else with_fallback(_merge(got, rule, 3))


def charge_names(db, act: dict, cls: str | None, duty_text: str | None, ai, mode: str = "merge", duty_label: str | None = None) -> list[str]:
    rule = rule_charges(act, cls, duty_text)
    f = act["fields"]
    text = " ".join(str((f.get(k) or {}).get("value")) for k in ("content", "specific") if (f.get(k) or {}).get("value"))
    got = RC.ai_charges(text, cls, duty_label, ai) if ai is not None else None
    if not got:
        return rule
    return got if mode == "ai" else _merge(got, rule, RC.MAX_CHARGES)


def judge_duty(got: list[str], want: list[str]) -> str:
    if not got:
        return "없음"
    return "적중" if set(got) & set(want) else "무관"


def judge_charges(got: list[str], want: list[str]) -> str:
    if got and got[0] in want:
        return "첫째"
    return "3개 안" if set(got[:3]) & set(want) else "무관"


def main() -> int:
    for _s in (sys.stdout, sys.stderr):
        if hasattr(_s, "reconfigure"):
            _s.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default=str(ROOT / "tests/eval/recommend_dev.json"))
    ap.add_argument("--manifest", default=str(ROOT / "models/ax4/model-manifest.json"))
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--mode", default="merge", choices=["ai", "merge", "program"],
                    help="ai: AI가 고른 것만 · merge: AI + 규칙(시제품) · program: 프로그램 질문이 쓰는 함수 그대로(--no-llm이면 규칙 + 마지막 후보)")
    ap.add_argument("--with-duty", action="store_true", help="건명을 고를 때 AI가 고른 의무 조항을 함께 보인다")
    ap.add_argument("--reference", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--dump", default="", help="사례별 추천 목록을 저장(합침 방식을 따로 계산할 때)")
    ap.add_argument("--keep-rule", type=int, default=0, help="반드시 남기는 규칙 후보 수(0이면 프로그램 값)")
    ap.add_argument("--save", default="")
    ap.add_argument("--baseline", default="")
    a = ap.parse_args()
    mock = MockInferenceAdapter()
    ai = None
    if not a.no_llm and not a.reference:
        from app.inference.llm import LlamaAdapter  # noqa: PLC0415
        ai = LlamaAdapter(Path(a.manifest))
        ai.status()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        db = open_db(tmp, mock)
        if a.reference:
            Path(a.reference).write_text(reference(db), encoding="utf-8")
            print(a.reference)
            return 0
        data = json.loads(Path(a.cases).read_text(encoding="utf-8"))
        sealed = "holdout" in Path(a.cases).name
        cases = [c for c in data["cases"] if not a.only or c["id"] in a.only.split(",")]
        if a.keep_rule:
            RC.KEEP_RULE = a.keep_rule
        mode = "rule" if ai is None and a.mode != "program" else a.mode
        first_text = {}

        def f_duty(c):
            if mode == "program":  # 2단계 질문(engine._duty_options)과 같은 함수. 사용자가 1번을 고른다고 보고 그 문장을 건명 추천에 넘긴다
                opts = RC.duty_options(db, c["act"], ACT_DATE, None, ai)
                first_text[c["id"]] = opts[0]["text"] if opts else None
                return list(dict.fromkeys(x for o in opts for x in sorted(RC._arts_of(o))))  # noqa: SLF001
            return rule_duty(db, c["act"], ACT_DATE) if mode == "rule" else duty_articles(db, c["act"], ACT_DATE, ai, mode)

        def f_charges(c, duty):
            if mode == "program":
                return [o["category"] for o in RC.charge_options(act_of(c["act"]), c["cls"], first_text.get(c["id"]), ai)]
            if mode == "rule":
                return rule_charges(act_of(c["act"]), c["cls"], None)
            return charge_names(db, act_of(c["act"]), c["cls"], None, ai, mode, duty_label=(duty[0] if duty and a.with_duty else None))
        rows = []
        for c in cases:
            t0 = time.perf_counter()
            try:
                d = f_duty(c)
                ch = f_charges(c, d)
                jd, jc = judge_duty(d, c["duty"]), judge_charges(ch, c["charges"])
            except Exception as e:  # noqa: BLE001
                d, ch, jd, jc = [], [], f"오류 {type(e).__name__}", "오류"
            secs = time.perf_counter() - t0
            rows.append({"id": c["id"], "duty": jd, "charges": jc, "secs": secs, "got": [d, ch]})
            if not sealed:
                print(f"{c['id']} 의무 {jd} · 건명 {jc} {secs:4.1f}초", flush=True)
                if jd != "적중" or jc != "첫째":
                    print(f"     행위: {c['act']}\n     의무 추천 {d} / 정답 {c['duty']}\n     건명 추천 {ch} / 정답 {c['charges']}")
    n = len(rows)

    def cnt(key, val):
        return sum(r[key] == val for r in rows)
    print(f"의무 조항({n}건): 적중 {cnt('duty', '적중')} · 무관 {cnt('duty', '무관')} · 없음 {cnt('duty', '없음')}")
    print(f"징계건명({n}건): 첫째 적중 {cnt('charges', '첫째')} · 3개 안 적중 {cnt('charges', '첫째') + cnt('charges', '3개 안')} · 무관 {cnt('charges', '무관')}")
    ts = sorted(r["secs"] for r in rows)
    print(f"응답 시간 중앙값 {ts[len(ts) // 2]:.1f}초, 최대 {ts[-1]:.1f}초")
    if a.dump:
        Path(a.dump).write_text(json.dumps({r["id"]: r["got"] for r in rows}, ensure_ascii=False), encoding="utf-8")
    if a.save:
        Path(a.save).write_text(json.dumps({r["id"]: [r["duty"], r["charges"]] for r in rows}, ensure_ascii=False, indent=0, sort_keys=True) + "\n",
                                encoding="utf-8")
    if a.baseline:
        base = json.loads(Path(a.baseline).read_text(encoding="utf-8"))
        rank = {"적중": 2, "없음": 1, "무관": 0, "첫째": 2, "3개 안": 1}
        worse = [r["id"] for r in rows if r["id"] in base and (rank.get(r["duty"], 0) < rank.get(base[r["id"]][0], 0)
                                                               or rank.get(r["charges"], 0) < rank.get(base[r["id"]][1], 0))]
        better = [r["id"] for r in rows if r["id"] in base and r["id"] not in worse
                  and (rank.get(r["duty"], 0) > rank.get(base[r["id"]][0], 0) or rank.get(r["charges"], 0) > rank.get(base[r["id"]][1], 0))]
        print(f"앞선 판정과 비교: 나빠짐 {len(worse)} · 좋아짐 {len(better)}" + ("" if sealed else f" {worse} / {better}"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
