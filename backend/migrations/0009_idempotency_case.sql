-- 재시도용 응답 기록에 사건을 잇는다(2026-12-17 점검): 응답 본문에 대화·사건 내용이 들어 있어 사건을 지울 때 함께 지운다.
-- 예전 기록은 어느 사건 것인지 알 수 없고 재시도 동안만 쓰므로 비운다.
DELETE FROM idempotency_keys;
ALTER TABLE idempotency_keys ADD COLUMN case_id TEXT REFERENCES cases(id) ON DELETE CASCADE;
CREATE INDEX idx_idempotency_case ON idempotency_keys(case_id);
