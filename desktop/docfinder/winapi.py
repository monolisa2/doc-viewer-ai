"""Windows 에서만 되는 일들(ctypes). 다른 OS 에서는 '안 됨'을 돌려준다."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

WIN = sys.platform == "win32"
NO_WINDOW = 0x08000000 if WIN else 0  # 검은 콘솔 창이 번쩍이지 않게
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "MoaFinder"


def foreground_rect() -> tuple[int, int, int, int] | None:
    """맨 앞 창의 테두리(왼, 위, 오른, 아래). 그림자는 뺀다."""
    if not WIN:
        return None
    import ctypes
    from ctypes import wintypes
    hwnd = ctypes.windll.user32.GetForegroundWindow()
    if not hwnd:
        return None
    r = wintypes.RECT()
    ok = ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(r), ctypes.sizeof(r)) == 0
    if not ok and not ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r)):
        return None
    return (r.left, r.top, r.right, r.bottom) if r.right - r.left > 8 and r.bottom - r.top > 8 else None


def wheel(x: int, y: int, notches: int) -> bool:
    """(x, y)에 마우스를 두고 휠을 굴린다. notches 가 음수면 아래로."""
    if not WIN:
        return False
    import ctypes
    u = ctypes.windll.user32
    u.SetCursorPos(int(x), int(y))
    u.mouse_event(0x0800, 0, 0, ctypes.c_ulong(int(notches) * 120 & 0xFFFFFFFF), 0)
    return True


def recycle(paths: list[str]) -> bool:
    """파일을 휴지통으로 보낸다(되살릴 수 있음)."""
    if not WIN or not paths:
        return False
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
                    ("fFlags", ctypes.c_uint16), ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", wintypes.LPVOID),
                    ("lpszProgressTitle", wintypes.LPCWSTR)]

    buf = ctypes.create_unicode_buffer("\0".join(os.path.normpath(p) for p in paths) + "\0\0")
    op = SHFILEOPSTRUCTW(None, 3, ctypes.cast(buf, wintypes.LPCWSTR), None, 0x0040 | 0x0010 | 0x0004 | 0x0400, False, None, None)
    # FO_DELETE, ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.fAnyOperationsAborted


def autostart_command() -> str | None:
    if not getattr(sys, "frozen", False):
        return None  # 설치본에서만
    return f'"{sys.executable}" --tray'


def get_autostart() -> bool:
    if not WIN:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, RUN_NAME)
            return True
    except OSError:
        return False


def set_autostart(on: bool) -> bool:
    if not WIN:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                cmd = autostart_command()
                if not cmd:
                    return False
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(k, RUN_NAME)
                except FileNotFoundError:
                    pass
        return True
    except OSError:
        return False


def already_running(name: str = "MoaFinder.SingleInstance") -> bool:
    """같은 프로그램이 이미 떠 있으면 True. (뮤텍스는 프로그램이 끝날 때까지 쥐고 있는다.)"""
    if not WIN:
        return False
    import ctypes
    k = ctypes.windll.kernel32
    k.CreateMutexW.restype = ctypes.c_void_p
    already_running.handle = k.CreateMutexW(None, False, name)
    return k.GetLastError() == 183  # ERROR_ALREADY_EXISTS


OCR_PS = r'''
param([string]$List)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$rt = [System.Reflection.Assembly]::LoadWithPartialName('System.Runtime.WindowsRuntime')
$ext = $rt.GetType('System.WindowsRuntimeSystemExtensions')
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Storage.Streams.RandomAccessStream, Windows.Storage.Streams, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]
$asTask = ($ext.GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($op, $type) { $t = $asTask.MakeGenericMethod($type).Invoke($null, @($op)); $t.Wait(-1) | Out-Null; $t.Result }
$engine = $null
foreach ($tag in @('ko', 'en-US')) {
  $lang = New-Object Windows.Globalization.Language $tag
  if ([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($lang)) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang); if ($engine) { break } }
}
if (-not $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if (-not $engine) { Write-Output '__NOENGINE__'; exit 0 }
Write-Output ('__LANG__' + $engine.RecognizerLanguage.LanguageTag)
$i = 0
foreach ($Path in [IO.File]::ReadAllLines($List, [Text.Encoding]::UTF8)) {
  Write-Output ('__FILE__' + $i); $i++
  try {
    $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($Path)) ([Windows.Storage.StorageFile])
    $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    foreach ($line in $result.Lines) { Write-Output $line.Text }
    $stream.Dispose()
  } catch { }
}
'''


def _prepare(src: Path, dst: Path):
    from PIL import Image
    with Image.open(src) as img:
        img = img.convert("RGB")
        big = max(img.size)
        if big > 4000:      # 인식기가 받는 크기 한도 안으로
            k = 4000 / big
            img = img.resize((round(img.width * k), round(img.height * k)))
        elif big < 1200:    # 작은 글자는 키워야 잘 읽힌다
            img = img.resize((img.width * 2, img.height * 2), Image.Resampling.LANCZOS)
        img.save(dst, "PNG", compress_level=1)


def ocr_many(images: list[Path], timeout: float = 600) -> dict:
    """그림 여러 장의 글자를 한 번에 읽는다(Windows 내장 인식기, 인터넷 없음). texts 는 그림 순서대로."""
    if not WIN:
        return {"ok": False, "error": "글자 읽기는 Windows 에서만 됩니다."}
    import shutil
    tmp = Path(tempfile.mkdtemp(prefix="moa-ocr-"))
    try:
        paths = []
        for i, src in enumerate(images):
            dst = tmp / f"{i:04d}.png"
            _prepare(src, dst)
            paths.append(str(dst))
        (tmp / "list.txt").write_text("\n".join(paths), encoding="utf-8")
        script = tmp / "ocr.ps1"
        script.write_text(OCR_PS, encoding="utf-8-sig")
        # 예전 Windows PowerShell(5.1)이어야 한다. 새 PowerShell(7)에서 물려받은 모듈 경로는 지운다.
        exe = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
        env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
        r = subprocess.run([str(exe), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script), "-List", str(tmp / "list.txt")],
                           capture_output=True, timeout=timeout, creationflags=NO_WINDOW, env=env)
        out = r.stdout.decode("utf-8", "replace").replace("\r", "")
        if "__NOENGINE__" in out:
            return {"ok": False, "error": "Windows 에 글자 인식 언어가 없습니다. 설정 → 시간 및 언어 → 언어에서 한국어의 ‘광학 문자 인식’을 설치해 주세요."}
        if "__LANG__" not in out:
            return {"ok": False, "error": "글자를 읽지 못했습니다.", "detail": (r.stderr.decode("utf-8", "replace") + out)[-600:]}
        head, *blocks = out.split("__FILE__")
        texts = [""] * len(images)
        for b in blocks:
            idx, _, text = b.partition("\n")
            if idx.strip().isdigit() and int(idx) < len(texts):
                texts[int(idx)] = text.strip()
        return {"ok": True, "texts": texts, "lang": head.partition("__LANG__")[2].strip()}
    except (subprocess.TimeoutExpired, OSError):
        return {"ok": False, "error": "글자를 읽지 못했습니다."}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def ocr(image_path: Path) -> dict:
    r = ocr_many([image_path], timeout=60)
    return {"ok": True, "text": r["texts"][0], "lang": r["lang"]} if r.get("ok") else r
