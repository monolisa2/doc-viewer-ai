-- 모아 허브 저장소 (D1). 여러 번 돌려도 안전하다.
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, name TEXT, tok TEXT UNIQUE, created INTEGER, seen INTEGER);
CREATE TABLE IF NOT EXISTS notes (
  uid TEXT PRIMARY KEY, title TEXT, body TEXT, kind TEXT, grp TEXT,
  created INTEGER, updated INTEGER, deleted INTEGER DEFAULT 0,
  src TEXT, secs REAL, audio TEXT, audio_parts INTEGER DEFAULT 0, audio_size INTEGER DEFAULT 0,
  stt TEXT, auto TEXT, dev TEXT, srv INTEGER
);
CREATE INDEX IF NOT EXISTS notes_srv ON notes(srv);
CREATE TABLE IF NOT EXISTS audio (uid TEXT, idx INTEGER, data BLOB, PRIMARY KEY (uid, idx));
CREATE TABLE IF NOT EXISTS stt (uid TEXT, idx INTEGER, start REAL, text TEXT, PRIMARY KEY (uid, idx));
