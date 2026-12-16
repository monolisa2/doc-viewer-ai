"""변환기 컨테이너(네트워크 없음) 안에서 하위 프로세스로 돌리는 텍스트 추출.
신뢰할 수 없는 업로드 파일을 여는 파서(pymupdf, openpyxl, XML, OLE)는 모두 여기서만 돈다.

  python -m app.extract_job <kind> <input> [<pdf>]   → stdout 에 JSON 한 줄
  환경 변수 EXTRACT_OCR 에 OCR 옵션(JSON)이 있으면 PDF 의 스캔 쪽을 OCR 한다.
  kind: pdf | xlsx(변환된 pdf 필요) | hwpx_xml | hwp_ole
결과: {"ok": true, "blocks": [...], "page_count": N} 또는 {"ok": false, "error": "<사용자용 문구>"}"""
import json
import os
import resource
import sys
from dataclasses import asdict
from pathlib import Path

MEMORY_LIMIT_BYTES = 1536 * 1024 * 1024  # 압축 폭탄 등으로 변환기 전체가 죽지 않게 프로세스 메모리를 묶는다


def run(kind: str, inp: Path, pdf: Path | None, ocr: dict | None = None) -> dict:
    from .errors import UserFacingError
    from . import extract as ex

    data = inp.read_bytes()
    try:
        if kind == "pdf":
            blocks, pages = ex.pdf_blocks(data, ex.OcrOptions(**ocr) if ocr else None)
        elif kind == "xlsx":
            if pdf is None:
                raise UserFacingError("엑셀 변환본이 없습니다.")
            texts = ex.pdf_page_texts(pdf.read_bytes())
            blocks = ex.xlsx_blocks(data)
            ex.attach_sheet_pages(blocks, texts)
            pages = len(texts)
        elif kind == "hwpx_xml":
            blocks = ex.hwpx_xml_blocks(data)
            pages = len({b.locator for b in blocks}) or 1
        elif kind == "hwp_ole":
            blocks = ex.hwp_ole_blocks(data)
            pages = len({b.locator for b in blocks}) or 1
        else:
            return {"ok": False, "error": "알 수 없는 추출 종류"}
    except UserFacingError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "blocks": [asdict(b) for b in blocks], "page_count": pages}


def main(argv: list[str]) -> int:
    try:
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT_BYTES, MEMORY_LIMIT_BYTES))
    except (ValueError, OSError):
        pass
    kind, inp = argv[0], Path(argv[1])
    pdf = Path(argv[2]) if len(argv) > 2 else None
    # 라이브러리가 stdout 에 안내문을 찍어도(예: pymupdf) 결과 JSON 이 깨지지 않도록
    # 원래 stdout 은 결과 전용으로 떼어 두고, 추출하는 동안의 출력은 stderr 로 보낸다.
    sys.stdout.flush()
    result_fd = os.dup(1)
    os.dup2(2, 1)
    try:
        ocr = json.loads(os.environ["EXTRACT_OCR"]) if os.environ.get("EXTRACT_OCR") else None
        res = run(kind, inp, pdf, ocr)
    except MemoryError:
        res = {"ok": False, "error": "문서가 너무 커서 처리할 수 없습니다."}
    sys.stdout.flush()
    with os.fdopen(result_fd, "w", encoding="utf-8") as out:
        out.write(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
