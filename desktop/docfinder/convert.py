"""문서 변환(한글·워드·엑셀·파워포인트 ↔ PDF). 모두 이 PC 안에서만 한다.

- 한글(HWP·HWPX) → PDF: 화면(브라우저 엔진) 안에서 rhwp 가 쪽을 그림 말(SVG)로 그리고,
  여기서는 그것을 이 PC의 Edge(없으면 Chrome)로 '인쇄'해 PDF 로 만든다. 글자는 글자로 남아 찾기·복사가 된다.
- 워드·엑셀·파워포인트 → PDF, PDF → 워드: 이 PC에 깔린 MS Office 를 조용히 불러 시킨다. 없으면 LibreOffice.
  둘 다 없으면 못 한다(안내문을 돌려준다).
- PDF → 한글: 화면 안에서 rhwp 가 만든 파일을 받아 저장만 한다(tools.Jobs 의 conv.save)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import winapi

WORD_EXT = {".doc", ".docx", ".rtf", ".odt"}
EXCEL_EXT = {".xls", ".xlsx", ".ods"}
PPT_EXT = {".ppt", ".pptx", ".odp"}
OFFICE_EXT = WORD_EXT | EXCEL_EXT | PPT_EXT
HWP_EXT = {".hwp", ".hwpx"}
MAX_PAGES = 500
TIMEOUT = 240


class ConvertError(Exception):
    pass


def _run(cmd: list[str], timeout: int = TIMEOUT, env: dict | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, creationflags=winapi.NO_WINDOW, env=env)
    except subprocess.TimeoutExpired:
        raise ConvertError("너무 오래 걸려 멈췄습니다. 파일이 아주 크거나, 다른 창이 물어보는 것이 떠 있을 수 있어요.") from None
    except OSError:
        raise ConvertError("변환 프로그램을 실행하지 못했습니다.") from None


def _good(p: Path, min_size: int = 200) -> bool:
    return p.is_file() and p.stat().st_size >= min_size


# ───────── 브라우저(Edge·Chrome)로 PDF 인쇄
def find_browser() -> str | None:
    env = os.environ.get("MOAFINDER_BROWSER")
    if env:
        return env if Path(env).is_file() else None
    if winapi.WIN:
        roots = [os.environ.get(k) for k in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
        for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
            for root in roots:
                if root and (Path(root) / rel).is_file():
                    return str(Path(root) / rel)
        return None
    for name in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
        p = shutil.which(name)
        if p:
            return p
    return None


_SVG_SIZE = re.compile(r'<svg\b[^>]*?\bwidth="([\d.]+)"[^>]*?\bheight="([\d.]+)"', re.S)


def clean_svg(svg: str) -> str:
    """믿을 수 없는 문서에서 나온 그림 말이므로, 스크립트·이벤트·바깥 주소는 뺀다(인쇄용 쪽에는 CSP 도 건다)."""
    svg = re.sub(r"<script\b[\s\S]*?</script\s*>", "", svg, flags=re.I)
    svg = re.sub(r"<(foreignObject|iframe|object|embed)\b[\s\S]*?</\1\s*>", "", svg, flags=re.I)
    svg = re.sub(r"\son[a-z]+\s*=\s*(\"[^\"]*\"|'[^']*')", "", svg, flags=re.I)
    svg = re.sub(r"((?:xlink:)?href)\s*=\s*([\"'])\s*(?!data:|#)[^\"']*\2", r"\1=\2#\2", svg, flags=re.I)
    return svg


def svgs_to_pdf(svgs: list[str], out: Path):
    if not svgs:
        raise ConvertError("쪽이 없는 문서입니다.")
    if len(svgs) > MAX_PAGES:
        raise ConvertError(f"{MAX_PAGES}쪽이 넘는 문서는 바꾸지 못합니다.")
    exe = find_browser()
    if not exe:
        raise ConvertError("한글 문서를 PDF로 만들려면 Edge 나 Chrome 이 필요합니다(Windows 에는 보통 Edge 가 들어 있어요).")
    m = _SVG_SIZE.search(svgs[0])
    w, h = (float(m.group(1)), float(m.group(2))) if m else (793.7, 1122.5)
    pages = []
    for s in svgs:
        mm = _SVG_SIZE.search(s)
        pw, ph = (float(mm.group(1)), float(mm.group(2))) if mm else (w, h)
        pages.append(f'<div class="p" style="width:{pw}px;height:{ph}px">{clean_svg(s)}</div>')
    html = ('<!doctype html><meta charset="utf-8">'
            "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:\">"
            f"<style>@page{{size:{w}px {h}px;margin:0}}html,body{{margin:0;background:#fff}}.p{{overflow:hidden;break-after:page}}"
            ".p:last-child{break-after:auto}svg{display:block}</style>" + "".join(pages))
    with tempfile.TemporaryDirectory(prefix="moa-print-", ignore_cleanup_errors=True) as tmp:
        t = Path(tmp)
        (t / "print.html").write_text(html, encoding="utf-8")
        pdf = t / "out.pdf"
        cmd = [exe, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--disable-extensions", "--no-first-run",
               f"--user-data-dir={t / 'profile'}", f"--print-to-pdf={pdf}", (t / "print.html").as_uri()]
        if not winapi.WIN and os.geteuid() == 0:
            cmd.insert(1, "--no-sandbox")
        _run(cmd)
        if not _good(pdf):
            raise ConvertError("PDF로 만들지 못했습니다.")
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(pdf, out)


def svgpages_to_pdf(src: Path, out: Path):
    """화면에서 올린 쪽 그림 묶음(JSON 문자열 배열)을 PDF 로."""
    try:
        svgs = json.loads(src.read_text(encoding="utf-8"))
        if not isinstance(svgs, list) or not all(isinstance(s, str) and s.lstrip().startswith("<svg") for s in svgs):
            raise ValueError
    except (ValueError, OSError, UnicodeDecodeError):
        raise ConvertError("한글 문서를 읽지 못했습니다.") from None
    svgs_to_pdf(svgs, out)


# ───────── MS Office(설치되어 있을 때)
_PROG = {"word": "Word.Application", "excel": "Excel.Application", "ppt": "PowerPoint.Application"}


def has_office(kind: str) -> bool:
    if not winapi.WIN:
        return False
    try:
        import winreg
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, _PROG[kind] + r"\CLSID"))
        return True
    except OSError:
        return False


# 경로는 환경 변수로 넘긴다(따옴표·한글 이름 문제를 피하려고). 매크로는 실행하지 않게 막고 읽기 전용으로 연다.
_PS = {
    "word2pdf": """
$a = New-Object -ComObject Word.Application
try { $a.Visible = $false; $a.DisplayAlerts = 0; $a.AutomationSecurity = 3
  $d = $a.Documents.Open($env:MOA_IN, $false, $true)
  $d.ExportAsFixedFormat($env:MOA_OUT, 17)
  $d.Close($false) } finally { $a.Quit() }
""",
    "pdf2word": """
$a = New-Object -ComObject Word.Application
try { $a.Visible = $false; $a.DisplayAlerts = 0; $a.AutomationSecurity = 3
  $d = $a.Documents.Open($env:MOA_IN, $false, $true)
  $d.SaveAs2($env:MOA_OUT, 16)
  $d.Close($false) } finally { $a.Quit() }
""",
    "excel2pdf": """
$a = New-Object -ComObject Excel.Application
try { $a.Visible = $false; $a.DisplayAlerts = $false; $a.AutomationSecurity = 3
  $b = $a.Workbooks.Open($env:MOA_IN, 0, $true)
  $b.ExportAsFixedFormat(0, $env:MOA_OUT)
  $b.Close($false) } finally { $a.Quit() }
""",
    "ppt2pdf": """
$a = New-Object -ComObject PowerPoint.Application
try { $a.AutomationSecurity = 3
  $d = $a.Presentations.Open($env:MOA_IN, -1, 0, 0)
  $d.SaveAs($env:MOA_OUT, 32)
  $d.Close() } finally { $a.Quit() }
""",
}


def _office(script: str, src: Path, out: Path) -> bool:
    """MS Office 로 해 본다. 되면 True. 안 되면(없거나 실패) False 를 돌려 다른 방법을 쓰게 한다."""
    out.unlink(missing_ok=True)
    env = {**os.environ, "MOA_IN": str(src), "MOA_OUT": str(out)}
    try:
        _run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
              "$ErrorActionPreference='Stop';" + _PS[script]], env=env)
    except ConvertError:
        return False
    return _good(out)


# ───────── LibreOffice(설치되어 있을 때)
_LO_SAFE = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableMacrosExecution" oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Calc/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>2</value></prop></item>
<item oor:path="/org.openoffice.Office.Writer/Content/Update"><prop oor:name="Link" oor:op="fuse"><value>2</value></prop></item>
</oor:items>
"""


def find_soffice() -> str | None:
    env = os.environ.get("MOAFINDER_SOFFICE")
    if env:
        return env if Path(env).is_file() else None
    if winapi.WIN:
        for root in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
            p = Path(root or "") / "LibreOffice" / "program" / "soffice.exe"
            if root and p.is_file():
                return str(p)
        return None
    return shutil.which("soffice") or shutil.which("libreoffice")


def _soffice(src: Path, out: Path, to: str, infilter: str | None = None) -> bool:
    exe = find_soffice()
    if not exe:
        return False
    with tempfile.TemporaryDirectory(prefix="moa-lo-", ignore_cleanup_errors=True) as tmp:
        t = Path(tmp)
        (t / "profile" / "user").mkdir(parents=True)
        (t / "profile" / "user" / "registrymodifications.xcu").write_text(_LO_SAFE, encoding="utf-8")
        work = t / ("in" + src.suffix.lower())      # 이름에 든 글자 때문에 실패하지 않게 단순한 이름으로
        shutil.copyfile(src, work)
        cmd = [exe, f"-env:UserInstallation={(t / 'profile').as_uri()}", "--headless", "--invisible", "--norestore", "--nolockcheck"]
        if infilter:
            cmd.append(f"--infilter={infilter}")
        cmd += ["--convert-to", to, "--outdir", str(t / "out"), str(work)]
        try:
            _run(cmd)
        except ConvertError:
            return False
        got = t / "out" / f"in.{to.split(':')[0]}"
        if not _good(got):
            return False
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(got, out)
        return True


NEED_OFFICE = "이 PC에 MS Office(워드·엑셀·파워포인트)나 LibreOffice 가 있어야 바꿀 수 있습니다. 둘 다 못 찾았거나, 이 파일을 열지 못했습니다."


def office_to_pdf(src: Path, out: Path):
    ext = src.suffix.lower()
    kind = "word" if ext in WORD_EXT else "excel" if ext in EXCEL_EXT else "ppt" if ext in PPT_EXT else None
    if not kind:
        raise ConvertError(f"PDF로 바꿀 수 없는 형식입니다: {ext}")
    out.parent.mkdir(parents=True, exist_ok=True)
    if has_office(kind) and _office(f"{kind}2pdf", src, out):
        return
    if _soffice(src, out, "pdf"):
        return
    raise ConvertError(NEED_OFFICE)


def pdf_to_docx(src: Path, out: Path):
    out.parent.mkdir(parents=True, exist_ok=True)
    if has_office("word") and _office("pdf2word", src, out):
        return
    if _soffice(src, out, "docx:MS Word 2007 XML", "writer_pdf_import"):
        return
    raise ConvertError(NEED_OFFICE)


def engines() -> dict:
    return {"word": has_office("word"), "excel": has_office("excel"), "ppt": has_office("ppt"),
            "libre": bool(find_soffice()), "browser": bool(find_browser())}
