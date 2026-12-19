"""사람·값 찾기 테스트: 배포용 한글 문서, 엑셀 날짜 칸과 긴 표의 머리글, AI 도구의 이름 일치·조각 순서."""
import io
import os
import struct
import zipfile
from pathlib import Path

import olefile
import pytest

from docfinder import extract
from docfinder.extract import read_hwp, read_xlsx

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


# ───────── 배포용(읽기 전용) 한글 문서
def _rand(seed):
    while True:
        seed = (seed * 214013 + 2531011) & 0xFFFFFFFF
        yield (seed >> 16) & 0x7FFF


def _dist_head(seed: int, key: bytes) -> bytes:
    """규격대로 256바이트 머리를 만든다: 씨앗 4바이트 + (4+씨앗&15) 자리의 열쇠, 4번째 바이트부터 수열로 XOR."""
    data = bytearray(os.urandom(256))
    data[0:4] = struct.pack("<I", seed)
    off = 4 + (seed & 0xF)
    data[off:off + 16] = key
    rnd, k, n = _rand(seed), 0, 0
    for i in range(256):
        if n == 0:
            k = next(rnd) & 0xFF
            n = (next(rnd) & 0xF) + 1
        if i >= 4:
            data[i] ^= k
        n -= 1
    return bytes(data)


def _cfb(streams: dict[str, bytes]) -> bytes:
    """아주 작은 OLE(복합 문서) 쓰개. 경로 'FileHeader', 'ViewText/Section0' 처럼 한 단계 저장소까지.
    스트림은 4096바이트 이상으로 채워 일반 섹터에 둔다(미니 스트림 없이)."""
    SEC, END, FREE, FATS = 512, 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFD
    items = [(p, (d + b"\0" * max(0, 4096 - len(d)))) for p, d in streams.items()]
    # 디렉터리: 0 뿌리, 그다음 차례로
    entries = [{"name": "Root Entry", "type": 5, "child": -1, "right": -1, "start": END, "size": 0}]
    storages = {}
    for path, _ in items:
        parts = path.split("/")
        if len(parts) == 2 and parts[0] not in storages:
            storages[parts[0]] = len(entries)
            entries.append({"name": parts[0], "type": 1, "child": -1, "right": -1, "start": 0, "size": 0})
    data_start = 2          # 0: FAT, 1: 디렉터리(4개 = 한 섹터)
    chunks, sec = [], data_start
    for path, d in items:
        parts = path.split("/")
        n = (len(d) + SEC - 1) // SEC
        entries.append({"name": parts[-1], "type": 2, "child": -1, "right": -1, "start": sec, "size": len(d), "parent": storages.get(parts[0]) if len(parts) == 2 else 0})
        chunks.append((sec, n, d))
        sec += n
    for path in storages:
        entries[storages[path]]["parent"] = 0
    # 형제 사슬: 같은 부모의 자식들을 right 로 잇는다
    for i, e in enumerate(entries[1:], 1):
        par = entries[e["parent"]]
        if par["child"] < 0:
            par["child"] = i
        else:
            j = par["child"]
            while entries[j]["right"] >= 0:
                j = entries[j]["right"]
            entries[j]["right"] = i
    assert len(entries) <= 4 and sec <= 128
    fat = [FATS, END] + [FREE] * 126
    for s, n, _ in chunks:
        for k in range(n):
            fat[s + k] = s + k + 1 if k < n - 1 else END
    hdr = bytearray(512)
    hdr[0:8] = bytes.fromhex("D0CF11E0A1B11AE1")
    struct.pack_into("<HHHHH", hdr, 24, 0x3E, 3, 0xFFFE, 9, 6)
    struct.pack_into("<IIIIIIIII", hdr, 40, 0, 1, 1, 0, 4096, END, 0, END, 0)
    struct.pack_into("<I", hdr, 76, 0)
    for k in range(1, 109):
        struct.pack_into("<I", hdr, 76 + 4 * k, FREE)
    dirsec = bytearray()
    for e in entries:
        b = bytearray(128)
        nm = e["name"].encode("utf-16-le")
        b[0:len(nm)] = nm
        struct.pack_into("<HBB", b, 64, len(nm) + 2, e["type"], 1)
        struct.pack_into("<iii", b, 68, -1, e["right"], e["child"])
        struct.pack_into("<II", b, 116, e["start"], e["size"])
        dirsec += b
    dirsec += b"\0" * (SEC - len(dirsec))
    for k in range(len(entries), 4):    # 빈 칸
        struct.pack_into("<iii", dirsec, k * 128 + 68, -1, -1, -1)
    out = bytes(hdr) + struct.pack("<128I", *fat) + bytes(dirsec)
    for s, n, d in chunks:
        out += d + b"\0" * (n * SEC - len(d))
    return out


def _distribute(hwp: bytes) -> bytes:
    """보통 한글 문서를 배포용으로 바꾼다(첫 구역만)."""
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    ole = olefile.OleFileIO(io.BytesIO(hwp))
    fh = bytearray(ole.openstream("FileHeader").read())
    body = ole.openstream("BodyText/Section0").read()
    ole.close()
    props = struct.unpack_from("<I", fh, 36)[0] | 0x4
    struct.pack_into("<I", fh, 36, props)
    seed, key = 0x5EED1234, os.urandom(16)
    head = struct.pack("<I", 28 | (256 << 20)) + _dist_head(seed, key)
    plain = body + b"\0" * (-len(body) % 16)
    enc = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return _cfb({"FileHeader": bytes(fh), "ViewText/Section0": head + enc.update(plain) + enc.finalize()})


def test_distribution_hwp_is_read():
    src = (SAMPLES / "회의록_가상.hwp").read_bytes()
    plain = read_hwp(src)[0].text
    dist = _distribute(src)
    ole = olefile.OleFileIO(io.BytesIO(dist))
    assert ole.exists("ViewText/Section0") and not ole.exists("BodyText/Section0")
    ole.close()
    text = read_hwp(dist)[0].text
    assert "경영회의" in text and text == plain


def test_distribution_key_matches_spec():
    """열쇠 풀이가 규격(씨앗 → MSVC rand 수열 XOR → 4+(씨앗&15) 자리 16바이트)과 맞는지."""
    key = bytes(range(16))
    for seed in (0, 1, 0xFFFFFFFF, 0x12345678, 0xABCDEF0F):
        assert extract._distdoc_key(_dist_head(seed, key)) == key


def test_broken_distribution_hwp_gives_reason():
    src = (SAMPLES / "회의록_가상.hwp").read_bytes()
    ole = olefile.OleFileIO(io.BytesIO(src))
    fh = bytearray(ole.openstream("FileHeader").read())
    ole.close()
    struct.pack_into("<I", fh, 36, struct.unpack_from("<I", fh, 36)[0] | 0x4)
    bad = _cfb({"FileHeader": bytes(fh), "ViewText/Section0": b"\x01" * 300})
    with pytest.raises(extract.ReadError, match="배포용"):
        read_hwp(bad)


# ───────── 엑셀 날짜·머리글
def _xlsx(rows: list[list], styles: str, date1904=False) -> bytes:
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    rel = 'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    xml = []
    for i, r in enumerate(rows, 1):
        cells = []
        for j, v in enumerate(r):
            if v is None:
                continue
            ref = f"{chr(66 + j)}{i}"     # B 열부터(왼쪽 빈 열이 있어도 칸이 맞는지)
            if isinstance(v, tuple):      # (값, 스타일 번호)
                cells.append(f'<c r="{ref}" s="{v[1]}"><v>{v[0]}</v></c>')
            elif isinstance(v, (int, float)):
                cells.append(f'<c r="{ref}"><v>{v}</v></c>')
            else:
                cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{v}</t></is></c>')
        xml.append(f'<row r="{i}">{"".join(cells)}</row>')
    pr = '<workbookPr date1904="1"/>' if date1904 else ""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns} {rel}>{pr}<sheets><sheet name="사원명부" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="x"/></Relationships>')
        z.writestr("xl/styles.xml", f'<styleSheet {ns}>{styles}</styleSheet>')
        z.writestr("xl/worksheets/sheet1.xml", f'<worksheet {ns}><sheetData>{"".join(xml)}</sheetData></worksheet>')
    return buf.getvalue()


STYLES = ('<numFmts count="2"><numFmt numFmtId="176" formatCode="yyyy&quot;년&quot; m&quot;월&quot; d&quot;일&quot;"/>'
          '<numFmt numFmtId="177" formatCode="#,##0&quot;원&quot;"/></numFmts>'
          '<cellXfs count="5"><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="176"/><xf numFmtId="177"/><xf numFmtId="22"/></cellXfs>')


def test_xlsx_dates_and_header_per_block():
    people = [[f"사원{i:03d}", (30000 + i, 1), "개발팀", (4200000 + i, 3)] for i in range(60)]
    people[37] = ["남현석", (30448, 2), "인사팀", (5100000, 3)]
    rows = [["2026 사원명부"], ["성명", "생년월일", "부서", "월급"]] + people + [["기록", (46000.5, 4)]]
    parts = read_xlsx(_xlsx(rows, STYLES))
    text = "\n".join(p.text for p in parts)
    assert "남현석 | 1983-05-12 | 인사팀 | 5100000" in text            # 날짜 칸은 날짜로, 금액 형식은 숫자 그대로
    assert "사원000 | 1982-02-18 | 개발팀" in text
    assert "2025-12-09 12:00" in text                                   # 날짜+시각 형식
    assert len(parts) > 3 and all(p.where == "사원명부 시트" for p in parts)
    assert parts[0].text.startswith("2026 사원명부\n성명 | 생년월일 | 부서 | 월급")
    for p in parts[1:]:                                                 # 나눈 조각마다 머리글이 앞에
        assert p.text.startswith("성명 | 생년월일 | 부서 | 월급\n")
    hit = [p.text for p in parts if "남현석" in p.text][0]
    assert hit.startswith("성명 | 생년월일")


def test_xlsx_empty_cells_keep_columns_and_1904():
    rows = [["성명", "입사일", "메모", "부서"], ["가나다", (1000, 1), None, "영업팀"]]
    text = read_xlsx(_xlsx(rows, STYLES, date1904=True))[0].text
    assert text.splitlines()[1] == "가나다 | 1906-09-27 |  | 영업팀"


def test_date_code_detection():
    yes = ["yyyy-mm-dd", 'yyyy"년" m"월" d"일"', "[$-412]yyyy\\-mm\\-dd", "h:mm AM/PM", "mm/dd/yy;@", "[h]:mm:ss"]
    no = ["General", "#,##0", '#,##0"원"', "0.00%", "@", '"d"0', "0.00E+00", "[Red]#,##0"]
    assert all(extract._is_date_code(c) for c in yes), [c for c in yes if not extract._is_date_code(c)]
    assert not any(extract._is_date_code(c) for c in no), [c for c in no if extract._is_date_code(c)]


# ───────── AI 도구: 사람 이름이 든 조각 먼저, 이름이 맞는 파일은 늘 알려 주기
def test_search_tool_prefers_name_chunks_and_lists_name_files(tmp_path):
    from docfinder.server import App
    from docfinder.store import Store
    docs = tmp_path / "docs"
    docs.mkdir()
    for i in range(30):                         # 나이·정년 이야기만 있는 규정(사람 이름 없음)
        (docs / f"규정{i:02d}.txt").write_text(f"제{i}조 정년과 나이. 직원의 나이는 만 나이로 계산하며 정년은 만 60세이다. 나이 기준 {i}.", encoding="utf-8")
    (docs / "인사기록카드.txt").write_text("성 명 | 남 현 석 | 생년월일 | 1983. 05. 12.\n부 서 | 인사팀", encoding="utf-8")
    (docs / "이력서_남현석.txt").write_text("이 력 서\n경력: 가상상사 인사팀", encoding="utf-8")
    store = Store(tmp_path / "d" / "index.db")
    a = App(store, None)
    store.add_folder(str(docs))
    a.indexer.run()
    ctx = {"conv": "x", "cites": [], "outputs": [], "tools": [], "lv": {}}
    out = a.ai._call(ctx, "search_documents", {"query": "남현석 나이"})
    first = out.split("\n\n")[0]
    assert first.startswith("[1] 인사기록카드.txt") and "1983" in first          # 이름이 든 조각이 맨 앞
    assert "파일 이름에 찾는 말이 든 파일:" in out and "이력서_남현석.txt" in out.split("파일 이름에 찾는 말이 든 파일:")[1]
    assert ctx["tools"][0]["label"] == "문서에서 찾기" and ctx["tools"][0]["ok"]
    store.close()


def test_for_ai_orders_by_rare_terms():
    from docfinder.search import Hit, Searcher
    hits = [Hit(1, 1, 0.9, 0.9, 0), Hit(2, 2, 0.8, 0.8, 0), Hit(3, 3, 0.3, 0, 1), Hit(4, 4, 0.5, 0.2, 1)]
    has = {3: {"남현석", "나이"}, 4: {"남현석"}, 1: {"나이"}}
    got = [h.chunk_id for h in Searcher._for_ai(hits, has, {"남현석"}, ["남현석", "나이"], 8)]
    assert got[:2] == [3, 4] and set(got[2:]) <= {1, 2}
    assert [h.chunk_id for h in Searcher._for_ai(hits, has, set(), ["나이"], 2)] == [1, 2]


# ───────── AI 연결: 글로 적은 도구 부르기, 깨진 글자
def test_text_tool_calls_are_parsed():
    from docfinder.llm import _text_calls
    names = {"search_documents", "find_files", "read_pages"}
    c = _text_calls('[{"name": "search_documents", "arguments": {"query": "남현석 이력서"}}]', names)
    assert c[0]["name"] == "search_documents" and c[0]["args"] == {"query": "남현석 이력서"} and len(c[0]["id"]) == 9 and c[0]["id"].isalnum()
    assert _text_calls('search_documents("남현석 나이")', names)[0]["args"] == {"query": "남현석 나이"}
    assert _text_calls("read_pages(file_id=12)", names)[0]["args"] == {"file_id": 12}
    assert _text_calls('[{"name": "delete_all", "arguments": {}}]', names) == []
    assert _text_calls("남현석은 만 43세입니다 [1].", names) == []


def test_broken_hangul_is_mended(monkeypatch):
    from docfinder import llm
    asked = []

    def fake(base, model, key, system, messages, tools, timeout, local=False):
        asked.append(bool(tools))
        if messages[-1]["role"] == "user":
            calls = [{"id": "abcdefghi", "name": "search_documents", "args": {"query": "\ufffd\ufffd도\ufffd\ufffd 연봉"}}]
            return {"text": "", "calls": calls, "assistant": {}}
        text = "\ufffd\ufffd도\ufffd\ufffd의 연봉은 9400만 원입니다 [1]." if tools else "윤도윤의 연봉은 9400만 원입니다 [1]."
        return {"text": text, "calls": [], "assistant": {"role": "assistant", "content": text, "tool_calls": []}}
    monkeypatch.setattr(llm, "_openai", fake)
    cfg = {"provider": "hub", "model": "hub", "base": "https://example.invalid/v1"}
    tools = [{"name": "search_documents", "description": "", "parameters": {}}]
    r = llm.chat(cfg, "tok", "s", [{"role": "user", "content": "윤도윤 연봉은?"}], tools)
    assert r["calls"][0]["args"]["query"] == "윤도윤 연봉"                 # 사용자 말에서 되살린다
    msgs = [{"role": "user", "content": "윤도윤 연봉은?"}, {"role": "tool", "tool_call_id": "abcdefghi", "name": "search_documents", "content": "[1] …"}]
    asked.clear()
    r = llm.chat(cfg, "tok", "s", msgs, tools)
    assert r["text"].startswith("윤도윤의 연봉") and asked == [True, False]   # 깨진 답은 도구 없이 다시 묻는다
