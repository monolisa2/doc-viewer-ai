"""색인 저장소(SQLite 파일 하나). 파일 목록, 문서 조각(글·위치·뜻 벡터), 키워드 색인을 둔다.

키워드 색인은 FTS5 trigram 이라 한국어처럼 띄어쓰기가 들쭉날쭉한 글도 부분 일치로 찾는다.
조각마다 공백을 모두 뺀 글(flat)을 따로 두어 "2026 년"과 "2026년"을 같게 본다.
"""
from __future__ import annotations

import re
import sqlite3
import threading
from pathlib import Path

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS folders (path TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS files (
  id INTEGER PRIMARY KEY,
  path TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL,
  flat_name TEXT NOT NULL,
  kind TEXT NOT NULL,
  size INTEGER NOT NULL,
  mtime REAL NOT NULL,
  status TEXT NOT NULL,           -- ok | error
  error TEXT,
  indexed_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS chunks (
  id INTEGER PRIMARY KEY,
  file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
  seq INTEGER NOT NULL,
  loc TEXT,
  text TEXT NOT NULL,
  flat TEXT NOT NULL,
  emb BLOB
);
CREATE INDEX IF NOT EXISTS chunks_file ON chunks(file_id);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(flat, content='chunks', content_rowid='id', tokenize='trigram');
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
  INSERT INTO chunks_fts(rowid, flat) VALUES (new.id, new.flat);
END;
CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
  INSERT INTO chunks_fts(chunks_fts, rowid, flat) VALUES ('delete', old.id, old.flat);
END;
"""


def flatten(s: str) -> str:
    """공백을 모두 빼고 영문은 소문자로. 키워드 비교용."""
    return re.sub(r"\s+", "", s).lower()


class Store:
    def __init__(self, db_path: Path):
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.path = db_path
        self.conn = sqlite3.connect(db_path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.executescript(SCHEMA)
        self.lock = threading.RLock()
        self.version = 0  # 조각이 바뀔 때마다 올림(검색 쪽 벡터 캐시 갱신용)

    def q(self, sql: str, args=()) -> list[sqlite3.Row]:
        with self.lock:
            return self.conn.execute(sql, args).fetchall()

    def x(self, sql: str, args=()) -> sqlite3.Cursor:
        with self.lock:
            return self.conn.execute(sql, args)

    # ---- 폴더
    def folders(self) -> list[str]:
        return [r["path"] for r in self.q("SELECT path FROM folders ORDER BY path")]

    def add_folder(self, path: str):
        self.x("INSERT OR IGNORE INTO folders(path) VALUES (?)", (path,))

    def remove_folder(self, path: str):
        with self.lock:
            self.x("DELETE FROM folders WHERE path = ?", (path,))
            prefix = path.rstrip("\\/")
            ids = [r["id"] for r in self.q("SELECT id, path FROM files") if _under(r["path"], prefix)]
            self.delete_files(ids)

    # ---- 설정
    def get(self, key: str, default: str | None = None) -> str | None:
        r = self.q("SELECT value FROM settings WHERE key = ?", (key,))
        return r[0]["value"] if r else default

    def set(self, key: str, value: str):
        self.x("INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))

    # ---- 파일·조각
    def known(self) -> dict[str, tuple[int, int, float]]:
        return {r["path"]: (r["id"], r["size"], r["mtime"]) for r in self.q("SELECT id, path, size, mtime FROM files")}

    def delete_files(self, ids: list[int]):
        if not ids:
            return
        with self.lock:
            self.conn.execute("BEGIN")
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                marks = ",".join("?" * len(part))
                self.conn.execute(f"DELETE FROM chunks WHERE file_id IN ({marks})", part)
                self.conn.execute(f"DELETE FROM files WHERE id IN ({marks})", part)
            self.conn.execute("COMMIT")
            self.version += 1

    def save_file(self, path: str, name: str, kind: str, size: int, mtime: float, now: float,
                  chunks: list[tuple[str | None, str, bytes | None]], error: str | None):
        """파일 하나의 색인을 통째로 바꾼다(옛 조각은 지움)."""
        with self.lock:
            self.conn.execute("BEGIN")
            try:
                self.conn.execute("DELETE FROM chunks WHERE file_id IN (SELECT id FROM files WHERE path = ?)", (path,))
                self.conn.execute(
                    "INSERT INTO files(path, name, flat_name, kind, size, mtime, status, error, indexed_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET name=excluded.name, flat_name=excluded.flat_name, "
                    "kind=excluded.kind, size=excluded.size, mtime=excluded.mtime, status=excluded.status, error=excluded.error, "
                    "indexed_at=excluded.indexed_at",
                    (path, name, flatten(name), kind, size, mtime, "error" if error else "ok", error, now),
                )
                fid = self.conn.execute("SELECT id FROM files WHERE path = ?", (path,)).fetchone()["id"]
                self.conn.executemany(
                    "INSERT INTO chunks(file_id, seq, loc, text, flat, emb) VALUES (?,?,?,?,?,?)",
                    [(fid, i, loc, text, flatten(text), emb) for i, (loc, text, emb) in enumerate(chunks)],
                )
                self.conn.execute("COMMIT")
            except Exception:
                self.conn.execute("ROLLBACK")
                raise
            self.version += 1

    def stats(self) -> dict:
        r = self.q("SELECT count(*) AS n, sum(status='ok') AS ok, sum(status='error') AS err FROM files")[0]
        c = self.q("SELECT count(*) AS n FROM chunks")[0]
        return {"files": r["n"] or 0, "ok": r["ok"] or 0, "errors": r["err"] or 0, "chunks": c["n"] or 0}

    def errors(self, limit: int = 200) -> list[dict]:
        return [dict(r) for r in self.q("SELECT path, name, error FROM files WHERE status = 'error' ORDER BY name LIMIT ?", (limit,))]

    def close(self):
        with self.lock:
            self.conn.close()


def _under(path: str, folder: str) -> bool:
    p = path.replace("\\", "/").lower()
    f = folder.replace("\\", "/").lower().rstrip("/")
    return p == f or p.startswith(f + "/")
