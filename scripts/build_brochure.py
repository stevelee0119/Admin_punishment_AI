"""설명자료 PDF 만들기: docs/설명자료/설명자료.html(원본) → A4 PDF.

원본의 자리표시({{VERSION}} 등)를 바꾼 사본을 같은 폴더에 잠깐 만들고, 설치된 Edge 또는 Chrome을 헤드리스로 띄워
인쇄한다(글꼴은 apps/web/src/assets/fonts의 IBM Plex Sans KR을 상대 경로로 읽음). 내용·형식을 바꿀 때는 원본 HTML을 고친다.

사용 예:
  python -I scripts/build_brochure.py --version "v.0.1.0 pilot300(2026.12.13.)" --release v0.1.0-pilot.300 \
      --commit abc1234 --build-date "2026.12.13. 12:00" --out docs/징계업무보조AI_설명자료_v0.1.0-pilot300.pdf
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "docs" / "설명자료" / "설명자료.html"
BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/chromium", "/usr/bin/chromium-browser", "/usr/bin/google-chrome",
]


def browser() -> str:
    for b in BROWSERS:
        if Path(b).exists():
            return b
    for name in ("msedge", "chrome", "chromium", "google-chrome"):
        if shutil.which(name):
            return shutil.which(name)
    sys.exit("Edge·Chrome을 찾지 못했습니다")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--version", required=True, help="표지 버전 문구, 예: v.0.1.0 pilot300(2026.12.13.)")
    ap.add_argument("--release", default="", help="릴리스 표의 최신 행 이름, 예: v0.1.0-pilot.300")
    ap.add_argument("--commit", default="")
    ap.add_argument("--build-date", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--src", default=str(SRC), help="원본 HTML(docs/설명자료/ 안의 파일, 기본 설명자료.html; 사용자 안내서·개발 경과도 같은 방식)")
    a = ap.parse_args()
    src = Path(a.src).resolve()
    html = src.read_text(encoding="utf-8")
    for k, v in {"VERSION": a.version, "RELEASE": a.release, "COMMIT": a.commit, "BUILD_DATE": a.build_date}.items():
        html = html.replace("{{" + k + "}}", v)
    if "{{" in html:
        sys.exit("바꾸지 않은 자리표시가 남았습니다: " + html[html.index("{{"):html.index("{{") + 20])
    tmp = src.with_name("_build.html")  # 같은 폴더에 두어야 글꼴·그림 상대 경로가 맞는다
    tmp.write_text(html, encoding="utf-8")
    out = (ROOT / a.out).resolve() if not os.path.isabs(a.out) else Path(a.out)
    out.unlink(missing_ok=True)
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as prof:
            subprocess.run([browser(), "--headless=new", "--disable-gpu", f"--user-data-dir={prof}", "--no-pdf-header-footer",
                            "--allow-file-access-from-files", f"--print-to-pdf={out}", tmp.as_uri()], check=True, timeout=180,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            # Windows Edge는 시작 프로그램이 먼저 끝나고 인쇄는 뒤 프로세스가 마친다(2026-12-17 실측) — 파일이 다 써질 때까지 기다린다.
            deadline, last = time.time() + 180, -1
            while time.time() < deadline:
                size = out.stat().st_size if out.exists() else -1
                if size > 0 and size == last:
                    break
                last = size
                time.sleep(1)
            else:
                sys.exit("PDF가 만들어지지 않았습니다: " + str(out))
    finally:
        tmp.unlink(missing_ok=True)
    print(out, out.stat().st_size)


if __name__ == "__main__":
    main()
