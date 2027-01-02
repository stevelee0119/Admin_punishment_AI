"""대화 평가 세트 묶음을 한 번에 재고, 두 측정을 사례별로 견준다(Windows 실측용 — 사용자 결정 2026-12-31: 채택 판정은 Windows 수치로).

한 세트씩 차례로 돌리고 끝난 세트는 표시해 두어, 중간에 끊겨도 같은 명령으로 이어 달린다(2026-12-09 평가 진행 방법).
봉인 세트는 사례별 판정(id → 결과)과 합계만 남긴다 — 문장·응답은 저장하지 않는다.

쓰는 법 (저장소 폴더에서, Windows는 backend\\.venv\\Scripts\\python)
  python -I scripts/measure_suite.py run --tag base --out <결과 폴더>                      # 현행(실제 A.X)
  python -I scripts/measure_suite.py run --tag cand --out <결과 폴더> --env DA_FIX_AI=1    # 후보(스위치를 켜고)
  python -I scripts/measure_suite.py run --tag rules --out <결과 폴더> --no-llm            # 규칙만
  python -I scripts/measure_suite.py compare --out <결과 폴더> base cand                   # 사례별 좋아짐·나빠짐
옵션: --sets dev|holdout|all(기본 all), --only <세트 이름,…>
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEV = ["dialogue_dev", "dialogue_dev2", "dialogue_dev2_g", "dialogue_dev2_w", "fields8_dev", "dialogue_q_dev"]
HOLDOUT = ["dialogue_holdout", "dialogue_holdout2", "dialogue_holdout2_g", "dialogue_holdout_v8", "fields8_holdout", "dialogue_q_holdout"]
GOOD = "ok"


def _sets(which: str, only: str) -> list[str]:
    names = {"dev": DEV, "holdout": HOLDOUT, "all": DEV + HOLDOUT}[which]
    pick = set(filter(None, only.split(",")))
    return [n for n in names if not pick or n in pick]


def run(a) -> int:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    for kv in a.env or []:
        k, _, v = kv.partition("=")
        env[k] = v
    meta = {"tag": a.tag, "env": a.env or [], "no_llm": a.no_llm, "platform": sys.platform, "python": sys.version.split()[0],
            "commit": subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()}
    (out / f"{a.tag}.meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    failed = 0
    for name in _sets(a.sets, a.only):
        done = out / f"{a.tag}.{name}.done"
        if done.exists():
            print(f"= {name}: 이미 끝남")
            continue
        cmd = [sys.executable, "-I", str(ROOT / "scripts" / "eval_dialogue.py"), "--cases", str(ROOT / "tests" / "eval" / f"{name}.json"),
               "--interpret", "wide", "--quiet", "--save-baseline", str(out / f"{a.tag}.{name}.verdicts.json")]
        if a.no_llm:
            cmd.append("--no-llm")
        if name in DEV:  # 개발 세트만 사례별 까닭을 남긴다(봉인 세트는 판정만)
            cmd += ["--json", str(out / f"{a.tag}.{name}.json")]
        t0 = time.time()
        with open(out / f"{a.tag}.{name}.log", "w", encoding="utf-8") as log:
            rc = subprocess.run(cmd, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT).returncode
        tail = (out / f"{a.tag}.{name}.log").read_text(encoding="utf-8", errors="replace").splitlines()[-3:]
        print(f"- {name}: {time.time() - t0:.0f}초 (종료 {rc})")
        for ln in tail:
            print("   ", ln)
        if rc not in (0, 1):  # 1은 기준선보다 나빠진 사례가 있을 때의 종료 코드(여기서는 쓰지 않음)
            failed += 1
            continue
        done.write_text(str(rc), encoding="utf-8")
    return 1 if failed else 0


def _verdicts(out: Path, tag: str, name: str) -> dict[str, str] | None:
    p = out / f"{tag}.{name}.verdicts.json"
    if not p.exists():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    return d.get("verdicts", d) if isinstance(d, dict) else None


def _count(v: dict[str, str]) -> str:
    c = {"ok": 0, "wrong": 0, "missed": 0}
    for r in v.values():
        c[r] = c.get(r, 0) + 1
    rest = sum(n for k, n in c.items() if k not in ("ok", "wrong", "missed"))
    return f"{c['ok']}·{c['wrong']}·{c['missed']}" + (f"(+기타 {rest})" if rest else "")


def _secs(out: Path, tag: str, name: str) -> str:
    p = out / f"{tag}.{name}.log"
    if not p.exists():
        return ""
    m = re.search(r"응답 시간: (.+)", p.read_text(encoding="utf-8", errors="replace"))
    return m.group(1).strip() if m else ""


def compare(a) -> int:
    out = Path(a.out)
    base, cand = a.tags
    print(f"| 세트 | {base} (바르게·잘못 저장·놓침) | {cand} | 좋아짐 | 나빠짐 | 응답 시간({cand}) |")
    print("|---|---|---|---|---|---|")
    tot = {"b": {}, "c": {}}
    worse_all: list[str] = []
    for group, names in (("개발", DEV), ("봉인", HOLDOUT)):
        gb: dict[str, str] = {}
        gc: dict[str, str] = {}
        for name in names:
            vb, vc = _verdicts(out, base, name), _verdicts(out, cand, name)
            if vb is None or vc is None:
                continue
            ids = sorted(set(vb) & set(vc))
            better = [i for i in ids if vb[i] != GOOD and vc[i] == GOOD]
            worse = [i for i in ids if vb[i] == GOOD and vc[i] != GOOD] + [i for i in ids if vb[i] == "missed" and vc[i] == "wrong"]
            worse_all += [f"{name}:{i}" for i in worse]
            print(f"| {name} | {_count(vb)} | {_count(vc)} | {len(better)} | {len(worse)} | {_secs(out, cand, name)} |")
            gb.update({f"{name}:{i}": vb[i] for i in ids})
            gc.update({f"{name}:{i}": vc[i] for i in ids})
        if gb:
            better = sum(1 for i in gb if gb[i] != GOOD and gc[i] == GOOD)
            worse = sum(1 for i in gb if (gb[i] == GOOD and gc[i] != GOOD) or (gb[i] == "missed" and gc[i] == "wrong"))
            print(f"| **{group} 합계 {len(gb)}건** | {_count(gb)} | {_count(gc)} | {better} | {worse} | |")
        tot["b"].update(gb)
        tot["c"].update(gc)
    if worse_all:
        print("\n나빠진 사례(id만): " + ", ".join(worse_all))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="mode", required=True)
    r = sub.add_parser("run")
    r.add_argument("--tag", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--sets", default="all", choices=["dev", "holdout", "all"])
    r.add_argument("--only", default="")
    r.add_argument("--env", action="append", help="켜고 잴 스위치(KEY=VALUE), 여러 번 줄 수 있다")
    r.add_argument("--no-llm", action="store_true")
    c = sub.add_parser("compare")
    c.add_argument("--out", required=True)
    c.add_argument("tags", nargs=2)
    a = ap.parse_args()
    return run(a) if a.mode == "run" else compare(a)


if __name__ == "__main__":
    raise SystemExit(main())
