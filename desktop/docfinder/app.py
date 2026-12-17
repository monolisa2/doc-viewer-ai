"""모아 실행 파일의 시작점.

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
    return App(store, embedder, pick_folder=pick_folder, ui=ui, policy=load_policy())


def load_policy() -> dict:
    """회사에서 미리 정해 두는 값. 실행 파일 옆 policy.json (또는 MOAFINDER_POLICY)에,
    회사용 빌드에 들어 있는 policy.work.json 을 더한다(끄는 기능은 합친다). 없으면 빈 값."""
    def load(c):
        try:
            if c and Path(c).is_file():
                v = json.loads(Path(c).read_text(encoding="utf-8-sig"))
                return v if isinstance(v, dict) else {}
        except (OSError, ValueError):
            pass
        return {}

    built = load(Path(sys._MEIPASS) / "policy.work.json") if getattr(sys, "_MEIPASS", None) else {}
    own = load(os.environ.get("MOAFINDER_POLICY")) or load(Path(sys.executable).parent / "policy.json")
    out = {**built, **own}
    disable = sorted({str(x) for x in (built.get("disable") or [])} | {str(x) for x in (own.get("disable") or [])})
    if disable:
        out["disable"] = disable
    return out


class WindowUI:
    """캡처할 때 창을 숨기고, 영역 선택 창(화면 전체를 덮는 창)을 띄운다."""

    def __init__(self, webview):
        self.webview = webview
        self.main = None
        self.over = None
        self.overlay_url = ""
        self.visible = True
        self.tray = None
        self.quick = None          # 빠른 찾기 창(숨겨 두었다가 단축키로 띄운다)
        self.recwin = None         # 녹화하는 동안 화면 위쪽에 떠 있는 '녹화 중 · 멈추기' 줄
        self._rec_hidden = False

    def hide(self):
        if self.main:
            self.visible = False
            self.main.hide()

    def show(self):
        if self.main:
            self.visible = True
            self.main.show()

    def show_quick(self):
        if self.quick:
            try:
                self.quick.show()
                self.quick.evaluate_js("window.focusQuick && window.focusQuick()")
            except Exception:
                pass

    def hide_quick(self):
        if self.quick:
            try:
                self.quick.hide()
            except Exception:
                pass

    def rec_bar(self, on: bool):
        """녹화 중 표시줄을 보이거나 숨긴다. 되는 Windows 에서는 이 줄이 영상에 찍히지 않게 한다."""
        if not self.recwin:
            return
        try:
            if on:
                self.recwin.show()
                if sys.platform == "win32" and not self._rec_hidden:
                    import ctypes
                    hwnd = ctypes.windll.user32.FindWindowW(None, "모아 녹화")
                    if hwnd:
                        self._rec_hidden = bool(ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, 0x11))   # 화면 찍기에서 빼기
            else:
                self.recwin.hide()
        except Exception:
            pass

    def poke(self):
        """큰 창이 상태를 바로 다시 받아 가게 한다."""
        try:
            self.main.evaluate_js("window.Moa && window.Moa.refresh()")
        except Exception:
            pass

    def notify(self, text: str):
        if self.tray:
            try:
                self.tray.notify(text, "모아")
            except Exception:
                pass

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
    d.rounded_rectangle((4, 4, 60, 60), radius=16, fill=(114, 98, 208, 255))
    d.ellipse((17, 17, 39, 39), outline="white", width=6)
    d.line((36, 36, 47, 47), fill="white", width=6)
    run = lambda fn: (lambda icon, item: threading.Thread(target=fn, daemon=True).start())  # noqa: E731
    menu = pystray.Menu(
        pystray.MenuItem("모아 열기", run(ui.show), default=True),
        pystray.MenuItem("빠른 찾기", run(ui.show_quick)),
        pystray.MenuItem("영역 캡처", run(lambda: app.capture.shot("region"))),
        pystray.MenuItem("전체 화면 캡처", run(lambda: app.capture.shot("full"))),
        pystray.MenuItem("녹화 멈추기", run(app.capture.record_stop)),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("끝내기", run(quit_app)),
    )
    icon = pystray.Icon("MoaFinder", img, "모아", menu)
    icon.run_detached()
    return icon


class Hotkeys:
    """Ctrl+Alt+글쇠 전역 단축키(Windows). apply() 로 언제든 바꿔 등록한다."""

    WM_APP = 0x8000

    def __init__(self):
        self.wanted: list[tuple[int, str, object]] = []
        self.done: list[str] = []
        self.tid = None
        self.ready = threading.Event()

    def apply(self, actions: list[tuple[int, str, object]]) -> list[str]:
        if sys.platform != "win32":
            return []
        import ctypes
        self.wanted = actions
        self.ready.clear()
        if self.tid is None:
            threading.Thread(target=self._loop, daemon=True).start()
        else:
            ctypes.windll.user32.PostThreadMessageW(self.tid, self.WM_APP, 0, 0)
        self.ready.wait(2)
        return list(self.done)

    def _register(self, user32, count: int) -> int:
        for i in range(count):
            user32.UnregisterHotKey(None, i + 1)
        self.done = []
        for i, (vk, label, _) in enumerate(self.wanted):
            if user32.RegisterHotKey(None, i + 1, 0x0001 | 0x0002 | 0x4000, vk):  # ALT | CONTROL | NOREPEAT
                self.done.append(label)
        self.ready.set()
        return len(self.wanted)

    def _loop(self):
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        self.tid = ctypes.windll.kernel32.GetCurrentThreadId()
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # 이 스레드의 메시지 대기열을 만든다
        count = self._register(user32, 0)
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == self.WM_APP:
                count = self._register(user32, count)
            elif msg.message == 0x0312 and 1 <= msg.wParam <= len(self.wanted):  # WM_HOTKEY
                threading.Thread(target=self.wanted[msg.wParam - 1][2], daemon=True).start()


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
        app.ensure_inbox()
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
    holder["win"] = ui.main = webview.create_window("모아", url, width=1280, height=840, min_size=(860, 580), hidden=args.tray)
    ui.quick = webview.create_window("빠른 찾기", url.replace("/?k=", "/quick.html?k="), width=760, height=500, frameless=True, on_top=True,
                                     hidden=True, easy_drag=False, resizable=False)
    ui.quick.events.closing += lambda: (ui.hide_quick(), quitting.is_set())[1]   # 닫기는 숨기기로(끝낼 때만 진짜로 닫음)
    try:
        sw = 1280
        if sys.platform == "win32":
            import ctypes
            sw = ctypes.windll.user32.GetSystemMetrics(0) or sw
        ui.recwin = webview.create_window("모아 녹화", url.replace("/?k=", "/rec.html?k="), width=310, height=58, x=max(0, (sw - 310) // 2), y=8,
                                          frameless=True, on_top=True, hidden=True, easy_drag=True, resizable=False, min_size=(200, 50))
        ui.recwin.events.closing += lambda: quitting.is_set()
    except Exception:
        ui.recwin = None
    quitting = threading.Event()

    def quit_app():
        quitting.set()
        if holder.get("tray"):
            try:
                holder["tray"].stop()
            except Exception:
                pass
        for w in (ui.quick, ui.recwin):
            try:
                w.destroy()
            except Exception:
                pass
        ui.main.destroy()

    def on_closing():
        # 닫아도 트레이에 남아 단축키가 계속 되게 한다(설정에서 끌 수 있음).
        if quitting.is_set() or not app.tray or app.store.get("close_to_tray", "1") != "1":
            return True
        ui.hide()
        return False

    ui.visible = not args.tray
    ui.main.events.closing += on_closing
    try:
        holder["tray"] = start_tray(app, ui, quit_app)
        app.tray = holder["tray"] is not None
        ui.tray = holder["tray"]
    except Exception:
        app.tray = False
    if args.tray and not app.tray:
        threading.Timer(1.0, ui.show).start()  # 트레이를 못 띄우면 숨은 채로 남지 않게
    hk = Hotkeys()
    cap = app.capture
    acts = {"region": lambda: cap.shot("region"), "full": lambda: cap.shot("full"), "window": lambda: cap.shot("window"), "recstop": cap.record_stop, "quick": ui.show_quick}

    def apply_hotkeys() -> list[str]:
        letters = app.hotkey_letters()
        return hk.apply([(ord(letters[k]), f"Ctrl+Alt+{letters[k]} {name}", acts[k]) for k, _, name in app.HOTKEYS])

    try:
        app.hotkeys = apply_hotkeys()
        app.apply_hotkeys = apply_hotkeys
    except Exception:
        app.hotkeys = []
    app.ensure_inbox()
    threading.Timer(0.5, app.start_background).start()
    webview.start()
    return 0


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    raise SystemExit(main())
