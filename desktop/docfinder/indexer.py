"""색인 만들기: 고른 폴더를 돌며 바뀐 파일만 다시 읽어 조각으로 나누고 뜻 벡터를 붙인다.
지워진 파일은 색인에서도 뺀다. 한 번에 하나의 작업만 돌고, 진행 상황은 status 로 본다."""
from __future__ import annotations

import fnmatch
import os
import re
import threading
import traceback
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, ThreadPoolExecutor, as_completed, wait
from concurrent.futures.process import BrokenProcessPool
import multiprocessing
from pathlib import Path

import numpy as np

from .embed import Embedder
from . import winapi
from .extract import PDFIUM, Part, ReadError, file_type, read
from .store import Store

MAX_FILE = 100 * 1024 * 1024
MAX_NAMES = 500_000  # 이름 색인에 담는 파일 수 한도
CHUNK = 500
OVERLAP = 80
READERS_N = max(2, min(6, (os.cpu_count() or 4) - 1))   # 함께 읽는 파일 수
EMBED_BATCH = 128   # 한 번에 뜻 벡터를 붙이는 조각 수
MAX_CHUNKS = 3000   # 문서 하나에서 담는 조각 수 한도(아주 긴 기록 파일이 색인을 다 차지하지 않게). 약 150만 자
# 내용이 아직 PC에 없는(클라우드에만 있는) 파일: 읽으면 전부 내려받게 되므로 건너뛴다.
CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000   # OFFLINE | RECALL_ON_OPEN | RECALL_ON_DATA_ACCESS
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


IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".gif", ".webp"}
IMAGE_MIN, IMAGE_MAX = 15 * 1024, 25 * 1024 * 1024   # 아이콘처럼 작은 그림, 너무 큰 그림은 건너뛴다
IMAGE_BATCH = 12

OCR_MAX_PAGES = 60   # 스캔 문서 하나에서 글자를 읽을 쪽 수 한도


def ocr_pdf(path: Path) -> list[Part]:
    """글자가 없는(스캔한) PDF: 쪽을 그림으로 그려 Windows 글자 인식으로 읽는다."""
    import shutil
    import tempfile

    import pypdfium2 as pdfium
    tmp = Path(tempfile.mkdtemp(prefix="moa-scan-"))
    try:
        with PDFIUM:
            doc = pdfium.PdfDocument(str(path))
            images = []
            for i in range(min(len(doc), OCR_MAX_PAGES)):
                page = doc[i]
                w, h = page.get_size()
                img = page.render(scale=min(2.2, 2600 / max(w, h, 1))).to_pil()
                out = tmp / f"{i:04d}.png"
                img.save(out, "PNG", compress_level=1)
                images.append(out)
                page.close()
            doc.close()
        r = winapi.ocr_many(images)
        if not r.get("ok"):
            return []
        return [Part(t, f"{i + 1}쪽") for i, t in enumerate(r["texts"]) if t.strip()]
    except Exception:
        return []
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def read_chunks(path: str) -> tuple[list[tuple[str | None, str]], str | None]:
    """파일 하나를 읽어 조각으로 나눈다. (조각들, 못 읽은 이유). 따로 띄운 프로세스에서도 불린다."""
    p = Path(path)
    chunks: list[tuple[str | None, str]] = []
    slow = os.environ.get("MOAFINDER_TEST_SLOW")     # 시험용: 이름에 이 말이 든 파일은 끝나지 않는 것처럼 군다
    if slow and slow in p.name:
        time.sleep(3600)
    try:
        for part in read(p):
            for c in chunk_text(part.text):
                chunks.append((part.where, c))
            if len(chunks) >= MAX_CHUNKS:
                chunks = chunks[:MAX_CHUNKS]
                break
        return (chunks, None) if chunks else ([], "읽을 수 있는 글자가 없습니다.")
    except ReadError as e:
        return [], str(e)
    except Exception as e:  # 파일 하나 때문에 전체가 멈추지 않게
        return [], f"읽는 중 오류: {type(e).__name__}"


def _worker_init():
    """읽기 프로세스: 우선순위를 낮춰 PC 와 화면이 느려지지 않게 한다."""
    try:
        if winapi.WIN:
            import ctypes
            k = ctypes.windll.kernel32
            k.SetPriorityClass(k.GetCurrentProcess(), 0x00004000)   # BELOW_NORMAL
        else:
            os.nice(5)
    except Exception:
        pass


PROC_MIN = 40          # 읽을 파일이 이보다 많을 때만 프로세스를 따로 띄운다(적으면 띄우는 시간이 더 든다)
PROC_N = max(2, min(4, (os.cpu_count() or 4) - 1))
FILE_LIMIT = 180       # 파일 하나를 읽는 데 이 시간(초)이 넘으면 그 파일은 건너뛴다


class Indexer:
    def __init__(self, store: Store, embedder: Embedder | None):
        self.store = store
        self.embedder = embedder
        self.lock = threading.Lock()
        self.stop_flag = threading.Event()
        self.exclude: list[str] = []
        self.status = {"running": False, "phase": "idle", "done": 0, "total": 0, "current": "", "last_run": None, "last_added": 0, "cloud": 0, "started": 0, "error": None, "readers": "thread"}

    def excluded(self, name: str) -> bool:
        """사용자가 빼 둔 이름인지. 줄마다 하나: 폴더·파일 이름 또는 *.tmp 같은 모양."""
        n = name.lower()
        return any(n == pat or fnmatch.fnmatchcase(n, pat) for pat in self.exclude)

    # 폴더 아래의 파일(숨김·시스템 폴더 제외). every=True 면 문서가 아닌 파일도 준다(이름으로 찾기용).
    def walk(self, folders: list[str], every: bool = False):
        for root in folders:
            if not os.path.isdir(root):
                continue
            for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
                dirnames[:] = [d for d in dirnames if not d.startswith((".", "~$")) and d.lower() not in SKIP_DIRS and not self.excluded(d)]
                for fn in filenames:
                    if fn.startswith("~$") or self.excluded(fn):  # 오피스 임시 파일, 사용자가 빼 둔 것
                        continue
                    p = Path(dirpath) / fn
                    if every or file_type(p):
                        yield p

    def run(self) -> bool:
        """한 번 훑는다. 이미 돌고 있으면 False."""
        if self.store.get("paused") == "1" or not self.lock.acquire(blocking=False):
            return False
        try:
            self.stop_flag.clear()
            self.exclude = [x.strip().lower() for x in (self.store.get("exclude") or "").splitlines() if x.strip()][:200]
            st = self.status
            st.update(running=True, phase="scan", done=0, total=0, current="", last_added=0, cloud=0, started=time.time(), error=None)
            cloud = want = 0
            images_on = winapi.WIN and self.store.get("ocr_images", "0") == "1"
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
                is_image = images_on and p.suffix.lower() in IMAGE_EXT
                if not file_type(p) and not is_image:
                    continue
                key = str(p)
                seen.add(key)
                if s.st_size > MAX_FILE or (is_image and not IMAGE_MIN <= s.st_size <= IMAGE_MAX):
                    continue
                if getattr(s, "st_file_attributes", 0) & CLOUD_ONLY:
                    cloud += 1
                    continue
                want += 1
                old = known.get(key)
                if old and old[1] == s.st_size and abs(old[2] - s.st_mtime) < 1e-3:
                    continue
                todo.append((p, s.st_size, s.st_mtime))
            self.store.replace_names(names)
            self.store.set("found", str(want))
            gone = [v[0] for k, v in known.items() if k not in seen]
            self.store.delete_files(gone)
            # 최근에 고친 파일부터 읽는다(먼저 찾을 가능성이 높음).
            todo.sort(key=lambda t: -t[2])
            # 1단계: 글자만 읽어 저장한다 → 낱말로는 바로 찾을 수 있다. 여러 파일을 함께 읽는다.
            st.update(phase="index", total=len(todo))
            pics = [t for t in todo if t[0].suffix.lower() in IMAGE_EXT]
            todo = [t for t in todo if t[0].suffix.lower() not in IMAGE_EXT]
            st["cloud"] = cloud
            mode = os.environ.get("MOAFINDER_READERS", "")
            if todo:
                st["readers"] = "thread"
            if todo and mode != "thread" and (mode == "process" or len(todo) >= PROC_MIN):
                try:
                    todo = self.read_in_processes(todo)     # 못 한 것만 돌려준다(프로세스를 못 띄웠을 때)
                except Exception:
                    self.log(traceback.format_exc())
            if todo and not self.stop_flag.is_set():
                with ThreadPoolExecutor(max_workers=READERS_N, thread_name_prefix="moa-read") as pool:
                    # 느린 파일 하나가 다른 파일을 막지 않게, 끝나는 대로 센다.
                    for _ in as_completed([pool.submit(self.index_file, *t) for t in todo]):
                        st["done"] += 1
            # 그림 속 글자: 여러 장씩 묶어 Windows 글자 인식에 넘긴다.
            for i in range(0, len(pics), IMAGE_BATCH):
                if self.stop_flag.is_set():
                    break
                part = pics[i:i + IMAGE_BATCH]
                st["current"] = part[0][0].name
                self.index_images(part)
                st["done"] += len(part)
            st["last_added"] = st["done"]
            self.ocr_scanned()
            # 2단계: 뜻 벡터를 뒤에서 채운다(중간에 꺼도 다음에 이어서).
            self.embed_pending()
            return True
        except Exception as e:
            # 무슨 일이 있어도 조용히 죽지 않는다: 이유를 화면과 기록 파일에 남기고, 다음 차례에 이어서 읽는다.
            self.status["error"] = f"읽다가 멈췄습니다({type(e).__name__}). 잠시 뒤 이어서 읽습니다."
            self.log(traceback.format_exc())
            return True
        finally:
            self.status.update(running=False, phase="idle", current="", last_run=time.time())
            self.lock.release()

    def log(self, text: str):
        try:
            with open(self.store.path.parent / "log.txt", "a", encoding="utf-8", errors="replace") as f:
                f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {text}\n")
        except Exception:
            pass

    def save_read(self, t: tuple[Path, int, float], chunks: list, error: str | None):
        p, size, mtime = t
        kind = file_type(p) or "txt"
        rows = [(w, c, None) for w, c in chunks]
        try:
            self.store.save_file(str(p), p.name, kind, size, mtime, time.time(), rows, error)
        except Exception as e:  # 저장이 안 되는 파일 하나 때문에 나머지를 못 읽는 일이 없게
            self.log(f"{p}: {traceback.format_exc()}")
            try:
                self.store.save_file(str(p), p.name, kind, size, mtime, time.time(), [], f"저장하는 중 오류: {type(e).__name__}")
            except Exception:
                pass

    def index_file(self, p: Path, size: int, mtime: float):
        if self.stop_flag.is_set():
            return
        self.status["current"] = p.name
        chunks, error = read_chunks(str(p))
        self.save_read((p, size, mtime), chunks, error)

    def read_in_processes(self, todo: list) -> list:
        """파일 읽기를 따로 띄운 프로세스들에 맡긴다. 끝내지 못한 파일 목록을 돌려준다(보통 빈 목록)."""
        st = self.status
        ctx = multiprocessing.get_context("spawn")
        new_pool = lambda n: ProcessPoolExecutor(max_workers=n, mp_context=ctx, initializer=_worker_init)  # noqa: E731

        def kill(pool):
            for proc in list(getattr(pool, "_processes", {}).values()):
                try:
                    proc.kill()
                except Exception:
                    pass
            pool.shutdown(wait=False, cancel_futures=True)

        pool = new_pool(PROC_N)
        # 프로세스가 뜨는지 먼저 본다. 안 뜨면(설치 환경 문제) 예전 방식으로 읽게 전부 돌려준다.
        try:
            pool.submit(os.getpid).result(timeout=120)
        except Exception:
            self.log("읽기 프로세스를 띄우지 못해 예전 방식으로 읽습니다.\n" + traceback.format_exc())
            kill(pool)
            return todo
        st["readers"] = "process"
        rest = list(reversed(todo))         # 뒤에서 꺼내 쓰므로 뒤집어 둔다(최근 파일 먼저)
        flying: dict = {}                   # 일 맡긴 것 → (파일, 맡긴 시각). 프로세스 수만큼만 맡겨, 맡긴 것은 곧 읽히고 있는 것이다
        try:
            while (rest or flying) and not self.stop_flag.is_set():
                while rest and len(flying) < PROC_N:
                    t = rest.pop()
                    flying[pool.submit(read_chunks, str(t[0]))] = (t, time.time())
                done, _ = wait(flying, timeout=5, return_when=FIRST_COMPLETED)
                suspects = []                # 프로세스가 죽을 때 읽고 있던 파일들
                for fut in done:
                    t, _t0 = flying.pop(fut)
                    st["current"] = t[0].name
                    try:
                        chunks, error = fut.result()
                    except BrokenProcessPool:
                        suspects.append(t)
                        continue
                    except Exception as e:
                        chunks, error = [], f"읽는 중 오류: {type(e).__name__}"
                    self.save_read(t, chunks, error)
                    st["done"] += 1
                now = time.time()
                slow = [f for f, (t, t0) in flying.items() if now - t0 > FILE_LIMIT]
                if slow and not suspects:    # 너무 오래 걸리는 파일은 건너뛴다(그 프로세스를 끝내야 하므로 모두 다시 띄운다)
                    for f in slow:
                        t, _t0 = flying.pop(f)
                        st["current"] = t[0].name
                        self.log(f"너무 오래 걸려 건너뜀: {t[0]}")
                        self.save_read(t, [], f"읽는 데 너무 오래 걸려 건너뛰었습니다({FILE_LIMIT // 60}분 넘음).")
                        st["done"] += 1
                    rest.extend(t for t, _t0 in flying.values())
                    flying.clear()
                    kill(pool)
                    pool = new_pool(PROC_N)
                elif suspects:
                    # 프로세스가 죽었다. 함께 읽던 파일을 하나씩 따로 읽어, 문제 파일만 골라 건너뛴다.
                    suspects += [t for t, _t0 in flying.values()]
                    flying.clear()
                    kill(pool)
                    for t in suspects:
                        if self.stop_flag.is_set():
                            break
                        one = new_pool(1)
                        try:
                            chunks, error = one.submit(read_chunks, str(t[0])).result(timeout=FILE_LIMIT)
                            one.shutdown(wait=False)
                        except Exception:
                            chunks, error = [], "읽다가 멈추거나 꺼져서 건너뛰었습니다(파일이 손상되었을 수 있어요)."
                            self.log(f"건너뜀: {t[0]}")
                            kill(one)
                        self.save_read(t, chunks, error)
                        st["done"] += 1
                    pool = new_pool(PROC_N)
        finally:
            if flying or self.stop_flag.is_set():
                kill(pool)
            else:
                pool.shutdown(wait=False)
        return []

    def ocr_scanned(self):
        """글자가 없는(스캔한) PDF 를 글자 인식으로 읽는다. 오래 걸리므로 보통 문서를 다 읽은 뒤에 한다."""
        if not (winapi.WIN and self.store.get("ocr_scans", "1") == "1"):
            return
        rows = self.store.q("SELECT path, name, size, mtime FROM files WHERE status = 'error' AND error LIKE '글자가 없는%' ORDER BY mtime DESC")
        if not rows:
            return
        st = self.status
        st.update(phase="ocr", done=0, total=len(rows), current="")
        for r in rows:
            if self.stop_flag.is_set():
                break
            st["current"] = r["name"]
            p = Path(r["path"])
            chunks = [(f"{part.where} · 스캔", c, None) for part in ocr_pdf(p) for c in chunk_text(part.text)][:MAX_CHUNKS]
            # 못 읽었으면 다른 말로 적어 두어 다음에 또 시도하지 않는다(파일이 바뀌면 다시 읽는다).
            self.store.save_file(r["path"], r["name"], "pdf", r["size"], r["mtime"], time.time(), chunks,
                                 None if chunks else "스캔한 문서인데 글자를 읽어 내지 못했습니다.")
            st["done"] += 1

    def index_images(self, part: list[tuple[Path, int, float]]):
        r = winapi.ocr_many([p for p, _, _ in part])
        texts = r.get("texts") if r.get("ok") else None
        for i, (p, size, mtime) in enumerate(part):
            t = (texts[i] if texts and i < len(texts) else "").strip()
            # 글자가 거의 없는 그림(사진 등)은 'skip' 으로 적어 두고 다시 읽지 않는다. 인식이 실패했으면 적지 않아 다음에 다시 해 본다.
            if texts is None:
                continue
            chunks = [("그림 속 글자", c, None) for c in chunk_text(t)] if len(re.sub(r"\s", "", t)) >= 8 else []
            self.store.save_file(str(p), p.name, "image", size, mtime, time.time(), chunks, None, status=None if chunks else "skip")

    def embed_pending(self):
        if not self.embedder:
            return
        st = self.status
        total = self.store.count_pending()
        if not total:
            return
        st.update(phase="embed", done=0, total=total, current="", started=time.time())
        while not self.stop_flag.is_set():
            ids = self.store.pending_ids(EMBED_BATCH * 40)   # 순서 매기기는 가끔만(조각이 수십만 개여도 느려지지 않게)
            if not ids:
                break
            for i in range(0, len(ids), EMBED_BATCH):
                if self.stop_flag.is_set():
                    break
                rows = self.store.chunks_for_embed(ids[i:i + EMBED_BATCH])
                if rows:
                    st["current"] = rows[0]["name"]
                    vecs = self.embedder.encode([f"{Path(r['name']).stem}\n{r['text']}" for r in rows])
                    self.store.set_embs([(r["id"], v.astype(np.float16).tobytes()) for r, v in zip(rows, vecs)])
                st["done"] = min(total, st["done"] + len(ids[i:i + EMBED_BATCH]))


class AutoIndexer(threading.Thread):
    """켜져 있는 동안 주기적으로(기본 10분) 바뀐 파일을 다시 읽는다. kick() 으로 바로 돌릴 수 있다."""

    def __init__(self, indexer: Indexer, every: float = 600):
        super().__init__(daemon=True)
        self.indexer = indexer
        self.every = every
        self.wake = threading.Event()
        self.alive = True

    def kick(self):
        self.wake.set()

    def stop(self):
        """끝낸다(돌고 있던 작업이 멈출 때까지 기다림)."""
        self.alive = False
        self.indexer.stop_flag.set()
        self.wake.set()
        if self.is_alive():
            self.join(30)

    def run(self):
        while self.alive:
            try:
                self.indexer.run()
            except Exception:
                self.indexer.log(traceback.format_exc())
            self.wake.wait(self.every)
            self.wake.clear()
