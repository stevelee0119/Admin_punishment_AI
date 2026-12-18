"""requirements.lock.txt의 각 패키지에 PyPI가 공개한 파일 확인값(sha256)을 붙인다(2026-12-17 점검 16번).

사용: python -I scripts/lock_hashes.py backend/requirements.lock.txt   (종속성을 올린 뒤 다시 실행. 패키지 이름·버전만 PyPI에 묻는다)
확인값이 있으면 pip이 자동으로 모든 파일을 대조하고(--require-hashes), 목록에 없는 패키지가 딸려 오면 설치를 멈춘다.
"""
import json
import re
import sys
import urllib.request
from pathlib import Path


def hashes(name: str, version: str) -> list[str]:
    with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/{version}/json", timeout=60) as r:
        return sorted({u["digests"]["sha256"] for u in json.load(r)["urls"] if not u["yanked"]})


for path in map(Path, sys.argv[1:]):
    out = []
    for line in path.read_text("utf-8").splitlines():
        m = re.match(r"([A-Za-z0-9_.-]+)==([^\s;\\]+)\s*(;[^\\]*)?", line)
        if m:
            found = hashes(m[1], m[2])
            if not found:
                raise SystemExit(f"{m[1]}=={m[2]}: 확인값 없음")
            out.append(" \\\n".join([f"{m[1]}=={m[2]}{(' ' + m[3].strip()) if m[3] else ''}", *(f"    --hash=sha256:{h}" for h in found)]))
        elif not line.lstrip().startswith("--hash"):
            out.append(line)
    path.write_text("\n".join(out) + "\n", "utf-8", newline="\n")
    print(path, sum("==" in x for x in out), "개")
