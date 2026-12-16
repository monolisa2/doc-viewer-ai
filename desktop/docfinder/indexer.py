"""색인 만들기: 고른 폴더를 돌며 바뀐 파일만 다시 읽어 조각으로 나누고 뜻 벡터를 붙인다.
지워진 파일은 색인에서도 뺀다. 한 번에 하나의 작업만 돌고, 진행 상황은 status 로 본다."""
from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path

import numpy as np

from .embed import Embedder
from .extract import ReadError, file_type, read
from .store import Store

MAX_FILE = 100 * 1024 * 1024
MAX_NAMES = 500_000  # 이름 색인에 담는 파일 수 한도
CHUNK = 500
OVERLAP = 80
# 사용자 문서가 아닌 폴더는 건너뛴다.
SKIP_DIRS = {
    "node_modules", ".git", ".svn", "__pycache__", "$recycle.bin", "system volume information", "appdata",
    "windows", "program files", "program files (x86)", "programdata", ".venv", "venv", ".cache",
}


def chunk_text(text: str, size: int = CHUNK, overlap: int = OVERLAP) -> list[str]:
    """문단 경계를 지키며 size 글자 안팎으로 자르고, 앞 조각 끝 overlap 글자를 다음 조각 앞에 붙인다."""
    paras = [p.strip() for p in re.split(r"\n+", text) if p.strip()]
    pieces: list[str] = []
    for p in paras:
        while len(p) > size:
            cut = max(p.rfind(" ", 0, size), p.rfind(".", 0, size), p.rfind("다", 0, size))
            cut = cut + 1 if cut > size // 2 else size
            pieces.append(p[:cut].strip())
            p = p[cut:].strip()
        if p:
            pieces.append(p)
    out: list[str] = []
    cur = ""
    for p in pieces:
        if cur and len(cur) + 1 + len(p) > size:
            out.append(cur)
            tail = cur[-overlap:]
            cur = f"{tail[tail.find(' ') + 1:] if ' ' in tail else tail}\n{p}"
        else:
            cur = f"{cur}\n{p}" if cur else p
    if cur:
        out.append(cur)
    return out


class Indexer:
    def __init__(self, store: Store, embedder: Embedder | None):
        self.store = store
        self.embedder = embedder
        self.lock = threading.Lock()
        self.stop_flag = threading.Event()
        self.status = {"running": False, "phase": "idle", "done": 0, "total": 0, "current": "", "last_run": None, "last_added": 0}

    # 폴더 아래의 파일(숨김·시스템 폴더 제외). every=True 면 문서가 아닌 파일도 준다(이름으로 찾기용).
    def walk(self, folders: list[str], every: bool = False):
        for root in folders:
            if not os.path.isdir(root):
                continue
            for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
                dirnames[:] = [d for d in dirnames if not d.startswith((".", "~$")) and d.lower() not in SKIP_DIRS]
                for fn in filenames:
                    if fn.startswith("~$"):  # 오피스 임시 파일
                        continue
                    p = Path(dirpath) / fn
                    if every or file_type(p):
                        yield p

    def run(self) -> bool:
        """한 번 훑는다. 이미 돌고 있으면 False."""
        if not self.lock.acquire(blocking=False):
            return False
        try:
            self.stop_flag.clear()
            st = self.status
            st.update(running=True, phase="scan", done=0, total=0, current="", last_added=0)
            known = self.store.known()
            seen: set[str] = set()
            todo: list[tuple[Path, int, float]] = []
            names: list[tuple[str, str, int, float]] = []
            for p in self.walk(self.store.folders(), every=True):
                try:
                    s = p.stat()
                except OSError:
                    continue
                if len(names) < MAX_NAMES:
                    names.append((str(p), p.name, s.st_size, s.st_mtime))
                if not file_type(p):
                    continue
                key = str(p)
                seen.add(key)
                if s.st_size > MAX_FILE:
                    continue
                old = known.get(key)
                if old and old[1] == s.st_size and abs(old[2] - s.st_mtime) < 1e-3:
                    continue
                todo.append((p, s.st_size, s.st_mtime))
            self.store.replace_names(names)
            gone = [v[0] for k, v in known.items() if k not in seen]
            self.store.delete_files(gone)
            # 최근에 고친 파일부터 읽는다(먼저 찾을 가능성이 높음).
            todo.sort(key=lambda t: -t[2])
            st.update(phase="index", total=len(todo))
            for p, size, mtime in todo:
                if self.stop_flag.is_set():
                    break
                st["current"] = p.name
                self.index_file(p, size, mtime)
                st["done"] += 1
            st["last_added"] = st["done"]
            return True
        finally:
            self.status.update(running=False, phase="idle", current="", last_run=time.time())
            self.lock.release()

    def index_file(self, p: Path, size: int, mtime: float):
        kind = file_type(p) or "txt"
        chunks: list[tuple[str | None, str, bytes | None]] = []
        error = None
        try:
            for part in read(p):
                for c in chunk_text(part.text):
                    chunks.append((part.where, c, None))
            if not chunks:
                error = "읽을 수 있는 글자가 없습니다."
        except ReadError as e:
            error = str(e)
        except Exception as e:  # 파일 하나 때문에 전체가 멈추지 않게
            error = f"읽는 중 오류: {type(e).__name__}"
        if chunks and self.embedder:
            vecs = self.embedder.encode([f"{p.stem}\n{c[1]}" for c in chunks])
            chunks = [(loc, text, v.astype(np.float16).tobytes()) for (loc, text, _), v in zip(chunks, vecs)]
        self.store.save_file(str(p), p.name, kind, size, mtime, time.time(), chunks, error)


class AutoIndexer(threading.Thread):
    """켜져 있는 동안 주기적으로(기본 10분) 바뀐 파일을 다시 읽는다. kick() 으로 바로 돌릴 수 있다."""

    def __init__(self, indexer: Indexer, every: float = 600):
        super().__init__(daemon=True)
        self.indexer = indexer
        self.every = every
        self.wake = threading.Event()

    def kick(self):
        self.wake.set()

    def run(self):
        while True:
            self.indexer.run()
            self.wake.wait(self.every)
            self.wake.clear()
