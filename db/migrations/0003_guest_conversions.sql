-- 로그인 없이 파일 변환: 비회원은 브라우저 쿠키(무작위 값)의 해시(guest_id)로 자기 변환만 본다.
ALTER TABLE conversions ALTER COLUMN user_id DROP NOT NULL;
ALTER TABLE conversions ADD COLUMN guest_id text;
ALTER TABLE conversions ADD CONSTRAINT conversions_owner_chk CHECK ((user_id IS NULL) <> (guest_id IS NULL));
CREATE INDEX conversions_guest_created_idx ON conversions (guest_id, created_at DESC) WHERE guest_id IS NOT NULL;

-- 비회원 하루 변환 한도. key 는 접속 IP 해시(프록시 뒤) 또는 비회원 ID.
CREATE TABLE guest_usage (
  key         text NOT NULL,
  date        date NOT NULL,
  conversions integer NOT NULL DEFAULT 0,
  PRIMARY KEY (key, date)
);
