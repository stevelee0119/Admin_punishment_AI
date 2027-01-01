"""정상 답만으로 1~10단계를 끝까지 진행할 때, 실제 AI를 켠 결과가 AI 없이 진행한 결과와 같은지 본다(2027-01-01).

다른 평가 도구는 평가할 한 문장 앞까지를 AI 없이 진행한다 — AI가 평범한 답을 다른 항목 고치기로 읽어 앞 값을 덮어써도 보이지 않는다.
AI가 문장을 다듬는 칸(polished)은 견주지 않고, AI가 행위 말에서 더 읽은 세부 요소(부위·수단 등)는 '더 읽음'으로 따로 센다. 다른 칸이 있으면 종료 코드 1.
의무 조항·건명은 번호가 아니라 이름으로 답한다(추천 순서는 AI가 정하므로 '1번'이 같은 조항이 아니다).
  backend/.venv/bin/python -I scripts/eval_canon.py [--manifest 파일] [--only base,officer]
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
_sp = importlib.util.spec_from_file_location("eval_dialogue", ROOT / "scripts" / "eval_dialogue.py")
EV = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(EV)
SKIP = re.compile(r"/(?:polished|polished_from|sentence_from|kind_ai|kind_ai_from|linked_act_ids)$")


# 정상 답 파일의 '해당돼요.'는 예전 질문('해당되나요?')의 답이다. 지금 질문은 언제 요청했는지를 묻는다(2026-12-13).
ANSWERS = {"legality": "2026년 12월 15일에 요청했어요."}


class Screen(EV.Api):
    """화면(useDialogue)처럼 '추천하고 있어요'·'묶고 있어요' 알림을 받으면 이어서 요청한다('정리하고 있어요'는 EV._say가 한다)."""

    def post(self, p, b=None, mutate=True):
        out = super().post(p, b, mutate)
        if p.endswith(("/dialogue/start", "/dialogue/messages", "/recommend", "/polish")):
            for m in [m for m in out if isinstance(m, dict)]:
                for job in ("recommend", "group"):
                    if (m.get("payload") or {}).get(job) == "pending":
                        out = out + self.post(f"{p.split('/dialogue/')[0].split('/messages/')[0]}/messages/{m['id']}/{job}", {})
        return out


def answers(canon: dict, plain: dict | None) -> dict:
    steps = {k: {**v, **{x: y for x, y in ANSWERS.items() if x in v}} for k, v in canon["steps"].items()}
    if plain:
        name, duty = plain.get("act1/charge_category"), re.search(r"제\d+조", plain.get("act1/duty_basis") or "")
        steps["2"] = {**steps["2"], **({"charge": name} if name else {}), **({"duty": f"{duty.group()}로 해 주세요."} if duty else {})}
    return {**canon, "steps": steps}


def run(api, canon: dict) -> tuple[dict, str]:
    last = max(int(k) for k in canon["steps"])
    before = {c["id"] for c in _cases(api)}
    try:
        EV.position(api, canon, last, "__end__")
        end = ""
    except (LookupError, RuntimeError) as e:  # '__end__'는 없는 질문이라 마지막 단계까지 간 뒤 늘 여기로 온다
        end = str(e)
    cid = next(c["id"] for c in _cases(api) if c["id"] not in before)
    return {k: v for k, v in EV.flatten(api.get(f"/v1/cases/{cid}")).items() if not SKIP.search(k)}, end


def _cases(api) -> list[dict]:
    r = api.get("/v1/cases")
    return r if isinstance(r, list) else r.get("items") or r.get("cases") or []


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", default=str(ROOT / "models/ax4/model-manifest.json"))
    ap.add_argument("--only", default="")
    a = ap.parse_args()
    from app.inference.llm import LlamaAdapter  # noqa: PLC0415
    from app.inference.mock import MockInferenceAdapter  # noqa: PLC0415
    mock, ai = MockInferenceAdapter(), LlamaAdapter(Path(a.manifest))
    if not ai.status().available:
        sys.exit("AI 모델을 쓸 수 없습니다")
    variants = json.loads((ROOT / "tests/eval/dialogue_canon.json").read_text(encoding="utf-8"))["variants"]
    pick = [v for v in variants if not a.only or v in a.only.split(",")]
    bad = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        sw = EV.Switch(mock, ai)
        api = EV.make(sw, Path(tmp), "wide")
        api.__class__ = Screen
        for v in pick:
            sw.target = mock
            plain, e1 = run(api, answers(variants[v], None))
            sw.target, t0 = ai, time.time()
            got, e2 = run(api, answers(variants[v], plain))
            diff = {k: (plain.get(k), got.get(k)) for k in sorted({*plain, *got}) if plain.get(k) != got.get(k)}
            more = {k: diff.pop(k)[1] for k in list(diff) if EV._DETAIL.match(k) and not plain.get(k)}
            bad += len(diff) + (e1 != e2)
            print(f"{v}: 칸 {len(plain)}개 중 다른 칸 {len(diff)}개, {time.time() - t0:.0f}초", "" if e1 == e2 else f"끝난 자리 다름: {e1} / {e2}", flush=True)
            if more:
                print("   AI가 행위 말에서 더 읽음:", more, flush=True)
            for k, (x, y) in diff.items():
                print(f"   {k}: AI 없음 {str(x)[:90]!r} → AI {str(y)[:90]!r}", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
