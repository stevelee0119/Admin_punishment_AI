"""릴리스하려는 커밋이 원격 main에 들어 있는지 확인한다(2027-01-02 사용자 지시: 릴리스는 main에 병합한 커밋으로만).

쓰는 법: python -I scripts/check_release_source.py <커밋> [원격/브랜치, 기본 origin/main]
들어 있으면 0, 들어 있지 않거나 확인할 수 없으면 1. 사람이 릴리스를 요청하기 전에 미리 돌려 볼 수도 있다(먼저 git fetch origin main).
"""
from __future__ import annotations

import subprocess
import sys


def git(*a: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *a], capture_output=True, text=True, encoding="utf-8", errors="replace")


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    commit, base = sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "origin/main"
    for ref in (base, commit):
        if git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").returncode:
            print(f"릴리스를 멈춥니다: {ref}을(를) 찾을 수 없어 main에 병합했는지 확인하지 못했습니다.")
            return 1
    if git("merge-base", "--is-ancestor", commit, base).returncode:
        print(f"릴리스를 멈춥니다: 커밋 {commit[:12]}은(는) {base}에 병합되지 않았습니다. "
              "릴리스는 main에 병합한 커밋으로만 만듭니다(CLAUDE.md). PR을 main에 병합한 뒤 main에서 다시 요청해 주세요. "
              "게시하지 않는 시험 빌드는 release 없이 실행하면 됩니다.")
        return 1
    print(f"확인: 커밋 {commit[:12]}은(는) {base}에 들어 있습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
