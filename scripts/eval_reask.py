"""여러 턴에 걸친 동작 평가(2027-01-01에 고친 것): 되풀이 질문 넘어가기·넘어간 질문에 나중에 답하기·나눠 답하기·미루는 말·위원회 장소.
표준 대화 평가(eval_dialogue.py)는 한 문장씩만 재므로 이 동작을 보지 못한다. 앞 단계는 규칙만으로 정상 답을 채우고, 재는 말부터 실제 A.X로 처리한다.

  backend/.venv/bin/python -I scripts/eval_reask.py [--no-llm] [--part repeat|dialogue|all] [--json 파일]
가상 값만 쓴다. 끝마다 결과를 저장하고, 같은 --json으로 다시 돌리면 끝난 것은 건너뛴다.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
_sp = importlib.util.spec_from_file_location("eval_dialogue", ROOT / "scripts" / "eval_dialogue.py")
EV = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(EV)
CANON = json.loads((ROOT / "tests/eval/dialogue_canon.json").read_text(encoding="utf-8"))["variants"]

# 되풀이: 못 알아들을 말(군말)을 세 번까지. 세 번째 질문은 나오지 않아야 하고, 그 말이 값으로 저장되면 안 된다
MUTTER = ["음"]  # 입력은 키보드라 뜻 없는 문장("그게 좀 그래요")은 재지 않는다(2027-01-01 사용자 지시)
SLOTS = [("base", s, k) for s in range(5, 11) for k in CANON["base"]["steps"][str(s)]] + [
    ("officer", 7, "approval"), ("officer", 7, "approval_reply"), ("defer", 7, "deferral_reason"), ("base", 3, "material_dates")]
CALLS = [0]  # 실제 모델을 부른 수(0이면 AI로 잰 것이 아니다)
_BLANK = {"<모름>", "unknown", "확인 필요", None}

# 대화: (이름, 경로, 단계, 질문, 말들, 끝난 뒤 있어야 할 칸(값 None이면 바뀌지 않아야 함), 다음 질문 또는 None)
_DT = "2026년 12월 15일 14시예요"
TALKS = [
    ("장소만 답함", "base", 5, "hearing", [_DT, "장소는 대대 회의실이에요"], {"case/hearing_place": "대대 회의실", "act1/location": None}, "directions"),
    ("장소는 모름", "base", 5, "hearing", [_DT, "장소는 모르겠어요"],
     {"case/hearing_place": "<모름>", "case/hearing_datetime": "2026-12-15 14:00", "act1/location": None}, "directions"),
    ("모름(일시는 앎)", "base", 5, "hearing", [_DT, "모르겠어요"], {"case/hearing_place": "<모름>", "case/hearing_datetime": "2026-12-15 14:00"}, "directions"),
    ("장소 먼저", "base", 5, "hearing", ["장소는 본관 소회의실이고 2026년 12월 15일 14시예요"],
     {"case/hearing_place": "본관 소회의실", "case/hearing_datetime": "2026-12-15 14:00", "act1/location": None}, "directions"),
    ("남은 글자", "base", 5, "hearing", ["2026년 12월 15일 14시 대대 회의실이요. 아 15시요"], {"case/hearing_place": "대대 회의실"}, None),
    ("일시 나눠 답하기", "base", 5, "hearing", ["12. 3.", "26", "14"], {"case/hearing_datetime": "2026-12-03 14:00"}, None),
    ("둘 다 전달·연도 나중", "base", 5, "notice_delivery", ["둘 다 12월 3일 10시에 줬어요", "2026년이요"],
     {"case/notice_received_at": "2026-12-03 10:00", "case/attend_received_at": "2026-12-03 10:00"}, None),
    ("미루는 말 1", "base", 7, "legality_reply", ["담당자한테 다시 물어보고 적을게요"], {"case/legality_reply": None}, "legality_reply"),
    ("미루는 말 2", "base", 5, "notice_special", ["회신 받으면 알려 드릴게요"], {"case/notice_special": None}, "notice_special"),
    ("미루는 말 3", "base", 10, "remaining", ["법무실에 확인해 보고 말씀드릴게요"], {"case/remaining_procedures": None}, "remaining"),
    ("나중에 = 모름", "base", 7, "legality_reply", ["나중에 알려 드릴게요"], {"case/legality_reply": "<모름>"}, None),
    ("표결 넘긴 뒤 답함", "base", 6, "vote", ["음", "음", "표결은 근신 10일 3표, 견책 2표예요"], {"vote1/count": "3", "vote2/count": "2"}, None),
    ("표결 모름 뒤 답함", "base", 6, "vote", ["모르겠어요", "표결은 근신 10일 3표, 견책 2표예요"], {"vote1/count": "3", "vote2/count": "2"}, None),
    ("맞지 않는 표결은 버림", "base", 6, "vote", ["근신 10일 2표요", "음", "음"], {"vote1/count": None}, "decision_result"),
    ("위원 수 넘긴 뒤 답함", "base", 5, "members", ["음", "음", "위원 수는 5명이에요"], {"member/count": "5"}, "recusal"),
    ("처분서 넘긴 뒤 답함", "base", 8, "delivery", ["음", "음", "처분서는 2026년 12월 15일 9시에 직접 줬어요"],
     {"case/delivered_at": "2026-12-15 09:00", "case/delivery_status": "delivered"}, None),
    ("보고일 넘긴 뒤 답함", "base", 10, "report_date", ["모르겠어요", "최종 결과보고일은 2026년 12월 30일이에요"], {"case/report_date": "2026-12-30"}, None),
    ("작성일 모름", "base", 3, "material_dates", ["모름"], {}, "-material_dates"),
]


def _say(api, sw, cid, step, text):
    before = EV.flatten(api.get(f"/v1/cases/{cid}"))
    sw.target = sw.test
    t0 = time.time()
    try:
        msgs = EV._say(api, cid, step, text)  # noqa: SLF001
    finally:
        sw.target = sw.setup
    after = EV.flatten(api.get(f"/v1/cases/{cid}"))
    q = EV._last_question(msgs)  # noqa: SLF001
    diff = {k: after.get(k) for k in {*before, *after} if before.get(k) != after.get(k)}
    return diff, (q or {}).get("slot"), time.time() - t0, after


def repeat(api, sw, var, step, slot, word):
    cid, _ = EV.position(api, CANON[var], step, slot)
    times, got, nxt = [], {}, slot
    for _ in range(3):
        diff, nxt, sec, _ = _say(api, sw, cid, step, word)
        got.update(diff)
        times.append(sec)
        if nxt != slot:
            break
    stored = {k: v for k, v in got.items() if isinstance(v, str) and any(w in v for w in (word, word.rstrip("요")) if len(w) > 1)}
    other = {k: v for k, v in got.items() if v not in _BLANK}
    return {"ok": nxt != slot and not stored and not other, "turns": len(times), "next": nxt, "diff": got, "sec": times}


def talk(api, sw, _name, var, step, slot, says, want, nxt_want):
    cid, _ = EV.position(api, CANON[var], step, slot)
    start = EV.flatten(api.get(f"/v1/cases/{cid}"))
    steps, nxt, after = [], slot, start
    for s in says:
        diff, nxt, sec, after = _say(api, sw, cid, step, s)
        steps.append({"said": s, "diff": diff, "next": nxt, "sec": sec})
    bad = {k: (v, after.get(k)) for k, v in want.items() if after.get(k) != (start.get(k) if v is None else v)}
    if nxt_want and ((nxt == nxt_want[1:]) if nxt_want.startswith("-") else (nxt != nxt_want)):
        bad["다음 질문"] = (nxt_want, nxt)
    return {"ok": not bad, "bad": bad, "steps": steps, "sec": [x["sec"] for x in steps]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--part", default="all", choices=["all", "repeat", "dialogue"])
    ap.add_argument("--json", default="")
    ap.add_argument("--manifest", default=str(ROOT / "models/ax4/model-manifest.json"))
    a = ap.parse_args()
    from app.inference.mock import MockInferenceAdapter  # noqa: PLC0415
    mock = MockInferenceAdapter()
    test = mock
    if not a.no_llm:
        from app.inference.llm import LlamaAdapter  # noqa: PLC0415
        test = LlamaAdapter(Path(a.manifest))
        st = test.status()
        if not st.available:
            sys.exit(f"AI 모델을 쓸 수 없습니다: {st}")
        from app.inference import llm as K  # noqa: PLC0415
        _chat0 = K._chat  # noqa: SLF001

        def counted(*args, **kw):
            CALLS[0] += 1
            return _chat0(*args, **kw)
        K._chat = counted  # noqa: SLF001
    sw = EV.Switch(mock, test)
    path = Path(a.json) if a.json else None
    res = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}
    jobs = []
    if a.part != "dialogue":
        jobs += [(f"되풀이 {v}:{s}:{k} ‘{w}’", lambda api, v=v, s=s, k=k, w=w: repeat(api, sw, v, s, k, w)) for w in MUTTER for v, s, k in SLOTS]
    if a.part != "repeat":
        jobs += [(f"대화 {t[0]}", lambda api, t=t: talk(api, sw, *t)) for t in TALKS]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        api = EV.make(sw, Path(tmp), "wide")
        for name, job in jobs:
            if name in res:
                continue
            CALLS[0] = 0
            try:
                res[name] = job(api)
            except Exception as e:  # noqa: BLE001 — 한 사례의 오류로 나머지를 잃지 않는다
                sw.target = sw.setup
                res[name] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:300], "sec": []}
            res[name]["calls"] = CALLS[0]
            if path:
                path.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
            if not res[name]["ok"]:
                print("틀림", name, json.dumps({k: v for k, v in res[name].items() if k not in ("ok", "sec")}, ensure_ascii=False)[:600], flush=True)
    for head, mark in (("되풀이", "‘음’"), ("되풀이(참고: 뜻이 없는 문장)", "‘그게"), ("대화", "대화 ")):
        rs = [r for n, r in res.items() if mark in n]
        if rs:
            sec = sorted(x for r in rs for x in r["sec"])
            print(f"{head}: 바르게 {sum(r['ok'] for r in rs)}/{len(rs)}, AI 호출 {sum(r.get('calls', 0) for r in rs)}회, 응답 중앙값 {sec[len(sec) // 2]:.1f}초·상위 5% {sec[int(len(sec) * .95)]:.1f}초·최대 {sec[-1]:.1f}초")
    return 0


if __name__ == "__main__":
    sys.exit(main())
