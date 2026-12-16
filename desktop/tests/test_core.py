"""모아 핵심 동작 테스트(모델 없이도 도는 것 위주). 저장소의 samples/ 문서를 쓴다.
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

import sys
# Windows 에서는 스캔한 PDF 견본도 글자 인식으로 읽힌다 → 읽은 문서가 하나 더 많다.
N_OK = 6 if sys.platform == "win32" else 5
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
    assert st["ok"] == N_OK and st["ok"] + st["errors"] == 7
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
        assert code == 200 and json.loads(body)["stats"]["ok"] == N_OK
        assert _get(base + "/")[0] == 401            # 토큰 없는 화면 요청
        assert _get(url)[0] == 200
        assert _get(base + "/../store.py")[0] in (401, 404)
        # 색인에 없는 경로는 열어 주지 않는다
        assert app.open_path("/etc/passwd", False) == {"ok": False, "error": "열 수 없는 위치입니다."}
    finally:
        httpd.shutdown()


# ───────── 예전 형식·메일·웹문서, 필터, 기록, 회사 설정
FIX = Path(__file__).parent / "fixtures"


def test_old_office_formats():
    assert "지체상금" in read(FIX / "용역계약서_가상.doc")[0].text
    xls = read(FIX / "2026_예산_가상.xls")
    assert len(xls) == 2 and xls[0].where.endswith("시트") and "개발팀" in xls[0].text
    ppt = read(FIX / "발표자료_가상.ppt")
    assert [p.where for p in ppt] == ["1번 슬라이드", "2번 슬라이드"]


def test_mail_and_html(tmp_path):
    from email.message import EmailMessage
    m = EmailMessage()
    m["Subject"] = "3분기 워크숍 장소 안내"
    m["From"] = "kim@example.com"
    m.set_content("워크숍은 강릉 연수원에서 엽니다.")
    m.add_alternative("<p>워크숍은 <b>강릉 연수원</b>에서 엽니다.</p><script>alert(1)</script>", subtype="html")
    (tmp_path / "안내.eml").write_bytes(bytes(m))
    t = read(tmp_path / "안내.eml")[0].text
    assert "3분기 워크숍 장소 안내" in t and "강릉 연수원" in t and "alert" not in t
    (tmp_path / "공지.html").write_text("<html><head><style>p{}</style><title>사내 공지</title></head><body><p>주차장 공사는 5월에 끝납니다.</p></body></html>", encoding="utf-8")
    t = read(tmp_path / "공지.html")[0].text
    assert "주차장 공사" in t and "p{}" not in t


def test_kind_groups_and_period(app, docs):
    for f in FIX.iterdir():
        shutil.copy(f, docs / f.name)
    old = docs / "용역계약서_가상.docx"
    os.utime(old, (1_000_000_000, 1_000_000_000))
    app.indexer.run()
    kinds = {f["kind"] for f in app.searcher.search("예산", kind="excel")["files"]}
    assert kinds == {"xls", "xlsx"}
    assert {f["kind"] for f in app.searcher.search("지체상금", kind="word")["files"]} == {"doc", "docx"}
    import time
    recent = app.searcher.search("지체상금", since=time.time() - 86400)["files"]
    names = [f["name"] for f in recent]
    assert "용역계약서_가상.doc" in names and "용역계약서_가상.docx" not in names


def test_history_settings_and_notes_export(app, tmp_path, monkeypatch):
    monkeypatch.setenv("MOAFINDER_OUT", str(tmp_path / "out"))
    for q in ["가나", "다라", "가나"]:
        app.remember(q)
    assert app.history()[:2] == ["가나", "다라"]
    assert app.set_settings({"afterCapture": "clip"})["afterCapture"] == "clip"
    assert app.set_settings({"hotkeys": {"region": "q"}})["hotkeys"]["region"] == "Q"
    assert not app.set_settings({"hotkeys": {"full": "Q"}})["ok"]       # 겹침
    assert not app.set_settings({"hotkeys": {"full": "가"}})["ok"]
    assert app.export_notes()["ok"] is False
    app.store.save_note(None, "장보기", "우유\n달걀", False, 1.0)
    r = app.export_notes()
    assert r["count"] == 1 and "우유" in next(Path(r["folder"]).iterdir()).read_text(encoding="utf-8-sig")


def test_policy_disables_features(tmp_path):
    store = Store(tmp_path / "p" / "index.db")
    a = App(store, None, policy={"disable": ["video"], "outDir": str(tmp_path)})
    httpd, url = serve(a)
    try:
        base = url.split("/?")[0]
        assert json.loads(_get(base + "/api/status", a.token)[1])["disabled"] == ["video"]
        req = urllib.request.Request(base + "/api/video/start", data=b'{"url":"http://127.0.0.1:1/x.mp4"}', headers={"X-Token": a.token, "Content-Type": "application/json"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        assert e.value.code == 403
        assert a.out_dir() == tmp_path and a.settings()["outDirLocked"]
    finally:
        httpd.shutdown()
        store.close()


def test_no_outside_connections(tmp_path, docs, embedder, monkeypatch):
    """문서를 읽고 찾는 동안 내 PC(127.0.0.1) 밖으로 나가는 연결이 하나도 없어야 한다."""
    import socket
    outside = []
    real = socket.socket.connect

    def spy(self, addr, *a):
        if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1", "localhost"):
            outside.append(addr)
        return real(self, addr, *a)

    monkeypatch.setattr(socket.socket, "connect", spy)
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, *a, **k: outside.append(host) if host not in ("127.0.0.1", "localhost", None, "") else [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (host or "127.0.0.1", a[0] if a else 0))])
    store = Store(tmp_path / "n" / "index.db")
    a = App(store, embedder)
    store.add_folder(str(docs))
    a.indexer.run()
    httpd, url = serve(a)
    try:
        base = url.split("/?")[0]
        from urllib.parse import quote
        assert _get(base + "/api/search?q=" + quote("지체상금"), a.token)[0] == 200
        assert _get(base + "/api/names?q=pdf", a.token)[0] == 200
        a.store.save_note(None, "t", "b", False, 1.0)
        a.export_notes()
    finally:
        httpd.shutdown()
        store.close()
    assert outside == []


def test_inbox_and_instant_pickup(tmp_path, embedder, monkeypatch):
    """보관함에 넣은 파일과, 지켜보는 폴더에 새로 생긴 파일이 몇 초 안에 찾아진다."""
    import io
    import time
    monkeypatch.setenv("MOAFINDER_INBOX", str(tmp_path / "보관함"))
    store = Store(tmp_path / "w" / "index.db")
    a = App(store, embedder, auto_every=3600)
    assert a.ensure_inbox() == tmp_path / "보관함" and a.ensure_inbox() is None
    a.start_background()

    def wait(q, name):
        for _ in range(100):
            if any(f["name"] == name for f in a.searcher.search(q)["files"]):
                return True
            time.sleep(0.2)
        return False

    try:
        data = (SAMPLES / "용역계약서_가상.docx").read_bytes()
        r = a.inbox_put("계약서.docx", "묶음/../계약서.docx", io.BytesIO(data), len(data))
        assert r == {"ok": True, "name": "계약서.docx", "readable": True}
        assert (tmp_path / "보관함" / "묶음" / "계약서.docx").is_file()
        assert wait("지체상금", "계약서.docx")
        assert a.inbox_put("그림.xyz", "", io.BytesIO(b"abc"), 3)["readable"] is False
        # 탐색기로 그냥 넣은 파일도
        time.sleep(1.2)
        (tmp_path / "보관함" / "회식 장소.txt").write_text("이번 회식은 을지로 골뱅이 골목에서 합니다.", encoding="utf-8")
        assert wait("골뱅이", "회식 장소.txt")
        # 보관함을 뺐다가 파일을 넣으면 다시 등록된다
        a.remove_folder(str((tmp_path / "보관함").resolve()))
        assert a.status()["inboxOn"] is False
        a.inbox_put("메모.txt", "", io.BytesIO("다시 등록".encode()), 13)
        assert a.status()["inboxOn"] is True
    finally:
        a.watcher.stop()
        time.sleep(2.0)   # 늦게 오는 변화 알림까지 지나간 뒤
        a.auto.stop()
        store.close()


def test_two_stage_index_and_vector_cache(tmp_path, docs, embedder):
    """글자만 먼저 읽어도 낱말로 찾아지고, 뜻 벡터는 나중에 붙는다. 벡터 캐시는 새로 붙은 것만 더 읽는다."""
    if embedder is None:
        pytest.skip("내장 모델 필요")
    store = Store(tmp_path / "t" / "index.db")
    a = App(store, embedder)
    store.add_folder(str(docs))
    real = a.indexer.embed_pending
    a.indexer.embed_pending = lambda: None
    a.indexer.run()
    st = store.stats()
    assert st["chunks"] > 0 and st["pending"] == st["chunks"]
    assert a.searcher.search("지체상금")["files"][0]["name"] == "용역계약서_가상.docx"   # 낱말로는 벌써 찾아짐
    assert a.searcher._n == 0
    real()
    assert store.stats()["pending"] == 0
    assert a.searcher.search("월급날이 언제야?")["files"][0]["name"].startswith("취업규칙")
    n = a.searcher._n
    assert n == st["chunks"]
    (docs / "새 문서.txt").write_text("구내식당 점심은 11시 30분부터 1시까지 운영합니다.", encoding="utf-8")
    a.indexer.embed_pending = real
    a.indexer.run()
    assert a.searcher.search("구내식당 점심 시간")["files"][0]["name"] == "새 문서.txt" and a.searcher._n == n + 1
    store.close()


def test_names_only_changed_rows(tmp_path):
    store = Store(tmp_path / "n2" / "index.db")
    store.replace_names([("/a/가.txt", "가.txt", 1, 1.0), ("/a/나.txt", "나.txt", 2, 2.0)])
    store.replace_names([("/a/가.txt", "가.txt", 1, 1.0), ("/a/다.txt", "다.txt", 3, 3.0)])
    assert sorted(r["name"] for r in store.q("SELECT name FROM names")) == ["가.txt", "다.txt"]
    store.close()


def test_quick_search_handoff(app):
    httpd, url = serve(app)
    try:
        base = url.split("/?")[0]
        assert _get(url.replace("/?k=", "/quick.html?k="))[0] == 200
        from urllib.parse import quote
        assert _get(base + "/api/search?quick=1&q=" + quote("지체상금"), app.token)[0] == 200
        assert app.history() == []                      # 빠른 찾기는 기록하지 않는다
        req = urllib.request.Request(base + "/api/quick/full", data=json.dumps({"q": "지체상금"}).encode(), headers={"X-Token": app.token, "Content-Type": "application/json"})
        urllib.request.urlopen(req).close()
        assert json.loads(_get(base + "/api/status", app.token)[1])["ask"] == "지체상금"
        assert json.loads(_get(base + "/api/status", app.token)[1])["ask"] is None   # 한 번만
    finally:
        httpd.shutdown()


def test_extras_attachments_exclude_pause_export_favs(app, docs, tmp_path, monkeypatch):
    from email.message import EmailMessage
    monkeypatch.setenv("MOAFINDER_OUT", str(tmp_path / "out"))
    m = EmailMessage()
    m["Subject"] = "계약서 보냅니다"
    m.set_content("첨부 확인 부탁드립니다.")
    m.add_attachment((SAMPLES / "용역계약서_가상.docx").read_bytes(), maintype="application", subtype="octet-stream", filename="계약서 최종.docx")
    (docs / "메일.eml").write_bytes(bytes(m))
    (docs / "백업").mkdir()
    (docs / "백업" / "옛 문서.txt").write_text("폐기 예정 창고 열쇠는 경비실에 있습니다.", encoding="utf-8")
    (docs / "임시.bak.txt").write_text("임시 파일 창고 열쇠", encoding="utf-8")
    # 멈춰 두면 읽지 않는다
    app.set_paused(True)
    assert app.indexer.run() is False and app.status()["index"]["paused"]
    app.set_paused(False)
    app.indexer.run()
    hit = [f for f in app.searcher.search("지체상금", kind="mail")["files"]]
    assert hit and hit[0]["snippets"][0]["loc"] == "첨부: 계약서 최종.docx"
    assert app.searcher.search("창고 열쇠")["files"]
    # 빼 두기
    app.set_exclude("백업\n*.bak.txt\n")
    app.indexer.run()
    assert app.searcher.search("창고 열쇠")["files"] == [] and app.status()["exclude"] == "백업\n*.bak.txt"
    # 내보내기
    r = app.export_search("지체상금", None, 0)
    text = Path(r["file"]).read_text(encoding="utf-8-sig")
    assert r["ok"] and "용역계약서_가상.docx" in text and text.startswith("찾은 말,지체상금")
    assert app.export_search("zzqqxx", None, 0)["ok"] is False
    # 즐겨찾기
    path = app.searcher.search("지체상금")["files"][0]["path"]
    app.store.set_fav(path, True, 1.0)
    assert [f["path"] for f in app.store.favs()] == [path] and app.searcher.search("지체상금")["files"][0]["fav"] is True
    app.store.set_fav(path, False, 2.0)
    assert app.store.favs() == []


def test_pdf_reading_is_safe_across_threads():
    """PDF 엔진은 여러 스레드에서 함께 쓰면 죽는다 → 잠금으로 한 번에 하나만. (잠금이 빠지면 이 테스트에서 프로그램이 죽는다)"""
    from concurrent.futures import ThreadPoolExecutor
    pdf = SAMPLES / "취업규칙_한빛데이터_가상.pdf"
    with ThreadPoolExecutor(8) as pool:
        out = list(pool.map(lambda _: len(read(pdf)), range(48)))
    assert out == [20] * 48


def test_summary_skips_number_only_lines(app):
    r = app.searcher.search("급여 지급일이 언제야?")
    assert r["summary"] and all("지급" in s["text"] or len(s["text"]) > 30 for s in r["summary"])
    assert not any(s["text"].startswith("5 년 17 일") for s in r["summary"])
