"""공개 별표·별지 서식 파일(HWP/PDF) 내려받기 + PDF 본문 추출.

입력: packages/content/dev-package/attachments.json (build_content_package.py 결과)
출력: packages/content/raw/forms/<doc_id>/<번호>.{hwp,pdf,txt}, packages/content/raw/forms/manifest.json

- law.go.kr의 /LSW/flDownload.do?flSeq=…&bylClsCd=… 형식으로 받는다.
- 파일 서명(HWP: OLE 복합문서, PDF: %PDF)을 확인하고 SHA-256을 기록한다. HTML 응답은 실패로 처리한다.
- HWP는 공식 원본 보관용이다. HWPX 템플릿 변환(한컴 한글에서 HWPX로 저장 + 자리표시자 삽입)은 허용된 Windows 환경에서 한다.

사용: python3 -I scripts/fetch_forms.py
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
ATT = ROOT / "packages/content/dev-package/attachments.json"
OUT = ROOT / "packages/content/raw/forms"
MAGIC = {"hwp": b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "pdf": b"%PDF"}


def lsw_url(u: str) -> str:
    qs = parse_qs(urlparse(u).query, keep_blank_values=True)
    return f"https://www.law.go.kr/LSW/flDownload.do?flSeq={qs['flSeq'][0]}&bylClsCd={qs.get('bylClsCd', [''])[0]}"


def fetch(url: str) -> bytes:
    last = None
    for attempt in range(5):  # 연결 재설정(속도 제한 추정) 시 지수 대기 후 재시도
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (offline-package-builder)"})
            with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310 — 고정 도메인
                return r.read()
        except OSError as exc:
            last = exc
            time.sleep(2 ** attempt)
    raise last  # type: ignore[misc]


def main() -> int:
    atts = json.loads(ATT.read_text("utf-8"))
    manifest = []
    fails = 0
    for a in atts:
        safe = re.sub(r"[^0-9A-Za-z가-힣의제호]", "", a["kind"] + a["number"])
        d = OUT / a["doc_id"]
        d.mkdir(parents=True, exist_ok=True)
        entry = {"id": a["id"], "doc_id": a["doc_id"], "kind": a["kind"], "number": a["number"], "title": a["title"], "files": {}}
        for ext, url in sorted(a["files"].items()):
            existing = [p for p in (d / f"{safe}.{ext}", d / f"{safe}.hwpx") if p.exists() and (ext == "hwp" or p.suffix == ".pdf")]
            fetched = not existing
            try:
                data = existing[0].read_bytes() if existing else fetch(lsw_url(url))
                if ext == "hwp" and data[:2] == b"PK" and data[30:38] == b"mimetype" and b"application/hwp+zip" in data[:120]:
                    ext = "hwpx"  # '한글' 링크가 HWPX(OWPML) 원본을 내려주는 경우
                elif not data.startswith(MAGIC[ext]):
                    raise ValueError("unexpected content (not %s)" % ext)
                path = d / f"{safe}.{ext}"
                path.write_bytes(data)
                info = {"path": str(path.relative_to(ROOT)), "sha256": hashlib.sha256(data).hexdigest(), "size": len(data),
                        "download_url": lsw_url(url)}
                if ext == "pdf":
                    txt = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, check=False).stdout
                    (d / f"{safe}.txt").write_text(txt, "utf-8")
                    info["text_chars"] = len(txt.strip())
                entry["files"][ext] = info
            except Exception as exc:  # noqa: BLE001
                fails += 1
                entry["files"][ext] = {"error": str(exc), "download_url": lsw_url(url)}
            if fetched:
                time.sleep(1.0)
        manifest.append(entry)
        print(a["id"], a["title"], {k: ("ok" if "sha256" in v else "FAIL") for k, v in entry["files"].items()})
    (OUT / "manifest.json").write_text(json.dumps({"retrieved_at": "2026-11-29", "forms": manifest}, ensure_ascii=False, indent=1), "utf-8")
    print(f"done: {len(manifest)} attachments, failures {fails}")
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
