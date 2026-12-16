"""스캔 PDF OCR: tesseract(kor)가 설치된 환경(worker 이미지)에서만 돈다."""
import shutil
import subprocess
from pathlib import Path

import pytest

from app import extract as ex

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


def _has_kor() -> bool:
    if not shutil.which("tesseract"):
        return False
    out = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True)
    return "kor" in out.stdout.split()


needs_tesseract = pytest.mark.skipif(not _has_kor(), reason="tesseract + kor 학습 데이터가 없음")


@needs_tesseract
def test_scan_pdf_ocr_reads_korean():
    blocks, pages = ex.pdf_blocks((SAMPLES / "스캔본_가상.pdf").read_bytes(), ex.OcrOptions())
    assert pages == 2
    assert all(b.ocr for b in blocks) and {b.page for b in blocks} == {1, 2}
    text = "".join("".join(b.text for b in blocks).split())
    for want in ["사용일3일전까지", "15,000원", "체력단련", "월50,000원", "2026년6월30일", "정보보안교육"]:
        assert want in text, want


def test_scan_pdf_without_ocr_has_no_text():
    blocks, _ = ex.pdf_blocks((SAMPLES / "스캔본_가상.pdf").read_bytes(), None)
    assert sum(len(b.text.strip()) for b in blocks) < 50


@needs_tesseract
def test_text_pdf_is_not_ocred():
    blocks, _ = ex.pdf_blocks((SAMPLES / "취업규칙_한빛데이터_가상.pdf").read_bytes(), ex.OcrOptions())
    assert blocks and not any(b.ocr for b in blocks)


def test_clean_ocr_drops_noise_lines():
    raw = "회의실은 3일 전까지 예약합니다.   |\n~ <\n01\n재발급 비용 15,000원\n‘’ ."
    assert ex._clean_ocr(raw) == "회의실은 3일 전까지 예약합니다.\n재발급 비용 15,000원"
