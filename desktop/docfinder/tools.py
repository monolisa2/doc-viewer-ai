"""도구 모음: 화면 캡처·녹화, PDF, 압축. 모두 이 PC 안에서만 처리하고, 결과는 '문서\\모아찾기' 폴더에 둔다."""
from __future__ import annotations

import io
import os
import re
import secrets
import shutil
import sys
import threading
import time
import zipfile
from pathlib import Path

MAX_UPLOAD = 1024 * 1024 * 1024      # 파일 하나 1GB
MAX_JOB_FILES = 2000
MAX_UNZIP_BYTES = 8 * 1024 ** 3      # 풀었을 때 합계 8GB
MAX_UNZIP_FILES = 100_000
MAX_PIXELS = 80_000_000
IMG_EXT = {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}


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


def default_out_dir() -> Path:
    if os.environ.get("MOAFINDER_OUT"):
        return Path(os.environ["MOAFINDER_OUT"])
    docs = Path.home() / "Documents"
    return (docs if docs.is_dir() else Path.home()) / "모아찾기"


def stamp() -> str:
    return time.strftime("%Y-%m-%d %H%M%S")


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


class Capture:
    """화면 찍기. ui 가 있으면(창 실행) 찍기 전에 창을 숨기고, 영역 선택 창을 띄운다."""

    def __init__(self, out_dir, grabber=None, ui=None):
        self._out = out_dir            # () -> Path
        self.grabber = grabber or screen_grab
        self.ui = ui                   # hide() / show() / overlay() / close_overlay()
        self.lock = threading.Lock()
        self.pending = None            # 영역 선택을 기다리는 화면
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
            self.ui.hide()
            time.sleep(0.35)  # 창이 사라질 시간

    def _show(self):
        if self.ui:
            self.ui.show()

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
            if mode == "region" and self.ui:
                self.pending = img
                try:
                    self.ui.overlay()
                    return {"ok": True, "pending": True}
                except Exception:
                    self.pending = None  # 선택 창을 못 띄우면 전체를 저장하고 화면에서 자르게 한다
            item = self._store(img)
            copied = clipboard_image(img) if mode == "full" else False
            self._show()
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
                if r - l >= 4 and b - t >= 4:
                    cut = img.crop((l, t, r, b))
                    out = {"ok": True, "item": self._store(cut), "copied": clipboard_image(cut)}
        finally:
            if self.ui:
                try:
                    self.ui.close_overlay()
                finally:
                    self.ui.show()
            self.version += 1
        return out

    def list(self) -> list[dict]:
        items = [describe(p) for p in self.dir.iterdir() if p.is_file() and p.suffix.lower() in IMG_EXT]
        items.sort(key=lambda d: -d["mtime"])
        return items[:300]

    def path_of(self, name: str) -> Path | None:
        p = self.dir / safe_name(name)
        return p if p.name == name and p.is_file() and p.suffix.lower() in IMG_EXT else None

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
    def record_start(self, seconds: float = 10, fps: int = 5) -> dict:
        if self.rec["running"] or self.rec["saving"] or self.pending is not None:
            return {"ok": False, "error": "이미 진행 중입니다."}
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

    def _record(self, seconds: float, fps: int):
        from PIL import Image
        frames = []
        try:
            self._hide()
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


def _open_pdf(path: Path):
    import pypdfium2 as pdfium
    try:
        return pdfium.PdfDocument(str(path))
    except Exception as e:
        if "password" in str(e).lower():
            raise ToolError(f"암호가 걸린 PDF는 다룰 수 없습니다: {path.name}") from None
        raise ToolError(f"PDF를 열 수 없습니다(깨졌거나 PDF가 아님): {path.name}") from None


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


def pdf_extract(path: Path, pages: list[int], out: Path):
    import pypdfium2 as pdfium
    src = _open_pdf(path)
    new = pdfium.PdfDocument.new()
    new.import_pages(src, pages=pages)
    new.save(str(out))
    new.close()
    src.close()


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
                doc = _open_pdf(p)
                info["pages"] = len(doc)
                doc.close()
            except ToolError as e:
                info["warn"] = str(e)
        return info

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
        except ToolError as e:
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

        def need_pdf(fs):
            for f in fs:
                if not f["name"].lower().endswith(".pdf"):
                    raise ToolError(f"PDF 파일만 넣어 주세요: {f['name']}")

        if op == "pdf.merge":
            need_pdf(files)
            out = unique_path(pdf_dir, f"{stem} 외 {len(files) - 1}개 합침.pdf")
            pdf_merge([f["path"] for f in files], out)
            return [out], pdf_dir
        if op in ("pdf.extract", "pdf.split", "pdf.rotate", "pdf.images", "pdf.text"):
            need_pdf(files)
            outs: list[Path] = []
            for f in files:
                st = Path(f["name"]).stem
                doc = _open_pdf(f["path"])
                total = len(doc)
                doc.close()
                if op == "pdf.extract":
                    pages = parse_pages(str(o.get("pages") or ""), total)
                    out = unique_path(pdf_dir, f"{st} (뽑은 쪽).pdf")
                    pdf_extract(f["path"], pages, out)
                    outs.append(out)
                elif op == "pdf.split":
                    outs += pdf_split(f["path"], int(o.get("every") or 1), unique_path(pdf_dir, f"{st} 나눔"), st)
                elif op == "pdf.rotate":
                    pages = parse_pages(str(o["pages"]), total) if o.get("pages") else None
                    out = unique_path(pdf_dir, f"{st} (돌림).pdf")
                    pdf_rotate(f["path"], pages, int(o.get("degrees") or 90), out)
                    outs.append(out)
                elif op == "pdf.images":
                    outs += pdf_to_images(f["path"], unique_path(pdf_dir, f"{st} 그림"), st, str(o.get("format") or "png"), int(o.get("dpi") or 150))
                else:
                    out = unique_path(pdf_dir, f"{st}.txt")
                    pdf_text(f["path"], out)
                    outs.append(out)
            folder = outs[0].parent if outs and op in ("pdf.split", "pdf.images") and len(files) == 1 else pdf_dir
            return outs, folder
        if op == "pdf.fromimages":
            out = unique_path(pdf_dir, f"{stem}.pdf" if len(files) == 1 else f"{stem} 외 {len(files) - 1}장.pdf")
            images_to_pdf([f["path"] for f in files], out)
            return [out], pdf_dir
        if op == "zip.make":
            top = {re.split(r"[\\/]", f["rel"])[0] for f in files}
            base = top.pop() if len(top) == 1 and any(re.search(r"[\\/]", f["rel"]) for f in files) else (stem if len(files) == 1 else f"{stem} 외 {len(files) - 1}개")
            out = unique_path(zip_dir, f"{safe_name(str(o.get('name') or '') or base)}.zip")
            zip_make([(f["path"], f["rel"]) for f in files], out)
            return [out], zip_dir
        if op == "zip.extract":
            outs = []
            for f in files:
                if not f["name"].lower().endswith(".zip"):
                    raise ToolError(f"ZIP 파일만 풀 수 있습니다: {f['name']}")
                dest = unique_path(zip_dir, Path(f["name"]).stem)
                try:
                    zip_extract(f["path"], dest, str(o.get("password") or "") or None)
                except ToolError:
                    shutil.rmtree(dest, ignore_errors=True)
                    raise
                outs.append(dest)
            return outs, (outs[0] if len(outs) == 1 else zip_dir)
        raise ToolError("알 수 없는 작업입니다.")
