"""배포할 모델 파일이 앱에 고정한 값(packages/content/models.json)과 같은지 본다. 다르면 1.

사용: python -I scripts/check_model_pins.py llm=models/ax4/model-manifest.json embed=models/e5/model-manifest.json rerank=models/rerank/model-manifest.json
rerank는 manifest 하나에 정밀 모델과 거르기 모델(screen)이 함께 있어 둘 다 본다(고정값 rerank·rerank_screen).
"""
import hashlib
import json
import sys
from pathlib import Path

PINS = json.loads((Path(__file__).resolve().parents[1] / "packages/content/models.json").read_text("utf-8"))


def same(role: str, manifest: Path, m: dict | None = None) -> bool:
    if m is None:
        m = json.loads(manifest.read_text("utf-8"))
        if role == "rerank":  # 거르기 모델도 함께
            return all([same("rerank", manifest, {k: v for k, v in m.items() if k != "screen"}), same("rerank_screen", manifest, m.get("screen") or {"file": "-", "model_id": None, "sha256": None})])
    with open(manifest.parent / m["file"], "rb") as fh:
        real = hashlib.file_digest(fh, "sha256").hexdigest()
    ok = PINS[role] == {"model_id": m["model_id"], "sha256": real} and m["sha256"] == real
    print(f"{role}: {'일치' if ok else '불일치'} (파일 {real}, 앱 {PINS[role]['sha256']})")
    return ok


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows CI 콘솔(cp1252)은 한글을 못 내 첫 줄에서 멈췄다(2026-12-21)
    pairs = [a.split("=", 1) for a in sys.argv[1:]]
    sys.exit(0 if pairs and all([same(r, Path(p)) for r, p in pairs]) else 1)
