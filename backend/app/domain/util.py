from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Any


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def new_id() -> str:
    return str(uuid.uuid4())


def dumps(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def loads(s: str | None) -> Any:
    return None if s is None else json.loads(s)


def fingerprint(v: Any) -> str:
    return hashlib.sha256(dumps(v).encode("utf-8")).hexdigest()


def is_uuid(s: str) -> bool:
    try:
        return str(uuid.UUID(s)) == s.lower()
    except (ValueError, AttributeError):
        return False
