"""모아찾기 실행 파일의 시작점.

  python -m docfinder.app            창으로 실행(Windows: WebView2, pywebview 필요)
  python -m docfinder.app --browser  기본 브라우저로 열기(창 라이브러리 없이)
  python -m docfinder.app --serve    서버만 띄우고 주소를 출력(테스트용)

색인(읽어 둔 내용)은 사용자 폴더 아래에만 저장한다: %LOCALAPPDATA%/MoaFinder (그 밖의 OS는 ~/.moafinder).
"""
from __future__ import annotations

import argparse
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


def build(pick_folder=None) -> App:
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
    return App(store, embedder, pick_folder=pick_folder)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="moafinder")
    ap.add_argument("--browser", action="store_true", help="창 대신 기본 브라우저로 연다")
    ap.add_argument("--serve", action="store_true", help="서버만 띄우고 주소를 출력한다")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--url-file", help="화면 주소를 이 파일에 적는다(창 없는 실행 파일 점검용)")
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

    import webview  # pywebview

    holder: dict = {}

    def pick_folder() -> str | None:
        win = holder.get("win")
        if not win:
            return None
        res = win.create_file_dialog(webview.FOLDER_DIALOG)
        return res[0] if res else None

    app = build(pick_folder)
    _, url = serve(app, args.port)
    holder["win"] = webview.create_window("모아찾기", url, width=1240, height=820, min_size=(820, 560))
    threading.Timer(0.5, app.start_background).start()
    webview.start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
