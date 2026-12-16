"""모아찾기 실행 파일의 시작점.

  python -m docfinder.app            창으로 실행(Windows: WebView2, pywebview 필요)
  python -m docfinder.app --browser  기본 브라우저로 열기(창 라이브러리 없이)
  python -m docfinder.app --serve    서버만 띄우고 주소를 출력(테스트용)

색인(읽어 둔 내용)은 사용자 폴더 아래에만 저장한다: %LOCALAPPDATA%/MoaFinder (그 밖의 OS는 ~/.moafinder).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

from .server import App, serve
from .store import Store


def data_dir() -> Path:
    if os.environ.get("MOAFINDER_DATA"):
        return Path(os.environ["MOAFINDER_DATA"])
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "MoaFinder"
    return Path.home() / ".moafinder"


def model_dir() -> Path | None:
    """내장 모델 폴더. 설치본은 실행 파일 옆 model/, 개발 중에는 MOAFINDER_MODEL 또는 desktop/model."""
    cands = [os.environ.get("MOAFINDER_MODEL")]
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    cands += [base / "model", Path(sys.executable).parent / "model"]
    for c in cands:
        if c and (Path(c) / "model_quantized.onnx").is_file() and (Path(c) / "tokenizer.json").is_file():
            return Path(c)
    return None


def build(pick_folder=None, ui=None) -> App:
    store = Store(data_dir() / "index.db")
    embedder = None
    md = model_dir()
    if md:
        try:
            from .embed import Embedder
            embedder = Embedder(md)
        except Exception as e:  # 모델이 없어도 키워드 검색은 된다
            if sys.stderr:
                print(f"[moafinder] 뜻 검색 모델을 불러오지 못했습니다: {type(e).__name__}", file=sys.stderr)
    return App(store, embedder, pick_folder=pick_folder, ui=ui)


class WindowUI:
    """캡처할 때 창을 숨기고, 영역 선택 창(화면 전체를 덮는 창)을 띄운다."""

    def __init__(self, webview):
        self.webview = webview
        self.main = None
        self.over = None
        self.overlay_url = ""

    def hide(self):
        if self.main:
            self.main.hide()

    def show(self):
        if self.main:
            self.main.show()

    def overlay(self):
        self.over = self.webview.create_window("영역 선택", self.overlay_url, fullscreen=True, frameless=True, on_top=True, easy_drag=False)

    def close_overlay(self):
        over, self.over = self.over, None
        if over:  # 요청을 보낸 창을 바로 닫으면 응답이 끊기므로 조금 뒤에 닫는다
            threading.Timer(0.15, over.destroy).start()


def start_tray(app, ui, quit_app):
    """알림 영역(트레이) 아이콘. Windows 에서만."""
    if sys.platform != "win32":
        return None
    import pystray
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((4, 4, 60, 60), radius=16, fill=(86, 105, 255, 255))
    d.ellipse((17, 17, 39, 39), outline="white", width=6)
    d.line((36, 36, 47, 47), fill="white", width=6)
    run = lambda fn: (lambda icon, item: threading.Thread(target=fn, daemon=True).start())  # noqa: E731
    menu = pystray.Menu(
        pystray.MenuItem("모아찾기 열기", run(ui.show), default=True),
        pystray.MenuItem("영역 캡처", run(lambda: app.capture.shot("region"))),
        pystray.MenuItem("전체 화면 캡처", run(lambda: app.capture.shot("full"))),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("끝내기", run(quit_app)),
    )
    icon = pystray.Icon("MoaFinder", img, "모아찾기", menu)
    icon.run_detached()
    return icon


def start_hotkeys(actions: list[tuple[int, str, object]]) -> list[str]:
    """Ctrl+Alt+글쇠 전역 단축키(Windows). 등록된 것의 이름을 돌려준다."""
    if sys.platform != "win32":
        return []
    import ctypes
    from ctypes import wintypes

    done: list[str] = []
    ready = threading.Event()

    def loop():
        user32 = ctypes.windll.user32
        for i, (vk, label, _) in enumerate(actions):
            if user32.RegisterHotKey(None, i + 1, 0x0001 | 0x0002 | 0x4000, vk):  # ALT | CONTROL | NOREPEAT
                done.append(label)
        ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == 0x0312 and 1 <= msg.wParam <= len(actions):  # WM_HOTKEY
                threading.Thread(target=actions[msg.wParam - 1][2], daemon=True).start()

    threading.Thread(target=loop, daemon=True).start()
    ready.wait(2)
    return done


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="moafinder")
    ap.add_argument("--browser", action="store_true", help="창 대신 기본 브라우저로 연다")
    ap.add_argument("--serve", action="store_true", help="서버만 띄우고 주소를 출력한다")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--url-file", help="화면 주소를 이 파일에 적는다(창 없는 실행 파일 점검용)")
    ap.add_argument("--tray", action="store_true", help="창을 띄우지 않고 트레이에서 시작한다(자동 실행용)")
    args = ap.parse_args(argv)

    if args.serve or args.browser:
        app = build()
        app.start_background()
        _, url = serve(app, args.port)
        if args.url_file:
            Path(args.url_file).write_text(url, encoding="utf-8")
        if sys.stdout:  # 창 전용 실행 파일에는 표준 출력이 없다
            print(url, flush=True)
        if args.browser:
            webbrowser.open(url)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return 0

    from . import winapi
    inst = data_dir() / "instance.json"
    if winapi.already_running():
        # 이미 떠 있으면 그 창을 앞으로 불러오고 끝낸다.
        try:
            info = json.loads(inst.read_text(encoding="utf-8"))
            import urllib.request
            req = urllib.request.Request(f"http://127.0.0.1:{int(info['port'])}/api/show", data=b"{}", method="POST",
                                         headers={"X-Token": str(info["token"]), "Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=3).close()
        except Exception:
            pass
        return 0

    import webview  # pywebview

    holder: dict = {}

    def pick_folder() -> str | None:
        win = holder.get("win")
        if not win:
            return None
        res = win.create_file_dialog(webview.FOLDER_DIALOG)
        return res[0] if res else None

    ui = WindowUI(webview)
    app = build(pick_folder, ui)
    httpd, url = serve(app, args.port)
    try:  # 두 번째로 켠 쪽이 이 창을 부를 수 있게(사용자 폴더 안, 실행할 때마다 바뀜)
        inst.write_text(json.dumps({"port": httpd.server_address[1], "token": app.token}), encoding="utf-8")
    except OSError:
        pass
    ui.overlay_url = url.replace("/?k=", "/overlay.html?k=")
    holder["win"] = ui.main = webview.create_window("모아찾기", url, width=1280, height=840, min_size=(860, 580), hidden=args.tray)
    quitting = threading.Event()

    def quit_app():
        quitting.set()
        if holder.get("tray"):
            try:
                holder["tray"].stop()
            except Exception:
                pass
        ui.main.destroy()

    def on_closing():
        # 닫아도 트레이에 남아 단축키가 계속 되게 한다(설정에서 끌 수 있음).
        if quitting.is_set() or not app.tray or app.store.get("close_to_tray", "1") != "1":
            return True
        ui.main.hide()
        return False

    ui.main.events.closing += on_closing
    try:
        holder["tray"] = start_tray(app, ui, quit_app)
        app.tray = holder["tray"] is not None
    except Exception:
        app.tray = False
    if args.tray and not app.tray:
        threading.Timer(1.0, ui.show).start()  # 트레이를 못 띄우면 숨은 채로 남지 않게
    try:
        cap = app.capture
        app.hotkeys = start_hotkeys([
            (ord("A"), "Ctrl+Alt+A 영역 캡처", lambda: cap.shot("region")),
            (ord("S"), "Ctrl+Alt+S 전체 캡처", lambda: cap.shot("full")),
            (ord("W"), "Ctrl+Alt+W 창 캡처", lambda: cap.shot("window")),
            (ord("R"), "Ctrl+Alt+R 녹화 멈춤", cap.record_stop),
        ])
    except Exception:
        app.hotkeys = []
    threading.Timer(0.5, app.start_background).start()
    webview.start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
