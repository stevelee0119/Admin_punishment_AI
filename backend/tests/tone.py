"""화면 문구의 말투 검사(사용자 결정 2026-11-30): 군대식 지시·공문 말투를 쓰지 않는다."""
import re

_BANNED = re.compile(r"하십시오|할\s*것\.|할\s*것$|실시하|실시할|바람\.|바랍니다|입력값\s*오류|기재\s*요망|요망")


def lint(text: str) -> list[str]:
    return _BANNED.findall(text or "")
