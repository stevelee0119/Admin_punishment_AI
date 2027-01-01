"""한 번에 여러 항목을 적은 말의 처리: 항목마다 제 칸에 들어갔는가(2027-01-01 사용자 지시).
  backend/.venv/bin/python -I scripts/eval_multi.py --no-llm [--shard 0/4] [--json 파일]"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
_sp = importlib.util.spec_from_file_location("eval_dialogue", ROOT / "scripts" / "eval_dialogue.py")
EV = importlib.util.module_from_spec(_sp)
_sp.loader.exec_module(EV)
CANON = json.loads((ROOT / "tests/eval/dialogue_canon.json").read_text(encoding="utf-8"))["variants"]["base"]
TEXT = ("case/hearing_directions", "case/notice_special", "case/remaining_procedures", "case/hearing_place", "case/committee_name", "subject/", "act1/location")


def fits(want: str, got) -> bool:
    return want[1:] in str(got) if want.startswith("*") else got == want


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true")
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--json", default="")
    ap.add_argument("--cases", default=str(ROOT / "tests/eval/multi_items_dev.json"))
    ap.add_argument("--manifest", default=str(ROOT / "models/ax4/model-manifest.json"))
    a = ap.parse_args()
    from app.inference.mock import MockInferenceAdapter  # noqa: PLC0415
    mock = test = MockInferenceAdapter()
    if not a.no_llm:
        from app.inference.llm import LlamaAdapter  # noqa: PLC0415
        test = LlamaAdapter(Path(a.manifest))
        if not test.status().available:
            sys.exit("AI 모델을 쓸 수 없습니다")
    sw = EV.Switch(mock, test)
    i, n = map(int, a.shard.split("/"))
    res, got_n, all_n = {}, 0, 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        api = EV.make(sw, Path(tmp), "wide")
        for c in json.loads(Path(a.cases).read_text(encoding="utf-8"))["cases"][i::n]:
            cid, _ = EV.position(api, CANON, c["step"], c["slot"])
            before = EV.flatten(api.get(f"/v1/cases/{cid}"))
            sw.target = sw.test
            try:
                msgs = EV._say(api, cid, c["step"], c["text"])  # noqa: SLF001
            finally:
                sw.target = sw.setup
            after = EV.flatten(api.get(f"/v1/cases/{cid}"))
            miss = {k: after.get(k) for k, v in c["expect"].items() if not fits(v, after.get(k))}
            stray = {k: after[k] for k in after if before.get(k) != after[k] and k not in c["expect"] and k.startswith(TEXT)}
            q = EV._last_question(msgs)  # noqa: SLF001
            got_n += len(c["expect"]) - len(miss)
            all_n += len(c["expect"])
            res[c["id"]] = {"ok": not miss and not stray, "form": c["form"], "slot": c["slot"], "miss": miss, "stray": stray, "next": (q or {}).get("slot")}
            if a.json:
                Path(a.json).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"바르게 {sum(r['ok'] for r in res.values())}/{len(res)} · 항목 {got_n}/{all_n}")
    for k, r in res.items():
        if not r["ok"]:
            print(k, r["slot"], r["form"], "빠짐", r["miss"], "딴 칸", r["stray"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
