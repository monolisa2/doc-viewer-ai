"""문서 한 건 처리: 변환 → 추출 → 청킹 → 임베딩 → 요약."""
import json
import logging

from . import config
from .chunking import chunk_blocks
from .convert_client import run_job
from .embeddings import embed, to_pgvector
from .errors import UserFacingError
from .extract import Block, rhwp_blocks
from .storage import converted_key, get_storage
from .summarize import summarize

log = logging.getLogger("worker")


class Extracted:
    def __init__(self, blocks: list[Block], page_count: int, pdf_path: str | None):
        self.blocks = blocks
        self.page_count = page_count
        self.pdf_path = pdf_path


def _ocr_params() -> dict | None:
    if not config.OCR_ENABLED:
        return None
    return {"lang": config.OCR_LANG, "dpi": config.OCR_DPI, "psm": config.OCR_PSM, "max_pages": config.OCR_MAX_PAGES,
            "page_timeout": config.OCR_PAGE_TIMEOUT_SEC, "min_chars": config.SCAN_MIN_CHARS_PER_PAGE}


def _isolated_extract(kind: str, data: bytes, ext: str, pdf: bytes | None = None) -> tuple[list[Block], int]:
    """업로드 파일을 여는 파서는 네트워크 없는 변환기 컨테이너에서만 돌린다(워커는 DB·외부 API에 닿으므로).
    PDF(와 DOCX 변환본)는 스캔 쪽 OCR 을 함께 하므로 시간 상한을 늘린다."""
    params: dict = {"kind": kind}
    timeout = None
    if kind == "pdf" and (ocr := _ocr_params()):
        params["ocr"] = ocr
        timeout = config.OCR_JOB_TIMEOUT_SEC
    extra = None
    if pdf is not None:
        params["pdf"] = "converted.pdf"
        extra = {"converted.pdf": pdf}
    res = run_job("extract", data, ext, timeout, params=params, extra_files=extra)
    try:
        out = json.loads(res.output.read_text())
    finally:
        res.cleanup()
    blocks = [Block(text=b["text"], page=b.get("page"), locator=b.get("locator"), table=bool(b.get("table")),
                    ocr=bool(b.get("ocr"))) for b in out.get("blocks", [])]
    return blocks, int(out.get("page_count") or 0)


def _office_to_pdf(doc: dict, data: bytes) -> tuple[bytes, str]:
    res = run_job("office_to_pdf", data, doc["file_type"])
    try:
        key = converted_key(doc["user_id"], str(doc["id"]))
        get_storage().put_file(key, res.output)
        return res.output.read_bytes(), key
    finally:
        res.cleanup()


def _hwp(doc: dict, data: bytes) -> Extracted:
    try:
        res = run_job("hwp_extract", data, doc["file_type"])
        try:
            blocks, pages = rhwp_blocks(json.loads(res.output.read_text()))
        finally:
            res.cleanup()
        return Extracted(blocks, pages, None)
    except UserFacingError as e:
        log.info("rhwp failed for %s (%s); falling back", doc["id"], e)
    # 대체 수단: HWPX 는 섹션 XML 직접 파싱, HWP 는 OLE 레코드 직접 파싱(pyhwp 방식)
    kind = "hwpx_xml" if doc["file_type"] == "hwpx" else "hwp_ole"
    blocks, sections = _isolated_extract(kind, data, doc["file_type"])
    return Extracted(blocks, sections, None)


def extract(doc: dict) -> Extracted:
    data = get_storage().read(doc["original_path"])
    t = doc["file_type"]
    if t == "pdf":
        blocks, pages = _isolated_extract("pdf", data, "pdf")
        return Extracted(blocks, pages, None)
    if t == "docx":
        pdf, key = _office_to_pdf(doc, data)
        blocks, pages = _isolated_extract("pdf", pdf, "pdf")
        return Extracted(blocks, pages, key)
    if t == "xlsx":
        pdf, key = _office_to_pdf(doc, data)
        blocks, pages = _isolated_extract("xlsx", data, "xlsx", pdf)
        return Extracted(blocks, pages, key)
    if t in ("hwp", "hwpx"):
        return _hwp(doc, data)
    raise UserFacingError("지원하지 않는 형식입니다.")


def is_searchable(ex: Extracted) -> bool:
    """쪽당 평균 추출 글자 수가 기준(50자) 미만이면 스캔본으로 본다."""
    chars = sum(len("".join(b.text.split())) for b in ex.blocks)
    return chars / max(ex.page_count, 1) >= config.SCAN_MIN_CHARS_PER_PAGE


def process(conn, doc: dict) -> None:
    doc_id, user_id = doc["id"], doc["user_id"]
    ex = extract(doc)
    searchable = is_searchable(ex)
    ocr_pages = len({b.page for b in ex.blocks if b.ocr})

    with conn.transaction():
        conn.execute("UPDATE documents SET pdf_path = %s, page_count = %s, searchable = %s, ocr_pages = %s "
                     "WHERE id = %s AND user_id = %s",
                     (ex.pdf_path, ex.page_count, searchable, ocr_pages, doc_id, user_id))
        # 재처리: 기존 조각을 지우고 새로 넣는다
        conn.execute("DELETE FROM chunks WHERE document_id = %s AND user_id = %s", (doc_id, user_id))

    summary, keywords = None, None
    if searchable:
        chunks = chunk_blocks(ex.blocks, config.CHUNK_SIZE, config.CHUNK_OVERLAP)
        vectors = embed([c.content for c in chunks], "passage") if chunks else []
        with conn.transaction():
            conn.execute("DELETE FROM chunks WHERE document_id = %s AND user_id = %s", (doc_id, user_id))
            with conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO chunks (document_id, user_id, seq, content, page, locator, embedding) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s::vector)",
                    [(doc_id, user_id, c.seq, c.content, c.page, c.locator, to_pgvector(v)) for c, v in zip(chunks, vectors)],
                )
            # 관련 문서 추천용 문서 임베딩: 조각 임베딩의 평균
            conn.execute("UPDATE documents SET embedding = (SELECT avg(embedding) FROM chunks WHERE document_id = %s "
                         "AND user_id = %s AND embedding IS NOT NULL) WHERE id = %s AND user_id = %s",
                         (doc_id, user_id, doc_id, user_id))
        full_text = "\n\n".join(b.text for b in ex.blocks)
        try:
            summary, keywords = summarize(full_text)
        except Exception as e:  # 요약 실패는 문서 처리 전체를 실패로 만들지 않는다(검색은 가능)
            log.warning("summary failed for %s: %s", doc_id, type(e).__name__)
            summary, keywords = None, None

    log.info("doc %s: type=%s pages=%s blocks=%d searchable=%s ocr_pages=%d", doc_id, doc["file_type"], ex.page_count,
             len(ex.blocks), searchable, ocr_pages)
    return summary, keywords
