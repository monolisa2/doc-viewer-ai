"""AI 서비스 키 보관. Windows 에서는 로그인한 계정으로만 풀리게 암호화(DPAPI)해 파일에 둔다. 색인 DB 에는 넣지 않는다."""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path


def _dpapi(data: bytes, protect: bool) -> bytes:
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    buf = ctypes.create_string_buffer(data, len(data))
    src, out = BLOB(len(data), buf), BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if protect else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("키를 보관하지 못했습니다.")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(out.pbData)


class Keys:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.Lock()

    def _load(self) -> dict:
        try:
            raw = self.path.read_bytes()
            if sys.platform == "win32":
                raw = _dpapi(raw, False)
            d = json.loads(raw.decode("utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def get(self, name: str) -> str:
        with self.lock:
            return str(self._load().get(name) or "")

    def set(self, name: str, value: str):
        with self.lock:
            d = self._load()
            if value:
                d[name] = value
            else:
                d.pop(name, None)
            raw = json.dumps(d).encode("utf-8")
            if sys.platform == "win32":
                raw = _dpapi(raw, True)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
            os.replace(tmp, self.path)
