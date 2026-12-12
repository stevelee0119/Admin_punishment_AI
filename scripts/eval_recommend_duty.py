"""⑤-b 실측(2026-12-12): 프로그램 경로(--mode program) 그대로에서, AI 건명 추천에 사용자가 고른(1번) 의무 조항 문장을 넘길 때.

저장소 코드는 바꾸지 않는다: recommend.charge_options가 받은 duty_text를 ai_charges의 duty_label로 넘기도록 실행 중에만 감싼다.
사용: DA_ROOT=<저장소> python -I eval_recommend_duty.py [eval_recommend.py 인자...]
"""
import os
import runpy
import sys
from pathlib import Path

ROOT = Path(os.environ.get("DA_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(ROOT / "backend"))
from app.dialogue import recommend as RC  # noqa: E402

_orig_options, _orig_ai = RC.charge_options, RC.ai_charges
_duty = {"text": None}


def charge_options(act, cls, duty_text, ai=None):
    _duty["text"] = duty_text
    try:
        return _orig_options(act, cls, duty_text, ai)
    finally:
        _duty["text"] = None


def ai_charges(act_text, cls, duty_label, ai):
    return _orig_ai(act_text, cls, duty_label or _duty["text"], ai)


RC.charge_options, RC.ai_charges = charge_options, ai_charges
sys.argv = [str(ROOT / "scripts/eval_recommend.py"), *sys.argv[1:]]
runpy.run_path(sys.argv[0], run_name="__main__")
