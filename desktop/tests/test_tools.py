"""도구(캡처·PDF·압축·메모·이름 찾기) 테스트. 화면 없이 도는 것만."""
import io
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from docfinder import tools
from docfinder.indexer import Indexer
from docfinder.server import App
from docfinder.store import Store
from docfinder.tools import Capture, Jobs, ToolError, parse_pages, safe_name, zip_extract

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
PDF = SAMPLES / "취업규칙_한빛데이터_가상.pdf"


class FakeUI:
    def __init__(self):
        self.log = []

    def hide(self): self.log.append("hide")
    def show(self): self.log.append("show")
    def overlay(self): self.log.append("overlay")
    def close_overlay(self): self.log.append("close")


def grab(_all=False):
    return Image.new("RGB", (400, 200), "#3366cc")


def test_parse_pages_and_names():
    assert parse_pages("1-3, 5, 8-", 10) == [0, 1, 2, 4, 7, 8, 9]
    assert parse_pages("2~3", 5) == [1, 2]
    for bad in ("", "0", "4-2", "11", "a", "1,,2"):
        with pytest.raises(ToolError):
            parse_pages(bad, 10)
    assert safe_name("../../etc/pa:ss?wd") == "pa_ss_wd"
    assert safe_name("CON.txt") == "_CON.txt" and safe_name("  .. ") == "파일"


def test_capture_full_region_and_save(tmp_path, monkeypatch):
    monkeypatch.setattr(tools.time, "sleep", lambda s: None)
    ui = FakeUI()
    cap = Capture(lambda: tmp_path, grabber=grab, ui=ui)
    r = cap.shot("full")
    assert r["ok"] and Path(r["item"]["path"]).is_file() and ui.log == ["hide", "show"]
    # 영역: 선택 창이 뜨고, 고른 비율만큼 잘린다
    r = cap.shot("region")
    assert r == {"ok": True, "pending": True} and cap.pending_png()[:4] == b"\x89PNG"
    assert not cap.shot("full")["ok"]  # 고르는 중에는 다른 캡처를 막는다
    r = cap.crop(0.25, 0.5, 0.5, 0.5)
    assert Image.open(r["item"]["path"]).size == (200, 100) and ui.log[-2:] == ["close", "show"]
    assert cap.pending is None and not cap.crop(0, 0, 1, 1)["ok"]
    # 취소
    cap.shot("region")
    assert not cap.crop(0, 0, 0, 0, cancel=True)["ok"] and len(cap.list()) == 2
    # 편집본 저장: PNG 만 받는다. 이름은 캡처 폴더 밖을 가리킬 수 없다.
    buf = io.BytesIO(); grab().save(buf, "PNG")
    name = cap.list()[0]["name"]
    assert cap.save_png(buf.getvalue(), name)["name"] == name
    assert cap.save_png(buf.getvalue(), "../../x.png")["name"] != "x.png"
    with pytest.raises(ToolError):
        cap.save_png(b"<html>", None)
    assert cap.path_of("../index.db") is None
    assert cap.delete(name) and len(cap.list()) == 2


def test_record_gif(tmp_path):
    cap = Capture(lambda: tmp_path, grabber=grab)
    assert cap.record_start(1, 5)["ok"] and not cap.record_start(1)["ok"]
    cap.record_stop()
    for _ in range(100):
        if not (cap.rec["running"] or cap.rec["saving"]):
            break
        tools.time.sleep(0.05)
    gifs = [i for i in cap.list() if i["name"].endswith(".gif")]
    assert len(gifs) == 1 and Image.open(gifs[0]["path"]).format == "GIF"


def _job(jobs, files, op, opts=None):
    job = jobs.new()
    for name, data in files:
        assert jobs.upload(job, name, name, io.BytesIO(data), len(data))["ok"]
    return jobs.run(job, op, opts or {})


def test_pdf_jobs(tmp_path):
    import pypdfium2 as pdfium
    jobs = Jobs(tmp_path / "work", lambda: tmp_path / "out")
    data = PDF.read_bytes()
    total = len(pdfium.PdfDocument(str(PDF)))
    r = _job(jobs, [("a.pdf", data), ("b.pdf", data)], "pdf.merge")
    assert r["ok"] and len(pdfium.PdfDocument(r["outputs"][0]["path"])) == total * 2
    r = _job(jobs, [("a.pdf", data)], "pdf.extract", {"pages": "2-3,1"})
    assert len(pdfium.PdfDocument(r["outputs"][0]["path"])) == 3
    assert "쪽까지" in _job(jobs, [("a.pdf", data)], "pdf.extract", {"pages": "999"})["error"]
    r = _job(jobs, [("a.pdf", data)], "pdf.split", {"every": "7"})
    assert r["count"] == -(-total // 7)
    r = _job(jobs, [("a.pdf", data)], "pdf.rotate", {"degrees": "90", "pages": "1"})
    doc = pdfium.PdfDocument(r["outputs"][0]["path"])
    assert doc[0].get_rotation() == 90 and doc[1].get_rotation() == 0
    r = _job(jobs, [("a.pdf", data)], "pdf.images", {"format": "jpg", "dpi": "50"})
    assert r["count"] == total and Image.open(r["outputs"][0]["path"]).format == "JPEG"
    png = io.BytesIO(); Image.new("RGBA", (300, 200), (255, 0, 0, 128)).save(png, "PNG")
    r = _job(jobs, [("1.png", png.getvalue()), ("2.png", png.getvalue())], "pdf.fromimages")
    assert len(pdfium.PdfDocument(r["outputs"][0]["path"])) == 2
    r = _job(jobs, [("a.pdf", data)], "pdf.text")
    assert "취업규칙" in Path(r["outputs"][0]["path"]).read_text(encoding="utf-8-sig")
    assert "PDF 파일만" in _job(jobs, [("a.txt", b"x")], "pdf.merge")["error"]
    assert "열 수 없습니다" in _job(jobs, [("a.pdf", b"not pdf"), ("b.pdf", data)], "pdf.merge")["error"]
    assert not any((tmp_path / "work").iterdir())  # 임시 파일은 남기지 않는다


def test_zip_roundtrip_and_safety(tmp_path):
    jobs = Jobs(tmp_path / "work", lambda: tmp_path / "out")
    r = _job(jobs, [("보고서.txt", "가나다".encode()), ("보고서.txt", b"second")], "zip.make", {"name": "묶음"})
    z = Path(r["outputs"][0]["path"])
    assert z.name == "묶음.zip" and sorted(zipfile.ZipFile(z).namelist()) == ["보고서 (2).txt", "보고서.txt"]
    r = _job(jobs, [("묶음.zip", z.read_bytes())], "zip.extract")
    assert (Path(r["outputs"][0]["path"]) / "보고서.txt").read_text(encoding="utf-8") == "가나다"
    # 폴더 밖으로 빠져나가려는 이름, 한글 Windows 식(CP949) 이름
    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("../../밖.txt", "x")
        zf.writestr("/abs/절대.txt", "y")
    dest = tmp_path / "dest"
    assert zip_extract(evil, dest) == 2
    assert not (tmp_path / "밖.txt").exists() and (dest / "밖.txt").is_file() and (dest / "abs" / "절대.txt").is_file()
    old = zipfile.ZipInfo("한글.txt".encode("cp949").decode("cp437"))  # UTF-8 표시가 없는 옛 방식
    assert tools._zip_name(old) == "한글.txt"
    with pytest.raises(ToolError):
        zip_extract(PDF, tmp_path / "d2")


def test_notes_names_and_open_rules(tmp_path, monkeypatch):
    monkeypatch.setenv("MOAFINDER_OUT", str(tmp_path / "out"))
    store = Store(tmp_path / "data" / "index.db")
    app = App(store, None, grabber=grab)
    a = store.save_note(None, "거래처", "김 과장 02-000", False, 1.0)
    b = store.save_note(None, "", "장 볼 것\n우유", True, 2.0)
    assert [n["id"] for n in store.notes()] == [b, a] and [n["id"] for n in store.notes("김과장")] == [a]
    assert store.save_note(a, "거래처", "바뀜", False, 3.0) == a and store.note(a)["body"] == "바뀜"
    store.delete_note(b)
    assert len(store.notes()) == 1
    # 이름으로 찾기: 문서가 아닌 파일도, % 같은 글자는 글자 그대로
    docs = tmp_path / "docs"; docs.mkdir()
    (docs / "사진 100%.JPG").write_bytes(b"x"); (docs / "메모.txt").write_text("안녕", encoding="utf-8")
    store.add_folder(str(docs)); Indexer(store, None).run()
    assert [f["name"] for f in store.find_names("사진 jpg")] == ["사진 100%.JPG"]
    assert len(store.find_names("100%")) == 1 and store.find_names("%") != [] and store.find_names("_") == []
    # 열 수 있는 곳: 색인된 파일, 이름 색인의 파일, 결과 폴더 아래
    assert app._may_open(str(docs / "사진 100%.JPG")) and app._may_open(str(tmp_path / "out" / "PDF" / "a.pdf"))
    assert not app._may_open(str(tmp_path / "out" / ".." / "secret.txt")) and not app._may_open("/etc/passwd")
    store.remove_folder(str(docs))
    assert store.find_names("사진") == []
