-- 2026-12-02 사용자 요청: AI 설명 사용자 검증·해석 메모.
-- ai_feedback: AI 설명에 대한 사용자 판정(맞음/틀림)과 바른 해석. 평가 세트·학습 자료로 모으는 기록(암호화 DB 안에만 둠).
CREATE TABLE ai_feedback (
  id TEXT PRIMARY KEY,
  case_id TEXT NOT NULL,
  message_id TEXT NOT NULL,
  question TEXT NOT NULL,
  explanation TEXT NOT NULL,
  verdict TEXT NOT NULL CHECK (verdict IN ('right', 'wrong')),
  note TEXT,
  article_ids_json TEXT NOT NULL,
  created_at TEXT NOT NULL
);
-- interpretation_notes: 사용자(법무 담당)가 확인한 해석. 그 조문이 근거로 찾아지면 '검토된 해석'으로 함께 보이고 AI 설명의 근거가 된다.
CREATE TABLE interpretation_notes (
  id TEXT PRIMARY KEY,
  article_ids_json TEXT NOT NULL,
  title TEXT NOT NULL,
  text TEXT NOT NULL,
  origin TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
