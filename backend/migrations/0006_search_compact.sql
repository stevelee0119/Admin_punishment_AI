-- 계획 4 Task 3: 띄어쓰기 무시 검색. 제목+본문에서 공백·줄바꿈·탭을 지운 사본을 trigram으로 색인한다.
CREATE VIRTUAL TABLE source_articles_compact_fts USING fts5(article_id UNINDEXED, body, tokenize = 'trigram');
INSERT INTO source_articles_compact_fts(article_id, body)
  SELECT id, replace(replace(replace(replace(title || text, ' ', ''), char(10), ''), char(13), ''), char(9), '') FROM source_articles;
