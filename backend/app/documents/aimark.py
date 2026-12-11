"""우측 초안에서 AI가 정리한 부분 노란 표시(2026-12-11 사용자 요청).

서식 파일에는 아무 표시도 넣지 않는다. 화면 배치(layout)에서만, 다듬은 문장이 들어간 문단의 글자 묶음(run)을
바뀐 글자 범위에서 나눠 'ai': True를 단다. 글자 위치는 그대로라 줄 나눔(lines)은 바뀌지 않는다.
"""
from __future__ import annotations

from . import layout as L


def _split(runs: list[dict], spans: list[tuple[int, int]]) -> list[dict]:
    cuts = sorted({p for s, e in spans for p in (s, e)})
    out, pos = [], 0
    for r in runs:
        text, start = r["text"], pos
        pos += len(text)
        edges = [start] + [c for c in cuts if start < c < pos] + [pos]
        for a, b in zip(edges, edges[1:]):
            if b <= a:
                continue
            piece = {**r, "text": text[a - start:b - start]}
            if any(s <= a and b <= e for s, e in spans):
                piece["ai"] = True
            out.append(piece)
    return out or runs


def mark(layout: dict, polished: list[tuple[str, list[tuple[int, int]]]]) -> bool:
    """polished: (다듬은 문장, 바뀐 글자 범위). 문단 글에서 그 문장을 찾으면 범위만큼 표시한다. 표시했으면 True."""
    hit = False
    for b in L.walk(layout):
        if b["type"] != "p" or not b["runs"]:
            continue
        text = "".join(r["text"] for r in b["runs"])
        spans = []
        for sent, rel in polished:
            i = text.find(sent)
            if i >= 0 and rel:
                spans += [(i + s, i + e) for s, e in rel]
        if spans:
            b["runs"] = _split(b["runs"], spans)
            hit = True
    return hit
