-- 파일 형식 변환(워드·PDF·한글 등). 결과 파일은 만든 뒤 24시간 동안만 보관한다.
CREATE TABLE conversions (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id      text NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  filename     text NOT NULL,
  source_type  text NOT NULL CHECK (source_type IN ('pdf','docx','xlsx','hwp','hwpx')),
  target_type  text NOT NULL CHECK (target_type IN ('pdf','docx','hwp','hwpx')),
  size_bytes   bigint NOT NULL,
  status       text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','processing','ready','failed')),
  error        text,
  source_path  text NOT NULL,
  result_path  text,
  result_bytes bigint,
  attempts     integer NOT NULL DEFAULT 0,
  started_at   timestamptz,
  finished_at  timestamptz,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX conversions_user_created_idx ON conversions (user_id, created_at DESC);
CREATE INDEX conversions_status_idx ON conversions (status);

ALTER TABLE usage_daily ADD COLUMN conversions integer NOT NULL DEFAULT 0;
