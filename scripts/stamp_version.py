"""빌드할 프로그램 버전을 적는다(2027-01-02 사용자 결정: 번호는 0.1.<빌드 번호>, 한 곳에서 관리).

쓰는 법: python -I scripts/stamp_version.py 0.1.530 [--root 저장소]
적는 곳: packages/content/app-version.json(백엔드·화면이 읽음), apps/desktop/package.json(설치 파일·Electron이 읽음).
저장소에는 개발용 0.1.0을 두고, CI가 빌드할 때만 바꾼다(커밋하지 않음).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("version")
    ap.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    a = ap.parse_args()
    if not re.fullmatch(r"\d+\.\d+\.\d+", a.version):
        print(f"버전은 0.1.530처럼 점으로 나눈 수 세 개여야 합니다: {a.version}", file=sys.stderr)
        return 2
    for rel in ("packages/content/app-version.json", "apps/desktop/package.json"):
        p = a.root / rel
        d = json.loads(p.read_text(encoding="utf-8"))
        d["version"] = a.version
        p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"버전 {a.version}")
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):  # Windows CI 콘솔(cp1252)에서도 한글을 낸다
        _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
