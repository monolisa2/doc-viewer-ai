"use client";
// 한글(HWP·HWPX) 읽기 전용 뷰어. rhwp(@rhwp/core, WASM)로 쪽을 SVG로 그린다.
// 문서는 브라우저 안에서만 처리되고 외부로 나가지 않는다.
import { useEffect, useRef, useState } from "react";

type RhwpDoc = { pageCount(): number; renderPageSvg(i: number): string; free(): void };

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
  const holder = useRef<HTMLDivElement>(null);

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

  const total = doc?.pageCount() ?? 0;
  const current = total ? Math.min(Math.max(1, page), total) : 1;

  useEffect(() => {
    if (!doc || !holder.current) return;
    try {
      // rhwp 가 만든 SVG를 그대로 넣는다. 스크립트·이벤트 속성은 제거한다(신뢰할 수 없는 입력).
      const svg = doc.renderPageSvg(current - 1)
        .replace(/<script[\s\S]*?<\/script>/gi, "")
        .replace(/\son[a-z]+\s*=\s*("[^"]*"|'[^']*')/gi, "");
      holder.current.innerHTML = svg;
    } catch {
      setError("이 쪽을 그리지 못했습니다.");
    }
  }, [doc, current]);

  return (
    <>
      <div className="viewer-toolbar">
        <button onClick={() => setPage(Math.max(1, current - 1))} disabled={current <= 1}>이전</button>
        <input aria-label="쪽 번호" type="number" min={1} max={total || 1} value={current} style={{ width: 70 }}
          onChange={(e) => setPage(Number(e.target.value) || 1)} />
        <span className="muted">/ {total || "…"}쪽</span>
        <button onClick={() => setPage(Math.min(total, current + 1))} disabled={!total || current >= total}>다음</button>
        {downloadUrl && <a className="btn" href={downloadUrl}>원본 다운로드</a>}
        <span className="muted" style={{ fontSize: 12 }}>읽기 전용 · rhwp</span>
      </div>
      {error ? <p className="error" style={{ padding: 16 }}>{error}</p> : (
        <div className="viewer-page" data-testid="hwp-page" data-page={current} ref={holder} style={{ minHeight: 200, minWidth: 200 }} />
      )}
    </>
  );
}
