-- 판정과 문서 판이 어느 프로그램·자료로 만들어졌는지(2027-01-02, version.made_by). 이 열이 생기기 전 것은 NULL.
ALTER TABLE rule_evaluations ADD COLUMN made_by TEXT;
ALTER TABLE document_versions ADD COLUMN made_by TEXT;
