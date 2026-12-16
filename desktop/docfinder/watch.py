"""등록한 폴더에 파일이 들어오거나 바뀌면 바로 알려 준다(몇 초 안에 다시 읽게).
Windows: ReadDirectoryChangesW(하위 폴더 포함, 기다리는 동안 CPU를 쓰지 않음).
그 밖: 폴더들의 고친 시각을 2초마다 견주어 본다(개발·시험용)."""
from __future__ import annotations

import os
import sys
import threading
import time

WIN = sys.platform == "win32"
SETTLE = 1.5        # 마지막 변화 뒤 이만큼 조용하면 알린다(복사 중인 파일을 반쯤 읽지 않게)
MAX_POLL_DIRS = 3000


class _WinWatch(threading.Thread):
    def __init__(self, path: str, changed):
        super().__init__(daemon=True)
        self.path, self.changed, self.handle = path, changed, None

    def run(self):
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.restype = wintypes.HANDLE
        k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k.ReadDirectoryChangesW.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD,
                                            ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p, ctypes.c_void_p]
        h = k.CreateFileW(self.path, 0x0001, 0x7, None, 3, 0x02000000, None)   # FILE_LIST_DIRECTORY, 모두 공유, OPEN_EXISTING, BACKUP_SEMANTICS
        if not h or h == wintypes.HANDLE(-1).value:
            return
        self.handle = h
        buf = ctypes.create_string_buffer(16384)
        got = wintypes.DWORD()
        # 이름·폴더 이름·크기·고친 시각이 바뀔 때
        while self.handle and k.ReadDirectoryChangesW(h, buf, len(buf), True, 0x1 | 0x2 | 0x8 | 0x10, ctypes.byref(got), None, None):
            if self.handle:
                self.changed()
        self.stop()

    def stop(self):
        h, self.handle = self.handle, None
        if h:
            import ctypes
            from ctypes import wintypes
            k = ctypes.WinDLL("kernel32")
            k.CancelIoEx.argtypes = [wintypes.HANDLE, ctypes.c_void_p]
            k.CloseHandle.argtypes = [wintypes.HANDLE]
            k.CancelIoEx(h, None)
            k.CloseHandle(h)


class _PollWatch(threading.Thread):
    def __init__(self, path: str, changed):
        super().__init__(daemon=True)
        self.path, self.changed, self.alive = path, changed, True

    def sig(self):
        out, n = [], 0
        for d, dirs, files in os.walk(self.path, onerror=lambda e: None):
            n += 1
            if n > MAX_POLL_DIRS:
                break
            try:
                out.append((d, os.stat(d).st_mtime_ns, len(files)))
                for f in files[:200]:
                    st = os.stat(os.path.join(d, f))
                    out.append((f, st.st_mtime_ns, st.st_size))
            except OSError:
                pass
        return hash(tuple(out))

    def run(self):
        last = self.sig()
        while self.alive:
            time.sleep(1.0)
            now = self.sig()
            if now != last:
                last = now
                self.changed()

    def stop(self):
        self.alive = False


class Watcher:
    """sync(folders) 로 지켜볼 폴더를 맞춘다. 변화가 잦아들면 on_change() 를 한 번 부른다."""

    def __init__(self, on_change, settle: float = SETTLE):
        self.on_change, self.settle = on_change, settle
        self.watches: dict[str, object] = {}
        self.lock = threading.Lock()
        self.timer: threading.Timer | None = None

    def _changed(self):
        with self.lock:
            if self.timer:
                self.timer.cancel()
            self.timer = threading.Timer(self.settle, self.on_change)
            self.timer.daemon = True
            self.timer.start()

    def sync(self, folders: list[str]):
        with self.lock:
            for p in list(self.watches):
                if p not in folders:
                    self.watches.pop(p).stop()
            for p in folders:
                if p not in self.watches and os.path.isdir(p):
                    w = (_WinWatch if WIN else _PollWatch)(p, self._changed)
                    self.watches[p] = w
                    w.start()

    def stop(self):
        self.sync([])
