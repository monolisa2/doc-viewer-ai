"""규모 시험: 가짜 문서 N개를 만들어 읽는 속도·찾는 속도·메모리를 잰다.
  python tools/bench.py --docs 10000              # 글자 읽기·낱말 찾기만
  python tools/bench.py --docs 1000 --model model # 뜻 분석 속도까지
  python tools/bench.py --docs 10000 --fake-vectors --model model   # 벡터가 다 붙었다고 치고 찾는 속도·메모리
"""
from __future__ import annotations

import argparse
import io
import os
import random
import resource
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np  # noqa: E402

from docfinder.indexer import Indexer  # noqa: E402
from docfinder.search import Searcher  # noqa: E402
from docfinder.store import Store  # noqa: E402

W1 = "계약 예산 회의 보고 일정 검수 납품 인사 휴가 급여 매출 고객 프로젝트 개발 디자인 영업 구매 견적 품의 결재 출장 교육 보안 감사 정산 세금 계산서 발주 재고 물류".split()
W2 = "기간 금액 담당자 승인 변경 연장 지연 완료 예정 검토 요청 확인 제출 수정 반려 협의 조정 확대 축소 신규 기존 분기 상반기 하반기 월간 주간".split()
END = "합니다. 하였습니다. 예정입니다. 바랍니다. 됩니다. 확인했습니다. 논의했습니다. 정했습니다.".split()


def sentence(r: random.Random) -> str:
    n = r.randint(6, 14)
    return " ".join(r.choice(W1 if i % 2 else W2) + r.choice(["", "은", "를", "의", "에서", f" {r.randint(1, 9999)}"]) for i in range(n)) + " " + r.choice(END)


def text(r: random.Random) -> str:
    return "\n\n".join(" ".join(sentence(r) for _ in range(r.randint(3, 7))) for _ in range(r.randint(2, 14)))


def docx(body: str) -> bytes:
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/></Types>')
        paras = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in body.split("\n\n"))
        z.writestr("word/document.xml", f'<?xml version="1.0"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>{paras}</w:body></w:document>')
    return b.getvalue()


def make(root: Path, n: int):
    r = random.Random(7)
    for i in range(n):
        d = root / f"부서{i % 40:02d}" / f"{2020 + i % 7}년"
        d.mkdir(parents=True, exist_ok=True)
        body = text(r)
        name = f"{r.choice(W1)} {r.choice(W2)} {i:06d}"
        k = i % 10
        if k < 6:
            (d / f"{name}.txt").write_text(body, encoding="utf-8")
        elif k < 8:
            (d / f"{name}.html").write_text("<html><body>" + "".join(f"<p>{p}</p>" for p in body.split("\n\n")) + "</body></html>", encoding="utf-8")
        else:
            (d / f"{name}.docx").write_bytes(docx(body))


def rss_mb() -> float:
    v = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return v / (1024 * 1024 if sys.platform == "darwin" else 1024)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--docs", type=int, default=5000)
    ap.add_argument("--model")
    ap.add_argument("--fake-vectors", action="store_true", help="뜻 분석을 건너뛰고 아무 벡터나 붙인다(찾는 속도·메모리만 볼 때)")
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="moa-bench-"))
    try:
        t = time.time()
        make(tmp / "docs", a.docs)
        print(f"가짜 문서 {a.docs:,}개 만들기 {time.time() - t:.1f}초")
        emb = None
        if a.model:
            from docfinder.embed import Embedder
            emb = Embedder(Path(a.model))
        store = Store(tmp / "index.db")
        store.add_folder(str(tmp / "docs"))
        ix = Indexer(store, None if a.fake_vectors else emb)
        t = time.time()
        orig = ix.embed_pending
        marks = {}
        ix.embed_pending = lambda: (marks.setdefault("read", time.time()), orig())[1]
        ix.run()
        read_s = marks["read"] - t
        st = store.stats()
        print(f"1단계(글자 읽기): {read_s:.1f}초 → 1초에 문서 {a.docs / read_s:,.0f}개  (조각 {st['chunks']:,}개, 문서당 {st['chunks'] / a.docs:.1f}개)")
        if emb and not a.fake_vectors:
            es = time.time() - marks["read"]
            print(f"2단계(뜻 분석): {es:.1f}초 → 1초에 조각 {st['chunks'] / es:,.1f}개, 문서 {a.docs / es:,.1f}개")
        if a.fake_vectors:
            rng = np.random.default_rng(1)
            t = time.time()
            while True:
                rows = store.pending_embs(5000)
                if not rows:
                    break
                v = rng.standard_normal((len(rows), 384)).astype(np.float32)
                v /= np.linalg.norm(v, axis=1, keepdims=True)
                store.set_embs([(r["id"], x.astype(np.float16).tobytes()) for r, x in zip(rows, v)])
            print(f"(아무 벡터 붙이기 {time.time() - t:.1f}초)")
        t = time.time()
        ix.run()
        print(f"바뀐 것 없이 다시 훑기: {time.time() - t:.1f}초")
        print(f"색인 파일 크기: {(tmp / 'index.db').stat().st_size / 1e6:,.0f}MB")
        se = Searcher(store, emb)
        qs = ["계약 기간 연장", "3분기 매출 예산", "출장 정산 언제까지", "보안 감사 일정 변경", "신규 고객 견적"]
        t = time.time()
        se.search(qs[0])
        print(f"첫 찾기(벡터를 메모리에 올림): {time.time() - t:.2f}초")
        ts = []
        for q in qs * 3:
            t = time.time()
            r = se.search(q)
            ts.append(time.time() - t)
        print(f"찾기: 평균 {sum(ts) / len(ts) * 1000:.0f}ms, 가장 느린 것 {max(ts) * 1000:.0f}ms (결과 {len(r['files'])}개)")
        print(f"메모리 최대 사용: {rss_mb():,.0f}MB")
        store.close()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
