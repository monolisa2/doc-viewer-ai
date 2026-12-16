"use client";
// PDF.js 뷰어. 한 번에 한 쪽을 그리고, initialPage(1부터) 쪽에서 연다.
// 쪽 썸네일, 문서 안 찾기(강조), 폭 맞춤·확대·축소를 지원한다.
import { useEffect, useRef, useState } from "react";
import type { PDFDocumentProxy, RenderTask } from "pdfjs-dist";
import {
  FindBox, HighlightLayer, normalizeForFind, normalizeQuery, usePageKeys, useScrollActiveThumb, useVisibleOnce,
  type FindMatch,
} from "./viewer/common";

type TextItem = { str: string; transform: number[]; width: number; height: number };

function PdfThumb({ doc, n, active, onClick }: { doc: PDFDocumentProxy; n: number; active: boolean; onClick: () => void }) {
  const [ref, visible] = useVisibleOnce<HTMLButtonElement>();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    if (!visible) return;
    let task: RenderTask | null = null;
    let cancelled = false;
    (async () => {
      const pg = await doc.getPage(n);
      if (cancelled || !canvasRef.current) return;
      const base = pg.getViewport({ scale: 1 });
      const vp = pg.getViewport({ scale: (96 * 2) / base.width }); // 화면 96px 폭, 선명하게 2배로 그린다
      canvasRef.current.width = vp.width;
      canvasRef.current.height = vp.height;
      task = pg.render({ canvas: canvasRef.current, viewport: vp });
      await task.promise.catch(() => {});
    })();
    return () => { cancelled = true; task?.cancel(); };
  }, [visible, doc, n]);
  return (
    <button ref={ref} className={`thumb${active ? " active" : ""}`} onClick={onClick} data-thumb={n} data-testid="thumb"
      aria-label={`${n}쪽`} aria-current={active ? "page" : undefined}>
      <canvas ref={canvasRef} />
      <span>{n}</span>
    </button>
  );
}

export default function PdfViewer({ url, initialPage = 1, downloadUrl }: { url: string; initialPage?: number; downloadUrl?: string }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null);
  const [page, setPage] = useState(initialPage);
  const [error, setError] = useState<string | null>(null);
  const [zoom, setZoom] = useState<number | "fit">("fit");
  const [shownScale, setShownScale] = useState(1);
  const [boxWidth, setBoxWidth] = useState(0);
  const [showThumbs, setShowThumbs] = useState(true);
  const [matches, setMatches] = useState<FindMatch[] | null>(null);
  const [matchIdx, setMatchIdx] = useState(0);
  const [finding, setFinding] = useState(false);
  const [rendered, setRendered] = useState(0);
  const findToken = useRef(0);
  const textCache = useRef(new Map<number, TextItem[]>());

  useEffect(() => {
    setPage(initialPage);
  }, [initialPage]);

  useEffect(() => {
    let cancelled = false;
    let task: { destroy(): Promise<void> } | null = null;
    textCache.current.clear();
    (async () => {
      try {
        const pdfjs = await import("pdfjs-dist");
        pdfjs.GlobalWorkerOptions.workerSrc = "/vendor/pdf.worker.min.mjs";
        const t = pdfjs.getDocument({ url, withCredentials: true });
        task = t;
        const loaded = await t.promise;
        if (cancelled) return;
        setDoc(loaded);
      } catch {
        if (!cancelled) setError("문서를 열 수 없습니다.");
      }
    })();
    return () => {
      cancelled = true;
      task?.destroy();
    };
  }, [url]);

  // 폭 맞춤을 위해 보이는 영역의 폭을 따라간다.
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setBoxWidth(el.clientWidth));
    ro.observe(el);
    setBoxWidth(el.clientWidth);
    return () => ro.disconnect();
  }, [doc, error]);

  const total = doc?.numPages ?? 0;
  const current = total ? Math.min(Math.max(1, page), total) : page;

  useEffect(() => {
    if (!doc || !canvasRef.current || (zoom === "fit" && !boxWidth)) return;
    let task: RenderTask | null = null;
    let cancelled = false;
    (async () => {
      const pg = await doc.getPage(current);
      if (cancelled) return;
      const base = pg.getViewport({ scale: 1 });
      const scale = zoom === "fit" ? Math.max(0.2, (boxWidth - 24) / base.width) : zoom;
      setShownScale(scale);
      const dpr = window.devicePixelRatio || 1;
      const viewport = pg.getViewport({ scale: scale * dpr });
      const canvas = canvasRef.current!;
      canvas.width = viewport.width;
      canvas.height = viewport.height;
      canvas.style.width = `${viewport.width / dpr}px`;
      canvas.style.height = `${viewport.height / dpr}px`;
      task = pg.render({ canvas, viewport });
      await task.promise.catch(() => {});
      if (!cancelled) setRendered((r) => r + 1);
    })();
    return () => {
      cancelled = true;
      task?.cancel();
    };
  }, [doc, current, zoom, boxWidth]);

  async function pageText(n: number) {
    let items = textCache.current.get(n);
    if (!items) {
      const pg = await doc!.getPage(n);
      const tc = await pg.getTextContent();
      items = (tc.items as unknown[]).filter((i): i is TextItem => typeof (i as TextItem).str === "string");
      textCache.current.set(n, items);
    }
    return items;
  }

  async function find(q: string) {
    const nq = normalizeQuery(q);
    const token = ++findToken.current;
    if (!doc || !nq) return clearFind();
    setFinding(true);
    const found: FindMatch[] = [];
    for (let n = 1; n <= doc.numPages; n++) {
      const items = await pageText(n);
      if (token !== findToken.current) return;
      const { text, pos } = normalizeForFind(items.map((i) => i.str));
      if (!text.includes(nq)) continue;
      const vp = (await doc.getPage(n)).getViewport({ scale: 1 });
      for (let at = text.indexOf(nq); at >= 0; at = text.indexOf(nq, at + nq.length)) {
        // 찾은 글자들을 원래 조각별로 묶어 조각마다 사각형 하나를 만든다(조각 안 위치는 글자 수 비율로 어림).
        const byItem = new Map<number, [number, number]>();
        for (let k = at; k < at + nq.length; k++) {
          const [ii, ci] = pos[k];
          const r = byItem.get(ii);
          byItem.set(ii, r ? [Math.min(r[0], ci), Math.max(r[1], ci)] : [ci, ci]);
        }
        const rects = [...byItem].map(([ii, [c0, c1]]) => {
          const it = items[ii];
          const [, , c, d, e, f] = it.transform;
          const fh = Math.hypot(c, d) || it.height || 10;
          const len = it.str.length || 1;
          const x0 = e + (it.width * c0) / len;
          const x1 = e + (it.width * (c1 + 1)) / len;
          const [ax, ay] = vp.convertToViewportPoint(x0, f - fh * 0.25);
          const [bx, by] = vp.convertToViewportPoint(x1, f + fh * 0.9);
          return {
            x: Math.min(ax, bx) / vp.width, y: Math.min(ay, by) / vp.height,
            w: Math.abs(bx - ax) / vp.width, h: Math.abs(by - ay) / vp.height,
          };
        });
        found.push({ page: n, rects });
      }
    }
    if (token !== findToken.current) return;
    setFinding(false);
    setMatches(found);
    // 지금 쪽이나 그 뒤에서 처음 나오는 곳부터 보여 준다.
    const first = Math.max(0, found.findIndex((m) => m.page >= current));
    setMatchIdx(first);
    if (found.length) setPage(found[first].page);
  }

  function clearFind() {
    findToken.current++;
    setFinding(false);
    setMatches(null);
    setMatchIdx(0);
  }

  function moveMatch(delta: number) {
    if (!matches?.length) return;
    const i = (matchIdx + delta + matches.length) % matches.length;
    setMatchIdx(i);
    setPage(matches[i].page);
  }

  const currentMatch = matches?.[matchIdx] ?? null;
  const pageMatches = matches?.filter((m) => m.page === current) ?? [];

  // 고른 결과가 화면 밖이면 그곳으로 스크롤한다.
  useEffect(() => {
    if (!currentMatch) return;
    scrollRef.current?.querySelector(".hl.current")?.scrollIntoView({ block: "center", inline: "nearest" });
  }, [currentMatch, rendered]);

  const go = (p: number) => setPage(Math.min(Math.max(1, p), total || 1));
  usePageKeys(() => go(current - 1), () => go(current + 1));
  const thumbsRef = useScrollActiveThumb(current);

  const zoomBy = (f: number) => setZoom(Math.min(4, Math.max(0.3, Math.round(shownScale * f * 10) / 10)));

  return (
    <>
      <div className="viewer-toolbar">
        <button className={`icon-btn thumbs-toggle${showThumbs ? " on" : ""}`} onClick={() => setShowThumbs((v) => !v)}
          aria-label="쪽 목록 보기" aria-pressed={showThumbs} title="쪽 목록" data-testid="toggle-thumbs">☰</button>
        <button onClick={() => go(current - 1)} disabled={current <= 1}>이전</button>
        <input
          aria-label="쪽 번호" type="number" min={1} max={total || 1} value={current} style={{ width: 64 }}
          onChange={(e) => setPage(Number(e.target.value) || 1)}
        />
        <span className="muted">/ {total || "…"}쪽</span>
        <button onClick={() => go(current + 1)} disabled={!total || current >= total}>다음</button>
        <span className="tb-sep" />
        <button className="icon-btn" onClick={() => zoomBy(1 / 1.2)} aria-label="축소">－</button>
        <span className="muted zoom-label" data-testid="zoom-label">{Math.round(shownScale * 100)}%</span>
        <button className="icon-btn" onClick={() => zoomBy(1.2)} aria-label="확대">＋</button>
        <button className={zoom === "fit" ? "on" : ""} onClick={() => setZoom("fit")} aria-pressed={zoom === "fit"} data-testid="fit-width">
          폭 맞춤
        </button>
        <span className="tb-sep" />
        <FindBox onSearch={find} count={matches ? matches.length : null} index={matchIdx} busy={finding} onMove={moveMatch} onClear={clearFind} />
        {downloadUrl && <a className="btn tb-right" href={downloadUrl}>PDF 다운로드</a>}
      </div>
      {error ? <p className="error" style={{ padding: 16 }}>{error}</p> : (
        <div className="viewer-body">
          {showThumbs && doc && (
            <div className="thumbs" ref={thumbsRef} data-testid="thumbs">
              {Array.from({ length: total }, (_, i) => (
                <PdfThumb key={i + 1} doc={doc} n={i + 1} active={i + 1 === current} onClick={() => setPage(i + 1)} />
              ))}
            </div>
          )}
          <div className="viewer-scroll" ref={scrollRef}>
            <div className="viewer-page zoomable" data-testid="pdf-page" data-page={current}>
              <div className="page-wrap">
                <canvas ref={canvasRef} />
                {!!pageMatches.length && <HighlightLayer matches={pageMatches} current={currentMatch} />}
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
