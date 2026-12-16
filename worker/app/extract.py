"""형식별 텍스트 추출. 결과는 Block 목록(텍스트 + 쪽 번호 또는 위치)."""
import io
import re
import struct
import zipfile
import zlib
from dataclasses import dataclass
from xml.etree import ElementTree as ET  # 요소 타입용

from defusedxml.ElementTree import fromstring as safe_fromstring

import pymupdf

from .errors import UserFacingError


@dataclass
class Block:
    text: str
    page: int | None = None      # PDF 기준 쪽 번호(1부터)
    locator: str | None = None   # 쪽 번호가 없을 때의 위치(시트명, 구역 번호)
    table: bool = False
    ocr: bool = False            # 스캔 쪽을 글자 인식(OCR)으로 읽은 조각


# ---------------------------------------------------------------- OCR(스캔 쪽)
@dataclass
class OcrOptions:
    lang: str = "kor+eng"
    dpi: int = 300
    psm: int = 6                 # 6: 한 덩어리 글. 잡음이 있는 스캔에서 3(자동 배치)보다 훨씬 안정적이었다
    max_pages: int = 50          # 문서 하나에서 OCR 할 최대 쪽 수(처리 시간 상한)
    page_timeout: int = 60
    min_chars: int = 50          # 쪽의 추출 글자 수가 이보다 적으면 스캔 쪽 후보


def _image_coverage(page) -> float:
    """쪽 면적 중 그림이 덮는 비율(0~1). 스캔 쪽은 거의 1이다."""
    area = abs(page.rect) or 1.0
    covered = 0.0
    try:
        for info in page.get_image_info():
            r = pymupdf.Rect(info["bbox"]) & page.rect
            covered += abs(r)
    except Exception:
        return 0.0
    return min(1.0, covered / area)


_JUNK_LINE = re.compile(r"^[\W_\d]{0,3}$")


def _clean_ocr(text: str) -> str:
    """OCR 결과에서 잡음 줄(기호만 있거나 글자 비율이 낮은 줄)과 줄 끝의 세로선 오인식을 걷어 낸다."""
    out = []
    for line in text.splitlines():
        line = re.sub(r"[\s|¦‘’'`~]+$", "", line).strip()
        if not line or _JUNK_LINE.match(line):
            continue
        letters = sum(ch.isalnum() for ch in line)
        if letters / len(line) < 0.5:
            continue
        out.append(re.sub(r"[ \t]{2,}", " ", line))
    return "\n".join(out)


def ocr_page(page, opt: OcrOptions) -> str:
    """쪽을 그림으로 그려 tesseract 로 읽는다. 점 잡음을 미디언 필터로 줄인 뒤 넘긴다.
    tesseract 는 이 프로세스(변환기 컨테이너, 네트워크 없음)의 하위 프로세스로 돌고 시간 제한을 받는다."""
    import subprocess
    import tempfile

    from PIL import Image, ImageFilter

    pix = page.get_pixmap(dpi=opt.dpi, colorspace=pymupdf.csGRAY)
    img = Image.frombytes("L", (pix.width, pix.height), pix.samples).filter(ImageFilter.MedianFilter(3))
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        img.save(f.name)
        del img, pix
        try:
            res = subprocess.run(["tesseract", f.name, "-", "-l", opt.lang, "--psm", str(opt.psm), "--dpi", str(opt.dpi)],
                                 capture_output=True, timeout=opt.page_timeout)
        except (subprocess.TimeoutExpired, FileNotFoundError):
            return ""
    if res.returncode != 0:
        return ""
    return _clean_ocr(res.stdout.decode("utf-8", "replace"))


# ---------------------------------------------------------------- PDF
def open_pdf(data: bytes) -> pymupdf.Document:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise UserFacingError("PDF 파일이 손상되어 열 수 없습니다.")
    if doc.needs_pass or doc.is_encrypted:
        raise UserFacingError("암호가 걸린 PDF는 처리할 수 없습니다.")
    if doc.page_count == 0:
        raise UserFacingError("쪽이 없는 PDF입니다.")
    return doc


def _inside(inner, outer, slack: float = 2.0) -> bool:
    return (inner[0] >= outer[0] - slack and inner[1] >= outer[1] - slack
            and inner[2] <= outer[2] + slack and inner[3] <= outer[3] + slack)


def _page_tables(page) -> list[tuple[tuple, str]]:
    """쪽 안의 표를 마크다운으로(위치 포함). 표 찾기에 실패하면 빈 목록 — 일반 텍스트로만 처리한다."""
    try:
        found = page.find_tables()
    except Exception:
        return []
    out = []
    for t in found.tables:
        try:
            md = t.to_markdown(clean=False).strip()
        except Exception:
            continue
        if md.count("\n") >= 2:  # 머리글 + 구분선 + 한 행 이상
            out.append((tuple(t.bbox), md))
    return out


def pdf_blocks(data: bytes, ocr: OcrOptions | None = None) -> tuple[list[Block], int]:
    """쪽 단위로 텍스트를 뽑는다. 표는 마크다운 표 조각으로 따로 떼어 행·열 관계를 살린다.
    같은 쪽의 문단과 표는 위에서 아래 순서를 지킨다.
    ocr 를 주면 글자가 거의 없고 그림이 쪽 대부분을 덮는 쪽(스캔 쪽)을 OCR 로 읽는다."""
    doc = open_pdf(data)
    blocks: list[Block] = []
    ocr_done = 0
    try:
        for i, page in enumerate(doc):
            try:
                tables = _page_tables(page)
                items: list[tuple[float, str, bool]] = [(bbox[1], md, True) for bbox, md in tables]
                for b in page.get_text("dict", sort=True)["blocks"]:
                    if b.get("type") != 0:  # 이미지 블록
                        continue
                    # 표 안의 줄은 표 조각에 이미 들어 있으므로 줄 단위로 걸러 낸다
                    kept = [ln for ln in b["lines"] if not any(_inside(ln["bbox"], bbox) for bbox, _ in tables)]
                    lines = ["".join(s["text"] for s in ln["spans"]) for ln in kept]
                    t = re.sub(r"[ \t]+\n", "\n", "\n".join(lines)).strip()
                    if t:
                        items.append((kept[0]["bbox"][1], t, False))  # 표를 뺀 뒤 첫 줄의 위치로 순서를 정한다
            except Exception:
                raise UserFacingError(f"PDF {i + 1}쪽을 읽지 못했습니다. 파일이 손상되었을 수 있습니다.")
            items.sort(key=lambda x: x[0])
            if ocr and ocr_done < ocr.max_pages:
                chars = sum(len("".join(t.split())) for _, t, _ in items)
                if chars < ocr.min_chars and _image_coverage(page) >= 0.5:
                    ocr_done += 1
                    text = ocr_page(page, ocr)
                    if len("".join(text.split())) > chars:
                        blocks.append(Block(text=text, page=i + 1, ocr=True))
                        continue
            text_parts: list[str] = []
            for _, t, is_table in items:
                if is_table:
                    if text_parts:
                        blocks.append(Block(text="\n\n".join(text_parts), page=i + 1))
                        text_parts = []
                    blocks.append(Block(text=t, page=i + 1, table=True))
                else:
                    text_parts.append(t)
            if text_parts:
                blocks.append(Block(text="\n\n".join(text_parts), page=i + 1))
        return blocks, doc.page_count
    finally:
        doc.close()


def pdf_page_texts(data: bytes) -> list[str]:
    doc = open_pdf(data)
    try:
        return [p.get_text("text") for p in doc]
    finally:
        doc.close()


# ---------------------------------------------------------------- XLSX
def _cell_str(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        s = f"{v:,}" if isinstance(v, int) and abs(v) >= 10000 else str(v)
    elif hasattr(v, "isoformat"):
        s = v.isoformat(sep=" ") if hasattr(v, "hour") else v.isoformat()
        s = s.replace(" 00:00:00", "")
    else:
        s = str(v)
    return s.replace("|", "\\|").replace("\n", " ").strip()


def xlsx_blocks(data: bytes) -> list[Block]:
    """시트 단위. 연속된 행 묶음을 마크다운 표 하나로 만든다(빈 행으로 표를 나눈다)."""
    import openpyxl

    try:
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise UserFacingError("엑셀 파일이 손상되었거나 암호가 걸려 있어 열 수 없습니다.")
    blocks: list[Block] = []
    try:
        for ws in wb.worksheets:
            rows: list[list[str]] = []

            def flush():
                if not rows:
                    return
                width = max(len(r) for r in rows)
                norm = [r + [""] * (width - len(r)) for r in rows]
                # 모든 행에서 비어 있는 열은 뺀다
                keep = [j for j in range(width) if any(r[j] for r in norm)]
                norm = [[r[j] for j in keep] for r in norm]
                lines = [f"| {' | '.join(norm[0])} |", f"| {' | '.join('---' for _ in keep)} |"]
                lines += [f"| {' | '.join(r)} |" for r in norm[1:]]
                blocks.append(Block(text="\n".join(lines), locator=f"시트 '{ws.title}'", table=True))
                rows.clear()

            for row in ws.iter_rows(values_only=True):
                cells = [_cell_str(v) for v in row]
                while cells and not cells[-1]:
                    cells.pop()
                if not cells:
                    flush()
                else:
                    rows.append(cells)
            flush()
    finally:
        wb.close()
    return blocks


def attach_sheet_pages(blocks: list[Block], pdf_texts: list[str]) -> None:
    """엑셀 표 조각이 PDF 변환본 몇 쪽에 있는지 셀 값으로 찾아 page 를 채운다(못 찾으면 시트명만)."""
    norm_pages = [re.sub(r"\s+", "", t) for t in pdf_texts]
    start = 0
    for b in blocks:
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", b.text) if c.strip() and c.strip() != "---"]
        probes = [re.sub(r"\s+", "", c.replace("\\|", "|")) for c in cells if len(c) >= 2][:6]
        if not probes:
            continue
        for i in range(start, len(norm_pages)):
            if sum(p in norm_pages[i] for p in probes) >= max(1, len(probes) // 2):
                b.page = i + 1
                start = i
                break


# ---------------------------------------------------------------- HWP / HWPX (rhwp 결과)
def rhwp_blocks(result: dict) -> tuple[list[Block], int]:
    blocks = [
        Block(text=b["text"], page=b.get("page"), locator=f"{b['section']}구역", table=bool(b.get("table")))
        for b in result.get("blocks", [])
        if b.get("text")
    ]
    return blocks, int(result.get("pageCount") or 0)


# ---------------------------------------------------------------- HWPX 대체 수단: zip 안의 섹션 XML 직접 파싱
_HP = "{http://www.hancom.co.kr/hwpml/2011/paragraph}"


def _para_text(p: ET.Element) -> str:
    out = []
    for run in p.iter(f"{_HP}run"):
        for t in run.findall(f"{_HP}t"):
            out.append("".join(t.itertext()))
    return "".join(out).strip()


def hwpx_xml_blocks(data: bytes) -> list[Block]:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise UserFacingError("HWPX 파일이 손상되어 열 수 없습니다.")
    names = sorted(
        (n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)),
        key=lambda n: int(re.search(r"(\d+)", n).group(1)),
    )
    if not names:
        raise UserFacingError("HWPX 안에서 본문을 찾지 못했습니다.")
    blocks: list[Block] = []
    for si, name in enumerate(names, start=1):
        info = z.getinfo(name)
        if info.file_size > 200 * 1024 * 1024:
            raise UserFacingError("HWPX 본문이 너무 큽니다.")
        root = safe_fromstring(z.read(name))
        loc = f"{si}구역"

        def walk(el: ET.Element):
            for child in el:
                if child.tag == f"{_HP}p":
                    tbls = list(child.iter(f"{_HP}tbl"))
                    if tbls:
                        for tbl in tbls:
                            rows = []
                            for tr in tbl.findall(f"{_HP}tr"):
                                rows.append([" ".join(_para_text(p) for p in tc.iter(f"{_HP}p")).replace("|", "\\|")
                                             for tc in tr.findall(f"{_HP}tc")])
                            if rows and any(any(r) for r in rows):
                                w = max(len(r) for r in rows)
                                rows = [r + [""] * (w - len(r)) for r in rows]
                                md = [f"| {' | '.join(rows[0])} |", f"| {' | '.join('---' for _ in rows[0])} |"]
                                md += [f"| {' | '.join(r)} |" for r in rows[1:]]
                                blocks.append(Block(text="\n".join(md), locator=loc, table=True))
                    else:
                        t = _para_text(child)
                        if t:
                            blocks.append(Block(text=t, locator=loc))
                else:
                    walk(child)

        walk(root)
    return blocks


# ---------------------------------------------------------------- HWP 대체 수단: OLE BodyText 레코드 직접 파싱(pyhwp 방식)
HWPTAG_PARA_TEXT = 67
MAX_SECTION_BYTES = 200 * 1024 * 1024  # 압축을 푼 구역 하나의 상한(압축 폭탄 방지)


def _hwp_para_text(payload: bytes) -> str:
    out = []
    i = 0
    n = len(payload) // 2
    while i < n:
        ch = struct.unpack_from("<H", payload, i * 2)[0]
        if ch < 32:
            if ch in (10, 13):
                out.append("\n")
                i += 1
            elif ch in (1, 2, 3, 11, 12, 14, 15, 16, 17, 18, 21, 22, 23):
                i += 8  # 확장/인라인 컨트롤은 8 WCHAR
            elif ch == 9:
                out.append("\t")
                i += 8
            elif ch in (4, 5, 6, 7, 8, 19, 20):
                i += 8
            else:
                i += 1
        else:
            out.append(chr(ch))
            i += 1
    return "".join(out).strip()


def _inflate(raw: bytes) -> bytes:
    """HWP 본문(raw deflate)을 풀되, 압축을 푼 크기가 상한을 넘으면 멈춘다."""
    d = zlib.decompressobj(-15)
    out = d.decompress(raw, MAX_SECTION_BYTES)
    if d.unconsumed_tail:
        raise UserFacingError("한글 문서 본문이 너무 큽니다.")
    return out


def hwp_ole_blocks(data: bytes) -> list[Block]:
    import olefile

    try:
        ole = olefile.OleFileIO(io.BytesIO(data))
    except Exception:
        raise UserFacingError("HWP 파일이 손상되어 열 수 없습니다.")
    try:
        header = ole.openstream("FileHeader").read()
        props = struct.unpack_from("<I", header, 36)[0]
        if props & 0x2:
            raise UserFacingError("암호가 걸린 한글 문서는 처리할 수 없습니다.")
        compressed = bool(props & 0x1)
        sections = sorted(
            (e for e in ole.listdir() if len(e) == 2 and e[0] == "BodyText" and e[1].startswith("Section")),
            key=lambda e: int(e[1][7:]),
        )
        if props & 0x4 or not sections:
            raise UserFacingError("배포용(읽기 전용) 한글 문서는 텍스트를 추출할 수 없습니다.")
        blocks: list[Block] = []
        for si, entry in enumerate(sections, start=1):
            raw = ole.openstream(entry).read()
            if compressed:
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
                        blocks.append(Block(text=t, locator=f"{si}구역"))
                pos += size
        return blocks
    finally:
        ole.close()
