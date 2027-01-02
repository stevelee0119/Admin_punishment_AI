"""자료 업데이트 파일(.daup) 만들기·서명 (PRD §13.2). 발행 담당 PC에서 실행한다.

서버를 쓸 수 없는 PC에 파일로 나눠 줄 때 쓴다. 서버에 올릴 것은 scripts/publish_update.py가 만든다.
사용: 자료 전체 묶음(법령·참고자료·판례·해석)
        python3 -I scripts/sign_update.py --bundle --key D:/secure/da-update-2027.key --key-id prod-2027 --out 자료-2027.110.1.daup
      자료 하나(package.json·articles.json(·attachments.json)이 있는 폴더)
        python3 -I scripts/sign_update.py --pkg packages/content/dev-package --key … --key-id prod-2027 --out content-2027-01.daup
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # -I로 실행해도 옆의 모듈을 찾게
import content_bundle as CB  # noqa: E402
from signing import load_private  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--pkg", type=Path)
    what.add_argument("--bundle", action="store_true")
    ap.add_argument("--key", required=True, type=Path)
    ap.add_argument("--key-id", required=True)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--min-app-version", default="0.1.0", help="--pkg일 때만(묶음은 bundle.json의 값을 씀)")
    a = ap.parse_args()
    if a.out.exists():
        print("출력 파일이 이미 있습니다.", file=sys.stderr)
        return 2
    if a.bundle:
        data, name = CB.signed(CB.CONTENT, load_private(a.key), a.key_id), f"자료 묶음 {CB.read_info(CB.CONTENT)['version']}"
    else:
        files = {n: (a.pkg / n).read_bytes() for n in CB.PART_FILES if (a.pkg / n).exists()}
        if "package.json" not in files or "articles.json" not in files:
            print("package.json·articles.json이 필요합니다.", file=sys.stderr)
            return 2
        pkg = json.loads(files["package.json"])
        m = {"package_id": pkg["package_id"], "type": "content", "version": pkg["version"], "min_app_version": a.min_app_version}
        data, name = CB.package(files, m, load_private(a.key), a.key_id), f"{pkg['package_id']} {pkg['version']}"
    a.out.write_bytes(data)
    print(f"{a.out} ({name}) 서명 완료")
    return 0


if __name__ == "__main__":
    for _s in (sys.stdout, sys.stderr):  # Windows 콘솔(cp1252 등)에서도 한글을 낸다
        _s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
