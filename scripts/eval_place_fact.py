#!/usr/bin/env python3
"""행위 문장의 장소 이름과 '…한 사실'류 끝맺음 평가(규칙만, 2026-12-26).

  backend/.venv/Scripts/python -I scripts/eval_place_fact.py [--root 다른 작업본] [--cases 세트] [--show]
세트: tests/eval/place_fact_dev.json(개발) · place_fact_holdout.json(봉인 — 합계만, --show가 듣지 않는다).
장소: 엔진의 장소 읽기(_loc) 값이 기대와 같으면 바르게, 다르면 잘못, 값이 없으면 놓침(기대가 없음이면 값이 없어야 바르게).
끝맺음: style.past 결과가 기대와 같으면 바르게. 기대가 없음이면 '하였다'를 붙이거나 다른 서술어로 바꾸지 않아야 바르게.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]


def _same(a: str, b: str) -> bool:
    f = lambda x: re.sub(r"[\s.]", "", x).replace("했다", "하였다").replace("봤다", "보았다").replace("줬다", "주었다")  # noqa: E731
    return f(a) == f(b)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(HERE))
    ap.add_argument("--cases", default=str(HERE / "tests/eval/place_fact_dev.json"))
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--save", default="")
    a = ap.parse_args()
    sys.path.insert(0, str(Path(a.root) / "backend"))
    from app.dialogue import engine as E  # noqa: PLC0415
    from app.dialogue import style as ST  # noqa: PLC0415
    data = json.loads(Path(a.cases).read_text(encoding="utf-8"))
    show = a.show and data.get("split") != "holdout"
    tally: dict = collections.defaultdict(collections.Counter)
    out = {}
    for part in ("place", "fact"):
        for c in data[part]:
            if part == "place":
                got, want = E._loc(c["text"]), c["place"]  # noqa: SLF001
                res = "ok" if got == want else "missed" if got is None else "wrong"
            else:
                got, want = ST.past(c["text"]), c["expect"]
                if want is None:
                    res = "ok" if _same(got, c["text"]) or not re.search(r"다$", got) else "wrong"
                    if res == "wrong" and got.endswith(("없었다", "없다", "이다", "였다", "있었다", "있다")) and _same(got[:-3], c["text"][: len(got) - 3]):
                        res = "ok"  # 같은 서술어의 끝맺음만 바뀐 것('없음' → '없었다')
                else:
                    res = "ok" if _same(got, want) else "missed" if _same(got, c["text"]) else "wrong"
            tally[part][res] += 1
            tally[f"{part}/{c['kind']}"][res] += 1
            out[c["id"]] = res
            if show and res != "ok":
                print(f"{res} {c['id']} {c['text']} | 결과 {got!r} | 기대 {want!r}")
    for k in sorted(tally):
        t = tally[k]
        print(f"{k:20} 바르게 {t['ok']:3} · 잘못 {t['wrong']:3} · 놓침 {t['missed']:3}")
    if a.save:
        Path(a.save).write_text(json.dumps(out), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
