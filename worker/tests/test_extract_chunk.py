"""워커 단위 테스트: /samples 문서 추출, 청킹 규칙, 스캔본 판정.
실행: cd worker && python -m pytest -q   (LibreOffice·rhwp 가 필요한 테스트는 없으면 건너뛴다)"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app import config
from app.chunking import chunk_blocks
from app.errors import UserFacingError
from app.extract import Block, hwp_ole_blocks, hwpx_xml_blocks, pdf_blocks, rhwp_blocks, xlsx_blocks
from app.pipeline import Extracted, is_searchable

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
HWP_SCRIPT = Path(__file__).resolve().parents[1] / "hwp" / "extract.mjs"
has_node_rhwp = shutil.which("node") and (HWP_SCRIPT.parent / "node_modules" / "@rhwp" / "core").exists()


def read(name):
    return (SAMPLES / name).read_bytes()


def test_pdf_pages_and_text():
    blocks, pages = pdf_blocks(read("취업규칙_한빛데이터_가상.pdf"))
    assert pages == 20
    by_page: dict[int, str] = {}
    for b in blocks:
        by_page[b.page] = by_page.get(b.page, "") + "\n" + b.text
    assert "15" in by_page[5] and "25" in by_page[5]          # 5쪽 연차휴가 표
    assert "100,000" in by_page[11]                           # 11쪽 숙박비 표
    assert "재택근무" in by_page[15]


def test_scan_pdf_not_searchable():
    blocks, pages = pdf_blocks(read("스캔본_가상.pdf"))
    assert pages == 2
    assert not is_searchable(Extracted(blocks, pages, None))


def test_text_pdf_searchable():
    blocks, pages = pdf_blocks(read("취업규칙_한빛데이터_가상.pdf"))
    assert is_searchable(Extracted(blocks, pages, None))


def test_broken_pdf_is_user_error():
    with pytest.raises(UserFacingError):
        pdf_blocks(read("깨진파일.pdf"))


def test_xlsx_sheets_as_markdown_tables():
    blocks = xlsx_blocks(read("2026_예산_가상.xlsx"))
    sheets = {b.locator for b in blocks}
    assert sheets == {"시트 '부서별 예산'", "시트 '분기별 매출'"}
    budget = "\n".join(b.text for b in blocks if "부서별" in b.locator)
    assert "| 개발팀 | 1,250,000,000 | 180,000,000 | 1,430,000,000 |" in budget
    assert all(b.table for b in blocks)


def test_hwpx_xml_fallback():
    blocks = hwpx_xml_blocks(read("사업계획서_가상.hwpx"))
    text = "\n".join(b.text for b in blocks)
    assert "50억원" in text and "| 개발 | 6명 |" in text
    assert {b.locator for b in blocks} == {"1구역", "2구역"}


def test_hwp_ole_fallback():
    blocks = hwp_ole_blocks(read("회의록_가상.hwp"))
    text = "\n".join(b.text for b in blocks)
    assert "2026년 2월 9일" in text and "주 2회" in text


@pytest.mark.skipif(not has_node_rhwp, reason="node + @rhwp/core 필요")
@pytest.mark.parametrize("name", ["회의록_가상.hwp", "사업계획서_가상.hwpx"])
def test_rhwp_extract(name):
    out = subprocess.run(["node", str(HWP_SCRIPT), str(SAMPLES / name)], capture_output=True, check=True, timeout=60)
    blocks, pages = rhwp_blocks(json.loads(out.stdout))
    assert pages >= 1 and blocks
    assert all(b.page and b.page >= 1 for b in blocks)
    assert any(b.table for b in blocks)


def test_chunking_size_overlap_and_location():
    paras = [f"문단 {i}. " + "가나다라마바사 " * 20 for i in range(12)]
    blocks = [Block(text="\n\n".join(paras[:6]), page=1), Block(text="\n\n".join(paras[6:]), page=2)]
    chunks = chunk_blocks(blocks, 800, 100)
    assert all(len(c.content) <= 800 + 120 for c in chunks)
    assert {c.page for c in chunks} == {1, 2}                       # 조각은 한 쪽 안에서만
    assert [c.seq for c in chunks] == list(range(len(chunks)))
    p1 = [c for c in chunks if c.page == 1]
    assert len(p1) >= 2 and p1[0].content[-40:] in p1[1].content   # 앞뒤 겹침


def test_table_kept_whole():
    table = "| a | b |\n| --- | --- |\n" + "\n".join(f"| {i} | {i * 2} |" for i in range(30))
    chunks = chunk_blocks([Block(text="앞 문단", page=3), Block(text=table, page=3, table=True)], 800, 100)
    tables = [c for c in chunks if "| a | b |" in c.content]
    assert len(tables) == 1 and tables[0].content == "앞 문단\n\n" + table   # 표 앞 문단(설명)과 함께 통째로


def test_reprocessing_is_deterministic():
    blocks, _ = pdf_blocks(read("취업규칙_한빛데이터_가상.pdf"))
    a = chunk_blocks(blocks, config.CHUNK_SIZE, config.CHUNK_OVERLAP)
    b = chunk_blocks(blocks, config.CHUNK_SIZE, config.CHUNK_OVERLAP)
    assert [(c.seq, c.content, c.page) for c in a] == [(c.seq, c.content, c.page) for c in b]


def test_pdf_table_as_markdown_without_duplicate_text():
    blocks, _ = pdf_blocks(read("취업규칙_한빛데이터_가상.pdf"))
    p5 = [b for b in blocks if b.page == 5]
    tables = [b for b in p5 if b.table]
    assert len(tables) == 1
    assert "|10 년|19 일|" in tables[0].text                  # 행·열 관계가 살아 있다
    assert all("19 일" not in b.text for b in p5 if not b.table)  # 표 글자가 문단에 다시 나오지 않는다


def test_extract_job_reports_user_error(tmp_path):
    from app.extract_job import run
    res = run("pdf", SAMPLES / "깨진파일.pdf", None)
    assert res == {"ok": False, "error": "PDF 파일이 손상되어 열 수 없습니다."}
    ok = run("hwp_ole", SAMPLES / "회의록_가상.hwp", None)
    assert ok["ok"] and ok["page_count"] >= 1 and any("4명" in b["text"] for b in ok["blocks"])


def test_hwp_decompression_limit():
    import zlib
    from app.extract import MAX_SECTION_BYTES, _inflate
    c = zlib.compressobj(9, zlib.DEFLATED, -15)
    bomb = c.compress(b"\0" * (MAX_SECTION_BYTES + 1024)) + c.flush()   # 수백 KB → 200MB 넘게 풀림
    assert len(bomb) < 1024 * 1024
    with pytest.raises(UserFacingError):
        _inflate(bomb)
    small = zlib.compressobj(9, zlib.DEFLATED, -15)
    assert _inflate(small.compress(b"abc") + small.flush()) == b"abc"


def test_extract_job_stdout_is_pure_json():
    """라이브러리 안내문이 stdout 에 섞여도 결과는 JSON 한 덩어리여야 한다(변환기가 그대로 파싱)."""
    import sys
    out = subprocess.run([sys.executable, "-m", "app.extract_job", "pdf", str(SAMPLES / "취업규칙_한빛데이터_가상.pdf")],
                         capture_output=True, cwd=Path(__file__).resolve().parent.parent, check=True)
    res = json.loads(out.stdout)
    assert res["ok"] and res["page_count"] == 20
