"""조문이 아닌 자료(판례 정리·검토된 해석): 자료 묶음이 DB에 넣은 것을 쓰고, 아직 없으면 프로그램에 든 파일을 쓴다."""
from __future__ import annotations

import json

from ..repositories.db import Database
from ..resources import content_root

FILES = {"precedents": "precedents/precedents.json", "notes": "interpretations/notes.json"}


def load(db: Database, name: str) -> dict:
    row = db.q1("SELECT body_json FROM content_documents WHERE name = ?", (name,))
    return json.loads(row["body_json"] if row else (content_root() / FILES[name]).read_text("utf-8"))
