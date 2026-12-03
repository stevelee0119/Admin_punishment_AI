-- B2: 혐의사실 스냅샷(§6.2 allegation_snapshots), 종결 보관 정보(§12.6)
CREATE TABLE allegation_snapshots (
  id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  version INTEGER NOT NULL,
  act_ids_json TEXT NOT NULL,
  content_json TEXT NOT NULL,
  content_fingerprint TEXT NOT NULL,
  confirmed_at TEXT NOT NULL,
  case_revision INTEGER NOT NULL,
  UNIQUE (case_id, version)
);

ALTER TABLE cases ADD COLUMN closed_at TEXT;
ALTER TABLE cases ADD COLUMN close_reason TEXT;
