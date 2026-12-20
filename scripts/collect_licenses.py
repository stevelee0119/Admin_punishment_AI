"""배포·시험 설치본에 넣을 라이선스·고지 모으기(사용자 결정 2026-12-01: 배포본·설치 시험본 모두 라이선스 내용 포함).

출력: apps/web/licenses/ (도움말 화면이 읽어 보여 주고, 설치 폴더의 resources/licenses에도 그대로 복사됨)
- models/  : AI 모델 고지·라이선스 전문(models/ax4, models/e5, models/rerank의 NOTICE·SOURCE_LICENSE·SOURCE_README.md 그대로)
- python-packages.txt : 백엔드에 묶이는 Python 패키지(이 스크립트를 실행한 파이썬 환경)의 이름·버전·라이선스와 라이선스 파일 원문
- npm-packages.txt    : 화면(apps/web)에 묶이는 npm 운영 의존성의 이름·버전·라이선스와 라이선스 파일 원문
내용은 설치된 패키지 정보·파일에서 그대로 가져온다(지어내지 않음). 원문이 없는 패키지는 '라이선스 파일 없음'으로 적는다.
사용: <백엔드 venv의 python> -I scripts/collect_licenses.py [--check]
  --check : 필수 파일이 모두 있는지만 확인(없으면 종료 코드 1). CI에서 설치본을 만들기 전에 쓴다.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "apps/web/licenses"
MODEL_FILES = {"ax4": ("NOTICE", "SOURCE_LICENSE", "SOURCE_README.md"), "e5": ("NOTICE", "SOURCE_LICENSE", "SOURCE_README.md"),
               "rerank": ("NOTICE", "SOURCE_LICENSE", "SOURCE_README.md")}
REQUIRED = ["README.txt", "python-packages.txt", "npm-packages.txt", "native/llama.cpp_LICENSE.txt", "native/sqlcipher_LICENSE.txt",
            "models/ax4/NOTICE.txt", "models/ax4/SOURCE_LICENSE.txt", "models/e5/NOTICE.txt", "models/e5/SOURCE_LICENSE.txt",
            "models/rerank/NOTICE.txt", "models/rerank/SOURCE_LICENSE.txt"]
_LIC_NAMES = ("LICENSE", "LICENCE", "COPYING", "NOTICE")


def _models() -> list[str]:
    missing = []
    for name, files in MODEL_FILES.items():
        src = ROOT / "models" / name
        dst = OUT / "models" / name
        dst.mkdir(parents=True, exist_ok=True)
        for f in files:
            out = dst / (f if "." in f else f + ".txt")  # 확장자 없는 파일은 .txt로(화면이 글자 파일로 읽도록)
            if (src / f).exists():
                shutil.copyfile(src / f, out)
            elif not out.exists():
                missing.append(f"models/{name}/{f}")
    return missing


# 파이썬 패키지 정보에 들어 있지 않은 함께 묶이는 네이티브 라이브러리(원문은 scripts/licenses/에 원본 그대로 보관)
NATIVE = {"llama.cpp_LICENSE.txt": "llama.cpp·ggml(llama-cpp-python에 포함된 AI 실행 엔진)",
          "sqlcipher_LICENSE.txt": "SQLCipher(사건 자료 암호화 데이터베이스, sqlcipher3가 사용)"}


def _native() -> None:
    dst = OUT / "native"
    dst.mkdir(parents=True, exist_ok=True)
    for f in NATIVE:
        shutil.copyfile(ROOT / "scripts/licenses" / f, dst / f)


def _python() -> int:
    lines = ["이 프로그램의 백엔드에 묶이는 Python 패키지와 라이선스(설치된 패키지 정보에서 자동 수집)", f"Python {sys.version.split()[0]}", ""]
    dists = sorted(metadata.distributions(), key=lambda d: (d.metadata["Name"] or "").lower())
    seen = set()
    for d in dists:
        name = d.metadata["Name"] or "?"
        if name.lower() in seen:
            continue
        seen.add(name.lower())
        lic = d.metadata.get("License-Expression") or d.metadata.get("License") or ""
        lic = lic.strip().splitlines()[0] if lic.strip() else ""
        cls = [c.split("::")[-1].strip() for c in d.metadata.get_all("Classifier") or [] if c.startswith("License ::")]
        lines.append("=" * 72)
        lines.append(f"{name} {d.version}")
        lines.append(f"라이선스: {lic or ', '.join(cls) or '표기 없음'}")
        texts = []
        for f in d.files or []:
            base = Path(str(f)).name.upper()
            if base.startswith(_LIC_NAMES) and "dist-info" in str(f) or (base.startswith(_LIC_NAMES) and "licenses" in str(f).lower()):
                try:
                    texts.append(Path(d.locate_file(f)).read_text("utf-8", errors="replace").strip())
                except OSError:
                    pass
        lines += (["", *texts] if texts else ["(라이선스 파일 없음)"])
        lines.append("")
    (OUT / "python-packages.txt").write_text("\n".join(lines), "utf-8")
    return len(seen)


def _npm() -> int:
    lines = ["이 프로그램의 화면(apps/web)에 묶이는 npm 운영 의존성과 라이선스(package-lock·node_modules에서 자동 수집)", ""]
    n = 0
    for app in ("apps/web", "apps/desktop"):
        lock = json.loads((ROOT / app / "package-lock.json").read_text("utf-8"))["packages"]
        for key, info in sorted(lock.items()):
            if not key or info.get("dev") or info.get("devOptional"):
                continue
            name = key.split("node_modules/")[-1]
            n += 1
            lines += ["=" * 72, f"{name} {info.get('version', '')} ({app})", f"라이선스: {info.get('license', '표기 없음')}"]
            pkg_dir = ROOT / app / key
            texts = []
            if pkg_dir.is_dir():
                for f in sorted(pkg_dir.iterdir()):
                    if f.is_file() and f.name.upper().startswith(_LIC_NAMES):
                        texts.append(f.read_text("utf-8", errors="replace").strip())
            lines += (["", *texts] if texts else ["(node_modules가 없어 라이선스 파일 원문을 넣지 못함)"])
            lines.append("")
    (OUT / "npm-packages.txt").write_text("\n".join(lines), "utf-8")
    return n


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows 콘솔(cp1252)에서 한글 출력 오류 방지
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if not a.check:
        missing_models = _models()
        _native()
        print(f"python 패키지 {_python()}개, npm 패키지 {_npm()}개")
        if missing_models:
            print("모델 라이선스 파일 없음:", missing_models)
    absent = [f for f in REQUIRED if not (OUT / f).exists() or (OUT / f).stat().st_size == 0]
    if absent:
        print("라이선스·고지 파일이 빠짐:", absent)
        return 1
    print("라이선스·고지 파일 확인 완료")
    return 0


if __name__ == "__main__":
    sys.exit(main())
