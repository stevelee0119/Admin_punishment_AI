-- 처리 중인 대화 한 턴(2027-01-02). 시작할 때 적고 끝나면 지운다. 남아 있으면 도중에 꺼진 것이라 다음에 잠금을 풀 때 턴 전으로 되돌린다.
CREATE TABLE open_turns (
  request_id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  step INTEGER NOT NULL,
  about TEXT,                  -- 이 턴이 이어받은 알림('정리하고 있어요' 등)의 메시지 id
  last_message INTEGER NOT NULL,
  last_change INTEGER NOT NULL,
  drafts_json TEXT NOT NULL,
  started_at TEXT NOT NULL
);
