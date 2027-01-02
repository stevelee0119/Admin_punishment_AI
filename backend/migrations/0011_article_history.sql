-- 조문의 개정·부칙(적용 시점)과 글을 아는 첫날(2027-01-02, retrieval/asof.py). 자료 패키지를 넣을 때 채운다.
ALTER TABLE source_articles ADD COLUMN history_json TEXT;
