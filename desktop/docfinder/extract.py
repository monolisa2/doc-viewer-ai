"""형식별 본문 읽기. 결과는 Part 목록(글 + 위치 이름). 위치는 "3쪽", "Sheet1 시트", "5번 슬라이드" 같은 말이다.

모두 이 PC 안에서만 읽는다(외부로 보내지 않음). 읽을 수 없는 파일은 ReadError 로 이유를 알려 준다.
한글(HWP·HWPX) 읽기는 웹 서비스 워커(worker/app/extract.py)의 방식을 옮겨 왔다.
"""
from __future__ import annotations

import io
import re
import threading
import struct
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree as ET

from defusedxml.ElementTree import fromstring as safe_fromstring, iterparse as safe_iterparse


class ReadError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 읽기 실패 이유."""


@dataclass
class Part:
    text: str
    where: str | None = None  # "3쪽", "Sheet1 시트", "2번 슬라이드", 없으면 None


MAX_INNER = 200 * 1024 * 1024  # 압축을 푼 내부 파일 하나의 상한(압축 폭탄 방지)

TYPES = {
    ".pdf": "pdf", ".hwp": "hwp", ".hwpx": "hwpx", ".docx": "docx", ".xlsx": "xlsx", ".pptx": "pptx",
    ".txt": "txt", ".md": "txt", ".csv": "txt", ".log": "txt",
    ".doc": "doc", ".xls": "xls", ".ppt": "ppt", ".eml": "mail", ".msg": "mail", ".html": "html", ".htm": "html",
}


def file_type(path: Path) -> str | None:
    return TYPES.get(path.suffix.lower())


def read(path: Path) -> list[Part]:
    kind = file_type(path)
    if kind is None:
        raise ReadError("지원하지 않는 형식입니다.")
    data = path.read_bytes()
    parts = READERS[kind](data)
    parts = [Part(_clean(p.text), p.where) for p in parts]
    return [p for p in parts if p.text]


def _clean(t: str) -> str:
    t = t.replace("\r\n", "\n").replace("\r", "\n").replace("\x00", "")
    t = re.sub(r"[ \t ]+", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def _zip(data: bytes, what: str) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ReadError(f"{what} 파일이 손상되어 열 수 없습니다.")


def _zread(z: zipfile.ZipFile, name: str) -> bytes:
    if z.getinfo(name).file_size > MAX_INNER:
        raise ReadError("파일 안의 본문이 너무 큽니다.")
    return z.read(name)


def _num_key(name: str) -> int:
    m = re.search(r"(\d+)\D*$", name)
    return int(m.group(1)) if m else 0


# ---------------------------------------------------------------- PDF
# PDFium 은 여러 스레드에서 함께 쓰면 죽는다. PDF 를 다루는 모든 곳(읽기·도구·스캔 글자 읽기)이 이 잠금을 잡는다.
PDFIUM = threading.RLock()


def pdfium_locked(fn):
    import functools

    @functools.wraps(fn)
    def wrap(*a, **k):
        with PDFIUM:
            return fn(*a, **k)
    return wrap


@pdfium_locked
def read_pdf(data: bytes) -> list[Part]:
    import pypdfium2 as pdfium

    try:
        doc = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as e:
        if "password" in str(e).lower():
            raise ReadError("암호가 걸린 PDF는 읽을 수 없습니다.")
        raise ReadError("PDF 파일이 손상되어 열 수 없습니다.")
    try:
        out = []
        for i in range(len(doc)):
            page = doc[i]
            tp = page.get_textpage()
            out.append(Part(tp.get_text_range(), f"{i + 1}쪽"))
            tp.close()
            page.close()
        if out and not any(p.text.strip() for p in out):
            raise ReadError("글자가 없는 PDF입니다(스캔본일 수 있음).")
        return out
    finally:
        doc.close()


# ---------------------------------------------------------------- 워드(DOCX)
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _w_para(p: ET.Element) -> str:
    out = []
    for el in p.iter():
        if el.tag == f"{_W}t":
            out.append(el.text or "")
        elif el.tag == f"{_W}tab":
            out.append("\t")
        elif el.tag in (f"{_W}br", f"{_W}cr"):
            out.append("\n")
    return "".join(out)


def read_docx(data: bytes) -> list[Part]:
    z = _zip(data, "워드")
    if "word/document.xml" not in z.namelist():
        raise ReadError("워드 본문을 찾지 못했습니다.")
    root = safe_fromstring(_zread(z, "word/document.xml"))
    lines: list[str] = []
    body = root.find(f"{_W}body")
    for el in (body if body is not None else []):
        if el.tag == f"{_W}p":
            lines.append(_w_para(el))
        elif el.tag == f"{_W}tbl":
            for tr in el.iter(f"{_W}tr"):
                cells = [" ".join(_w_para(p) for p in tc.iter(f"{_W}p")).strip() for tc in tr.findall(f"{_W}tc")]
                lines.append(" | ".join(cells))
    return [Part("\n".join(lines))]


# ---------------------------------------------------------------- 엑셀(XLSX)
_S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"


XLSX_CHARS = 2_000_000     # 엑셀 하나에서 읽는 글자 한도(이보다 긴 표는 앞부분만). 수십만 줄짜리 표에 붙잡혀 있지 않게
XLSX_STRINGS = 1_000_000


def _stream(z: zipfile.ZipFile, name: str, tag: str):
    """큰 XML 을 통째로 올리지 않고, tag 요소가 끝날 때마다 하나씩 준다(쓴 요소는 비운다)."""
    if z.getinfo(name).file_size > MAX_INNER * 5:
        raise ReadError("파일 안의 본문이 너무 큽니다.")
    with z.open(name) as f:
        for _, el in safe_iterparse(f, events=("end",)):
            if el.tag == tag:
                yield el
                el.clear()


def read_xlsx(data: bytes) -> list[Part]:
    z = _zip(data, "엑셀")
    names = set(z.namelist())
    shared: list[str] = []
    if "xl/sharedStrings.xml" in names:
        for si in _stream(z, "xl/sharedStrings.xml", f"{_S}si"):
            shared.append("".join(t.text or "" for t in si.iter(f"{_S}t"))[:2000])
            if len(shared) >= XLSX_STRINGS:
                break
    # 시트 이름과 파일 연결
    rels = {}
    if "xl/_rels/workbook.xml.rels" in names:
        for r in safe_fromstring(_zread(z, "xl/_rels/workbook.xml.rels")).findall(f"{_PR}Relationship"):
            rels[r.get("Id")] = "xl/" + r.get("Target", "").lstrip("/").removeprefix("xl/")
    sheets = []
    if "xl/workbook.xml" in names:
        for s in safe_fromstring(_zread(z, "xl/workbook.xml")).iter(f"{_S}sheet"):
            target = rels.get(s.get(f"{_R}id"))
            if target in names:
                sheets.append((s.get("name") or target, target))
    if not sheets:
        sheets = [(n.rsplit("/", 1)[-1], n) for n in sorted(names, key=_num_key) if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)]
    out = []
    budget = XLSX_CHARS
    for title, name in sheets:
        if budget <= 0:
            break
        rows = []
        for row in _stream(z, name, f"{_S}row"):
            vals = []
            for c in row.findall(f"{_S}c"):
                t = c.get("t")
                if t == "inlineStr":
                    v = "".join(x.text or "" for x in c.iter(f"{_S}t"))
                else:
                    ve = c.find(f"{_S}v")
                    v = ve.text if ve is not None and ve.text else ""
                    if t == "s" and v.isdigit() and int(v) < len(shared):
                        v = shared[int(v)]
                if v.strip():
                    vals.append(v.strip())
            if vals:
                line = " | ".join(vals)
                rows.append(line)
                budget -= len(line) + 1
                if budget <= 0:
                    break
        if rows:
            out.append(Part("\n".join(rows), f"{title} 시트"))
    return out


# ---------------------------------------------------------------- 파워포인트(PPTX)
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def read_pptx(data: bytes) -> list[Part]:
    z = _zip(data, "파워포인트")
    slides = sorted((n for n in z.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)), key=_num_key)
    out = []
    for n in slides:
        root = safe_fromstring(_zread(z, n))
        paras = ["".join(t.text or "" for t in p.iter(f"{_A}t")) for p in root.iter(f"{_A}p")]
        out.append(Part("\n".join(x for x in paras if x.strip()), f"{_num_key(n)}번 슬라이드"))
    return out


# ---------------------------------------------------------------- 한글(HWPX)
_HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"


def read_hwpx(data: bytes) -> list[Part]:
    z = _zip(data, "한글(HWPX)")
    names = sorted((n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)), key=_num_key)
    if not names:
        raise ReadError("HWPX 안에서 본문을 찾지 못했습니다.")
    lines: list[str] = []

    def own_text(p: ET.Element) -> str:
        return "".join("".join(t.itertext()) for run in p.findall(f"{_HP}run") for t in run.findall(f"{_HP}t"))

    def cell_text(tc: ET.Element) -> str:
        return " ".join(own_text(p).strip() for p in tc.iter(f"{_HP}p") if own_text(p).strip())

    def walk(el: ET.Element):
        for child in el:
            if child.tag == f"{_HP}p":
                t = own_text(child)
                if t.strip():
                    lines.append(t)
                # 표는 행마다 "칸 | 칸 | 칸" 한 줄로
                for run in child.findall(f"{_HP}run"):
                    for tbl in run.findall(f"{_HP}tbl"):
                        for tr in tbl.iter(f"{_HP}tr"):
                            cells = [cell_text(tc) for tc in tr.findall(f"{_HP}tc")]
                            if any(cells):
                                lines.append(" | ".join(cells))
            else:
                walk(child)

    for name in names:
        walk(safe_fromstring(_zread(z, name)))
    return [Part("\n".join(lines))]


# ---------------------------------------------------------------- 한글(HWP 5.0)
HWPTAG_PARA_TEXT = 67


def _hwp_para_text(payload: bytes) -> str:
    out = []
    i, n = 0, len(payload) // 2
    while i < n:
        ch = struct.unpack_from("<H", payload, i * 2)[0]
        if ch < 32:
            if ch in (10, 13):
                out.append("\n")
                i += 1
            elif ch == 9:
                out.append("\t")
                i += 8
            elif ch in (1, 2, 3, 4, 5, 6, 7, 8, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23):
                i += 8  # 확장·인라인 컨트롤은 8 WCHAR
            else:
                i += 1
        else:
            out.append(chr(ch))
            i += 1
    return "".join(out).strip()


def _inflate(raw: bytes) -> bytes:
    d = zlib.decompressobj(-15)
    out = d.decompress(raw, MAX_INNER)
    if d.unconsumed_tail:
        raise ReadError("한글 문서 본문이 너무 큽니다.")
    return out


def read_hwp(data: bytes) -> list[Part]:
    import olefile

    try:
        ole = olefile.OleFileIO(io.BytesIO(data))
    except Exception:
        raise ReadError("HWP 파일이 손상되었거나 예전 형식(HWP 97 이하)입니다.")
    try:
        if not ole.exists("FileHeader"):
            raise ReadError("HWP 파일이 아닙니다.")
        props = struct.unpack_from("<I", ole.openstream("FileHeader").read(), 36)[0]
        if props & 0x2:
            raise ReadError("암호가 걸린 한글 문서는 읽을 수 없습니다.")
        sections = sorted(
            (e for e in ole.listdir() if len(e) == 2 and e[0] == "BodyText" and e[1].startswith("Section")),
            key=lambda e: int(e[1][7:] or 0),
        )
        if props & 0x4 or not sections:
            raise ReadError("배포용(읽기 전용) 한글 문서는 읽을 수 없습니다.")
        lines: list[str] = []
        for entry in sections:
            raw = ole.openstream(entry).read()
            if props & 0x1:
                raw = _inflate(raw)
            pos = 0
            while pos + 4 <= len(raw):
                hdr = struct.unpack_from("<I", raw, pos)[0]
                tag, size = hdr & 0x3FF, (hdr >> 20) & 0xFFF
                pos += 4
                if size == 0xFFF:
                    size = struct.unpack_from("<I", raw, pos)[0]
                    pos += 4
                if tag == HWPTAG_PARA_TEXT:
                    t = _hwp_para_text(raw[pos:pos + size])
                    if t:
                        lines.append(t)
                pos += size
        return [Part("\n".join(lines))]
    finally:
        ole.close()


# ---------------------------------------------------------------- 텍스트
def read_txt(data: bytes) -> list[Part]:
    for enc in ("utf-8-sig", "cp949", "utf-16"):
        try:
            return [Part(data.decode(enc))]
        except UnicodeDecodeError:
            continue
    return [Part(data.decode("utf-8", errors="replace"))]


# ---------------------------------------------------------------- 예전 오피스(DOC·XLS·PPT)
def _ole(data: bytes, what: str):
    import io

    import olefile
    if not olefile.isOleFile(io.BytesIO(data)):
        raise ReadError(f"{what} 파일이 아니거나 손상되었습니다.")
    try:
        return olefile.OleFileIO(io.BytesIO(data))
    except Exception:
        raise ReadError(f"{what} 파일이 손상되어 열 수 없습니다.") from None


def read_doc(data: bytes) -> list[Part]:
    """워드 97~2003. 글 조각표(piece table)를 따라 본문 글자만 모은다."""
    import struct
    ole = _ole(data, "워드(DOC)")
    try:
        if not ole.exists("WordDocument"):
            raise ReadError("워드(DOC) 문서가 아닙니다.")
        wd = ole.openstream("WordDocument").read(MAX_INNER)
        flags = struct.unpack_from("<H", wd, 0x0A)[0]
        if flags & 0x0100:
            raise ReadError("암호가 걸린 문서는 읽을 수 없습니다.")
        tname = "1Table" if flags & 0x0200 else "0Table"
        if not ole.exists(tname):
            raise ReadError("워드(DOC) 문서가 손상되었습니다.")
        table = ole.openstream(tname).read(MAX_INNER)
        fc_clx, lcb_clx = struct.unpack_from("<II", wd, 0x01A2)
        clx = table[fc_clx:fc_clx + lcb_clx]
        i = 0
        while i < len(clx) and clx[i] == 1:  # 꾸밈 정보는 건너뛴다
            i += 3 + struct.unpack_from("<H", clx, i + 1)[0]
        if i >= len(clx) or clx[i] != 2:
            raise ReadError("워드(DOC) 문서의 글 위치를 찾지 못했습니다.")
        lcb = struct.unpack_from("<I", clx, i + 1)[0]
        plc = clx[i + 5:i + 5 + lcb]
        n = (len(plc) - 4) // 12
        cps = struct.unpack_from(f"<{n + 1}I", plc, 0)
        out = []
        for k in range(n):
            fc = struct.unpack_from("<I", plc, 4 * (n + 1) + 8 * k + 2)[0]
            count = cps[k + 1] - cps[k]
            if fc & 0x40000000:
                start = (fc & 0x3FFFFFFF) // 2
                out.append(wd[start:start + count].decode("cp1252", "replace"))
            else:
                out.append(wd[fc:fc + count * 2].decode("utf-16-le", "replace"))
        text = "".join(out)
    except (struct.error, IndexError):
        raise ReadError("워드(DOC) 문서가 손상되었습니다.") from None
    finally:
        ole.close()
    text = re.sub(r"\x13[^\x14\x15]*\x14", "", text)          # 필드 명령(쪽 번호·링크 주소)은 빼고 결과만
    text = re.sub(r"\x13[^\x15]*\x15", "", text)
    text = text.replace("\x07", " | ").replace("\r", "\n").replace("\x0b", "\n").replace("\x0c", "\n")
    text = re.sub(r"[\x00-\x08\x0e-\x1f]", "", text)
    return [Part(text, None)]


def read_xls(data: bytes) -> list[Part]:
    import xlrd
    try:
        book = xlrd.open_workbook(file_contents=data, on_demand=True)
    except xlrd.biffh.XLRDError as e:
        if "encrypt" in str(e).lower() or "password" in str(e).lower():
            raise ReadError("암호가 걸린 문서는 읽을 수 없습니다.") from None
        raise ReadError("엑셀(XLS) 파일이 아니거나 손상되었습니다.") from None
    except Exception:
        raise ReadError("엑셀(XLS) 파일이 손상되어 열 수 없습니다.") from None
    out = []
    for sh in book.sheets():
        rows = []
        for r in range(min(sh.nrows, 50_000)):
            cells = []
            for c in sh.row(r):
                v = c.value
                if c.ctype == 2 and float(v).is_integer():
                    v = int(v)
                elif c.ctype == 3:
                    try:
                        d = xlrd.xldate_as_datetime(v, book.datemode)
                        v = d.strftime("%Y-%m-%d") if d.hour == d.minute == d.second == 0 else d.strftime("%Y-%m-%d %H:%M")
                    except Exception:
                        pass
                v = str(v).strip()
                if v:
                    cells.append(v)
            if cells:
                rows.append(" | ".join(cells))
        if rows:
            out.append(Part("\n".join(rows), f"{sh.name} 시트"))
    return out


def read_ppt(data: bytes) -> list[Part]:
    """파워포인트 97~2003. 기록(record)을 차례로 훑어 글자 기록만 모은다."""
    import struct
    ole = _ole(data, "파워포인트(PPT)")
    try:
        if not ole.exists("PowerPoint Document"):
            raise ReadError("파워포인트(PPT) 문서가 아닙니다.")
        doc = ole.openstream("PowerPoint Document").read(MAX_INNER)
    finally:
        ole.close()
    slides: dict[int, list[str]] = {}
    state = {"list": 0, "slide": 0}

    def walk(a: int, b: int, where: str | None, depth: int = 0):
        while a + 8 <= b and depth < 32:
            ver, typ, ln = struct.unpack_from("<HHI", doc, a)
            body, end = a + 8, min(b, a + 8 + ln)
            if typ == 1011 and where == "list":       # 슬라이드 목록에서 다음 슬라이드로
                state["list"] += 1
            elif typ in (4000, 4008) and where:
                t = doc[body:end].decode("utf-16-le" if typ == 4000 else "latin-1", "replace").replace("\r", "\n").replace("\x0b", "\n").strip()
                key = state["list"] if where == "list" else state["slide"]
                if t and t not in slides.setdefault(key, []):
                    slides[key].append(t)
            elif ver & 0xF == 0xF:
                if typ == 1006:
                    state["slide"] += 1
                    walk(body, end, "slide", depth + 1)
                elif typ == 4080:
                    walk(body, end, "list", depth + 1)
                elif typ in (1016, 1008):               # 바탕(마스터)·메모 쪽은 뺀다
                    pass
                else:
                    walk(body, end, where, depth + 1)
            a = end if end > a else b

    try:
        walk(0, len(doc), None)
    except struct.error:
        raise ReadError("파워포인트(PPT) 문서가 손상되었습니다.") from None
    return [Part("\n".join(v), f"{k}번 슬라이드" if k else None) for k, v in sorted(slides.items()) if v]


# ---------------------------------------------------------------- 메일(EML·MSG), 웹 문서(HTML)
def _html_text(html: str) -> str:
    import html as _h
    html = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", html)
    html = re.sub(r"(?i)<(br|/p|/div|/tr|/li|/h[1-6])\b[^>]*>", "\n", html)
    return _h.unescape(re.sub(r"<[^>]+>", " ", html))


def read_html(data: bytes) -> list[Part]:
    return [Part(_html_text(read_txt(data)[0].text), None)]


def read_mail(data: bytes) -> list[Part]:
    extra: list[Part] = []
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":       # 아웃룩 MSG
        ole = _ole(data, "메일(MSG)")
        try:
            def prop(tag: str) -> str:
                for suffix, enc in (("001F", "utf-16-le"), ("001E", "cp949")):
                    name = f"__substg1.0_{tag}{suffix}"
                    if ole.exists(name):
                        return ole.openstream(name).read(MAX_INNER).decode(enc, "replace").strip("\x00")
                return ""
            subject, sender, to, body = prop("0037"), prop("0C1A"), prop("0E04"), prop("1000")
            if not body and ole.exists("__substg1.0_10130102"):
                body = _html_text(ole.openstream("__substg1.0_10130102").read(MAX_INNER).decode("utf-8", "replace"))
        finally:
            ole.close()
    else:
        import email
        from email import policy
        try:
            msg = email.message_from_bytes(data, policy=policy.default)
        except Exception:
            raise ReadError("메일 파일을 읽을 수 없습니다.") from None
        subject, sender, to = str(msg.get("subject") or ""), str(msg.get("from") or ""), str(msg.get("to") or "")
        part = msg.get_body(preferencelist=("plain", "html"))
        try:
            body = part.get_content() if part else ""
        except Exception:
            body = ""
        if part and part.get_content_type() == "text/html":
            body = _html_text(body)
        # 첨부 파일: 읽을 수 있는 형식이면 내용도 함께 읽는다(10개, 하나에 20MB까지).
        try:
            atts = list(msg.iter_attachments())[:10]
        except Exception:
            atts = []
        for a in atts:
            name = a.get_filename() or ""
            kind = TYPES.get(Path(name).suffix.lower())
            if not kind or kind == "mail":
                continue
            try:
                raw = a.get_payload(decode=True) or b""
                if 0 < len(raw) <= 20 * 1024 * 1024:
                    extra += [Part(x.text, f"첨부: {name}" + (f" · {x.where}" if x.where else "")) for x in READERS[kind](raw)]
            except Exception:
                continue
    head = "\n".join(x for x in (f"제목: {subject}" if subject else "", f"보낸 사람: {sender}" if sender else "", f"받는 사람: {to}" if to else "") if x)
    return [Part(f"{head}\n\n{body}", None)] + extra


READERS = {
    "pdf": read_pdf, "docx": read_docx, "xlsx": read_xlsx, "pptx": read_pptx,
    "hwpx": read_hwpx, "hwp": read_hwp, "txt": read_txt,
    "doc": read_doc, "xls": read_xls, "ppt": read_ppt, "mail": read_mail, "html": read_html,
}
