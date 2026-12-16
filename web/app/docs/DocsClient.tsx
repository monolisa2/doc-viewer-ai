"use client";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

type Doc = {
  id: string; filename: string; fileType: string; sizeBytes: number; status: string; error: string | null;
  summary: string | null; searchable: boolean | null; ocrPages?: number; createdAt: string;
};
type Usage = { questions: { remaining: number; limit: number }; uploads: { remaining: number; limit: number } };

const STATUS: Record<string, string> = { queued: "대기 중", processing: "처리 중", ready: "완료", failed: "실패" };
const ACCEPT = ".pdf,.hwp,.hwpx,.docx,.xlsx";

export default function DocsClient() {
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [over, setOver] = useState(false);
  const [messages, setMessages] = useState<string[]>([]);
  const inputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    const [d, u] = await Promise.all([fetch("/api/documents"), fetch("/api/usage")]);
    if (d.ok) setDocs((await d.json()).documents);
    if (u.ok) setUsage(await u.json());
  }, []);

  useEffect(() => { load(); }, [load]);

  // 처리 중인 문서가 있으면 3초마다 다시 불러온다.
  const pending = docs?.some((d) => d.status === "queued" || d.status === "processing");
  useEffect(() => {
    if (!pending) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [pending, load]);

  async function upload(files: FileList | File[]) {
    const notes: string[] = [];
    for (const f of Array.from(files)) {
      const fd = new FormData();
      fd.append("file", f);
      const res = await fetch("/api/documents", { method: "POST", body: fd });
      if (!res.ok) {
        const j = await res.json().catch(() => ({}));
        notes.push(`${f.name}: ${j.error ?? `업로드 실패 (${res.status})`}`);
      }
    }
    setMessages(notes);
    load();
  }

  async function remove(d: Doc) {
    if (!confirm(`"${d.filename}"을(를) 삭제할까요? 원본, 변환본, 검색 데이터가 모두 지워집니다.`)) return;
    await fetch(`/api/documents/${d.id}`, { method: "DELETE" });
    load();
  }

  async function retry(d: Doc) {
    await fetch(`/api/documents/${d.id}/retry`, { method: "POST" });
    load();
  }

  return (
    <main className="container">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", flexWrap: "wrap", gap: 8 }}>
        <h1 style={{ margin: "4px 0 12px" }}>내 문서</h1>
        {usage && (
          <span className="muted" data-testid="usage">
            오늘 남은 업로드 {usage.uploads.remaining}/{usage.uploads.limit}건 · 질문 {usage.questions.remaining}/{usage.questions.limit}회
          </span>
        )}
      </div>
      <div
        className={`dropzone${over ? " over" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }}
        onClick={() => inputRef.current?.click()}
        role="button" tabIndex={0}
      >
        <strong>파일을 끌어다 놓거나 눌러서 선택하세요</strong>
        <div className="muted">PDF, HWP, HWPX, DOCX, XLSX · 파일당 50MB까지</div>
        <input ref={inputRef} type="file" accept={ACCEPT} multiple hidden data-testid="file-input"
          onChange={(e) => { if (e.target.files) upload(e.target.files); e.target.value = ""; }} />
      </div>
      {messages.map((m, i) => <p key={i} className="error">{m}</p>)}

      {docs === null ? <p className="muted">불러오는 중…</p> : docs.length === 0 ? (
        <p className="muted">아직 올린 문서가 없습니다.</p>
      ) : (
        <div className="grid">
          {docs.map((d) => (
            <div key={d.id} className="card" data-testid="doc-card" data-status={d.status}>
              <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
                <span className="badge">{d.fileType.toUpperCase()}</span>
                <span className={`badge ${d.status}`}>{STATUS[d.status] ?? d.status}</span>
                {d.status === "ready" && d.searchable === false && (
                  <span className="badge scan" data-testid="scan-badge">스캔 문서라 검색·요약이 안 됩니다</span>
                )}
                {d.status === "ready" && d.searchable !== false && (d.ocrPages ?? 0) > 0 && (
                  <span className="badge scan" data-testid="ocr-badge" title="그림으로 된 쪽을 글자 인식(OCR)으로 읽었습니다. 틀린 글자가 있을 수 있습니다.">
                    글자 인식(OCR)
                  </span>
                )}
              </div>
              <h3 style={{ margin: "8px 0 4px", wordBreak: "break-all" }}>
                {d.status === "failed" ? d.filename : <Link href={`/docs/${d.id}`}>{d.filename}</Link>}
              </h3>
              {d.status === "failed" && <p className="error" style={{ fontSize: 14 }}>{d.error}</p>}
              {d.summary && <p className="muted" style={{ margin: "4px 0" }}>{d.summary.split("\n")[0]}</p>}
              <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
                {d.status === "failed" && <button onClick={() => retry(d)}>다시 시도</button>}
                <button className="btn-danger" onClick={() => remove(d)}>삭제</button>
              </div>
            </div>
          ))}
        </div>
      )}
    </main>
  );
}
