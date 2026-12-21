"""배포할 모델 파일이 앱에 고정한 값(packages/content/models.json)과 같은지 본다. 다르면 1.

사용: python -I scripts/check_model_pins.py llm=models/ax4/model-manifest.json embed=models/e5/model-manifest.json rerank=models/rerank/model-manifest.json
"""
import hashlib
import json
import sys
from pathlib import Path

PINS = json.loads((Path(__file__).resolve().parents[1] / "packages/content/models.json").read_text("utf-8"))


def same(role: str, manifest: Path) -> bool:
    m = json.loads(manifest.read_text("utf-8"))
    with open(manifest.parent / m["file"], "rb") as fh:
        real = hashlib.file_digest(fh, "sha256").hexdigest()
    ok = PINS[role] == {"model_id": m["model_id"], "sha256": real} and m["sha256"] == real
    print(f"{role}: {'일치' if ok else '불일치'} (파일 {real}, 앱 {PINS[role]['sha256']})")
    return ok


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows CI 콘솔(cp1252)은 한글을 못 내 첫 줄에서 멈췄다(2026-12-21)
    pairs = [a.split("=", 1) for a in sys.argv[1:]]
    sys.exit(0 if pairs and all([same(r, Path(p)) for r, p in pairs]) else 1)
