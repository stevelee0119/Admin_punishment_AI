"""두 브랜치를 합친 코드의 골든 기록을 통합 전 두 기록과 사례마다 대조한다(2027-01-02 통합 계획 Task 0).

쓰는 법: python -I scripts/merge_check.py <PR#3 기록> <PR#4 기록> <합친 코드의 기록...> [--show N] [--list 갈래]

갈래
- 그대로      : 두 쪽이 같았고 합친 것도 같다
- PR #3 동작  : 두 쪽이 달랐고 합친 것은 PR #3과 같다
- PR #4 동작  : 두 쪽이 달랐고 합친 것은 PR #4와 같다
- 섞임        : 사례 안의 칸·메시지마다 보면 모두 어느 한쪽과 같다(두 쪽의 변경이 한 사례에 함께 들어간 것)
- 둘 다 아님  : 어느 쪽에도 없는 값·메시지가 있다(까닭을 밝혀야 한다)
- 퇴보 의심   : 두 쪽이 같았는데 합친 것이 다르다. 1건이라도 있으면 종료 코드 1

봉인 사례는 문장·응답을 남기지 않으므로 번호와 달라진 칸 이름만 낸다.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

NAMES = ("그대로", "PR #3 동작", "PR #4 동작", "섞임", "둘 다 아님", "퇴보 의심")


def load(paths: list[Path]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for p in paths:
        for ln in p.read_text("utf-8").splitlines():
            r = json.loads(ln)
            out[r["id"]] = r
    return out


def _body(r: dict) -> dict:
    return r.get("row") or r.get("sealed") or {}


def leaves(o, path: str = "") -> set[tuple[str, str]]:
    """견줄 조각: 칸은 (경로, 값), 메시지는 순서와 상관없이 하나가 한 조각."""
    if isinstance(o, dict):
        if path.endswith("msgs[]") or ("kind" in o and "payload" in o) or ("type" in o and "payload" in o):
            return {("msg", json.dumps(o, ensure_ascii=False, sort_keys=True))}
        return set().union(*(leaves(v, f"{path}/{k}") for k, v in o.items())) if o else {(path, "{}")}
    if isinstance(o, list):
        return set().union(*(leaves(v, f"{path}[]") for v in o)) if o else {(path, "[]")}
    return {(path, json.dumps(o, ensure_ascii=False))}


def verdict(a: dict, b: dict, c: dict) -> str:
    da, db, dc = a["digest"], b["digest"], c["digest"]
    if da == db:
        return "그대로" if dc == da else "퇴보 의심"
    if dc == da:
        return "PR #3 동작"
    if dc == db:
        return "PR #4 동작"
    return "둘 다 아님" if leaves(_body(c)) - leaves(_body(a)) - leaves(_body(b)) else "섞임"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pr3", type=Path)
    ap.add_argument("pr4", type=Path)
    ap.add_argument("merged", type=Path, nargs="+")
    ap.add_argument("--show", type=int, default=15, help="갈래마다 보일 사례 번호 수")
    ap.add_argument("--list", default="", help="이 갈래의 사례 번호를 모두 낸다")
    a = ap.parse_args()
    g3, g4, g = load([a.pr3]), load([a.pr4]), load(a.merged)
    got: dict[str, list[str]] = defaultdict(list)
    missing = [k for k in g3 if k in g4 and k not in g]
    for k, c in g.items():
        if k in g3 and k in g4:
            got[verdict(g3[k], g4[k], c)].append(k)
    print(f"대조 {sum(map(len, got.values()))}건 · 합친 기록에 없음 {len(missing)}건 · 두 기록에 없는 새 사례 {sum(k not in g3 or k not in g4 for k in g)}건")
    for n in NAMES:
        ids = got[n]
        by = Counter(k.split(":")[0] for k in ids)
        print(f"{n}: {len(ids)}" + (f"  {dict(by)}" if ids and n != "그대로" else ""))
        if n in ("둘 다 아님", "퇴보 의심") or n == a.list:
            print("  " + " ".join(ids if n == a.list else ids[:a.show]))
    return 1 if got["퇴보 의심"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
