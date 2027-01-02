"""과거 시행 판(국가법령정보센터 본문 화면) → 조문 이력 자료 packages/content/raw/history/<문서>.json.

쓰는 법: python3 -I scripts/build_law_history.py <화면 폴더>
  화면 파일 이름은 <문서>_<lsiSeq 또는 admRulSeq>_<시행일>.html (예: LAW_MPA_260809_2024-08-28.html, 주소는 scripts/check_law_updates.py와 같은
  lsInfoR.do·admRulLsInfoR.do). 판 번호는 그 사이트의 연혁 화면에서 확인한다.
담는 것: 행위 당시 글을 따라야 하는 조문(app/retrieval/asof.BY_ACT)의 판마다의 글, 마지막 판의 부칙 전부.
절차 조문의 옛 글은 담지 않는다(절차는 지금 시행 중인 글을 따른다).
"""
from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "backend")]
import check_law_updates as CL  # noqa: E402
import law_changes as LC  # noqa: E402

from app.retrieval import asof  # noqa: E402

OUT = ROOT / "packages/content/raw/history"
_SUP = re.compile(r"(?s)<span class=\"bl\">(?:&nbsp;)*부(?:&nbsp;)+칙</span>.*?&lt;([^&]*?제[\d-]+호),\s*" + LC._DATE + r"\s*&gt;(.*?)(?=<a (?:name=\"J\d+\" )?id=\"J\d+\"|<!-- 부칙 영역 끝|$)")


def plain(part: str) -> str:
    """화면 조각 → 줄로 나눈 글(문단마다 한 줄)."""
    t = re.sub(r"(?is)<(script|style)\b.*?</\1>|<(?:img|input)\b(?:[^>\"]|\"[^\"]*\")*>", "", part)  # 그림 설명 속 '<…>'가 글로 새지 않게
    t = re.sub(r"(?i)</p>|<br\s*/?>|</div>|</li>", "\n", re.sub(r"\s+", " ", t))
    lines = (re.sub(r"\s+", " ", x).strip() for x in html.unescape(re.sub(r"<[^>]*>", "", t)).split("\n"))
    return "\n".join(x for x in lines if x)


def articles(body: str) -> dict[str, str]:
    body = re.sub(r"(?is)<(script|style)\b.*?</\1>", "", body)
    hits = list(CL.LABEL.finditer(body))
    out: dict[str, str] = {}
    for i, m in enumerate(hits):
        part = body[m.end(): hits[i + 1].start() if i + 1 < len(hits) else len(body)]
        out.setdefault(m.group(1), plain(CL.AFTER.split(part)[0]))
    return out


def supplement_lines(body: str) -> list[str]:
    """부칙을 raw/*.md와 같은 줄 꼴로(law_changes.supplements가 읽는다)."""
    out: list[str] = []
    for m in _SUP.finditer(body):
        out += [f"![부칙 <{m[1].strip()}, {m[2]}. {m[3]}. {m[4]}.>", *plain(m[5]).split("\n")]
    return out


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    OUT.mkdir(parents=True, exist_ok=True)
    versions: dict[str, list[tuple[str, str, str]]] = {}
    for f in sorted(Path(sys.argv[1]).glob("*.html")):
        doc, seq, day = f.stem.rsplit("_", 2)
        versions.setdefault(doc, []).append((day, seq, f.read_text("utf-8")))
    for doc, vs in versions.items():
        vs.sort()
        texts: dict[str, list[dict]] = {}
        for day, _, body in vs:
            for loc, text in articles(body).items():
                if asof.by_act(f"{doc}:{loc}") and (not texts.get(loc) or CL.squash(texts[loc][-1]["text"]) != CL.squash(text)):
                    texts.setdefault(loc, []).append({"seen": day, "text": text})
        data = {"doc_id": doc, "source": "국가법령정보센터 본문 화면", "versions": [{"effective": d, "seq": s} for d, s, _ in vs],
                "articles": texts, "supplements": supplement_lines(vs[-1][2])}
        (OUT / f"{doc}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8")
        print(doc, f"판 {len(vs)}개, 조문 {len(texts)}개(글이 바뀐 것 {sum(len(x) > 1 for x in texts.values())}), 부칙 {len(LC.supplements(data['supplements']))}개")
    return 0


if __name__ == "__main__":
    sys.exit(main())
