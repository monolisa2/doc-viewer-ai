"use client";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useState } from "react";
import ChatPanel from "@/components/ChatPanel";
import RelatedDocs from "@/components/RelatedDocs";
import type { DocRow } from "@/lib/documents";

const PdfViewer = dynamic(() => import("@/components/PdfViewer"), { ssr: false });
const HwpViewer = dynamic(() => import("@/components/HwpViewer"), { ssr: false });

function formatBytes(n: number) {
  if (n < 1024 * 1024) return `${Math.max(1, Math.round(n / 1024))}KB`;
  return `${(n / 1024 / 1024).toFixed(1)}MB`;
}

export default function DocView({ initial, initialPage }: { initial: DocRow; initialPage: number }) {
  const [doc, setDoc] = useState(initial);
  const pending = doc.status === "queued" || doc.status === "processing";

  useEffect(() => {
    if (!pending) return;
    const t = setInterval(async () => {
      const r = await fetch(`/api/documents/${doc.id}`);
      if (r.ok) setDoc((await r.json()).document);
    }, 3000);
    return () => clearInterval(t);
  }, [pending, doc.id]);

  const fileUrl = (variant: "original" | "pdf", download = false) =>
    `/api/documents/${doc.id}/file?variant=${variant}${download ? "&download=1" : ""}`;

  let viewer: React.ReactNode;
  if (doc.fileType === "pdf") {
    viewer = <PdfViewer url={fileUrl("original")} initialPage={initialPage} downloadUrl={fileUrl("original", true)} />;
  } else if (doc.fileType === "hwp" || doc.fileType === "hwpx") {
    viewer = <HwpViewer url={fileUrl("original")} initialPage={initialPage} downloadUrl={fileUrl("original", true)} />;
  } else if (doc.hasPdf) {
    viewer = <PdfViewer url={fileUrl("pdf")} initialPage={initialPage} downloadUrl={fileUrl("pdf", true)} />;
  } else if (pending) {
    viewer = <p style={{ padding: 16 }} className="muted">PDF로 변환하는 중입니다…</p>;
  } else {
    viewer = <p style={{ padding: 16 }} className="error">화면용 PDF를 만들지 못했습니다. {doc.error}</p>;
  }

  return (
    <div className="viewer-layout">
      {/* 좁은 화면 전용: 뷰어가 화면을 다 차지하므로 위에 제목과 요약·질문으로 가는 길을 둔다 */}
      <div className="viewer-mtitle">
        <Link href="/docs" aria-label="내 문서로">←</Link>
        <b title={doc.filename}>{doc.filename}</b>
        <a href="#doc-info">요약·질문 ↓</a>
      </div>
      <section className="viewer-pane" aria-label="문서 뷰어">{viewer}</section>
      <aside className="side-pane" id="doc-info">
        <div className="card">
          <div style={{ marginBottom: 6 }}><Link href="/docs" className="muted">← 내 문서</Link></div>
          <h2>{doc.filename}</h2>
          <div className="muted" style={{ marginBottom: 8 }}>
            <span className={`badge type-${doc.fileType}`}>{doc.fileType.toUpperCase()}</span>{" "}
            {doc.pageCount ? `${doc.pageCount}쪽 · ` : ""}{formatBytes(doc.sizeBytes)}
            {(doc.fileType === "hwp" || doc.fileType === "hwpx") && " · 읽기 전용 보기"}
            {doc.status !== "ready" && ` · ${pending ? "처리 중" : "실패"}`}
          </div>
          {doc.status === "failed" && <p className="error">{doc.error}</p>}
          {doc.status === "ready" && doc.searchable === false && (
            <span className="badge scan" data-testid="scan-badge">스캔 문서라 검색·요약이 안 됩니다</span>
          )}
          {doc.status === "ready" && doc.searchable !== false && doc.ocrPages > 0 && (
            <p className="badge scan" data-testid="ocr-badge">
              스캔 {doc.ocrPages}쪽을 글자 인식(OCR)으로 읽었습니다. 틀린 글자가 있을 수 있으니 원문과 함께 확인하세요.
            </p>
          )}
          {doc.summary && (
            <>
              <h3 style={{ fontSize: 15, marginBottom: 4 }}>요약</h3>
              <ul className="summary-list" data-testid="summary">
                {doc.summary.split("\n").filter(Boolean).map((l, i) => <li key={i}>{l.replace(/^\s*(?:[-•*]|\d{1,2}[.)])\s+/, "")}</li>)}
              </ul>
              <div className="disclaimer">AI가 생성한 요약이며 틀릴 수 있습니다.</div>
            </>
          )}
          {!!doc.keywords?.length && (
            <div className="keywords" style={{ marginTop: 10 }}>
              {doc.keywords.map((k) => <span key={k} className="chip">#{k}</span>)}
            </div>
          )}
        </div>
        {doc.status === "ready" && doc.searchable !== false && <RelatedDocs documentId={doc.id} />}
        {doc.status === "ready" && doc.searchable !== false && (
          <div className="card">
            <h3 style={{ fontSize: 15, marginTop: 0 }}>이 문서에 질문하기</h3>
            <ChatPanel documentIds={[doc.id]} placeholder="이 문서에 대해 질문하세요" />
          </div>
        )}
      </aside>
    </div>
  );
}
