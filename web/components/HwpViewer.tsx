"use client";
// 한글(HWP·HWPX) 읽기 전용 뷰어. rhwp(@rhwp/core, WASM)로 쪽을 SVG로 그린다.
// 문서는 브라우저 안에서만 처리되고 외부로 나가지 않는다.
// 쪽 썸네일, 문서 안 찾기(강조), 폭 맞춤·확대·축소를 지원한다.
import { useEffect, useRef, useState } from "react";
import {
  FindBox, HighlightLayer, usePageKeys, useScrollActiveThumb, useVisibleOnce, type FindMatch,
} from "./viewer/common";

type RhwpDoc = {
  pageCount(): number; renderPageSvg(i: number): string; free(): void;
  getPageInfo(i: number): string;
  searchAllText(q: string, caseSensitive: boolean, includeCells: boolean): string;
  getSelectionRects(sec: number, sp: number, sc: number, ep: number, ec: number): string;
  getSelectionRectsInCell(sec: number, pp: number, ctrl: number, cell: number, scp: number, sc: number, ecp: number, ec: number): string;
};
type Hit = { sec: number; para: number; charOffset: number; length: number; cellContext?: { parentPara: number; ctrlIdx: number; cellIdx: number; cellPara: number } };
type Rect = { pageIndex: number; x: number; y: number; width: number; height: number };

/** rhwp 가 만든 SVG에서 스크립트·이벤트 속성을 없앤다(신뢰할 수 없는 입력). */
const cleanSvg = (svg: string) =>
  svg.replace(/<script[\s\S]*?<\/script>/gi, "").replace(/\son[a-z]+\s*=\s*("[^"]*"|'[^']*')/gi, "");

function HwpThumb({ doc, n, active, onClick }: { doc: RhwpDoc; n: number; active: boolean; onClick: () => void }) {
  const [ref, visible] = useVisibleOnce<HTMLButtonElement>();
  const [src, setSrc] = useState<string | null>(null);
  useEffect(() => {
    if (!visible || src) return;
    try {
      // <img> 로 그리는 SVG 는 스크립트가 돌지 않는다.
      setSrc("data:image/svg+xml;charset=utf-8," + encodeURIComponent(cleanSvg(doc.renderPageSvg(n - 1))));
    } catch {}
  }, [visible, doc, n, src]);
  return (
    <button ref={ref} className={`thumb${active ? " active" : ""}`} onClick={onClick} data-thumb={n} data-testid="thumb"
      aria-label={`${n}쪽`} aria-current={active ? "page" : undefined}>
      {src ? <img src={src} alt="" /> : <div className="thumb-blank" />}
      <span>{n}</span>
    </button>
  );
}



let ready: Promise<typeof import("@rhwp/core")> | null = null;
function loadRhwp() {
  ready ??= (async () => {
    let ctx: CanvasRenderingContext2D | null = null;
    let last = "";
    // rhwp 가 줄바꿈 계산에 쓰는 글자 폭 측정 함수(초기화 전에 등록해야 한다)
    (globalThis as unknown as { measureTextWidth: (f: string, t: string) => number }).measureTextWidth = (font, text) => {
      ctx ??= document.createElement("canvas").getContext("2d");
      if (font !== last) { ctx!.font = font; last = font; }
      return ctx!.measureText(text).width;
    };
    const mod = await import("@rhwp/core");
    await mod.default({ module_or_path: "/vendor/rhwp_bg.wasm" });
    return mod;
  })();
  return ready;
}

export default function HwpViewer({ url, initialPage = 1, downloadUrl }: { url: string; initialPage?: number; downloadUrl?: string }) {
  const [doc, setDoc] = useState<RhwpDoc | null>(null);
  const [page, setPage] = useState(initialPage);
  const [error, setError] = useState<string | null>(null);
  const [zoom, setZoom] = useState<number | "fit">("fit");
  const [shownScale, setShownScale] = useState(1);
  const [boxWidth, setBoxWidth] = useState(0);
  const [showThumbs, setShowThumbs] = useState(true);
  const [matches, setMatches] = useState<FindMatch[] | null>(null);
  const [matchIdx, setMatchIdx] = useState(0);
  const [rendered, setRendered] = useState(0);
  const holder = useRef<HTMLDivElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setPage(initialPage);
  }, [initialPage]);

  useEffect(() => {
    let cancelled = false;
    let d: RhwpDoc | null = null;
    (async () => {
      try {
        const [mod, res] = await Promise.all([loadRhwp(), fetch(url, { credentials: "same-origin" })]);
        if (!res.ok) throw new Error(String(res.status));
        const bytes = new Uint8Array(await res.arrayBuffer());
        d = new mod.HwpDocument(bytes) as unknown as RhwpDoc;
        if (cancelled) return void d.free();
        setDoc(d);
      } catch {
        if (!cancelled) setError("한글 문서를 화면에 그릴 수 없습니다. 원본을 내려받아 확인하세요.");
      }
    })();
    return () => {
      cancelled = true;
      d?.free();
    };
  }, [url]);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setBoxWidth(el.clientWidth));
    ro.observe(el);
    setBoxWidth(el.clientWidth);
    return () => ro.disconnect();
  }, [doc, error]);

  const total = doc?.pageCount() ?? 0;
  const current = total ? Math.min(Math.max(1, page), total) : 1;

  useEffect(() => {
    if (!doc || !holder.current) return;
    try {
      holder.current.innerHTML = cleanSvg(doc.renderPageSvg(current - 1));
      setRendered((r) => r + 1);
    } catch {
      setError("이 쪽을 그리지 못했습니다.");
    }
  }, [doc, current]);

  // 확대 비율에 맞춰 SVG 크기를 정한다(폭 맞춤이면 보이는 폭에 맞춘다).
  useEffect(() => {
    const svg = holder.current?.querySelector("svg");
    if (!svg || (zoom === "fit" && !boxWidth)) return;
    const w = Number(svg.getAttribute("width")) || 794;
    const scale = zoom === "fit" ? Math.max(0.2, (boxWidth - 24) / w) : zoom;
    setShownScale(scale);
    svg.style.width = `${w * scale}px`;
    svg.style.height = "auto";
  }, [zoom, boxWidth, rendered]);

  function find(q: string) {
    const query = q.trim();
    if (!doc || !query) return clearFind();
    const found: FindMatch[] = [];
    try {
      const hits: Hit[] = JSON.parse(doc.searchAllText(query, false, true));
      const sizes = new Map<number, { width: number; height: number }>();
      const sizeOf = (i: number) => {
        if (!sizes.has(i)) sizes.set(i, JSON.parse(doc.getPageInfo(i)));
        return sizes.get(i)!;
      };
      for (const h of hits) {
        const c = h.cellContext;
        const rects: Rect[] = JSON.parse(c
          ? doc.getSelectionRectsInCell(h.sec, c.parentPara, c.ctrlIdx, c.cellIdx, c.cellPara, h.charOffset, c.cellPara, h.charOffset + h.length)
          : doc.getSelectionRects(h.sec, h.para, h.charOffset, h.para, h.charOffset + h.length));
        if (!rects.length) continue;
        const pi = rects[0].pageIndex;
        const size = sizeOf(pi);
        found.push({
          page: pi + 1,
          rects: rects.filter((r) => r.pageIndex === pi).map((r) => ({
            x: r.x / size.width, y: r.y / size.height, w: r.width / size.width, h: r.height / size.height,
          })),
        });
      }
    } catch {
      // 찾기에 실패해도 보기는 그대로 둔다.
    }
    found.sort((a, b) => a.page - b.page || a.rects[0].y - b.rects[0].y || a.rects[0].x - b.rects[0].x);
    setMatches(found);
    const first = Math.max(0, found.findIndex((m) => m.page >= current));
    setMatchIdx(first);
    if (found.length) setPage(found[first].page);
  }

  function clearFind() {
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
        <input aria-label="쪽 번호" type="number" min={1} max={total || 1} value={current} style={{ width: 64 }}
          onChange={(e) => setPage(Number(e.target.value) || 1)} />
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
        <FindBox onSearch={find} count={matches ? matches.length : null} index={matchIdx} busy={false} onMove={moveMatch} onClear={clearFind} />
        {downloadUrl && <a className="btn tb-right" href={downloadUrl} title="화면은 읽기 전용(rhwp)입니다">원본 다운로드</a>}
      </div>
      {error ? <p className="error" style={{ padding: 16 }}>{error}</p> : (
        <div className="viewer-body">
          {showThumbs && doc && (
            <div className="thumbs" ref={thumbsRef} data-testid="thumbs">
              {Array.from({ length: total }, (_, i) => (
                <HwpThumb key={i + 1} doc={doc} n={i + 1} active={i + 1 === current} onClick={() => setPage(i + 1)} />
              ))}
            </div>
          )}
          <div className="viewer-scroll" ref={scrollRef}>
            <div className="viewer-page zoomable" data-testid="hwp-page" data-page={current}>
              <div className="page-wrap">
                <div ref={holder} style={{ minHeight: 200, minWidth: 200 }} />
                {!!pageMatches.length && <HighlightLayer matches={pageMatches} current={currentMatch} />}
              </div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
