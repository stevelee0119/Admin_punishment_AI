"""독립 작성자가 쓴 '이미 입력한 값 고치기·답과 함께 고치기' 세트를 잰다(2027-01-01). 형식은 tests/eval/updates_dev.json.

판정: 바르게 / 일부(고칠 것 가운데 일부만, 틀린 것은 없음) / 잘못(틀린 값이나 바꾸면 안 되는 칸이 바뀜) / 답 놓침 / 안 됨 / 되물음(모호한 말 D에서는 바르게)
  backend/.venv/bin/python -I scripts/eval_updates_set.py tests/eval/updates_dev.json --no-llm [--shard 0/4] [--json 파일]
파일 이름에 holdout이 있으면 문장·응답·값을 내지 않고 판정만 낸다.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
_sp = importlib.util.spec_from_file_location("eval_dialogue", ROOT / "scripts" / "eval_dialogue.py")
EV = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(EV)
CANON = json.loads((ROOT / "tests/eval/dialogue_canon.json").read_text(encoding="utf-8"))["variants"]["base"]

AT = {"s5": (5, "directions"), "s5b": (5, "notice_special"), "s7": (7, "final"), "s8": (8, "delivery"), "s9": (9, "order_date")}
PATH = {"unit": "subject/unit", "rank": "subject/rank", "name": "subject/name", "position": "subject/position", "service_number": "subject/service_number",
        "act_date": "act1/date_exact", "act_time": "act1/time_text", "act_place": "act1/location", "committee": "case/committee_name",
        "authority": "case/authority_title", "referral_date": "case/referral_date", "hearing_at": "case/hearing_datetime", "hearing_place": "case/hearing_place",
        "directions": "case/hearing_directions", "notice_at": "case/notice_received_at", "attend_at": "case/attend_received_at", "held_at": "case/hearing_held_at",
        "decision": "case/decision_disposition", "action_date": "case/action_date", "disposition_date": "case/disposition_date", "delivered_at": "case/delivered_at",
        "order_to": "case/recipient_order", "edu_date": "case/edu_planned_date", "order_date": "case/order_date"}
FOLLOW = {"act_place": {"act1/content", "act1/title"}, "act_time": {"act1/content", "act1/title"}, "act_date": {"act1/content", "act1/title"},
          "decision": {"case/decision_period", "case/final_disposition", "case/final_period"},
          "rank": {"subject/rank_at_act"}, "unit": {"subject/unit_at_act"}, "position": {"subject/position_at_act"}}


def judge(c: dict, before: dict, after: dict, learned: dict, asked: bool) -> str:
    diff = {k for k in {*before, *after} if before.get(k) != after.get(k) and not k.endswith(("/polished", "/polished_from"))}
    want = {PATH[k]: v for k, v in c["change"].items()}
    ok = set(want) | set(learned) | {"case/allegation_change"} | {p for k in c["change"] for p in FOLLOW.get(k, ())}
    hit = [p for p, v in want.items() if str(after.get(p)) == v or (p == "subject/rank" and str(after.get(p)) in v)]
    wrong = [p for p in diff if p not in ok] + [p for p in want if p in diff and p not in hit]
    if wrong:
        return "잘못"
    if c.get("ask"):
        return "바르게" if asked or not (diff - set(learned)) else "잘못"
    got = {k: str(after.get(k)) for k in learned if k not in want and before.get(k) != after.get(k)}
    follow = {p for k in c["change"] for p in FOLLOW.get(k, ())}
    if any(v in g or "변경" in g or "수정" in g or "정정" in g for k, g in got.items() if k not in follow for v in want.values()):
        return "잘못"  # 고치는 말까지 지금 질문의 칸에 들어감
    if c.get("answer") and not got:  # 답의 값은 담당자가 달리 말할 수 있어 '들어갔는지'만 본다
        return "답 놓침" if len(hit) == len(want) else "안 됨"
    if len(hit) == len(want):
        return "바르게"
    return "되물음" if asked else ("일부" if hit else "안 됨")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--json", default="")
    ap.add_argument("--manifest", default=str(ROOT / "models/ax4/model-manifest.json"))
    a = ap.parse_args()
    hidden = "holdout" in Path(a.file).name
    from app.inference.mock import MockInferenceAdapter  # noqa: PLC0415
    mock = test = MockInferenceAdapter()
    if not a.no_llm:
        from app.inference.llm import LlamaAdapter  # noqa: PLC0415
        test = LlamaAdapter(Path(a.manifest))
        if not test.status().available:
            sys.exit("AI 모델을 쓸 수 없습니다")
    sw = EV.Switch(mock, test)
    i, n = map(int, a.shard.split("/"))
    cases = json.loads(Path(a.file).read_text(encoding="utf-8"))["cases"][i::n]
    res: dict = {}
    learn: dict = {}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        api = EV.make(sw, Path(tmp), "wide")
        for c in cases:
            step, slot = AT[c["slot"]]
            if slot not in learn:  # 이 질문의 정상 답이 바꾸는 칸
                cid, _ = EV.position(api, CANON, step, slot)
                b = EV.flatten(api.get(f"/v1/cases/{cid}"))
                EV._say(api, cid, step, CANON["steps"][str(step)][slot])  # noqa: SLF001
                x = EV.flatten(api.get(f"/v1/cases/{cid}"))
                learn[slot] = {k: v for k, v in x.items() if b.get(k) != v}
            cid, _ = EV.position(api, CANON, step, slot)
            b = EV.flatten(api.get(f"/v1/cases/{cid}"))
            sw.target = sw.test
            try:
                msgs = EV._say(api, cid, step, c["text"])  # noqa: SLF001
            finally:
                sw.target = sw.setup
            x = EV.flatten(api.get(f"/v1/cases/{cid}"))
            asked = any(m["type"] == "question" and m["payload"].get("slot") == "amend" for m in msgs)
            v = judge(c, b, x, learn[slot], asked)
            res[c["id"]] = {"v": v, "type": c["type"], "slot": c["slot"]}
            if not hidden:
                res[c["id"]] |= {"text": c["text"], "want": c["change"], "diff": {k: x.get(k) for k in x if x.get(k) != b.get(k)},
                                 "msg": " / ".join(str(m["payload"].get("text"))[:130] for m in msgs if m["role"] == "assistant")[:330]}
            if a.json:
                Path(a.json).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(Counter(r["v"] for r in res.values()), {t: dict(Counter(r["v"] for r in res.values() if r["type"] == t)) for t in "ABCD"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
