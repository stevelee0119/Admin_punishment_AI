"""자료 묶음의 번호 올리기·검사. 법령·참고자료·판례·해석(packages/content)을 고친 뒤 실행하고 함께 커밋한다.

쓰는 법:
  python -I scripts/bump_content.py                 내용이 바뀌었으면 오늘 날짜로 번호를 올려 bundle.json에 적는다
  python -I scripts/bump_content.py --min-app 0.1.540   이 자료에 필요한 프로그램 버전도 바꾼다
  python -I scripts/bump_content.py --check         내용과 bundle.json이 맞는지만 본다(CI). 다르면 종료 코드 1
"""
from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I로 실행해도 옆의 모듈을 찾게
import content_bundle as CB  # noqa: E402


def next_version(now: str, today: date) -> str:
    """오늘 번호(YYYY.MMDD.n). 이미 오늘이거나 더 뒤 날짜의 번호면 끝자리만 올린다."""
    cur = tuple(int(x) for x in now.split(".")) if now else (0, 0, 0)
    first = (today.year, today.month * 100 + today.day, 1)
    return ".".join(map(str, first if first > cur else (*cur[:2], cur[2] + 1)))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--root", type=Path, default=CB.CONTENT)
    ap.add_argument("--date", type=date.fromisoformat, default=date.today())
    ap.add_argument("--min-app")
    a = ap.parse_args()
    info = CB.read_info(a.root)
    same = info.get("sha256") == CB.digest(a.root) and info.get("packages") == CB.packages(a.root)
    if a.check:
        if not same:
            print("자료가 바뀌었는데 번호를 올리지 않았습니다. python -I scripts/bump_content.py를 실행하고 bundle.json을 함께 커밋해 주세요.", file=sys.stderr)
        return 0 if same else 1
    min_app = a.min_app or info.get("min_app_version", "0.1.0")
    if same and min_app == info["min_app_version"]:
        print(f"바뀐 자료가 없습니다({info['version']}).")
        return 0
    version = next_version(info.get("version", ""), a.date)
    CB.write_info(a.root, version, min_app)
    print(f"자료 번호 {info.get('version', '없음')} → {version}")
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):  # Windows 콘솔(cp1252 등)에서도 한글을 낸다
        _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
