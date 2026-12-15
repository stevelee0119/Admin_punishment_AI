"""실험 C 세기(2026-12-16): eval_dialogue를 그대로 돌리며 평가 턴에서 재합침 갈림길을 탄 횟수를 판정과 함께 남긴다(개발 세트 전용)."""
import json, sys
from pathlib import Path
ROOT = Path(sys.argv[1])
sys.path.insert(0, str(ROOT / "scripts")); sys.path.insert(0, str(ROOT / "backend"))
import eval_dialogue as EV
from app.dialogue import engine as EN
out = Path(sys.argv[2]); argv = sys.argv[3:]
log, last = [], []
_say0, _judge0 = EV._say, EV.judge
def say(api, cid, step, text):
    n = len(EN.MIXLOG); r = _say0(api, cid, step, text); last[:] = EN.MIXLOG[n:]; return r
def judge(before, after, expect, text="", slot=""):
    res, why = _judge0(before, after, expect, text, slot)
    log.append({"text": text, "slot": slot, "result": res, "why": why, "mix": list(last)})
    return res, why
EV._say, EV.judge = say, judge
sys.argv = ["eval_dialogue.py", *argv]
rc = EV.main()
out.write_text(json.dumps(log, ensure_ascii=False, indent=0), encoding="utf-8")
sys.exit(rc)
