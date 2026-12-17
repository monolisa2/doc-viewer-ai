"""색인 저장소(SQLite 파일 하나). 파일 목록, 문서 조각(글·위치·뜻 벡터), 키워드 색인을 둔다.

키워드 색인은 FTS5 trigram 이라 한국어처럼 띄어쓰기가 들쭉날쭉한 글도 부분 일치로 찾는다.
조각마다 공백을 모두 뺀 글(flat)을 따로 두어 "2026 년"과 "2026년"을 같게 본다.
"""
from __future__ import annotations

import re
import sqlite3
import threading
import time
import uuid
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
  status TEXT NOT NULL,           -- ok | error | skip(글자 없는 그림)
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
-- 이름으로 찾기: 고른 폴더 안의 모든 파일(문서가 아니어도)
CREATE TABLE IF NOT EXISTS names (
  path TEXT PRIMARY KEY, name TEXT NOT NULL, flat_name TEXT NOT NULL, ext TEXT NOT NULL, size INTEGER NOT NULL, mtime REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS notes (
  id INTEGER PRIMARY KEY, title TEXT NOT NULL DEFAULT '', body TEXT NOT NULL DEFAULT '', flat TEXT NOT NULL DEFAULT '',
  pinned INTEGER NOT NULL DEFAULT 0, created REAL NOT NULL, updated REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS favs (path TEXT PRIMARY KEY, added REAL NOT NULL);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(flat, content='chunks', content_rowid='id', tokenize='trigram');
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
  INSERT INTO chunks_fts(rowid, flat) VALUES (new.id, new.flat);
END;
CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
  INSERT INTO chunks_fts(chunks_fts, rowid, flat) VALUES ('delete', old.id, old.flat);
END;
"""


SAVE_BATCH = 200       # 한 번에 저장하는 조각 수(긴 문서를 저장하는 동안에도 화면이 기다리지 않게)
EMBED_PER_FILE = 24   # 문서 하나에서 뜻 벡터를 붙이는 조각 수(앞에서부터, 약 1만 자). 문서가 수만 개여도 하루 안에 끝나고 메모리를 덜 쓰게


def clean_text(s: str) -> str:
    return s.encode("utf-8", "replace").decode("utf-8").replace("\x00", "")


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
        self.version = 0  # 조각이 바뀔 때마다 올림
        # eseq: 뜻 벡터를 붙인 차례. 검색 쪽이 "지난번 이후에 붙은 벡터"만 더 읽을 수 있게 한다.
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(chunks)")}
        if "eseq" not in cols:
            self.conn.execute("ALTER TABLE chunks ADD COLUMN eseq INTEGER")
            self.conn.execute("UPDATE chunks SET eseq = id WHERE emb IS NOT NULL")
        self.conn.execute("CREATE INDEX IF NOT EXISTS chunks_eseq ON chunks(eseq)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS chunks_noemb ON chunks(id) WHERE emb IS NULL")
        self.conn.execute("CREATE INDEX IF NOT EXISTS files_status ON files(status)")
        ncols = {r[1] for r in self.conn.execute("PRAGMA table_info(notes)")}
        if "grp" not in ncols:        # 메모 그룹·알림(나중에 생긴 칸)
            self.conn.execute("ALTER TABLE notes ADD COLUMN grp TEXT NOT NULL DEFAULT ''")
            self.conn.execute("ALTER TABLE notes ADD COLUMN alarm REAL NOT NULL DEFAULT 0")
        if "uid" not in ncols:        # 모아 허브와 맞추기(나중에 생긴 칸)
            for c in ("uid TEXT", "dirty INTEGER NOT NULL DEFAULT 1", "kind TEXT NOT NULL DEFAULT ''", "src TEXT", "hub_audio TEXT"):
                self.conn.execute(f"ALTER TABLE notes ADD COLUMN {c}")
        self.conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS notes_uid ON notes(uid)")
        self.conn.execute("CREATE TABLE IF NOT EXISTS note_tombs (uid TEXT PRIMARY KEY, at REAL NOT NULL)")
        for (nid,) in self.conn.execute("SELECT id FROM notes WHERE uid IS NULL").fetchall():
            self.conn.execute("UPDATE notes SET uid = ? WHERE id = ?", (str(uuid.uuid4()), nid))
        self.eseq = self.conn.execute("SELECT coalesce(max(eseq), 0) FROM chunks").fetchone()[0]
        self.removed = 0  # 지운 조각 수(검색 쪽이 벡터 캐시를 언제 새로 짤지 정하는 데 씀)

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
            gone = [(r["path"],) for r in self.q("SELECT path FROM names") if _under(r["path"], prefix)]
            self.conn.executemany("DELETE FROM names WHERE path = ?", gone)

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
                self.removed += self.conn.execute(f"DELETE FROM chunks WHERE file_id IN ({marks})", part).rowcount
                self.conn.execute(f"DELETE FROM files WHERE id IN ({marks})", part)
            self.conn.execute("COMMIT")
            self.version += 1

    def save_file(self, path: str, name: str, kind: str, size: int, mtime: float, now: float,
                  chunks: list[tuple[str | None, str, bytes | None]], error: str | None, status: str | None = None):
        """파일 하나의 색인을 통째로 바꾼다(옛 조각은 지움)."""
        # 깨진 글자(짝 없는 대리 문자·NUL)가 섞이면 저장이 실패하므로 미리 바꾼다.
        name = clean_text(name)
        chunks = [(clean_text(loc) if loc else loc, clean_text(text), emb) for loc, text, emb in chunks]
        final = status or ("error" if error else "ok")
        rows_all = []
        first = chunks[:SAVE_BATCH]
        # 조각이 많으면 여러 번에 나눠 넣는다. 다 넣기 전에는 mtime 을 -1 로 두어, 중간에 꺼지면 다음에 다시 읽게 한다.
        many = len(chunks) > SAVE_BATCH
        with self.lock:
            self.conn.execute("BEGIN")
            try:
                self.removed += self.conn.execute("DELETE FROM chunks WHERE file_id IN (SELECT id FROM files WHERE path = ?)", (path,)).rowcount
                self.conn.execute(
                    "INSERT INTO files(path, name, flat_name, kind, size, mtime, status, error, indexed_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(path) DO UPDATE SET name=excluded.name, flat_name=excluded.flat_name, "
                    "kind=excluded.kind, size=excluded.size, mtime=excluded.mtime, status=excluded.status, error=excluded.error, "
                    "indexed_at=excluded.indexed_at",
                    (path, name, flatten(name), kind, size, -1.0 if many else mtime, final, error, now),
                )
                fid = self.conn.execute("SELECT id FROM files WHERE path = ?", (path,)).fetchone()["id"]
                self._insert_chunks(fid, 0, first)
                self.conn.execute("COMMIT")
            except Exception:
                self.conn.execute("ROLLBACK")
                raise
        for start in range(SAVE_BATCH, len(chunks), SAVE_BATCH):
            with self.lock:
                self.conn.execute("BEGIN")
                try:
                    self._insert_chunks(fid, start, chunks[start:start + SAVE_BATCH])
                    if start + SAVE_BATCH >= len(chunks):
                        self.conn.execute("UPDATE files SET mtime = ? WHERE id = ?", (mtime, fid))
                    self.conn.execute("COMMIT")
                except Exception:
                    self.conn.execute("ROLLBACK")
                    raise
        with self.lock:
            self.version += 1

    def _insert_chunks(self, fid: int, start: int, part: list):
        rows = []
        for i, (loc, text, emb) in enumerate(part, start):
            if emb is not None:
                self.eseq += 1
            rows.append((fid, i, loc, text, flatten(text), emb, self.eseq if emb is not None else None))
        self.conn.executemany("INSERT INTO chunks(file_id, seq, loc, text, flat, emb, eseq) VALUES (?,?,?,?,?,?,?)", rows)

    # ---- 뜻 벡터(나중에 붙이기)
    def pending_ids(self, limit: int) -> list[int]:
        """아직 뜻 벡터가 없는 조각(최근에 고친 문서 먼저). 문서마다 앞쪽 EMBED_PER_FILE 조각까지만 뜻 벡터를 붙인다:
        아주 긴 문서도 낱말로는 끝까지 찾아지고, 뜻으로 찾기는 앞부분에서 된다."""
        return [r["id"] for r in self.q(
            "SELECT c.id FROM chunks c JOIN files f ON f.id = c.file_id WHERE c.emb IS NULL AND c.seq < ? ORDER BY f.mtime DESC, c.id LIMIT ?",
            (EMBED_PER_FILE, limit))]

    def chunks_for_embed(self, ids: list[int]) -> list[sqlite3.Row]:
        marks = ",".join("?" * len(ids))
        return self.q(f"SELECT c.id, c.text, f.name FROM chunks c JOIN files f ON f.id = c.file_id WHERE c.emb IS NULL AND c.id IN ({marks})", ids)

    def count_pending(self) -> int:
        return self.q("SELECT count(*) AS n FROM chunks WHERE emb IS NULL AND seq < ?", (EMBED_PER_FILE,))[0]["n"]

    def set_embs(self, rows: list[tuple[int, bytes]]):
        with self.lock:
            self.conn.execute("BEGIN")
            out = []
            for cid, emb in rows:
                self.eseq += 1
                out.append((emb, self.eseq, cid))
            self.conn.executemany("UPDATE chunks SET emb = ?, eseq = ? WHERE id = ?", out)
            self.conn.execute("COMMIT")
            self.version += 1

    # ---- 이름으로 찾기
    def replace_names(self, rows: list[tuple[str, str, int, float]]):
        """(경로, 이름, 크기, 고친 때) 목록에 맞춘다. 바뀐 것만 고쳐 쓴다(파일이 많아도 빠르게)."""
        with self.lock:
            old = {r["path"]: (r["size"], r["mtime"]) for r in self.conn.execute("SELECT path, size, mtime FROM names")}
            new = {p: (n, sz, mt) for p, n, sz, mt in rows}
            gone = [(p,) for p in old if p not in new]
            put = [(p, n, flatten(n), (n.rsplit(".", 1)[1].lower() if "." in n else ""), sz, mt)
                   for p, (n, sz, mt) in new.items() if old.get(p) != (sz, mt)]
            if not gone and not put:
                return
            self.conn.execute("BEGIN")
            self.conn.executemany("DELETE FROM names WHERE path = ?", gone)
            self.conn.executemany("INSERT OR REPLACE INTO names(path, name, flat_name, ext, size, mtime) VALUES (?,?,?,?,?,?)", put)
            self.conn.execute("COMMIT")

    def find_names(self, query: str, limit: int = 200) -> list[dict]:
        terms = [flatten(t) for t in query.split() if t.strip()]
        if not terms:
            return []
        where = " AND ".join("flat_name LIKE ? ESCAPE '\\'" for _ in terms)
        args = ["%" + t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" for t in terms]
        return [dict(r) for r in self.q(f"SELECT path, name, ext, size, mtime FROM names WHERE {where} ORDER BY mtime DESC LIMIT ?", args + [limit])]

    # ---- 메모
    def notes(self, query: str = "", grp: str | None = None) -> list[dict]:
        terms = [flatten(t) for t in query.split() if t.strip()]
        where = " AND ".join("flat LIKE ?" for _ in terms) or "1"
        args = [f"%{t}%" for t in terms]
        if grp is not None:
            where += " AND grp = ?"
            args.append(grp)
        rows = self.q(f"SELECT id, title, substr(body, 1, 140) AS head, pinned, updated, grp, alarm FROM notes WHERE {where} ORDER BY pinned DESC, updated DESC LIMIT 500", args)
        return [dict(r) for r in rows]

    def note_groups(self) -> list[str]:
        return [r["grp"] for r in self.q("SELECT grp, count(*) AS n FROM notes WHERE grp != '' GROUP BY grp ORDER BY n DESC, grp LIMIT 100")]

    def note(self, note_id: int) -> dict | None:
        r = self.q("SELECT id, uid, title, body, pinned, created, updated, grp, alarm, kind, hub_audio FROM notes WHERE id = ?", (note_id,))
        return dict(r[0]) if r else None

    def save_note(self, note_id: int | None, title: str, body: str, pinned: bool, now: float, grp: str | None = None, alarm: float | None = None, kind: str = "", src: str | None = None) -> int:
        flat = flatten(title + body)
        with self.lock:
            if note_id and self.q("SELECT 1 FROM notes WHERE id = ?", (note_id,)):
                self.x("UPDATE notes SET title=?, body=?, flat=?, pinned=?, updated=?, dirty=1 WHERE id=?", (title, body, flat, int(pinned), now, note_id))
            else:
                note_id = self.x("INSERT INTO notes(title, body, flat, pinned, created, updated, uid, dirty, kind, src) VALUES (?,?,?,?,?,?,?,1,?,?)",
                                 (title, body, flat, int(pinned), now, now, str(uuid.uuid4()), kind, src)).lastrowid
            if grp is not None:
                self.x("UPDATE notes SET grp = ? WHERE id = ?", (grp, note_id))
            if alarm is not None:
                self.x("UPDATE notes SET alarm = ? WHERE id = ?", (alarm, note_id))
            return note_id

    def due_alarms(self, now: float) -> list[dict]:
        """울릴 때가 된 알림을 꺼내고 지운다(한 번만 울린다)."""
        with self.lock:
            rows = [dict(r) for r in self.q("SELECT id, title, substr(body, 1, 80) AS head, alarm FROM notes WHERE alarm > 0 AND alarm <= ?", (now,))]
            if rows:
                self.x("UPDATE notes SET alarm = 0 WHERE alarm > 0 AND alarm <= ?", (now,))
            return rows

    def all_notes(self) -> list[dict]:
        return [dict(r) for r in self.q("SELECT id, title, body, updated FROM notes ORDER BY updated DESC")]

    def delete_note(self, note_id: int):
        with self.lock:
            r = self.q("SELECT uid FROM notes WHERE id = ?", (note_id,))
            if r and r[0]["uid"]:
                self.x("INSERT OR REPLACE INTO note_tombs(uid, at) VALUES (?, ?)", (r[0]["uid"], time.time()))
            self.x("DELETE FROM notes WHERE id = ?", (note_id,))

    # ---- 모아 허브와 맞추기. 허브의 시각은 1000분의 1초, 여기는 초.
    def hub_dirty(self) -> list[dict]:
        return [dict(r) for r in self.q("SELECT id, uid, title, body, grp, kind, src, created, updated FROM notes WHERE dirty = 1 AND uid IS NOT NULL AND (title != '' OR body != '') LIMIT 200")]

    def hub_clean(self, uid: str, updated: float):
        self.x("UPDATE notes SET dirty = 0 WHERE uid = ? AND updated = ?", (uid, updated))

    def hub_tombs(self) -> list[dict]:
        return [dict(r) for r in self.q("SELECT uid, at FROM note_tombs LIMIT 200")]

    def hub_tomb_done(self, uid: str):
        self.x("DELETE FROM note_tombs WHERE uid = ?", (uid,))

    def hub_merge(self, r: dict, groups: dict) -> tuple[str, int | None]:
        """허브에서 받은 메모 하나를 반영한다. ("new"|"upd"|"del"|"keep", 메모 번호)"""
        with self.lock:
            cur = self.q("SELECT id, dirty, updated FROM notes WHERE uid = ?", (r["uid"],))
            cur = dict(cur[0]) if cur else None
            if r.get("deleted"):
                if cur:
                    self.x("DELETE FROM notes WHERE id = ?", (cur["id"],))
                return "del", None
            upd = (r.get("updated") or 0) / 1000
            if cur and cur["dirty"] and cur["updated"] > upd:          # 여기서 더 나중에 고친 것은 남긴다
                return "keep", cur["id"]
            title, body, kind = str(r.get("title") or ""), str(r.get("body") or ""), str(r.get("kind") or "")
            grp = str(r.get("grp") or "") or groups.get(kind, "")
            vals = (title, body, flatten(title + body), grp, kind, r.get("src"), r.get("audio"), (r.get("created") or 0) / 1000 or upd, upd)
            if cur:
                self.x("UPDATE notes SET title=?, body=?, flat=?, grp=?, kind=?, src=?, hub_audio=?, created=?, updated=?, dirty=0 WHERE id=?", vals + (cur["id"],))
                return "upd", cur["id"]
            nid = self.x("INSERT INTO notes(title, body, flat, grp, kind, src, hub_audio, created, updated, dirty, uid) VALUES (?,?,?,?,?,?,?,?,?,0,?)", vals + (r["uid"],)).lastrowid
            return "new", nid

    # ---- 즐겨찾기
    def set_fav(self, path: str, on: bool, now: float):
        if on:
            self.x("INSERT OR IGNORE INTO favs(path, added) VALUES (?, ?)", (path, now))
        else:
            self.x("DELETE FROM favs WHERE path = ?", (path,))

    def favs(self) -> list[dict]:
        return [dict(r) for r in self.q("SELECT f.id, f.path, f.name, f.kind, f.mtime FROM favs v JOIN files f ON f.path = v.path ORDER BY v.added DESC LIMIT 60")]

    def stats(self) -> dict:
        r = self.q("SELECT count(*) AS n, sum(status='ok') AS ok, sum(status='error') AS err FROM files")[0]
        c = self.q("SELECT count(*) AS n FROM chunks")[0]
        e = self.q("SELECT count(*) AS n FROM chunks WHERE emb IS NULL AND seq < ?", (EMBED_PER_FILE,))[0]
        n = self.q("SELECT count(*) AS n FROM names")[0]
        return {"found": int(self.get("found") or 0), "files": r["n"] or 0, "ok": r["ok"] or 0, "errors": r["err"] or 0, "chunks": c["n"] or 0, "pending": e["n"] or 0, "names": n["n"] or 0}

    def errors(self, limit: int = 200) -> list[dict]:
        return [dict(r) for r in self.q("SELECT path, name, error FROM files WHERE status = 'error' ORDER BY name LIMIT ?", (limit,))]

    def close(self):
        with self.lock:
            self.conn.close()


def _under(path: str, folder: str) -> bool:
    p = path.replace("\\", "/").lower()
    f = folder.replace("\\", "/").lower().rstrip("/")
    return p == f or p.startswith(f + "/")
