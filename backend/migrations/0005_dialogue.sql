-- 대화 엔진(재설계 2026-11-30): 사건 정보 변경 이력(바로 반영·말로 수정·되돌리기의 근거)
CREATE TABLE fact_history (
  id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  path TEXT NOT NULL,
  old_value_json TEXT,
  old_state TEXT,
  new_value_json TEXT,
  new_state TEXT NOT NULL,
  message_id TEXT,
  created_at TEXT NOT NULL,
  seq INTEGER NOT NULL
);
CREATE INDEX fact_history_case ON fact_history(case_id, seq);
