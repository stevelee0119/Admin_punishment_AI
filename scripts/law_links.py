"""프로그램이 기대는 조문의 지문 표(backend/app/retrieval/relies_table.py)를 확인·갱신한다(2027-01-02).

- 확인(기본): ① 코드·화면 글이 말하는 조문이 모두 표에 있는가 ② 표의 지문이 자료(packages/content)의 글과 같은가.
  다르면 달라진 자리와 그 조문을 말하는 코드의 위치를 보이고 1로 끝난다. 시험(test_law_links_0102)이 같은 검사를 한다.
- 갱신(--accept <조문>… 또는 --accept all): 개정된 글을 읽고 그 위치의 코드·문구를 확인(필요하면 수정)한 뒤에만 쓴다.
사용: backend/.venv/bin/python -I scripts/law_links.py [--accept …] [--where <조문>]
"""
from __future__ import annotations

import argparse
import ast
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.retrieval import cite, relies  # noqa: E402

APP, WEB = ROOT / "backend/app", ROOT / "apps/web/src"
TABLE = APP / "retrieval/relies_table.py"
PACKAGES = [ROOT / "packages/content" / d for d in ("dev-package", "dev-package-yegyu")]
SKIP = {"relies_table.py"}
_ID = re.compile(r"\b((?:LAW|DEC|RUL|ADM)_[A-Z0-9]+):\s?(제\d+조(?:의\d+)?|별표 ?\d+(?:의\d+)?)")
_BYEOL = re.compile(r"(시행규칙|징계령|훈령)\s*(별표)\s*(\d+(?:의\d+)?)")
_BYEOL_DOC = {"시행규칙": "RUL_MDD", "징계령": "RUL_MDD", "훈령": "ADM_3084"}
_BARE = re.compile(r"제\s*(\d+)\s*조(?:\s*의\s*(\d+))?")


def _strings(path: Path) -> list[tuple[int, str]]:
    if path.suffix != ".py":  # 화면 글: 주석을 뺀 줄
        text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), path.read_text("utf-8"), flags=re.S)
        return [(i, re.sub(r"(?<!:)//.*", "", ln)) for i, ln in enumerate(text.split("\n"), 1)]
    tree = ast.parse(path.read_text("utf-8"))
    docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
            and n.body and isinstance(n.body[0], ast.Expr)}
    return [(n.lineno, n.value) for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def articles() -> dict[str, list[dict]]:
    """자료의 조문: {'DEC_MDD:제9조': [판, …]}."""
    out = defaultdict(list)
    for p in PACKAGES:
        for a in json.loads((p / "articles.json").read_text("utf-8")):
            out[f"{a['doc_id']}:{a['article_locator']}"].append(a)
    return out


def places(known: dict[str, list[dict]]) -> tuple[dict[str, list[str]], list[str]]:
    """({조문: [파일:줄…]}, 자료에 없는 조문을 말한 곳)."""
    out, lost = defaultdict(list), []
    files = [p for p in APP.rglob("*.py") if p.name not in SKIP] + [p for p in WEB.rglob("*.ts*") if ".test." not in p.name]
    for path in sorted(files):
        for line, text in _strings(path):
            at = f"{path.relative_to(ROOT)}:{line}"
            ids = [f"{d}:{loc.replace(' ', '')}" for d, loc in _ID.findall(text)] + cite.find(text)
            ids += [f"{_BYEOL_DOC[d]}:{b}{n}" for d, b, n in _BYEOL.findall(text)]
            if path.name == "duty.py":  # 기본법 조문만 번호로 적는 모듈
                ids += [f"LAW_MSB:제{n}조" + (f"의{s}" if s else "") for n, s in _BARE.findall(text) if not cite.find(text)]
            for i in dict.fromkeys(ids):
                if i in known:
                    out[i].append(at)
                elif not i.startswith("LAW_MSB") or path.name != "duty.py":
                    lost.append(f"{i} ({at})")
    return out, lost


def table(known: dict[str, list[dict]], names) -> dict[str, tuple[dict, ...]]:
    return {i: tuple(dict(relies.prints(a["text"])) for a in known[i]) for i in sorted(names)}


def write(rows: dict[str, tuple[dict, ...]]) -> None:
    line = lambda v: " ".join(f"{k}={d}" for k, d in v.items())  # noqa: E731
    body = "".join(f"    {i!r}: ({' '.join(json.dumps(line(v), ensure_ascii=False) + ',' for v in vs)}),\n" for i, vs in rows.items())
    TABLE.write_text('"""프로그램이 기대는 조문의 지문: 조문마다 아는 판 하나에 글 하나(항·호=확인한 글의 확인값). scripts/law_links.py가 만든다 — 손으로 고치지 않는다."""\n\n'
                     "_ROWS: dict[str, tuple[str, ...]] = {\n" + body + "}\n"
                     'KNOWN: dict[str, tuple[dict[str, str], ...]] = {i: tuple(dict(x.split("=") for x in v.split(" ")) for v in vs) for i, vs in _ROWS.items()}\n', "utf-8")


def problems() -> tuple[list[str], dict, dict]:
    known = articles()
    used, lost = places(known)
    want = table(known, used)
    out = [f"자료에 없는 조문을 말함: {x}" for x in lost]
    for i in want:
        if i not in relies.KNOWN:
            out.append(f"지문 표에 없음: {i} ← {', '.join(used[i][:6])}")
        elif want[i] != relies.KNOWN[i]:
            gap = [relies.unit_name(u) or "전체" for v in want[i] if v not in relies.KNOWN[i] for u in relies._diff(relies.KNOWN[i], "\n".join(a["text"] for a in known[i] if dict(relies.prints(a["text"])) == v))]  # noqa: SLF001
            out.append(f"글이 바뀜: {i} {'·'.join(dict.fromkeys(gap)) or '(판이 줄거나 늘어남)'} ← 확인할 곳 {', '.join(used[i])}")
    out += [f"이제 아무도 말하지 않음(표에서 뺄 것): {i}" for i in relies.KNOWN if i not in want]
    return out, want, used


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--accept", nargs="+", metavar="조문")
    ap.add_argument("--where", metavar="조문")
    a = ap.parse_args()
    out, want, used = problems()
    if a.where:
        print("\n".join(used.get(a.where, ["없음"])))
        return 0
    if a.accept:
        every = a.accept == ["all"]
        write({i: v if every or i in a.accept else relies.KNOWN[i] for i, v in want.items() if every or i in a.accept or i in relies.KNOWN})
        print(f"지문을 적었습니다: {'모두' if every else ', '.join(a.accept)}")
        return 0
    print("\n".join(out) or f"기대는 조문 {len(want)}개의 글이 모두 확인한 글과 같습니다.")
    return 1 if out else 0


if __name__ == "__main__":
    sys.exit(main())
