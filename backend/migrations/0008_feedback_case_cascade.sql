-- 2026-12-17 사용자 결정: AI 설명 평가 기록(ai_feedback)은 사건을 삭제하면 함께 지운다.
-- 다른 사건 표처럼 cases를 참조해 단건·일괄 삭제 모두에서 DB가 함께 지운다. 이미 삭제한 사건의 남은 기록은 옮기지 않는다.
-- 해석 메모(interpretation_notes)는 공통 자료라 바꾸지 않는다.
CREATE TABLE ai_feedback_new (
  id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
  message_id TEXT NOT NULL,
  question TEXT NOT NULL,
  explanation TEXT NOT NULL,
  verdict TEXT NOT NULL CHECK (verdict IN ('right', 'wrong')),
  note TEXT,
  article_ids_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
INSERT INTO ai_feedback_new(id, case_id, message_id, question, explanation, verdict, note, article_ids_json, created_at)
  SELECT id, case_id, message_id, question, explanation, verdict, note, article_ids_json, created_at
  FROM ai_feedback WHERE case_id IN (SELECT id FROM cases) ORDER BY rowid;
DROP TABLE ai_feedback;
ALTER TABLE ai_feedback_new RENAME TO ai_feedback;
CREATE INDEX idx_ai_feedback_case ON ai_feedback(case_id);
