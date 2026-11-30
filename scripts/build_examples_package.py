"""징계혐의사실 기재례 원문(사용자 제공, 비식별)을 구조 자료로 변환한다.

입력: packages/content/examples/allegation_examples_raw.txt
출력: packages/content/examples/allegation_examples.json
- 사례마다 비위 유형(category)과 구성 부분(section: 직책·의무·의무위반행위·결론·비고·소제목)을 나눈다.
- Kanana가 문체를 참고하는 예시로만 쓴다. 의무 근거 조문은 사용자 확인 없이 문안에 넣지 않는다.
사용: python3 -I scripts/build_examples_package.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "packages/content/examples/allegation_examples_raw.txt"
OUT = ROOT / "packages/content/examples/allegation_examples.json"

LABELS = {"혐의사실 당시 및 현 직책": "position", "징계혐의자의 의무": "duty", "의무위반행위": "act", "결론": "conclusion",
          "의무위반행위+결론": "act_conclusion", "비고": "note"}
_CASE = re.compile(r"^\[CASE\s*(\d+)\.\s*(.+?)\]\s*$")
_LABEL = re.compile(r"^\(([^)]+)\)\s*(.*)$")
_HEAD = re.compile(r"^(\d+\.|[가-하]\.)\s+\S")


def label_kind(raw: str) -> str | None:
    base = re.sub(r"\d+", "", raw).replace(" ", "")
    for k, v in LABELS.items():
        if base == k.replace(" ", ""):
            return v
    return None


def parse(text: str) -> list[dict]:
    cases, cur, sec = [], None, None
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        m = _CASE.match(s)
        if m:
            cur = {"id": f"case{int(m.group(1)):02d}", "category": m.group(2).strip(), "sections": []}
            cases.append(cur)
            sec = None
            continue
        if cur is None:
            continue
        lm = _LABEL.match(s)
        kind = label_kind(lm.group(1)) if lm else None
        if kind:
            sec = {"kind": kind, "text": lm.group(2).strip()}
            cur["sections"].append(sec)
            continue
        if _HEAD.match(s) and len(s) <= 40 and (sec is None or sec["text"]):
            cur["sections"].append({"kind": "heading", "text": s})
            sec = None
            continue
        if sec is None:
            sec = {"kind": "text", "text": ""}
            cur["sections"].append(sec)
        sec["text"] = (sec["text"] + "\n" + s).strip()
    return cases


def main() -> None:
    cases = parse(SRC.read_text("utf-8"))
    out = {"package_id": "allegation-examples", "version": "2026.11.30",
           "source": "사용자 제공 징계혐의사실 기재례(비식별, ○○ 처리). 문체 참고용이며 법적 근거 확인용이 아니다.",
           "structure": ["혐의사실 당시 및 현 직책", "징계혐의자의 의무", "의무위반행위", "결론"], "cases": cases}
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), "utf-8")
    print(len(cases), "cases", sorted({c["category"] for c in cases}))


if __name__ == "__main__":
    main()
