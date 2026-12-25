"""v8 실측 결과 표를 사례별 판정 파일에서 다시 계산한다(문장 없음 — id·유형·단계·판정·턴 시간만).

사용: python -I docs/eval/2026-12-25-v8-실측/tables.py [판정 폴더(기본: 이 폴더의 판정/)]
판정 파일: <판>.<방식>.<세트>.json = [{"id","dim","step","result","secs"}...]
  판: r1207(12. 7. 릴리스) · current(현재 제품) · current2(현재 제품 2회차) · v8(현재 + v8 4장 전부) · v8part(1차 구현, 4장 요소 일부)
  result: ok(바르게) | wrong(잘못 저장) | missed(놓침) | setup_error·server_error(잴 수 없음)
"""
from __future__ import annotations

import json
import math
import statistics
import sys
from collections import Counter
from pathlib import Path

DIMS = [("N", "정형 응답"), ("H", "가정형 질문"), ("Q", "질문"), ("V", "구어체·비격식체"), ("C", "보류·비응답"), ("P", "부분 응답"),
        ("U", "미상 응답"), ("T", "오기·특수 표기"), ("M", "복수 정보"), ("O", "대상 외 항목"), ("R", "정정")]
AI_SECS = 1.0  # 턴 시간이 이보다 길면 AI를 부른 턴으로 센다(규칙만 턴은 0.1초 안팎)


def load(p: Path) -> dict[str, dict]:
    return {r["id"]: r for r in json.loads(p.read_text(encoding="utf-8"))}


def summary(rows: dict[str, dict]) -> str:
    c = Counter(r["result"] for r in rows.values())
    bad = sum(v for k, v in c.items() if k not in ("ok", "wrong", "missed"))
    n = len(rows) - bad
    ai = [r["secs"] for r in rows.values() if r.get("secs", 0) >= AI_SECS]
    med = statistics.median([r.get("secs", 0) for r in rows.values()]) if rows else 0
    return (f"바르게 {c['ok']} ({c['ok'] / n * 100:.1f}%) · 잘못 저장 {c['wrong']} · 놓침 {c['missed']} · 잴 수 없음 {bad} · "
            f"AI를 부른 턴 {len(ai)} · 턴 시간 중앙값 {med:.1f}초")


def sign_p(better: int, worse: int) -> float:
    """양측 부호 검정(바뀐 사례가 반반일 때 이만큼 치우칠 확률)."""
    n, k = better + worse, max(better, worse)
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n)


def paired(a: dict[str, dict], b: dict[str, dict]) -> str:
    ids = [i for i in a if i in b and a[i]["result"] in ("ok", "wrong", "missed") and b[i]["result"] in ("ok", "wrong", "missed")]
    better = [i for i in ids if a[i]["result"] != "ok" and b[i]["result"] == "ok"]
    worse = [i for i in ids if a[i]["result"] == "ok" and b[i]["result"] != "ok"]
    moves = Counter((a[i]["result"], b[i]["result"]) for i in ids if a[i]["result"] != b[i]["result"])
    oka, okb = sum(a[i]["result"] == "ok" for i in ids), sum(b[i]["result"] == "ok" for i in ids)
    wa, wb = sum(a[i]["result"] == "wrong" for i in ids), sum(b[i]["result"] == "wrong" for i in ids)
    return (f"함께 잰 {len(ids)}건: 바르게 {oka} → {okb} ({(okb - oka) / len(ids) * 100:+.1f}%p), 잘못 저장 {wa} → {wb}, "
            f"좋아짐 {len(better)} · 나빠짐 {len(worse)} (부호 검정 p={sign_p(len(better), len(worse)):.3f}), 옮겨 간 꼴 {dict(moves)}")


def by_dim(tabs: dict[str, dict[str, dict]]) -> None:
    names = list(tabs)
    print("| 유형 | 건수 | " + " | ".join(names) + " |")
    print("|---|---|" + "---|" * len(names))
    first = tabs[names[0]]
    for d, label in DIMS:
        ids = [i for i, r in first.items() if r["dim"] == d]
        cells = [str(sum(tabs[n].get(i, {}).get("result") == "ok" for i in ids)) for n in names]
        print(f"| {label} | {len(ids)} | " + " | ".join(cells) + " |")


def main() -> None:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "판정"
    files = sorted(root.glob("*.json"))
    tabs = {p.stem: load(p) for p in files}
    for name, rows in tabs.items():
        print(f"{name}: {summary(rows)}")
    sets = sorted({n.split(".", 2)[2] for n in tabs})
    for s in sets:
        print(f"\n## 세트 {s}")
        for mode in ("rules", "ai"):
            get = lambda who: tabs.get(f"{who}.{mode}.{s}")  # noqa: E731
            r, c, v = get("r1207"), get("current"), get("v8")
            if r and c:
                print(f"[{mode}] 12. 7. → 현재: {paired(r, c)}")
            if c and v:
                print(f"[{mode}] 현재 → 현재+v8: {paired(c, v)}")
            if r and v:
                print(f"[{mode}] 12. 7. → 현재+v8: {paired(r, v)}")
            vp = get("v8part")
            if c and vp:
                print(f"[{mode}] 현재 → 현재+v8(1차 구현, 4장 요소 일부): {paired(c, vp)}")
            if vp and v:
                print(f"[{mode}] 1차 구현 → 4장 전부: {paired(vp, v)}")
            c2 = get("current2")
            if c and c2:
                print(f"[{mode}] 현재(1회차) → 현재(2회차, 같은 코드): {paired(c, c2)}")
            have = {k: t for k, t in (("12. 7.", r), ("현재", c), ("현재+v8", v)) if t}
            if len(have) >= 2:
                print(f"\n유형별 바르게 건수 [{mode}]")
                by_dim(have)
                print()


if __name__ == "__main__":
    main()
