-- 0001_init: 확장, 테이블, 인덱스
-- {{EMBEDDING_DIM}} 은 마이그레이션 실행기가 환경 변수 EMBEDDING_DIM 값으로 치환한다.

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Auth.js(@auth/drizzle-adapter)가 쓰는 테이블 -------------------------------
CREATE TABLE users (
  id             text PRIMARY KEY DEFAULT gen_random_uuid()::text,
  email          text UNIQUE,
  name           text,
  "emailVerified" timestamptz,
  image          text,
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE accounts (
  "userId"            text NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  type                text NOT NULL,
  provider            text NOT NULL,
  "providerAccountId" text NOT NULL,
  refresh_token       text,
  access_token        text,
  expires_at          integer,
  token_type          text,
  scope               text,
  id_token            text,
  session_state       text,
  PRIMARY KEY (provider, "providerAccountId")
);

CREATE TABLE sessions (
  "sessionToken" text PRIMARY KEY,
  "userId"       text NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires        timestamptz NOT NULL
);

CREATE TABLE verification_tokens (
  identifier text NOT NULL,
  token      text NOT NULL,
  expires    timestamptz NOT NULL,
  PRIMARY KEY (identifier, token)
);

-- 서비스 테이블 ---------------------------------------------------------------
CREATE TABLE documents (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id       text NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  filename      text NOT NULL,
  file_type     text NOT NULL CHECK (file_type IN ('pdf','docx','xlsx','hwp','hwpx')),
  size_bytes    bigint NOT NULL,
  status        text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','processing','ready','failed')),
  error         text,
  original_path text NOT NULL,
  pdf_path      text,
  page_count    integer,
  summary       text,
  keywords      text[],
  searchable    boolean,
  attempts      integer NOT NULL DEFAULT 0,
  started_at    timestamptz,
  finished_at   timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX documents_user_created_idx ON documents (user_id, created_at DESC);
CREATE INDEX documents_status_idx ON documents (status);

CREATE TABLE chunks (
  id          bigserial PRIMARY KEY,
  document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  user_id     text NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  seq         integer NOT NULL,
  content     text NOT NULL,
  page        integer,
  locator     text,
  embedding   vector({{EMBEDDING_DIM}}),
  UNIQUE (document_id, seq)
);
CREATE INDEX chunks_user_document_idx ON chunks (user_id, document_id);
CREATE INDEX chunks_embedding_hnsw_idx ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX chunks_content_trgm_idx ON chunks USING gin (content gin_trgm_ops);

CREATE TABLE conversations (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id    text NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  title      text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX conversations_user_created_idx ON conversations (user_id, created_at DESC);

CREATE TABLE messages (
  id              bigserial PRIMARY KEY,
  conversation_id uuid NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  user_id         text NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role            text NOT NULL CHECK (role IN ('user','assistant')),
  content         text NOT NULL,
  citations       jsonb NOT NULL DEFAULT '[]'::jsonb,
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX messages_conversation_idx ON messages (conversation_id, id);
CREATE INDEX messages_user_idx ON messages (user_id);

CREATE TABLE usage_daily (
  user_id   text NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  date      date NOT NULL,
  questions integer NOT NULL DEFAULT 0,
  uploads   integer NOT NULL DEFAULT 0,
  PRIMARY KEY (user_id, date)
);
