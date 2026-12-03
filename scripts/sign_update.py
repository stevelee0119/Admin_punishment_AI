"""자료 업데이트 패키지(.daup) 만들기·서명 (PRD §13.2). 발행 담당 PC에서 실행한다.

입력: package.json·articles.json(·attachments.json)이 있는 자료 패키지 폴더(예: packages/content/dev-package).
출력: manifest.json + manifest.sig(Ed25519) + files/… ZIP. 앱은 내장 공개키로 서명을 확인한다.
사용: python3 -I scripts/sign_update.py --pkg packages/content/dev-package --key D:/secure/da-update-2027.key --key-id prod-2027 --out content-2027-01.daup
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
import zipfile
from pathlib import Path

from cryptography.hazmat.primitives.serialization import load_pem_private_key

ALLOWED = ("package.json", "articles.json", "attachments.json")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pkg", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--key-id", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--min-app-version", default="0.1.0")
    a = ap.parse_args()
    pkg_dir = Path(a.pkg)
    files = {n: (pkg_dir / n).read_bytes() for n in ALLOWED if (pkg_dir / n).exists()}
    if "package.json" not in files or "articles.json" not in files:
        print("package.json·articles.json이 필요합니다.", file=sys.stderr)
        return 2
    pkg = json.loads(files["package.json"])
    m = {"package_id": pkg["package_id"], "type": "content", "version": pkg["version"], "min_app_version": a.min_app_version,
         "signing_key_id": a.key_id, "files": [{"name": n, "size": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in files.items()]}
    mb = json.dumps(m, ensure_ascii=False, sort_keys=True).encode("utf-8")
    key = load_pem_private_key(Path(a.key).read_bytes(), password=None)
    out = Path(a.out)
    if out.exists():
        print("출력 파일이 이미 있습니다.", file=sys.stderr)
        return 2
    with zipfile.ZipFile(out, "x", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", mb)
        zf.writestr("manifest.sig", base64.b64encode(key.sign(mb)))
        for n, d in files.items():
            zf.writestr("files/" + n, d)
    print(f"{out} ({pkg['package_id']} {pkg['version']}) 서명 완료")
    return 0


if __name__ == "__main__":
    sys.exit(main())
