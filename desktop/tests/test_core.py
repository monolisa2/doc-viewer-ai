"""모아찾기 핵심 동작 테스트(모델 없이도 도는 것 위주). 저장소의 samples/ 문서를 쓴다.
실행: cd desktop && pytest -q   (뜻 검색까지 보려면 MOAFINDER_MODEL=모델폴더)"""
import json
import os
import shutil
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from docfinder.extract import ReadError, read
from docfinder.indexer import Indexer, chunk_text
from docfinder.search import Searcher, sentences, terms_of
from docfinder.server import App, serve
from docfinder.store import Store

SAMPLES = Path(__file__).resolve().parents[2] / "samples"
MODEL = os.environ.get("MOAFINDER_MODEL")


@pytest.fixture(scope="module")
def embedder():
    if not MODEL:
        return None
    from docfinder.embed import Embedder
    return Embedder(Path(MODEL))


@pytest.fixture()
def docs(tmp_path):
    d = tmp_path / "docs"
    d.mkdir()
    for f in SAMPLES.iterdir():
        if f.is_file():
            shutil.copy(f, d / f.name)
    return d


@pytest.fixture()
def app(tmp_path, docs, embedder):
    store = Store(tmp_path / "data" / "index.db")
    a = App(store, embedder)
    store.add_folder(str(docs))
    a.indexer.run()
    yield a
    store.close()


def test_read_each_format():
    assert "계약기간" in read(SAMPLES / "용역계약서_가상.docx")[0].text
    assert "경영회의" in read(SAMPLES / "회의록_가상.hwp")[0].text
    hwpx = read(SAMPLES / "사업계획서_가상.hwpx")[0].text
    assert "3단계 | 정식 출시 | 2026.09" in hwpx  # 표는 행마다 한 줄
    pdf = read(SAMPLES / "취업규칙_한빛데이터_가상.pdf")
    assert len(pdf) == 20 and pdf[7].where == "8쪽"
    xlsx = read(SAMPLES / "2026_예산_가상.xlsx")
    assert [p.where for p in xlsx] == ["부서별 예산 시트", "분기별 매출 시트"] and "개발팀" in xlsx[0].text


def test_unreadable_files_give_reasons():
    with pytest.raises(ReadError, match="손상"):
        read(SAMPLES / "깨진파일.pdf")
    with pytest.raises(ReadError, match="스캔"):
        read(SAMPLES / "스캔본_가상.pdf")


def test_txt_encodings(tmp_path):
    (tmp_path / "a.txt").write_bytes("한글 메모".encode("cp949"))
    assert read(tmp_path / "a.txt")[0].text == "한글 메모"


def test_chunking_keeps_everything():
    text = "\n".join(f"{i}번 문단입니다. " + "가나다라마바사 " * 20 for i in range(30))
    chunks = chunk_text(text)
    assert all(len(c) <= 700 for c in chunks)
    assert all(any(f"{i}번 문단" in c for c in chunks) for i in range(30))


def test_terms_and_sentences():
    assert terms_of("용역 계약 기간이 언제까지야?") == ["용역", "계약", "기간"]
    s = sentences("제3조(계약기간)\n계약기간은 9월 30일까지로 한다.\n구분 | 금액\n선금 | 100원")
    assert s[0].startswith("제3조(계약기간) 계약기간은") and "구분 선금, 금액 100원" in s[1]


def test_index_and_keyword_search(app):
    st = app.store.stats()
    assert st["ok"] == 5 and st["errors"] == 2
    r = app.searcher.search("지체상금")
    assert r["files"][0]["name"] == "용역계약서_가상.docx"
    assert any("지체상금" in s["text"] for s in r["summary"])
    # "2026 년"처럼 띄어 쓴 PDF 글자도 붙여 쓴 낱말로 찾는다
    r = app.searcher.search("급여 지급일")
    assert r["files"][0]["name"].startswith("취업규칙") and r["files"][0]["snippets"][0]["loc"] == "8쪽"
    assert app.searcher.search("회의록")["names"][0]["name"] == "회의록_가상.hwp"
    assert app.searcher.search("zzqqxx")["files"] == []
    assert [f["kind"] for f in app.searcher.search("예산", kind="xlsx")["files"]] == ["xlsx"]


def test_incremental_update_and_delete(app, docs):
    (docs / "새메모.txt").write_text("분기 워크숍은 제주도에서 연다.", encoding="utf-8")
    (docs / "회의록_가상.hwp").unlink()
    app.indexer.run()
    assert app.searcher.search("워크숍 제주도")["files"][0]["name"] == "새메모.txt"
    assert not app.store.q("SELECT 1 FROM files WHERE name = '회의록_가상.hwp'")
    assert app.indexer.status["last_added"] == 1  # 바뀐 파일만 다시 읽음
    app.store.remove_folder(str(docs))
    assert app.store.stats()["files"] == 0 and app.store.stats()["chunks"] == 0


@pytest.mark.skipif(not MODEL, reason="MOAFINDER_MODEL 이 있을 때만(뜻 검색)")
def test_semantic_search(app):
    r = app.searcher.search("월급날이 언제야?")  # 문서에는 '월급날'이라는 말이 없다
    assert r["files"][0]["name"].startswith("취업규칙")
    assert any("25" in s["text"] and "지급" in s["text"] for s in r["summary"])
    r = app.searcher.search("용역 계약 기간이 언제까지야?")
    assert "9월 30일" in r["summary"][0]["text"]


def _get(url, token=None, host=None):
    req = urllib.request.Request(url, headers={**({"X-Token": token} if token else {}), **({"Host": host} if host else {})})
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def test_server_requires_token_and_local_host(app):
    httpd, url = serve(app)
    base = url.split("/?")[0]
    try:
        assert _get(base + "/api/status")[0] == 401
        assert _get(base + "/api/status", "wrong")[0] == 401
        assert _get(base + "/api/status", app.token, host="evil.example")[0] == 403
        code, body = _get(base + "/api/status", app.token)
        assert code == 200 and json.loads(body)["stats"]["ok"] == 5
        assert _get(base + "/")[0] == 401            # 토큰 없는 화면 요청
        assert _get(url)[0] == 200
        assert _get(base + "/../store.py")[0] in (401, 404)
        # 색인에 없는 경로는 열어 주지 않는다
        assert app.open_path("/etc/passwd", False) == {"ok": False, "error": "색인에 없는 파일입니다."}
    finally:
        httpd.shutdown()
