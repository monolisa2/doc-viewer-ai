"use client";
// PDF.js 뷰어. 한 번에 한 쪽을 그리고, initialPage(1부터) 쪽에서 연다.
import { useEffect, useRef, useState } from "react";
import type { PDFDocumentProxy, RenderTask } from "pdfjs-dist";

export default function PdfViewer({ url, initialPage = 1, downloadUrl }: { url: string; initialPage?: number; downloadUrl?: string }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [doc, setDoc] = useState<PDFDocumentProxy | null>(null);
  const [page, setPage] = useState(initialPage);
  const [error, setError] = useState<string | null>(null);
  const [scale, setScale] = useState(1.3);

  useEffect(() => {
    setPage(initialPage);
  }, [initialPage]);

  useEffect(() => {
    let cancelled = false;
    let task: { destroy(): Promise<void> } | null = null;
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

  useEffect(() => {
    if (!doc || !canvasRef.current) return;
    let task: RenderTask | null = null;
    let cancelled = false;
    const p = Math.min(Math.max(1, page), doc.numPages);
    (async () => {
      const pg = await doc.getPage(p);
      if (cancelled) return;
      const dpr = window.devicePixelRatio || 1;
      const viewport = pg.getViewport({ scale: scale * dpr });
      const canvas = canvasRef.current!;
      canvas.width = viewport.width;
      canvas.height = viewport.height;
      canvas.style.width = `${viewport.width / dpr}px`;
      task = pg.render({ canvas, viewport });
      await task.promise.catch(() => {});
    })();
    return () => {
      cancelled = true;
      task?.cancel();
    };
  }, [doc, page, scale]);

  const total = doc?.numPages ?? 0;
  return (
    <>
      <div className="viewer-toolbar">
        <button onClick={() => setPage((p) => Math.max(1, p - 1))} disabled={page <= 1}>이전</button>
        <input
          aria-label="쪽 번호" type="number" min={1} max={total || 1} value={page} style={{ width: 70 }}
          onChange={(e) => setPage(Number(e.target.value) || 1)}
        />
        <span className="muted">/ {total || "…"}쪽</span>
        <button onClick={() => setPage((p) => Math.min(total, p + 1))} disabled={!total || page >= total}>다음</button>
        <button onClick={() => setScale((s) => Math.max(0.5, s - 0.2))}>－</button>
        <button onClick={() => setScale((s) => Math.min(3, s + 0.2))}>＋</button>
        {downloadUrl && <a className="btn" href={downloadUrl}>PDF 다운로드</a>}
      </div>
      {error ? <p className="error" style={{ padding: 16 }}>{error}</p> : (
        <div className="viewer-page" data-testid="pdf-page" data-page={page}>
          <canvas ref={canvasRef} />
        </div>
      )}
    </>
  );
}
