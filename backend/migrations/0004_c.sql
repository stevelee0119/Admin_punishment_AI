-- C: 사건 상태 이력(중지·대기·이송·재개·종결), 사용자 입력 실제 이벤트(§8.2 events), 표결 계산(§4.7)
CREATE TABLE case_events (
  id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  event_type TEXT NOT NULL,
  step INTEGER,
  occurred_on TEXT,
  reason TEXT,
  detail_json TEXT NOT NULL DEFAULT '{}',
  case_revision INTEGER NOT NULL,
  created_at TEXT NOT NULL
);
CREATE INDEX case_events_case ON case_events(case_id, created_at);

CREATE TABLE vote_calculations (
  id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  case_revision INTEGER NOT NULL,
  input_fingerprint TEXT NOT NULL,
  input_json TEXT NOT NULL,
  result_json TEXT NOT NULL,
  created_at TEXT NOT NULL,
  accepted_at TEXT
);

ALTER TABLE cases ADD COLUMN lifecycle_reason TEXT;
ALTER TABLE cases ADD COLUMN lifecycle_since TEXT;
