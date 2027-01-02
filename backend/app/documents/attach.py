"""붙임 문서의 줄 배치(제목 아래 빈 줄·건명 굵게·항목 사이 간격)."""
from __future__ import annotations

import re

from .devtemplate import BOLD_MARK


def attachment_lines(rows: list[str], lead: int = 2) -> list[str]:
    """붙임 「징계혐의사실」 줄 배치(2026-12-03 사용자 요청): 제목 아래 두 줄, 직책 설명과 사실 사이 한 줄,
    '1. 품위유지의무위반(기타)' 같은 건명 줄은 굵게, 항목마다 끝에 두 줄을 띄운다."""
    out = [""] * lead  # 처분서 별지 ‘징계대상사실’은 제목 아래 세 줄(2026-12-04 사용자 요청)
    for i, row in enumerate(r for r in rows if r):
        lines = str(row).split("\n")
        if i == 0 and not re.match(r"^\d+\.", lines[0]):
            out += lines + [""]
            continue
        if re.match(r"^\d+\.\s*\S", lines[0]):
            lines[0] = BOLD_MARK + lines[0]
        out += lines + ["", ""]
    return out
