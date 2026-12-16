"""도구 모음: 화면 캡처·녹화, PDF, 압축. 모두 이 PC 안에서만 처리하고, 결과는 '문서\\모아' 폴더에 둔다."""
from __future__ import annotations

import io
import os
import re
import secrets
import shutil
import sys
import threading
import time
import hashlib
import subprocess
import tarfile
import zipfile
from pathlib import Path

from . import winapi
from . import convert
from .convert import ConvertError
from .extract import PDFIUM, pdfium_locked

MAX_UPLOAD = 1024 * 1024 * 1024      # 파일 하나 1GB
MAX_JOB_FILES = 2000
MAX_UNZIP_BYTES = 8 * 1024 ** 3      # 풀었을 때 합계 8GB
MAX_UNZIP_FILES = 100_000
MAX_PIXELS = 80_000_000
IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}
MEDIA_EXT = IMG_EXT | {".mp4"}
ARCHIVE_EXT = (".zip", ".7z", ".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz", ".rar", ".iso", ".cab", ".lzh", ".arj")
SEVENZIP_ONLY = (".rar", ".iso", ".cab", ".lzh", ".arj")  # 함께 넣은 7-Zip 으로 푼다


class ToolError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 실패 이유."""


def safe_name(name: str, default: str = "파일") -> str:
    """파일 이름으로 쓸 수 없는 글자를 빼고 폴더 부분은 버린다."""
    name = re.split(r"[\\/]", str(name))[-1]
    name = re.sub(r'[<>:"|?*\x00-\x1f]', "_", name).strip(" .")
    if not name or name.upper().split(".")[0] in {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}:
        name = f"_{name}" if name else default
    if len(name) > 150:
        stem, dot, ext = name.rpartition(".")
        name = (stem[:140] + dot + ext[:8]) if dot else name[:150]
    return name


def unique_path(folder: Path, name: str) -> Path:
    """같은 이름이 있으면 ' (2)', ' (3)'… 을 붙인다."""
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / name
    stem, ext = (p.stem, p.suffix)
    i = 2
    while p.exists():
        p = folder / f"{stem} ({i}){ext}"
        i += 1
    return p


def default_inbox_dir() -> Path:
    """보관함: 파일을 넣기만 하면 바로 찾아지는 폴더."""
    if os.environ.get("MOAFINDER_INBOX"):
        return Path(os.environ["MOAFINDER_INBOX"])
    docs = Path.home() / "Documents"
    base = docs if docs.is_dir() else Path.home()
    old = base / "모아찾기 보관함"      # 이름을 바꾸기 전에 만든 폴더가 있으면 그대로 쓴다
    return old if old.is_dir() else base / "모아 보관함"


def default_out_dir() -> Path:
    if os.environ.get("MOAFINDER_OUT"):
        return Path(os.environ["MOAFINDER_OUT"])
    docs = Path.home() / "Documents"
    base = docs if docs.is_dir() else Path.home()
    old = base / "모아찾기"             # 이름을 바꾸기 전에 만든 폴더가 있으면 그대로 쓴다
    return old if old.is_dir() else base / "모아"


def stamp() -> str:
    return time.strftime("%Y-%m-%d %H%M%S")


def rename_inside(root: Path, path: str, new_name: str) -> Path:
    """root 아래에 있는 파일·폴더의 이름을 바꾼다. 확장자는 그대로 두고, 같은 이름이 있으면 덮어쓰지 않는다."""
    try:
        p = Path(path).resolve()
        ok = p.exists() and Path(root).resolve() in p.parents
    except OSError:
        ok = False
    if not ok:
        raise ToolError("이름을 바꿀 수 없는 파일입니다.")
    new = safe_name(str(new_name).strip(), "")
    if not new:
        raise ToolError("이름을 적어 주세요.")
    if p.is_file() and p.suffix and not new.lower().endswith(p.suffix.lower()):
        new += p.suffix
    target = p.with_name(new)
    if target == p:
        return p
    if target.exists() and not (target.name.lower() == p.name.lower()):
        raise ToolError("같은 이름의 파일이 이미 있어요.")
    try:
        p.rename(target)
    except OSError:
        raise ToolError("이름을 바꾸지 못했습니다. 파일이 다른 프로그램에서 열려 있는지 확인해 주세요.") from None
    return target


def describe(p: Path) -> dict:
    s = p.stat()
    return {"path": str(p), "name": p.name, "size": s.st_size, "mtime": s.st_mtime, "dir": p.is_dir()}


# ───────────────────────── 클립보드(Windows)
def clipboard_image(img) -> bool:
    """그림을 클립보드에 넣는다. Windows 에서만 된다."""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes

    buf = io.BytesIO()
    img.convert("RGB").save(buf, "BMP")
    data = buf.getvalue()[14:]  # 파일 머리(14바이트)를 뺀 DIB
    u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
    k32.GlobalAlloc.restype = wintypes.HGLOBAL
    k32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    k32.GlobalLock.restype = wintypes.LPVOID
    k32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    k32.GlobalFree.argtypes = [wintypes.HGLOBAL]
    u32.OpenClipboard.argtypes = [wintypes.HWND]
    u32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    u32.SetClipboardData.restype = wintypes.HANDLE
    h = k32.GlobalAlloc(0x0002, len(data))
    if not h:
        return False
    p = k32.GlobalLock(h)
    ctypes.memmove(p, data, len(data))
    k32.GlobalUnlock(h)
    for _ in range(8):
        if u32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        k32.GlobalFree(h)
        return False
    try:
        u32.EmptyClipboard()
        ok = bool(u32.SetClipboardData(8, h))  # CF_DIB
        if not ok:
            k32.GlobalFree(h)
        return ok
    finally:
        u32.CloseClipboard()


# ───────────────────────── 화면 캡처·녹화
def screen_grab(all_screens: bool = False):
    from PIL import ImageGrab
    return ImageGrab.grab(all_screens=all_screens) if sys.platform == "win32" else ImageGrab.grab()


def ffmpeg_exe() -> str | None:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def scroll_shift(prev, cur) -> int | None:
    """두 화면(회색, 같은 크기 numpy 배열)에서 cur 가 prev 보다 몇 줄 아래로 내려갔는지. 0=그대로, None=알 수 없음."""
    import numpy as np
    h = prev.shape[0]
    blocks = 24
    w = prev.shape[1] // blocks * blocks
    if h < 60 or w < blocks:
        return None
    a = prev[:, :w].reshape(h, blocks, -1).mean(axis=2).astype(np.float32)
    b = cur[:, :w].reshape(h, blocks, -1).mean(axis=2).astype(np.float32)
    if float(np.abs(a - b).mean()) < 0.4:
        return 0
    best, best_s = 1e9, None
    for sft in range(1, h - 40):
        d = float(np.abs(a[sft:] - b[:h - sft]).mean())
        if d < best:
            best, best_s = d, sft
    return best_s if best < 3.0 else None


def stitch(frames: list) -> "object":
    """스크롤하며 찍은 화면들을 세로로 이어 붙인다."""
    import numpy as np
    from PIL import Image
    out = [frames[0]]
    prev = np.asarray(frames[0].convert("L"))
    for f in frames[1:]:
        cur = np.asarray(f.convert("L"))
        sft = scroll_shift(prev, cur)
        if not sft:
            break
        out.append(f.crop((0, f.height - sft, f.width, f.height)))
        prev = cur
    total = sum(i.height for i in out)
    canvas = Image.new("RGB", (frames[0].width, total))
    y = 0
    for i in out:
        canvas.paste(i, (0, y))
        y += i.height
    return canvas


class LoopbackAudio:
    """PC 에서 나는 소리를 WAV 로 받아 적는다(Windows WASAPI 루프백). 안 되면 조용히 포기한다.
    소리가 안 날 때는 장치가 아무것도 주지 않으므로, 흐른 시간만큼 무음을 채워 화면과 길이를 맞춘다."""

    RATE = 44100

    def __init__(self, path: Path):
        self.path = path
        self.stop = threading.Event()
        self.ok = False
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def finish(self, seconds: float) -> bool:
        self.stop.set()
        self.thread.join(3)
        return self.ok and self.path.is_file() and self.path.stat().st_size > 1000

    def _run(self):
        try:
            import wave

            import numpy as np
            import soundcard as sc
            mic = sc.get_microphone(id=str(sc.default_speaker().name), include_loopback=True)
            with wave.open(str(self.path), "wb") as w, mic.recorder(samplerate=self.RATE, channels=2) as rec:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(self.RATE)
                t0 = time.time()
                written = 0
                while not self.stop.is_set():
                    data = rec.record(numframes=self.RATE // 10)
                    due = int((time.time() - t0) * self.RATE) - len(data)
                    if due - written > self.RATE // 5:  # 무음 구간 채우기
                        w.writeframes(b"\0" * 4 * (due - written))
                        written = due
                    w.writeframes((np.clip(data, -1, 1) * 32767).astype("<i2").tobytes())
                    written += len(data)
                    self.ok = True
        except Exception:
            self.ok = self.ok and self.path.is_file()


class Capture:
    """화면 찍기. ui 가 있으면(창 실행) 찍기 전에 창을 숨기고, 영역 선택 창을 띄운다."""

    def __init__(self, out_dir, grabber=None, ui=None):
        self._out = out_dir            # () -> Path
        self.grabber = grabber or screen_grab
        self.ui = ui                   # hide() / show() / overlay() / close_overlay()
        self.lock = threading.Lock()
        self.pending = None            # 영역 선택을 기다리는 화면
        self.pending_mode = "region"
        self.wheel = winapi.wheel      # 테스트에서 바꿔 끼운다
        self.after = lambda: "edit"    # 찍은 뒤: "edit"=창을 띄워 꾸미기, "clip"=클립보드에만(창이 숨어 있었으면 그대로)
        self._was_visible = True
        self._rec_proc = None
        self.version = 0
        self.rec = {"running": False, "saving": False, "left": 0, "error": None}
        self._rec_stop = threading.Event()

    @property
    def dir(self) -> Path:
        d = self._out() / "캡처"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _hide(self):
        if self.ui:
            self._was_visible = getattr(self.ui, "visible", True)
            self.ui.hide()
            time.sleep(0.35)  # 창이 사라질 시간

    def _show(self, note: str | None = None):
        if not self.ui:
            return
        if self._was_visible or self.after() == "edit":
            self.ui.show()
        elif note and hasattr(self.ui, "notify"):
            self.ui.notify(note)

    def _rec_bar(self, on: bool):
        bar = getattr(self.ui, "rec_bar", None)
        if bar:
            bar(on)

    def _store(self, img, prefix: str = "캡처") -> dict:
        p = unique_path(self.dir, f"{prefix} {stamp()}.png")
        img.save(p, "PNG")
        self.version += 1
        return describe(p)

    def shot(self, mode: str = "full", delay: float = 0) -> dict:
        if self.rec["running"] or not self.lock.acquire(blocking=False):
            return {"ok": False, "error": "다른 캡처가 진행 중입니다."}
        try:
            if self.pending is not None:
                return {"ok": False, "error": "영역을 고르는 중입니다."}
            self._hide()
            if delay:
                time.sleep(max(0.0, min(float(delay), 10.0)))
            try:
                img = self.grabber(mode == "full")
            except Exception:
                self._show()
                return {"ok": False, "error": "이 환경에서는 화면을 찍을 수 없습니다."}
            if mode == "scroll" and not (self.ui and winapi.WIN):
                self._show()
                return {"ok": False, "error": "스크롤 캡처는 Windows 창으로 실행했을 때만 됩니다."}
            if mode == "window":
                rect = winapi.foreground_rect()
                if rect:
                    try:
                        from PIL import ImageGrab
                        img = ImageGrab.grab(bbox=rect, all_screens=True)
                    except Exception:
                        pass
            if mode in ("region", "scroll") and self.ui:
                self.pending = img
                self.pending_mode = mode
                try:
                    self.ui.overlay()
                    return {"ok": True, "pending": True}
                except Exception:
                    self.pending = None  # 선택 창을 못 띄우면 전체를 저장하고 화면에서 자르게 한다
            item = self._store(img)
            copied = clipboard_image(img) if mode != "region" else False
            self._show("찍어서 클립보드에 넣었어요." if copied else "찍어서 저장했어요.")
            return {"ok": True, "item": item, "crop": mode == "region", "copied": copied}
        finally:
            self.lock.release()

    def pending_png(self) -> bytes | None:
        img = self.pending
        if img is None:
            return None
        buf = io.BytesIO()
        img.save(buf, "PNG", compress_level=1)
        return buf.getvalue()

    def crop(self, x: float, y: float, w: float, h: float, cancel: bool = False) -> dict:
        """영역 선택 창에서 고른 범위(0~1 비율)로 자른다."""
        img, self.pending = self.pending, None
        out: dict = {"ok": False, "error": "취소했습니다."}
        try:
            if img is not None and not cancel:
                W, H = img.size
                l, t = max(0, round(x * W)), max(0, round(y * H))
                r, b = min(W, round((x + w) * W)), min(H, round((y + h) * H))
                if r - l >= 4 and b - t >= 4 and self.pending_mode == "scroll":
                    if self.ui:
                        self.ui.close_overlay()
                    cut = self._scroll((l, t, r, b))
                    out = {"ok": True, "item": self._store(cut, "스크롤 캡처"), "copied": False}
                elif r - l >= 4 and b - t >= 4:
                    cut = img.crop((l, t, r, b))
                    out = {"ok": True, "item": self._store(cut), "copied": clipboard_image(cut)}
        finally:
            if self.ui:
                try:
                    self.ui.close_overlay()
                finally:
                    self._show("찍어서 클립보드에 넣었어요." if out.get("copied") else ("찍어서 저장했어요." if out.get("ok") else None))
            self.version += 1
        return out

    def _scroll(self, box: tuple[int, int, int, int], max_frames: int = 40, max_height: int = 30000):
        """고른 범위에 휠을 굴려 가며 찍어서 이어 붙인다. 더 내려가지 않으면 멈춘다."""
        import numpy as np
        time.sleep(0.5)  # 선택 창이 사라질 시간
        frames = [self.grabber(False).crop(box)]
        cx, cy = (box[0] + box[2]) // 2, (box[1] + box[3]) // 2
        height = frames[0].height
        while len(frames) < max_frames and height < max_height:
            self.wheel(cx, cy, -3)
            time.sleep(0.45)
            cur = self.grabber(False).crop(box)
            sft = scroll_shift(np.asarray(frames[-1].convert("L")), np.asarray(cur.convert("L")))
            if not sft:
                break
            frames.append(cur)
            height += sft
        return stitch(frames)

    def ocr(self, name: str) -> dict:
        p = self.path_of(name)
        if not p or p.suffix.lower() in (".gif", ".mp4"):
            return {"ok": False, "error": "그림을 찾을 수 없습니다."}
        return winapi.ocr(p)

    def list(self) -> list[dict]:
        items = [describe(p) for p in self.dir.iterdir() if p.is_file() and p.suffix.lower() in MEDIA_EXT]
        items.sort(key=lambda d: -d["mtime"])
        return items[:300]

    def path_of(self, name: str) -> Path | None:
        p = self.dir / safe_name(name)
        return p if p.name == name and p.is_file() and p.suffix.lower() in MEDIA_EXT else None

    def save_png(self, data: bytes, name: str | None = None) -> dict:
        """편집한 그림 저장. PNG 인지 확인하고, name 이 있으면 그 파일을 덮어쓴다."""
        from PIL import Image
        try:
            img = Image.open(io.BytesIO(data))
            if img.format != "PNG" or img.width * img.height > MAX_PIXELS:
                raise ValueError
            img.load()
        except Exception:
            raise ToolError("그림을 저장하지 못했습니다.") from None
        old = self.path_of(name) if name else None
        p = old if old and old.suffix.lower() == ".png" else unique_path(self.dir, f"캡처 {stamp()}.png")
        p.write_bytes(data)
        self.version += 1
        return describe(p)

    def delete(self, name: str) -> bool:
        p = self.path_of(name)
        if p:
            p.unlink()
            self.version += 1
        return bool(p)

    def copy(self, name: str) -> bool:
        from PIL import Image
        p = self.path_of(name)
        if not p:
            return False
        with Image.open(p) as img:
            return clipboard_image(img)

    # ---- 녹화(GIF)
    def record_start(self, seconds: float = 10, fps: int = 5, kind: str = "gif", sound: bool = False) -> dict:
        if self.rec["running"] or self.rec["saving"] or self.pending is not None:
            return {"ok": False, "error": "이미 진행 중입니다."}
        if kind == "mp4":
            return self._record_mp4(max(1.0, min(float(seconds), 1800.0)), sound)
        seconds = max(1.0, min(float(seconds), 30.0))
        fps = max(2, min(int(fps), 8))
        try:
            self.grabber(False)
        except Exception:
            return {"ok": False, "error": "이 환경에서는 화면을 찍을 수 없습니다."}
        self._rec_stop.clear()
        self.rec.update(running=True, saving=False, left=seconds, error=None)
        threading.Thread(target=self._record, args=(seconds, fps), daemon=True).start()
        return {"ok": True}

    def record_stop(self) -> dict:
        self._rec_stop.set()
        return {"ok": True}

    def _record_mp4(self, seconds: float, sound: bool = False) -> dict:
        """동영상(MP4) 녹화. 함께 들어 있는 ffmpeg 로 주 모니터를 찍는다. sound 면 PC 소리도 함께(되는 PC 에서만)."""
        exe = ffmpeg_exe()
        if not winapi.WIN or not exe:
            return {"ok": False, "error": "동영상 녹화는 Windows 에서만 됩니다."}
        out = unique_path(self.dir, f"녹화 {stamp()}.mp4")
        cmd = [exe, "-hide_banner", "-loglevel", "error", "-y", "-f", "gdigrab", "-framerate", "15", "-draw_mouse", "1", "-i", "desktop",
               "-t", f"{seconds:.0f}", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2", "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)]
        self._rec_stop.clear()
        self.rec.update(running=True, saving=False, left=seconds, error=None)

        def run():
            try:
                self._hide()
                self._rec_bar(True)
                wav = out.with_suffix(".wav")
                audio = LoopbackAudio(wav) if sound else None
                if audio:
                    audio.start()
                proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=winapi.NO_WINDOW)
                t0 = time.time()
                while proc.poll() is None:
                    self.rec["left"] = max(0.0, seconds - (time.time() - t0))
                    if self._rec_stop.wait(0.3):
                        try:
                            proc.stdin.write(b"q")  # ffmpeg 에게 '그만'
                            proc.stdin.flush()
                        except OSError:
                            pass
                        break
                self.rec.update(running=False, saving=True, left=0)
                self._show()
                try:
                    proc.wait(30)
                except subprocess.TimeoutExpired:
                    proc.kill()
                if audio:
                    if audio.finish(seconds) and out.is_file():
                        mixed = out.with_name(out.stem + " (소리).mp4")
                        r = subprocess.run([exe, "-hide_banner", "-loglevel", "error", "-y", "-i", str(out), "-i", str(wav), "-c:v", "copy",
                                            "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(mixed)],
                                           stdin=subprocess.DEVNULL, capture_output=True, timeout=300, creationflags=winapi.NO_WINDOW)
                        if r.returncode == 0 and mixed.is_file() and mixed.stat().st_size > 1000:
                            mixed.replace(out)
                        else:
                            mixed.unlink(missing_ok=True)
                            self.rec["error"] = "소리는 담지 못해 화면만 저장했습니다."
                    else:
                        self.rec["error"] = "소리는 담지 못해 화면만 저장했습니다."
                    wav.unlink(missing_ok=True)
                if not out.is_file() or out.stat().st_size < 1000:
                    out.unlink(missing_ok=True)
                    self.rec["error"] = "녹화하지 못했습니다."
            except Exception:
                self.rec["error"] = "녹화하지 못했습니다."
                self._show()
            finally:
                self._rec_bar(False)
                self.rec.update(running=False, saving=False, left=0)
                self.version += 1

        threading.Thread(target=run, daemon=True).start()
        return {"ok": True}

    def _record(self, seconds: float, fps: int):
        from PIL import Image
        frames = []
        try:
            self._hide()
            self._rec_bar(True)
            step = 1.0 / fps
            t0 = time.time()
            nxt = t0
            while not self._rec_stop.is_set() and time.time() - t0 < seconds:
                img = self.grabber(False)
                if img.width > 960:
                    img = img.resize((960, round(img.height * 960 / img.width)), Image.Resampling.BILINEAR)
                frames.append(img.convert("RGB").quantize(colors=128, method=Image.Quantize.FASTOCTREE))
                self.rec["left"] = max(0.0, seconds - (time.time() - t0))
                nxt += step
                self._rec_stop.wait(max(0.0, nxt - time.time()))
            self.rec.update(running=False, saving=True, left=0)
            self._show()
            if frames:
                p = unique_path(self.dir, f"녹화 {stamp()}.gif")
                frames[0].save(p, save_all=True, append_images=frames[1:], duration=int(1000 / fps), loop=0)
        except Exception:
            self.rec["error"] = "녹화하지 못했습니다."
            self._show()
        finally:
            self._rec_bar(False)
            self.rec.update(running=False, saving=False, left=0)
            self.version += 1


# ───────────────────────── PDF
def parse_pages(spec: str, total: int) -> list[int]:
    """'1-3, 5, 8-' → 0부터 세는 쪽 번호 목록(적은 순서 그대로)."""
    out: list[int] = []
    spec = (spec or "").replace(" ", "")
    if not spec:
        raise ToolError("쪽 번호를 적어 주세요. 예: 1-3, 5")
    for part in spec.split(","):
        m = re.fullmatch(r"(\d*)(?:([-~])(\d*))?", part)
        if not m or part in ("", "-", "~"):
            raise ToolError(f"쪽 번호를 알 수 없습니다: {part or '(빈칸)'}")
        a = int(m.group(1)) if m.group(1) else 1
        b = (int(m.group(3)) if m.group(3) else total) if m.group(2) else a
        if a < 1 or b > total or a > b:
            raise ToolError(f"이 문서는 1쪽부터 {total}쪽까지 있습니다: {part}")
        out.extend(range(a - 1, b))
    return out


@pdfium_locked
def _open_pdf(path: Path):
    import pypdfium2 as pdfium
    try:
        return pdfium.PdfDocument(str(path))
    except Exception as e:
        if "password" in str(e).lower():
            raise ToolError(f"암호가 걸린 PDF는 다룰 수 없습니다: {path.name}") from None
        raise ToolError(f"PDF를 열 수 없습니다(깨졌거나 PDF가 아님): {path.name}") from None


@pdfium_locked
def pdf_merge(paths: list[Path], out: Path):
    import pypdfium2 as pdfium
    if len(paths) < 2:
        raise ToolError("합칠 PDF를 둘 이상 넣어 주세요.")
    new = pdfium.PdfDocument.new()
    for p in paths:
        src = _open_pdf(p)
        new.import_pages(src)
        src.close()
    new.save(str(out))
    new.close()


@pdfium_locked
def pdf_extract(path: Path, pages: list[int], out: Path):
    import pypdfium2 as pdfium
    src = _open_pdf(path)
    new = pdfium.PdfDocument.new()
    new.import_pages(src, pages=pages)
    new.save(str(out))
    new.close()
    src.close()


@pdfium_locked
def pdf_split(path: Path, every: int, folder: Path, stem: str) -> list[Path]:
    src = _open_pdf(path)
    n = len(src)
    src.close()
    every = max(1, int(every))
    if n <= every:
        raise ToolError(f"이 문서는 {n}쪽이라 {every}쪽씩 나눌 것이 없습니다.")
    outs = []
    for a in range(0, n, every):
        b = min(n, a + every)
        label = f"{a + 1}" if b - a == 1 else f"{a + 1}-{b}"
        out = unique_path(folder, f"{stem} ({label}쪽).pdf")
        pdf_extract(path, list(range(a, b)), out)
        outs.append(out)
    return outs


@pdfium_locked
def pdf_rotate(path: Path, pages: list[int] | None, degrees: int, out: Path):
    if degrees not in (90, 180, 270):
        raise ToolError("90, 180, 270도 중에서 골라 주세요.")
    doc = _open_pdf(path)
    for i in (pages if pages is not None else range(len(doc))):
        page = doc[i]
        page.set_rotation((page.get_rotation() + degrees) % 360)
        page.close()
    doc.save(str(out))
    doc.close()


@pdfium_locked
def pdf_to_images(path: Path, folder: Path, stem: str, fmt: str = "png", dpi: int = 150) -> list[Path]:
    doc = _open_pdf(path)
    dpi = max(50, min(int(dpi), 300))
    fmt = "jpg" if fmt == "jpg" else "png"
    outs = []
    width = len(str(len(doc)))
    for i in range(len(doc)):
        page = doc[i]
        img = page.render(scale=dpi / 72).to_pil()
        out = unique_path(folder, f"{stem} {str(i + 1).zfill(width)}쪽.{fmt}")
        img.convert("RGB").save(out, "JPEG", quality=90) if fmt == "jpg" else img.save(out, "PNG")
        page.close()
        outs.append(out)
    doc.close()
    return outs


def images_to_pdf(paths: list[Path], out: Path):
    from PIL import Image, ImageOps
    if not paths:
        raise ToolError("그림 파일을 넣어 주세요.")
    pages = []
    for p in paths:
        try:
            img = Image.open(p)
            if img.width * img.height > MAX_PIXELS:
                raise ValueError
            img = ImageOps.exif_transpose(img)
            if img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGBA")
                bg = Image.new("RGB", img.size, "white")
                bg.paste(img, mask=img.split()[-1])
                img = bg
            else:
                img = img.convert("RGB")
            if img.width > 2480:  # A4 300dpi 너비
                img = img.resize((2480, round(img.height * 2480 / img.width)), Image.Resampling.LANCZOS)
            pages.append(img)
        except Exception:
            raise ToolError(f"그림을 열 수 없습니다: {p.name}") from None
    pages[0].save(out, "PDF", save_all=True, append_images=pages[1:], resolution=150)


@pdfium_locked
def pdf_delete(path: Path, pages: list[int], out: Path):
    src = _open_pdf(path)
    keep = [i for i in range(len(src)) if i not in set(pages)]
    src.close()
    if not keep:
        raise ToolError("모든 쪽을 지울 수는 없습니다.")
    pdf_extract(path, keep, out)


def _pypdf_reader(path: Path, password: str | None):
    from pypdf import PdfReader
    try:
        r = PdfReader(str(path))
        if r.is_encrypted:
            if not password:
                raise ToolError(f"암호가 걸린 PDF입니다. 암호를 넣어 주세요: {path.name}")
            if not r.decrypt(password):
                raise ToolError("암호가 맞지 않습니다.")
        return r
    except ToolError:
        raise
    except Exception:
        raise ToolError(f"PDF를 열 수 없습니다(깨졌거나 PDF가 아님): {path.name}") from None


@pdfium_locked
def pdf_lock(path: Path, password: str, out: Path):
    from pypdf import PdfWriter
    if len(password) < 4:
        raise ToolError("암호는 4글자 이상으로 정해 주세요.")
    w = PdfWriter(clone_from=_pypdf_reader(path, None))
    w.encrypt(password, algorithm="AES-256")
    with open(out, "wb") as f:
        w.write(f)


@pdfium_locked
def pdf_unlock(path: Path, password: str, out: Path):
    from pypdf import PdfWriter
    r = _pypdf_reader(path, password)
    if not r.is_encrypted:
        raise ToolError(f"암호가 걸려 있지 않은 PDF입니다: {path.name}")
    w = PdfWriter(clone_from=r)
    with open(out, "wb") as f:
        w.write(f)


@pdfium_locked
def pdf_compress(path: Path, out: Path, quality: int = 60, max_side: int = 1600):
    """그림을 줄이고 다시 눌러 담아 용량을 줄인다. 글자는 그대로 둔다."""
    from PIL import Image
    from pypdf import PdfWriter
    w = PdfWriter(clone_from=_pypdf_reader(path, None))
    quality = max(20, min(int(quality), 90))
    for page in w.pages:
        try:
            for img in page.images:
                try:
                    pil = img.image
                    if pil is None or pil.width * pil.height < 40_000 or pil.mode in ("RGBA", "LA", "P", "1"):
                        continue  # 작은 그림·투명 그림·흑백 도장은 건드리지 않는다
                    if max(pil.size) > max_side:
                        k = max_side / max(pil.size)
                        pil = pil.resize((max(1, round(pil.width * k)), max(1, round(pil.height * k))), Image.Resampling.LANCZOS)
                    img.replace(pil.convert("RGB"), quality=quality)
                except Exception:
                    continue
            page.compress_content_streams()
        except Exception:
            continue
    w.compress_identical_objects()
    with open(out, "wb") as f:
        w.write(f)
    if out.stat().st_size >= path.stat().st_size:  # 줄지 않았으면 원본을 그대로 준다
        shutil.copyfile(path, out)


@pdfium_locked
def pdf_text(path: Path, out: Path):
    from .extract import ReadError, read
    try:
        parts = read(path)
    except ReadError as e:
        raise ToolError(f"{path.name}: {e}") from None
    out.write_text("\n\n".join(f"[{p.where}]\n{p.text}" if p.where else p.text for p in parts), encoding="utf-8-sig")


# ───────────────────────── 압축
def zip_make(files: list[tuple[Path, str]], out: Path):
    if not files:
        raise ToolError("압축할 파일을 넣어 주세요.")
    used: set[str] = set()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for path, rel in files:
            parts = [safe_name(x) for x in re.split(r"[\\/]", rel) if x not in ("", ".", "..")] or [path.name]
            arc = "/".join(parts)
            base, i = arc, 2
            while arc.lower() in used:
                stem, dot, ext = base.rpartition(".")
                arc = f"{stem} ({i}){dot}{ext}" if dot and "/" not in ext else f"{base} ({i})"
                i += 1
            used.add(arc.lower())
            z.write(path, arc)


def _zip_name(info: zipfile.ZipInfo) -> str:
    """한글 Windows 에서 만든 압축 파일은 이름이 CP949 로 들어 있다(표시 없음). 그 경우를 되살린다."""
    if info.flag_bits & 0x800:
        return info.filename
    try:
        return info.filename.encode("cp437").decode("cp949")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return info.filename


def zip_extract(path: Path, dest: Path, password: str | None = None) -> int:
    """dest 아래에만 푼다(경로 빠져나가기·압축 폭탄 방지). 푼 파일 수를 돌려준다."""
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise ToolError(f"ZIP 파일이 아니거나 깨졌습니다: {path.name}") from None
    with z:
        infos = z.infolist()
        if len(infos) > MAX_UNZIP_FILES or sum(i.file_size for i in infos) > MAX_UNZIP_BYTES:
            raise ToolError("압축을 풀면 너무 큽니다(8GB 또는 10만 개 초과).")
        if any(i.flag_bits & 0x1 for i in infos) and not password:
            raise ToolError("암호가 걸린 압축 파일입니다. 암호를 넣어 주세요.")
        dest.mkdir(parents=True, exist_ok=True)
        root = dest.resolve()
        count = 0
        written = 0
        for info in infos:
            parts = [safe_name(x) for x in re.split(r"[\\/]", _zip_name(info)) if x not in ("", ".", "..")]
            if not parts:
                continue
            target = root.joinpath(*parts)
            if root not in target.resolve().parents and target.resolve() != root:
                continue
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                with z.open(info, pwd=password.encode("utf-8") if password else None) as src, open(target, "wb") as dst:
                    while True:
                        buf = src.read(1024 * 1024)
                        if not buf:
                            break
                        written += len(buf)
                        if written > MAX_UNZIP_BYTES:
                            raise ToolError("압축을 풀면 너무 큽니다.")
                        dst.write(buf)
            except RuntimeError:
                target.unlink(missing_ok=True)
                raise ToolError("암호가 맞지 않습니다.") from None
            except NotImplementedError:
                target.unlink(missing_ok=True)
                raise ToolError("이 압축 방식은 아직 풀지 못합니다(AES 암호 등).") from None
            except zipfile.BadZipFile:
                target.unlink(missing_ok=True)
                raise ToolError("암호가 맞지 않거나 파일이 깨졌습니다.") from None
            count += 1
        return count


def _check_tree(dest: Path):
    """푼 결과에 폴더 밖을 가리키는 링크가 있으면 지운다."""
    root = dest.resolve()
    for p in dest.rglob("*"):
        if p.is_symlink() or (root not in p.resolve().parents and p.resolve() != root):
            p.unlink(missing_ok=True)


def sevenzip_extract(path: Path, dest: Path, password: str | None = None) -> int:
    import py7zr
    try:
        with py7zr.SevenZipFile(path, "r", password=password or None) as z:
            if z.needs_password() and not password:
                raise ToolError("암호가 걸린 압축 파일입니다. 암호를 넣어 주세요.")
            info = z.archiveinfo()
            names = z.getnames()
            if info.uncompressed > MAX_UNZIP_BYTES or len(names) > MAX_UNZIP_FILES:
                raise ToolError("압축을 풀면 너무 큽니다(8GB 또는 10만 개 초과).")
            dest.mkdir(parents=True, exist_ok=True)
            z.extractall(path=dest)
    except ToolError:
        raise
    except py7zr.exceptions.PasswordRequired:
        raise ToolError("암호가 걸린 압축 파일입니다. 암호를 넣어 주세요.") from None
    except (py7zr.exceptions.Bad7zFile, py7zr.exceptions.CrcError, EOFError, OSError, ValueError, Exception) as e:
        if password:
            raise ToolError("암호가 맞지 않거나 파일이 깨졌습니다.") from None
        raise ToolError(f"7z 파일을 풀지 못했습니다: {path.name}") from e
    _check_tree(dest)
    return sum(1 for p in dest.rglob("*") if p.is_file())


def sevenzip_make(files: list[tuple[Path, str]], out: Path, password: str | None = None):
    import py7zr
    if not files:
        raise ToolError("압축할 파일을 넣어 주세요.")
    with py7zr.SevenZipFile(out, "w", password=password or None) as z:
        used: set[str] = set()
        for path, rel in files:
            arc = "/".join([safe_name(x) for x in re.split(r"[\\/]", rel) if x not in ("", ".", "..")] or [path.name])
            base, i = arc, 2
            while arc.lower() in used:
                arc = f"{base} ({i})"
                i += 1
            used.add(arc.lower())
            z.write(path, arc)


def tar_extract(path: Path, dest: Path) -> int:
    try:
        with tarfile.open(path) as t:
            members = t.getmembers()
            if len(members) > MAX_UNZIP_FILES or sum(m.size for m in members) > MAX_UNZIP_BYTES:
                raise ToolError("압축을 풀면 너무 큽니다(8GB 또는 10만 개 초과).")
            dest.mkdir(parents=True, exist_ok=True)
            t.extractall(dest, filter="data")  # 폴더 밖 경로·링크·특수 파일을 막는다
    except ToolError:
        raise
    except (tarfile.TarError, OSError, EOFError):
        raise ToolError(f"TAR 파일을 풀지 못했습니다: {path.name}") from None
    return sum(1 for p in dest.rglob("*") if p.is_file())


def sevenzip_exe() -> str | None:
    """함께 넣은 7-Zip(bin/7z.exe). 없으면 PC 에 설치된 것."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    cands = [base / "bin" / "7z.exe", Path(sys.executable).parent / "bin" / "7z.exe"]
    if winapi.WIN:
        cands += [Path(os.environ.get(k, "")) / "7-Zip" / "7z.exe" for k in ("ProgramFiles", "ProgramFiles(x86)") if os.environ.get(k)]
    for c in cands:
        if c.is_file():
            return str(c)
    return shutil.which("7z") or shutil.which("7zz")


def external_extract(path: Path, dest: Path, password: str | None = None) -> int:
    """RAR·ISO·CAB 등: 7-Zip 실행 파일로 푼다."""
    exe = sevenzip_exe()
    if not exe:
        raise ToolError("이 형식을 풀려면 7-Zip 이 필요한데 찾지 못했습니다.")
    pw = f"-p{password or ''}"  # 빈 암호라도 줘야 암호를 묻느라 멈추지 않는다
    run = lambda args: subprocess.run([exe, *args], capture_output=True, stdin=subprocess.DEVNULL, timeout=3600, creationflags=winapi.NO_WINDOW)  # noqa: E731
    try:
        r = run(["l", "-slt", "-sccUTF-8", pw, str(path)])
        text = (r.stdout + r.stderr).decode("utf-8", "replace")
        if r.returncode != 0:
            if "password" in text.lower() or "encrypted" in text.lower():
                raise ToolError("암호가 걸린 압축 파일입니다. 암호를 넣어 주세요." if not password else "암호가 맞지 않습니다.")
            raise ToolError(f"압축 파일을 열 수 없습니다(깨졌거나 지원하지 않는 형식): {path.name}")
        sizes = [int(x) for x in re.findall(r"^Size = (\d+)", text, re.M)]
        if sum(sizes) > MAX_UNZIP_BYTES or len(sizes) > MAX_UNZIP_FILES:
            raise ToolError("압축을 풀면 너무 큽니다(8GB 또는 10만 개 초과).")
        dest.mkdir(parents=True, exist_ok=True)
        r = run(["x", "-y", "-aou", "-sccUTF-8", f"-o{dest}", pw, str(path)])
        if r.returncode not in (0, 1):
            text = (r.stdout + r.stderr).decode("utf-8", "replace").lower()
            if "password" in text:
                raise ToolError("암호가 걸린 압축 파일입니다. 암호를 넣어 주세요." if not password else "암호가 맞지 않습니다.")
            raise ToolError(f"압축을 풀지 못했습니다: {path.name}")
    except subprocess.TimeoutExpired:
        raise ToolError("압축 푸는 데 너무 오래 걸려 멈췄습니다.") from None
    _check_tree(dest)
    return sum(1 for p in dest.rglob("*") if p.is_file())


def archive_stem(name: str) -> str:
    low = name.lower()
    for ext in sorted(ARCHIVE_EXT, key=len, reverse=True):
        if low.endswith(ext):
            return name[: -len(ext)] or "압축"
    return Path(name).stem


# ───────────────────────── 동영상 받기
class Downloader:
    """주소의 동영상을 내려받는다(yt-dlp). 보호(DRM)된 영상은 받을 수 없다."""

    def __init__(self, out_dir):
        self._out = out_dir
        self.state = {"running": False, "percent": 0.0, "title": "", "error": None, "file": None, "speed": ""}
        self._cancel = threading.Event()

    def start(self, url: str, quality: str = "best") -> dict:
        url = (url or "").strip()
        if self.state["running"]:
            return {"ok": False, "error": "이미 받는 중입니다."}
        if not re.match(r"^https?://[^\s/]+\.[^\s]+$", url) or len(url) > 2000:
            return {"ok": False, "error": "http:// 또는 https:// 로 시작하는 주소를 넣어 주세요."}
        self._cancel.clear()
        self.state.update(running=True, percent=0.0, title="", error=None, file=None, speed="")
        threading.Thread(target=self._run, args=(url, quality), daemon=True).start()
        return {"ok": True}

    def cancel(self) -> dict:
        self._cancel.set()
        return {"ok": True}

    def _run(self, url: str, quality: str):
        folder = self._out() / "동영상"
        folder.mkdir(parents=True, exist_ok=True)
        ff = ffmpeg_exe()

        def hook(d):
            if self._cancel.is_set():
                raise KeyboardInterrupt
            if d.get("status") == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                if total:
                    self.state["percent"] = round(min(99.0, d.get("downloaded_bytes", 0) * 100 / total), 1)
                sp = d.get("speed")
                self.state["speed"] = f"{sp / 1048576:.1f}MB/초" if sp else ""
                self.state["title"] = (d.get("info_dict") or {}).get("title") or self.state["title"]

        if quality == "audio":
            fmt = "ba[ext=m4a]/ba/b"
        elif ff:
            cap = "[height<=720]" if quality == "720" else ""
            fmt = f"bv*{cap}[ext=mp4]+ba[ext=m4a]/b{cap}[ext=mp4]/bv*{cap}+ba/b{cap}/b"
        else:
            fmt = "b[ext=mp4]/b"
        opts = {
            "format": fmt, "outtmpl": str(folder / "%(title).120B [%(id)s].%(ext)s"), "noplaylist": True, "quiet": True, "no_warnings": True,
            "noprogress": True, "progress_hooks": [hook], "windowsfilenames": True, "restrictfilenames": False, "overwrites": False,
            "retries": 3, "socket_timeout": 20, "merge_output_format": "mp4", "max_filesize": 8 * 1024 ** 3,
        }
        if ff:
            opts["ffmpeg_location"] = ff
        try:
            import yt_dlp
            with yt_dlp.YoutubeDL(opts) as y:
                info = y.extract_info(url, download=True)
                if info.get("_type") == "playlist":
                    info = (info.get("entries") or [info])[0]
                path = (info.get("requested_downloads") or [{}])[0].get("filepath") or y.prepare_filename(info)
                self.state.update(title=info.get("title") or "", file=describe(Path(path)) if Path(path).is_file() else None, percent=100.0)
                if not self.state["file"]:
                    self.state["error"] = "받은 파일을 찾지 못했습니다."
        except KeyboardInterrupt:
            self.state["error"] = "받기를 멈췄습니다."
        except Exception as e:
            msg = str(e)
            if "DRM" in msg:
                self.state["error"] = "보호(DRM)된 영상이라 받을 수 없습니다."
            elif "Unsupported URL" in msg:
                self.state["error"] = "이 주소에서는 동영상을 찾지 못했습니다."
            elif "Private" in msg or "Sign in" in msg or "login" in msg.lower():
                self.state["error"] = "로그인이 필요하거나 비공개인 영상입니다."
            else:
                self.state["error"] = "받지 못했습니다. 주소를 확인하거나 잠시 뒤에 다시 해 보세요."
        finally:
            self.state.update(running=False, speed="")


# ───────────────────────── 파일 정리(큰 파일·똑같은 파일)
class Cleaner:
    def __init__(self, store):
        self.store = store
        self.state = {"running": False, "done": 0, "total": 0, "groups": None}

    def large(self, limit: int = 100) -> list[dict]:
        return [dict(r) for r in self.store.q("SELECT path, name, ext, size, mtime FROM names ORDER BY size DESC LIMIT ?", (limit,))]

    def find_dupes(self, min_size: int = 100 * 1024) -> dict:
        if self.state["running"]:
            return {"ok": False, "error": "이미 찾는 중입니다."}
        self.state.update(running=True, done=0, total=0, groups=None)
        threading.Thread(target=self._dupes, args=(min_size,), daemon=True).start()
        return {"ok": True}

    def _dupes(self, min_size: int):
        try:
            rows = self.store.q("SELECT path, name, size, mtime FROM names WHERE size >= ? AND size IN "
                                "(SELECT size FROM names WHERE size >= ? GROUP BY size HAVING count(*) > 1) ORDER BY size DESC", (min_size, min_size))
            self.state["total"] = len(rows)
            by: dict[tuple[int, str], list[dict]] = {}
            for r in rows:
                self.state["done"] += 1
                try:
                    h = hashlib.sha1()
                    with open(r["path"], "rb") as f:
                        while True:
                            buf = f.read(4 * 1024 * 1024)
                            if not buf:
                                break
                            h.update(buf)
                except OSError:
                    continue
                by.setdefault((r["size"], h.hexdigest()), []).append(dict(r))
            groups = [{"size": k[0], "files": sorted(v, key=lambda d: d["mtime"])} for k, v in by.items() if len(v) > 1]
            groups.sort(key=lambda g: -g["size"] * (len(g["files"]) - 1))
            self.state["groups"] = groups[:300]
        finally:
            self.state["running"] = False

    def recycle(self, paths: list[str]) -> dict:
        ok = [p for p in paths if isinstance(p, str) and self.store.q("SELECT 1 FROM names WHERE path = ?", (p,)) and os.path.isfile(p)]
        if not ok:
            return {"ok": False, "error": "지울 파일이 없습니다."}
        if not winapi.WIN:
            return {"ok": False, "error": "휴지통으로 보내기는 Windows 에서만 됩니다."}
        if not winapi.recycle(ok):
            return {"ok": False, "error": "휴지통으로 보내지 못했습니다."}
        for p in ok:
            if not os.path.exists(p):
                self.store.x("DELETE FROM names WHERE path = ?", (p,))
        return {"ok": True, "count": len(ok)}


# ───────────────────────── 작업(파일을 받아 처리하고 결과 폴더에 저장)
class Jobs:
    def __init__(self, work_dir: Path, out_dir):
        self.work = work_dir
        self._out = out_dir
        self.jobs: dict[str, list[dict]] = {}
        self.lock = threading.Lock()
        shutil.rmtree(self.work, ignore_errors=True)  # 지난 실행의 임시 파일

    def new(self) -> str:
        with self.lock:
            for old in list(self.jobs)[:-20]:  # 버려진 작업 정리
                self.drop(old)
            job = secrets.token_hex(8)
            self.jobs[job] = []
            (self.work / job).mkdir(parents=True, exist_ok=True)
            return job

    def drop(self, job: str):
        self.jobs.pop(job, None)
        shutil.rmtree(self.work / job, ignore_errors=True)

    def upload(self, job: str, name: str, rel: str, stream, length: int) -> dict:
        files = self.jobs.get(job)
        if files is None:
            raise ToolError("작업을 찾을 수 없습니다. 다시 시도해 주세요.")
        if len(files) >= MAX_JOB_FILES:
            raise ToolError(f"한 번에 {MAX_JOB_FILES}개까지 넣을 수 있습니다.")
        name = safe_name(name)
        p = self.work / job / f"{len(files):05d}_{name}"
        left = length
        with open(p, "wb") as f:
            while left > 0:
                buf = stream.read(min(left, 1024 * 1024))
                if not buf:
                    break
                f.write(buf)
                left -= len(buf)
        if left:
            p.unlink(missing_ok=True)
            raise ToolError("파일을 받다가 끊겼습니다.")
        entry = {"path": p, "name": name, "rel": rel or name}
        files.append(entry)
        info = {"ok": True, "index": len(files) - 1, "name": name}
        if name.lower().endswith(".pdf"):
            try:
                with PDFIUM:
                    doc = _open_pdf(p)
                    info["pages"] = len(doc)
                    doc.close()
            except ToolError as e:
                info["warn"] = str(e)
        return info

    def run_paths(self, items: list[tuple[Path, str]], op: str, opts: dict) -> dict:
        """이미 이 PC에 있는 파일(색인된 문서)에 바로 작업한다. 원본은 읽기만 한다."""
        job = self.new()
        self.jobs[job].extend({"path": Path(p), "name": n, "rel": n} for p, n in items)
        return self.run(job, op, opts)

    def run(self, job: str, op: str, opts: dict) -> dict:
        files = self.jobs.get(job)
        if files is None:
            return {"ok": False, "error": "작업을 찾을 수 없습니다. 다시 시도해 주세요."}
        try:
            order = opts.get("order")
            if isinstance(order, list) and sorted(order) == list(range(len(files))):
                files = [files[i] for i in order]
            outs, folder = self._run(files, op, opts)
            return {"ok": True, "outputs": [describe(p) for p in outs[:200]], "count": len(outs), "folder": str(folder)}
        except (ToolError, ConvertError) as e:
            return {"ok": False, "error": str(e)}
        except Exception as e:
            return {"ok": False, "error": f"처리하지 못했습니다({type(e).__name__})."}
        finally:
            self.drop(job)

    def _run(self, files: list[dict], op: str, o: dict) -> tuple[list[Path], Path]:
        if not files:
            raise ToolError("파일을 넣어 주세요.")
        first = files[0]
        stem = Path(first["name"]).stem
        pdf_dir, zip_dir = self._out() / "PDF", self._out() / "압축"
        custom = str(o.get("name") or "").strip()

        def nm(default: str, ext: str = "", single: bool = True) -> str:
            """결과 이름. 사용자가 이름을 적었고 결과가 하나일 때는 그 이름을 쓴다."""
            if not custom or not single:
                return default + ext
            c = custom[:-len(ext)] if ext and custom.lower().endswith(ext) else custom
            return safe_name(c) + ext
        one = len(files) == 1

        def need_pdf(fs):
            for f in fs:
                if not f["name"].lower().endswith(".pdf"):
                    raise ToolError(f"PDF 파일만 넣어 주세요: {f['name']}")

        conv_dir = self._out() / "변환"
        if op == "conv.topdf":
            outs = []
            for f in files:
                low = f["name"].lower()
                if low.endswith(".svgpages"):       # 화면에서 rhwp 가 그려 보낸 한글 문서의 쪽들
                    out = unique_path(conv_dir, nm(Path(f["name"][:-len(".svgpages")]).stem, ".pdf", one))
                    convert.svgpages_to_pdf(f["path"], out)
                elif Path(low).suffix in convert.OFFICE_EXT:
                    out = unique_path(conv_dir, nm(Path(f["name"]).stem, ".pdf", one))
                    convert.office_to_pdf(f["path"], out)
                else:
                    raise ToolError(f"PDF로 바꿀 수 없는 형식입니다: {f['name']}")
                outs.append(out)
            return outs, conv_dir
        if op == "conv.pdf2docx":
            need_pdf(files)
            outs = []
            for f in files:
                out = unique_path(conv_dir, nm(Path(f["name"]).stem, ".docx", one))
                convert.pdf_to_docx(f["path"], out)
                outs.append(out)
            return outs, conv_dir
        if op == "conv.save":                        # 화면에서 rhwp 가 만든 한글 파일을 받아 두기
            outs = []
            for f in files:
                ext = Path(f["name"]).suffix.lower()
                with open(f["path"], "rb") as fh:
                    head = fh.read(8)
                if not ((ext == ".hwpx" and head[:2] == b"PK") or (ext == ".hwp" and head[:4] == b"\xd0\xcf\x11\xe0")):
                    raise ToolError("한글 파일로 만들지 못했습니다.")
                out = unique_path(conv_dir, nm(Path(f["name"]).stem, ext, one))
                shutil.copyfile(f["path"], out)
                outs.append(out)
            return outs, conv_dir
        if op == "pdf.merge":
            need_pdf(files)
            out = unique_path(pdf_dir, nm(f"{stem} 외 {len(files) - 1}개 합침", ".pdf"))
            pdf_merge([f["path"] for f in files], out)
            return [out], pdf_dir
        if op in ("pdf.lock", "pdf.unlock", "pdf.compress"):
            need_pdf(files)
            outs = []
            pw = str(o.get("password") or "")
            for f in files:
                st = Path(f["name"]).stem
                if op == "pdf.lock":
                    out = unique_path(pdf_dir, nm(f"{st} (암호)", ".pdf", one))
                    pdf_lock(f["path"], pw, out)
                elif op == "pdf.unlock":
                    out = unique_path(pdf_dir, nm(f"{st} (암호 없음)", ".pdf", one))
                    pdf_unlock(f["path"], pw, out)
                else:
                    out = unique_path(pdf_dir, nm(f"{st} (줄임)", ".pdf", one))
                    pdf_compress(f["path"], out, int(o.get("quality") or 60))
                outs.append(out)
            return outs, pdf_dir
        if op in ("pdf.extract", "pdf.split", "pdf.rotate", "pdf.images", "pdf.pageimage", "pdf.text", "pdf.delete"):
            need_pdf(files)
            outs: list[Path] = []
            for f in files:
                st = Path(f["name"]).stem
                with PDFIUM:
                    doc = _open_pdf(f["path"])
                    total = len(doc)
                    doc.close()
                if op == "pdf.extract":
                    pages = parse_pages(str(o.get("pages") or ""), total)
                    out = unique_path(pdf_dir, nm(f"{st} (뽑은 쪽)", ".pdf", one))
                    pdf_extract(f["path"], pages, out)
                    outs.append(out)
                elif op == "pdf.delete":
                    out = unique_path(pdf_dir, nm(f"{st} (쪽 지움)", ".pdf", one))
                    pdf_delete(f["path"], parse_pages(str(o.get("pages") or ""), total), out)
                    outs.append(out)
                elif op == "pdf.split":
                    outs += pdf_split(f["path"], int(o.get("every") or 1), unique_path(pdf_dir, nm(f"{st} 나눔", "", one)), nm(st, "", one))
                elif op == "pdf.rotate":
                    pages = parse_pages(str(o["pages"]), total) if o.get("pages") else None
                    out = unique_path(pdf_dir, nm(f"{st} (돌림)", ".pdf", one))
                    pdf_rotate(f["path"], pages, int(o.get("degrees") or 90), out)
                    outs.append(out)
                elif op == "pdf.pageimage":           # 한 쪽만 그림으로
                    n = parse_pages(str(o.get("pages") or "1"), total)[0] + 1
                    out = unique_path(pdf_dir, nm(f"{st} {n}쪽", ".png", one))
                    with PDFIUM:
                        out.parent.mkdir(parents=True, exist_ok=True)
                        doc = _open_pdf(f["path"])
                        try:
                            doc[n - 1].render(scale=2).to_pil().save(out, "PNG")
                        finally:
                            doc.close()
                    outs.append(out)
                elif op == "pdf.images":
                    outs += pdf_to_images(f["path"], unique_path(pdf_dir, nm(f"{st} 그림", "", one)), nm(st, "", one), str(o.get("format") or "png"), int(o.get("dpi") or 150))
                else:
                    out = unique_path(pdf_dir, nm(st, ".txt", one))
                    pdf_text(f["path"], out)
                    outs.append(out)
            folder = outs[0].parent if outs and op in ("pdf.split", "pdf.images") and len(files) == 1 else pdf_dir
            return outs, folder
        if op == "pdf.fromimages":
            out = unique_path(pdf_dir, nm(stem if one else f"{stem} 외 {len(files) - 1}장", ".pdf"))
            images_to_pdf([f["path"] for f in files], out)
            return [out], pdf_dir
        if op == "zip.make":
            top = {re.split(r"[\\/]", f["rel"])[0] for f in files}
            base = top.pop() if len(top) == 1 and any(re.search(r"[\\/]", f["rel"]) for f in files) else (stem if len(files) == 1 else f"{stem} 외 {len(files) - 1}개")
            seven = o.get("format") == "7z"
            out = unique_path(zip_dir, nm(safe_name(base), ".7z" if seven else ".zip"))
            pairs = [(f["path"], f["rel"]) for f in files]
            if seven:
                sevenzip_make(pairs, out, str(o.get("password") or "") or None)
            elif o.get("password"):
                raise ToolError("암호를 걸려면 형식을 7z 로 골라 주세요(ZIP 암호는 약해서 지원하지 않습니다).")
            else:
                zip_make(pairs, out)
            return [out], zip_dir
        if op == "zip.extract":
            outs = []
            for f in files:
                low = f["name"].lower()
                if not low.endswith(ARCHIVE_EXT):
                    raise ToolError(f"ZIP·7z·RAR·TAR 파일만 풀 수 있습니다: {f['name']}")
                dest = unique_path(zip_dir, nm(archive_stem(f["name"]), "", one))
                pw = str(o.get("password") or "") or None
                try:
                    if low.endswith(".zip"):
                        zip_extract(f["path"], dest, pw)
                    elif low.endswith(".7z"):
                        sevenzip_extract(f["path"], dest, pw)
                    elif low.endswith(SEVENZIP_ONLY):
                        external_extract(f["path"], dest, pw)
                    else:
                        tar_extract(f["path"], dest)
                except ToolError:
                    shutil.rmtree(dest, ignore_errors=True)
                    raise
                outs.append(dest)
            return outs, (outs[0] if len(outs) == 1 else zip_dir)
        raise ToolError("알 수 없는 작업입니다.")
