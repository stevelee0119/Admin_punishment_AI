-- 자료 묶음(2027-01-03 자동 업데이트 설계 10절): 법령·참고자료·판례·해석을 번호 하나로 바꾼다.
-- 조문은 지금처럼 source_articles에 두고, 묶음 번호(bundle)와 파일에서 바로 읽던 판례(precedents)·해석(notes)을 여기에 둔다.
CREATE TABLE content_documents (
  name TEXT PRIMARY KEY,
  version TEXT NOT NULL,
  body_json TEXT NOT NULL
);
