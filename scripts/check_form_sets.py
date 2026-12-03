"""서식 묶음 선언 점검: packages/content/form-sets/*/formset.json의 파일·sha256·앵커가 서식 파일과 맞는지 본다.

사용: backend/.venv/bin/python -I scripts/check_form_sets.py [묶음 이름 ...] [--write-sha]
- 묶음 이름을 주지 않으면 모든 묶음을 점검한다. 문제가 있으면 종료 코드 1.
- --write-sha: 서식 파일을 바꾼 뒤(새 개정본 등) 선언의 sha256을 새로 적는다. 앵커 점검은 그대로 한다.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.documents import formsets  # noqa: E402


def main(argv: list[str]) -> int:
    write = "--write-sha" in argv
    names = [a for a in argv if not a.startswith("--")] or sorted(
        p.parent.name for p in formsets.sets_dir().glob("*/formset.json"))
    bad = 0
    for name in names:
        data = formsets.load(name)
        if write:
            path = formsets.sets_dir() / name / "formset.json"
            raw = json.loads(path.read_text("utf-8"))
            for f in raw["forms"]:
                if f.get("file"):
                    f["sha256"] = hashlib.sha256(formsets.form_path(data, f).read_bytes()).hexdigest()
            path.write_text(json.dumps(raw, ensure_ascii=False, indent=1) + "\n", "utf-8")
            data = formsets.load(name)
        problems = formsets.check(data)
        print(f"[{name}] 서식 {len(data['forms'])}종, 문제 {len(problems)}건")
        for p in problems:
            print("  - " + p)
        bad += len(problems)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
