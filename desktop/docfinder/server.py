"""이 PC 안에서만 도는 작은 서버. 화면(ui/)과 API를 127.0.0.1 에만 연다.

보안:
- 127.0.0.1 에만 묶고, Host 머리글이 127.0.0.1/localhost 가 아니면 거절한다(DNS 리바인딩 방지).
- 모든 API는 실행할 때마다 새로 만드는 토큰(X-Token)이 있어야 한다 → 다른 웹사이트가 몰래 부를 수 없다.
- 파일 열기는 색인에 들어 있는 경로만 허용한다.
"""
from __future__ import annotations

import json
import mimetypes
import os
import secrets
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .indexer import AutoIndexer, Indexer
from .search import Searcher
from .store import Store

UI_DIR = Path(__file__).parent / "ui"


class App:
    def __init__(self, store: Store, embedder, pick_folder=None, auto_every: float = 600):
        self.store = store
        self.embedder = embedder
        self.indexer = Indexer(store, embedder)
        self.searcher = Searcher(store, embedder)
        self.auto = AutoIndexer(self.indexer, auto_every)
        self.token = secrets.token_urlsafe(24)
        self.pick_folder = pick_folder  # 창에서 폴더 고르기(없으면 화면에서 경로를 직접 입력)

    def start_background(self):
        self.auto.start()

    # ---- API
    def status(self) -> dict:
        return {
            "stats": self.store.stats(), "index": dict(self.indexer.status), "folders": self.store.folders(),
            "semantic": self.embedder is not None, "canPick": self.pick_folder is not None,
        }

    def add_folder(self, path: str | None) -> dict:
        if not path and self.pick_folder:
            path = self.pick_folder()
        if not path:
            return {"ok": False, "error": "폴더를 고르지 않았습니다."}
        p = Path(path).expanduser()
        if not p.is_dir():
            return {"ok": False, "error": "폴더를 찾을 수 없습니다."}
        self.store.add_folder(str(p.resolve()))
        self.auto.kick()
        return {"ok": True, "path": str(p.resolve())}

    def remove_folder(self, path: str) -> dict:
        self.store.remove_folder(path)
        return {"ok": True}

    def open_path(self, path: str, reveal: bool) -> dict:
        if not self.store.q("SELECT 1 FROM files WHERE path = ?", (path,)):
            return {"ok": False, "error": "색인에 없는 파일입니다."}
        if not os.path.exists(path):
            return {"ok": False, "error": "파일이 옮겨졌거나 지워졌습니다."}
        try:
            if sys.platform == "win32":
                if reveal:
                    subprocess.Popen(["explorer", "/select,", path])
                else:
                    os.startfile(path)  # noqa: S606 - 색인에 있는 사용자 문서만 연다
            elif sys.platform == "darwin":
                subprocess.Popen(["open", "-R", path] if reveal else ["open", path])
            else:
                subprocess.Popen(["xdg-open", os.path.dirname(path) if reveal else path])
        except Exception:
            return {"ok": False, "error": "파일을 열지 못했습니다."}
        return {"ok": True}

    def preview(self, file_id: int) -> dict:
        f = self.store.q("SELECT id, path, name, kind, size, mtime FROM files WHERE id = ?", (file_id,))
        if not f:
            return {"ok": False, "error": "찾을 수 없습니다."}
        rows = self.store.q("SELECT loc, text FROM chunks WHERE file_id = ? ORDER BY seq LIMIT 400", (file_id,))
        return {"ok": True, "file": dict(f[0]), "parts": [{"loc": r["loc"], "text": r["text"]} for r in rows]}


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # 검색어·경로를 로그에 남기지 않는다
            pass

        def _send(self, code: int, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0]
            return host in ("127.0.0.1", "localhost")

        def _authed(self) -> bool:
            return secrets.compare_digest(self.headers.get("X-Token") or "", app.token)

        def _body(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > 1024 * 1024:
                return {}
            try:
                v = json.loads(self.rfile.read(n))
                return v if isinstance(v, dict) else {}
            except Exception:
                return {}

        def do_GET(self):
            if not self._host_ok():
                return self._json({"error": "forbidden"}, 403)
            u = urlparse(self.path)
            if u.path.startswith("/api/"):
                if not self._authed():
                    return self._json({"error": "unauthorized"}, 401)
                q = parse_qs(u.query)
                if u.path == "/api/status":
                    return self._json(app.status())
                if u.path == "/api/search":
                    kind = (q.get("kind") or [""])[0] or None
                    return self._json(app.searcher.search((q.get("q") or [""])[0][:300], kind))
                if u.path == "/api/recent":
                    rows = app.store.q("SELECT id, path, name, kind, mtime FROM files WHERE status = 'ok' ORDER BY mtime DESC LIMIT 9")
                    return self._json({"files": [dict(r) for r in rows]})
                if u.path == "/api/errors":
                    return self._json({"errors": app.store.errors()})
                if u.path == "/api/preview":
                    try:
                        return self._json(app.preview(int((q.get("id") or ["0"])[0])))
                    except ValueError:
                        return self._json({"ok": False}, 400)
                return self._json({"error": "not found"}, 404)
            # 화면 파일
            rel = "index.html" if u.path in ("/", "") else u.path.lstrip("/")
            f = (UI_DIR / rel).resolve()
            if not str(f).startswith(str(UI_DIR.resolve()) + os.sep) or not f.is_file():
                return self._json({"error": "not found"}, 404)
            data = f.read_bytes()
            if rel == "index.html":
                # 화면을 연 쪽에만 토큰을 준다(시작 주소의 ?k= 가 맞을 때).
                k = (parse_qs(u.query).get("k") or [""])[0]
                if not secrets.compare_digest(k, app.token):
                    return self._json({"error": "unauthorized"}, 401)
                data = data.replace(b"__TOKEN__", app.token.encode())
            ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self._send(200, data, ctype)

        def do_POST(self):
            if not self._host_ok():
                return self._json({"error": "forbidden"}, 403)
            if not self._authed():
                return self._json({"error": "unauthorized"}, 401)
            u = urlparse(self.path)
            b = self._body()
            if u.path == "/api/folders/add":
                return self._json(app.add_folder(b.get("path")))
            if u.path == "/api/folders/remove":
                return self._json(app.remove_folder(str(b.get("path") or "")))
            if u.path == "/api/reindex":
                app.auto.kick()
                return self._json({"ok": True})
            if u.path == "/api/open":
                return self._json(app.open_path(str(b.get("path") or ""), bool(b.get("reveal"))))
            return self._json({"error": "not found"}, 404)

    return Handler


def serve(app: App, port: int = 0) -> tuple[ThreadingHTTPServer, str]:
    """서버를 띄우고 (서버, 화면 주소)를 돌려준다. port=0 이면 빈 포트를 고른다."""
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/?k={app.token}"
