"""다른 작성자가 쓴 대화 평가 세트를 형식만 검사해 개발/봉인 두 묶음으로 나눈다.

문장·기대값은 고치지 않는다. 형식이 틀린 건은 빼고 그 수와 이유만 적는다.
나누기는 문장을 보기 전에 기계적으로 한다(칸마다 id 해시 순으로 세워 3건 중 1건을 봉인으로).
봉인 묶음의 문장은 화면에 내지 않는다(건수 표만).

  backend/.venv/bin/python -I scripts/split_eval_set.py <받은 파일> --author G
      → tests/eval/dialogue_dev2_g.json(개발) · tests/eval/dialogue_holdout2_g.json(봉인)

받은 파일을 tests/eval/dialogue_dev2_g.json에 그대로 두었어도 된다(읽은 뒤 개발 묶음으로 덮어쓴다).
이미 나눈 파일(이 도구가 붙인 `divided` 표시가 있거나 봉인 사례가 든 파일)은 다시 나누지 않는다.
작성 지시문의 형식대로 모든 사례에 split "dev"가 적혀 온 것은 아직 나누지 않은 파일이다(나눌 때 다시 매긴다).
작성 지시문·받는 절차: docs/eval/2026-12-06-새개발세트-2-4단계/
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVAL = ROOT / "tests/eval"
DIMS = set("NVTMOPRUQHC")
NEED = {"id", "dim", "variant", "step", "slot", "text", "expect"}
# 기대값의 칸 이름 꼴(평가 도구가 사건을 펼쳐 보는 이름). "a|b"는 둘 중 한 칸.
KEY = re.compile(r"^(case|subject|act\d*|party\d*|material\d*|member\d*|hearing|notice|vote\d*|disposition)/[a-z_0-9]+$")
SEALED_EVERY = 3
DIVIDED = "칸마다 id 해시 순으로 세워 3건 중 1건을 봉인으로 나눔(scripts/split_eval_set.py)"


def load(path: Path):
    """작성 도구가 코드 울타리(```)로 싸거나 목록만 낸 경우도 읽는다."""
    raw = path.read_text(encoding="utf-8").strip()
    raw = re.sub(r"^```[a-z]*\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    starts = [i for i in (raw.find("{"), raw.find("[")) if i >= 0]
    return json.loads(raw[min(starts):max(raw.rfind("}"), raw.rfind("]")) + 1])


def load_cases(path: Path) -> list:
    data = load(path)
    return data["cases"] if isinstance(data, dict) else data


def already_divided(data) -> bool:
    """이 도구가 나눈 파일(표시가 있음)이거나 봉인 사례가 든 파일."""
    rows = data["cases"] if isinstance(data, dict) else data
    return (isinstance(data, dict) and "divided" in data) or any(isinstance(c, dict) and c.get("split") == "holdout" for c in rows)


def asked_questions(reference: Path | None) -> set:
    """정상 경로에서 실제로 묻는 (경로, 단계, 질문 칸, 몇 번째) 조합. 기준 자료가 없으면 평가 도구로 만든다."""
    if reference is None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            out = Path(tmp) / "reference.json"
            subprocess.run([sys.executable, "-I", str(ROOT / "scripts/eval_dialogue.py"), "--reference", str(out)],
                           check=True, stdout=subprocess.DEVNULL)
            ref = json.loads(out.read_text(encoding="utf-8"))
    else:
        ref = json.loads(reference.read_text(encoding="utf-8"))
    asked = set()
    for variant, qs in ref.items():
        for q in (qs["questions"] if isinstance(qs, dict) else qs):
            asked.add((variant, int(q["step"]), q["slot"], int(q.get("nth", 1))))
    return asked


def why_bad(c, asked: set, seen: set) -> str | None:
    if not isinstance(c, dict) or not NEED <= set(c):
        return "필수 항목 없음"
    if not isinstance(c["id"], str) or c["id"] in seen:
        return "id 중복"
    if c["dim"] not in DIMS:
        return "유형 표시"
    try:
        where = (c["variant"], int(c["step"]), c["slot"], int(c.get("nth", 1)))
    except (TypeError, ValueError):
        return "단계·번째 값"
    if where not in asked:
        return "그 경로에 없는 질문"
    if not isinstance(c["text"], str) or not c["text"].strip():
        return "빈 문장"
    if not isinstance(c["expect"], dict):
        return "기대값 꼴"
    if any(not KEY.match(part) for k in c["expect"] for part in k.split("|")):
        return "기대값 칸 이름"
    return None


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def split(cases: list) -> tuple[list, list]:
    """칸마다 id 해시 순으로 세워 3건 중 1건을 봉인으로(작성 순서·유형과 무관하게 고르게)."""
    groups = collections.defaultdict(list)
    for c in cases:
        groups[(int(c["step"]), c["slot"])].append(c)
    dev, sealed = [], []
    for key in sorted(groups):
        rows = sorted(groups[key], key=lambda c: hashlib.sha256(c["id"].encode()).hexdigest())
        for i, c in enumerate(rows):
            (sealed if i % SEALED_EVERY == 0 else dev).append(c)
    for c in dev:
        c["split"] = "dev"
    for c in sealed:
        c["split"] = "holdout"
    return sorted(dev, key=lambda c: c["id"]), sorted(sealed, key=lambda c: c["id"])


def table(rows: list, name: str) -> None:
    by = collections.Counter(f"{c['step']}:{c['slot']}" for c in rows)
    dims = collections.Counter(c["dim"] for c in rows)
    var = collections.Counter(c["variant"] for c in rows)
    print(f"{name}: {len(rows)}건")
    print(f"   칸 {dict(sorted(by.items()))}")
    print(f"   유형 {dict(sorted(dims.items()))} | 경로 {dict(sorted(var.items()))}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("source", help="받은 세트 파일")
    ap.add_argument("--author", required=True, help="작성자 표시 한 글자(예: G)")
    ap.add_argument("--dev", default="", help="개발 묶음 파일(기본 tests/eval/dialogue_dev2_<작성자>.json)")
    ap.add_argument("--sealed", default="", help="봉인 묶음 파일(기본 tests/eval/dialogue_holdout2_<작성자>.json)")
    ap.add_argument("--reference", default="", help="eval_dialogue.py --reference로 만든 기준 자료(없으면 지금 만든다)")
    ap.add_argument("--brief", default="docs/eval/2026-12-06-새개발세트-2-4단계/", help="세트 설명에 적을 작성 지시문 위치")
    a = ap.parse_args()
    tag = a.author.strip()
    src = Path(a.source)
    dev_path = Path(a.dev or EVAL / f"dialogue_dev2_{tag.lower()}.json")
    sealed_path = Path(a.sealed or EVAL / f"dialogue_holdout2_{tag.lower()}.json")

    data = load(src)
    if already_divided(data):
        print("이미 나눈 파일입니다(나눔 표시가 있거나 봉인 사례가 들어 있음). 다시 나누지 않습니다.")
        return 2
    rows = data["cases"] if isinstance(data, dict) else data
    if sealed_path.exists():
        print(f"봉인 묶음이 이미 있습니다: {sealed_path} — 지우고 다시 실행하거나 --sealed로 다른 이름을 주세요.")
        return 2

    # 이미 있는 세트의 id·문장(같은 질문 칸에서 글자까지 같은 문장은 새 정보가 없어 뺀다). 내용은 화면에 내지 않는다.
    seen_ids: set = set()
    seen_text: set = set()
    for p in sorted(EVAL.glob("dialogue_*.json")):
        if p.resolve() in (src.resolve(), dev_path.resolve()) or p.name == "dialogue_canon.json":
            continue
        try:
            old = json.loads(p.read_text(encoding="utf-8")).get("cases", [])
        except (json.JSONDecodeError, AttributeError):
            continue
        for c in old:
            seen_ids.add(c["id"])
            seen_text.add((c.get("variant", "base"), int(c["step"]), c["slot"], squash(c["text"])))

    asked = asked_questions(Path(a.reference) if a.reference else None)
    good, bad = [], collections.Counter()
    for c in rows:
        why = why_bad(c, asked, seen_ids)
        if why is None:
            same = (c["variant"], int(c["step"]), c["slot"], squash(c["text"]))
            if same in seen_text:
                why = "이미 있는 문장"
            seen_text.add(same)
        if why:
            bad[why] += 1
            continue
        seen_ids.add(c["id"])
        good.append(c)
    print(f"받은 건수 {len(rows)} · 형식이 맞는 건수 {len(good)}")
    print("뺀 건:", dict(bad) or "없음")
    off = sum(not c["id"].upper().startswith(tag.upper()) for c in good)
    if off:
        print(f"작성자 표시({tag})로 시작하지 않는 id {off}건(그대로 둠)")

    dev, sealed = split(good)
    note = (f"독립 작성 대화 평가 세트(가상 데이터, 작성자 {tag}: 프로그램 코드를 보지 않고 작성 지시문만 보고 씀 — {a.brief}). "
            'expect: 정확한 문자열 / "*a|b" / "~" / 목록(그중 하나) / "?"(바뀌어도 되고 아니어도 됨) / null / {} / 칸 이름 "a|b"(둘 중 한 칸).')
    dev_path.write_text(json.dumps({"description": "개발용. " + note, "divided": DIVIDED, "cases": dev}, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
    sealed_path.write_text(json.dumps({"description": "봉인. 이 세트에 맞춰 규칙·지시문을 고치지 않고 문장을 열어 보지 않는다. " + note,
                                       "divided": DIVIDED, "cases": sealed}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    table(dev, f"개발 {dev_path.name}")
    table(sealed, f"봉인 {sealed_path.name}")
    if src.resolve() not in (dev_path.resolve(), sealed_path.resolve()):
        print(f"받은 원본({src})에는 봉인 문장이 함께 들어 있습니다. 저장소에 넣지 말고 지우세요.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
