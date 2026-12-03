-- PRD §6.2 content_packages / source_articles 및 서식 목록, FTS5 trigram 색인(§9.4).
-- 비공개 자료도 들어갈 수 있으므로 색인은 암호화 DB 안에 둔다.
CREATE TABLE content_packages (
  id TEXT PRIMARY KEY,
  version TEXT NOT NULL,
  digest TEXT NOT NULL,
  issuer TEXT NOT NULL,
  installed_at TEXT NOT NULL,
  review_state TEXT NOT NULL CHECK (review_state IN ('draft','under_review','reviewed','retired')),
  effective_metadata_json TEXT NOT NULL
);

CREATE TABLE source_articles (
  id TEXT PRIMARY KEY,
  package_id TEXT NOT NULL REFERENCES content_packages(id),
  doc_id TEXT NOT NULL,
  document_name TEXT NOT NULL,
  document_kind TEXT NOT NULL,
  article_locator TEXT NOT NULL,
  title TEXT NOT NULL,
  chapter TEXT,
  text TEXT NOT NULL,
  effective_from TEXT,
  effective_to TEXT,
  source_url TEXT NOT NULL,
  source_origin TEXT NOT NULL,
  retrieved_at TEXT NOT NULL,
  review_state TEXT NOT NULL
);
CREATE INDEX ix_articles_doc ON source_articles(doc_id, article_locator);

CREATE TABLE source_attachments (
  id TEXT PRIMARY KEY,
  package_id TEXT NOT NULL REFERENCES content_packages(id),
  doc_id TEXT NOT NULL,
  document_name TEXT NOT NULL,
  kind TEXT NOT NULL,
  number TEXT NOT NULL,
  title TEXT NOT NULL,
  files_json TEXT NOT NULL,
  review_state TEXT NOT NULL
);

CREATE VIRTUAL TABLE source_articles_fts USING fts5(
  article_id UNINDEXED, document_name, title, text, tokenize = 'trigram'
);
