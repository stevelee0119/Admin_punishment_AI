-- PRD §6.2 중 A·B1 범위 테이블. 담당자·실적 필드는 두지 않는다.
CREATE TABLE cases (
  id TEXT PRIMARY KEY,
  internal_number TEXT NOT NULL UNIQUE,
  title TEXT,
  official_number TEXT,
  numbering_authority TEXT,
  service TEXT NOT NULL DEFAULT 'army' CHECK (service = 'army'),
  subject_type TEXT NOT NULL DEFAULT 'enlisted' CHECK (subject_type = 'enlisted'),
  current_step INTEGER NOT NULL DEFAULT 1 CHECK (current_step BETWEEN 1 AND 10),
  lifecycle TEXT NOT NULL DEFAULT 'active'
    CHECK (lifecycle IN ('active','waiting','suspended','transferred','closed','archived')),
  revision INTEGER NOT NULL DEFAULT 1,
  unit_snapshot_json TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX ix_cases_updated ON cases(updated_at DESC);

CREATE TABLE case_entities (
  id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('act','material','related_party','victim_preference','award','notice','member','vote','review','recipient')),
  position INTEGER NOT NULL,
  archived_at TEXT
);
CREATE INDEX ix_entities_case ON case_entities(case_id, kind, position);

CREATE TABLE case_facts (
  id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  scope TEXT NOT NULL,
  entity_id TEXT NOT NULL DEFAULT '',
  field_key TEXT NOT NULL,
  value_json TEXT,
  knowledge_state TEXT NOT NULL CHECK (knowledge_state IN ('known','explicitly_none','not_applicable','unknown')),
  source_message_id TEXT,
  confirmed_at TEXT NOT NULL,
  revision INTEGER NOT NULL,
  UNIQUE (case_id, scope, entity_id, field_key)
);

CREATE TABLE case_step_states (
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  step INTEGER NOT NULL CHECK (step BETWEEN 1 AND 10),
  state TEXT NOT NULL CHECK (state IN ('not_started','active','advanced','advanced_with_exception','not_applicable')),
  acknowledged_at TEXT,
  advanced_at TEXT,
  needs_review INTEGER NOT NULL DEFAULT 0,
  last_evaluation_id TEXT,
  PRIMARY KEY (case_id, step)
);

CREATE TABLE chat_messages (
  id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  step INTEGER NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('user','assistant','system')),
  type TEXT NOT NULL CHECK (type IN ('intro','question','user_text','inline_form','candidate_review','rule_summary','answer','document_notice','transition_notice','system_notice')),
  payload_json TEXT NOT NULL,
  request_id TEXT,
  created_at TEXT NOT NULL
);
CREATE INDEX ix_messages_case ON chat_messages(case_id, created_at, id);

CREATE TABLE draft_inputs (
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  step INTEGER NOT NULL,
  widget_id TEXT NOT NULL,
  content_json TEXT NOT NULL,
  saved_at TEXT NOT NULL,
  PRIMARY KEY (case_id, step, widget_id)
);

CREATE TABLE candidate_sets (
  id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  message_id TEXT NOT NULL REFERENCES chat_messages(id) ON DELETE CASCADE,
  base_revision INTEGER NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('pending','accepted','rejected','stale')),
  model_build_id TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE candidate_fields (
  id TEXT PRIMARY KEY,
  candidate_set_id TEXT NOT NULL REFERENCES candidate_sets(id) ON DELETE CASCADE,
  field_path TEXT NOT NULL,
  old_value_json TEXT,
  proposed_value_json TEXT NOT NULL,
  source_span_json TEXT NOT NULL,
  disposition TEXT NOT NULL DEFAULT 'pending' CHECK (disposition IN ('pending','accepted','edited','rejected'))
);

CREATE TABLE rule_evaluations (
  id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  case_revision INTEGER NOT NULL,
  step INTEGER NOT NULL,
  purpose TEXT NOT NULL CHECK (purpose IN ('document','transition','general')),
  ruleset_version TEXT NOT NULL,
  input_fingerprint TEXT NOT NULL,
  evaluated_at TEXT NOT NULL
);

CREATE TABLE rule_results (
  id TEXT PRIMARY KEY,
  evaluation_id TEXT NOT NULL REFERENCES rule_evaluations(id) ON DELETE CASCADE,
  rule_id TEXT NOT NULL,
  rule_version TEXT NOT NULL,
  category TEXT NOT NULL,
  review_state TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('pass','fail','needs_confirmation','not_applicable')),
  severity TEXT NOT NULL CHECK (severity IN ('info','warning','block_transition','block_document_completion')),
  input_fingerprint TEXT NOT NULL,
  source_ids_json TEXT NOT NULL,
  title TEXT NOT NULL,
  message TEXT NOT NULL,
  remediation_json TEXT NOT NULL
);

CREATE TABLE exception_records (
  id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  step INTEGER NOT NULL,
  evaluation_id TEXT NOT NULL REFERENCES rule_evaluations(id),
  result_ids_json TEXT NOT NULL,
  reason TEXT NOT NULL CHECK (length(trim(reason)) > 0 AND length(reason) <= 2000),
  input_fingerprint TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE workflow_transitions (
  id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  from_step INTEGER NOT NULL,
  to_step INTEGER NOT NULL,
  evaluation_id TEXT NOT NULL,
  exception_id TEXT,
  revision INTEGER NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE managed_blobs (
  id TEXT PRIMARY KEY,
  relative_path TEXT NOT NULL UNIQUE,
  encrypted_size INTEGER NOT NULL,
  digest TEXT NOT NULL,
  media_type TEXT NOT NULL,
  key_version INTEGER NOT NULL
);

CREATE TABLE documents (
  id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  step INTEGER NOT NULL,
  type_id TEXT NOT NULL,
  latest_version_id TEXT,
  UNIQUE (case_id, type_id)
);

CREATE TABLE document_versions (
  id TEXT PRIMARY KEY,
  document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  version_no INTEGER NOT NULL,
  case_revision INTEGER NOT NULL,
  snapshot_json TEXT NOT NULL,
  template_id TEXT NOT NULL,
  template_version TEXT NOT NULL,
  ruleset_version TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('draft','completed')),
  missing_json TEXT NOT NULL,
  review_required INTEGER NOT NULL DEFAULT 0,
  blob_id TEXT NOT NULL REFERENCES managed_blobs(id),
  digest TEXT NOT NULL,
  created_at TEXT NOT NULL,
  UNIQUE (document_id, version_no)
);

CREATE TABLE document_exports (
  id TEXT PRIMARY KEY,
  version_id TEXT NOT NULL REFERENCES document_versions(id) ON DELETE CASCADE,
  export_capability_id TEXT NOT NULL,
  file_name TEXT NOT NULL,
  exported_at TEXT NOT NULL
);

CREATE TABLE idempotency_keys (
  key TEXT PRIMARY KEY,
  operation TEXT NOT NULL,
  payload_hash TEXT NOT NULL,
  status_code INTEGER NOT NULL,
  response_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);

CREATE TABLE settings (
  key TEXT PRIMARY KEY,
  value_json TEXT NOT NULL
);

CREATE TABLE backup_history (
  id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('daily','manual','pre_update','pre_restore')),
  format_version INTEGER NOT NULL,
  app_version TEXT NOT NULL,
  schema_version INTEGER NOT NULL,
  digest TEXT NOT NULL,
  verified_state TEXT NOT NULL
);
