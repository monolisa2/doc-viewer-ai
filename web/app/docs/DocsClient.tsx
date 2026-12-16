"use client";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

type Doc = {
  id: string; filename: string; fileType: string; sizeBytes: number; status: string; error: string | null;
  pageCount: number | null; summary: string | null; searchable: boolean | null; ocrPages?: number; hasPdf: boolean; createdAt: string;
};
type Usage = { questions: { remaining: number; limit: number }; uploads: { remaining: number; limit: number } };
type Upload = { key: number; name: string; loaded: number; total: number; state: "uploading" | "done" | "error"; error?: string };
type Sort = "new" | "old" | "name";

const STATUS: Record<string, string> = { queued: "대기 중", processing: "처리 중", ready: "완료", failed: "실패" };
const TYPES = ["pdf", "hwp", "hwpx", "docx", "xlsx"] as const;
const ACCEPT = TYPES.map((t) => "." + t).join(",");

function formatBytes(n: number) {
  if (n < 1024) return `${n}B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)}KB`;
  return `${(n / 1024 / 1024).toFixed(1)}MB`;
}
function formatDate(s: string) {
  const d = new Date(s);
  return d.toLocaleDateString("ko-KR", { year: "numeric", month: "2-digit", day: "2-digit" }) +
    " " + d.toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit", hour12: false });
}
/** 처리 중인 문서가 지금 어느 단계인지. 워드·엑셀은 먼저 PDF로 바꾸고, 그다음 본문을 읽어 검색·요약을 만든다. */
function stageOf(d: Doc) {
  if (d.status === "queued") return "처리 순서를 기다리는 중";
  if (d.status !== "processing") return null;
  if ((d.fileType === "docx" || d.fileType === "xlsx") && !d.hasPdf) return "1/2 화면용 PDF로 바꾸는 중";
  return d.fileType === "docx" || d.fileType === "xlsx" ? "2/2 본문을 읽고 요약하는 중" : "본문을 읽고 요약하는 중";
}

/** XMLHttpRequest 로 올려야 업로드 진행률을 받을 수 있다(fetch 는 업로드 진행률을 주지 않는다). */
function sendFile(file: File, onProgress: (loaded: number, total: number) => void) {
  return new Promise<{ ok: boolean; status: number; body: { error?: string } }>((resolve) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/documents");
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded, e.total);
    xhr.onload = () => {
      let body = {};
      try { body = JSON.parse(xhr.responseText); } catch {}
      resolve({ ok: xhr.status >= 200 && xhr.status < 300, status: xhr.status, body });
    };
    xhr.onerror = () => resolve({ ok: false, status: 0, body: { error: "연결이 끊어졌습니다." } });
    const fd = new FormData();
    fd.append("file", file);
    xhr.send(fd);
  });
}

let uploadSeq = 0;

export default function DocsClient() {
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [over, setOver] = useState(false);
  const [uploads, setUploads] = useState<Upload[]>([]);
  const [query, setQuery] = useState("");
  const [type, setType] = useState<string>("all");
  const [sort, setSort] = useState<Sort>("new");
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    const [d, u] = await Promise.all([fetch("/api/documents"), fetch("/api/usage")]);
    if (d.ok) {
      const list: Doc[] = (await d.json()).documents;
      setDocs(list);
      setPicked((p) => new Set([...p].filter((id) => list.some((x) => x.id === id))));
    }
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
    const list = Array.from(files).map((f) => ({ f, key: ++uploadSeq }));
    if (!list.length) return;
    setUploads((u) => [
      ...u.filter((x) => x.state === "uploading"),
      ...list.map(({ f, key }) => ({ key, name: f.name, loaded: 0, total: f.size, state: "uploading" as const })),
    ]);
    const patch = (key: number, p: Partial<Upload>) => setUploads((u) => u.map((x) => (x.key === key ? { ...x, ...p } : x)));
    for (const { f, key } of list) {
      const res = await sendFile(f, (loaded, total) => patch(key, { loaded, total }));
      if (res.ok) patch(key, { state: "done", loaded: f.size });
      else patch(key, { state: "error", error: res.body.error ?? `업로드 실패 (${res.status})` });
      load();
    }
    // 성공한 줄은 잠시 뒤 치우고, 실패한 줄은 사용자가 볼 수 있게 남긴다.
    setTimeout(() => setUploads((u) => u.filter((x) => x.state !== "done")), 2500);
  }

  async function remove(d: Doc) {
    if (!confirm(`"${d.filename}"을(를) 삭제할까요? 원본, 변환본, 검색 데이터가 모두 지워집니다.`)) return;
    await fetch(`/api/documents/${d.id}`, { method: "DELETE" });
    load();
  }

  async function removePicked() {
    const ids = [...picked];
    if (!ids.length) return;
    if (!confirm(`선택한 문서 ${ids.length}건을 삭제할까요? 원본, 변환본, 검색 데이터가 모두 지워집니다.`)) return;
    setBusy(true);
    for (const id of ids) await fetch(`/api/documents/${id}`, { method: "DELETE" });
    setPicked(new Set());
    setBusy(false);
    load();
  }

  async function retry(d: Doc) {
    await fetch(`/api/documents/${d.id}/retry`, { method: "POST" });
    load();
  }

  const shown = useMemo(() => {
    if (!docs) return [];
    const q = query.trim().toLowerCase();
    const list = docs.filter((d) => (type === "all" || d.fileType === type) && (!q || d.filename.toLowerCase().includes(q)));
    if (sort === "name") list.sort((a, b) => a.filename.localeCompare(b.filename, "ko"));
    else if (sort === "old") list.sort((a, b) => a.createdAt.localeCompare(b.createdAt));
    else list.sort((a, b) => b.createdAt.localeCompare(a.createdAt));
    return list;
  }, [docs, query, type, sort]);

  const allShownPicked = shown.length > 0 && shown.every((d) => picked.has(d.id));
  const togglePick = (id: string) => setPicked((p) => {
    const n = new Set(p);
    if (n.has(id)) n.delete(id); else n.add(id);
    return n;
  });
  const toggleAll = () => setPicked((p) => {
    const n = new Set(p);
    if (allShownPicked) shown.forEach((d) => n.delete(d.id)); else shown.forEach((d) => n.add(d.id));
    return n;
  });

  return (
    <main className="container">
      <div className="page-head">
        <h1>내 문서</h1>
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
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); inputRef.current?.click(); } }}
        role="button" tabIndex={0}
      >
        <div className="dropzone-icon" aria-hidden>⇪</div>
        <strong>파일을 끌어다 놓거나 눌러서 선택하세요</strong>
        <div className="muted">PDF, HWP, HWPX, DOCX, XLSX · 파일당 50MB까지 · 여러 개를 한 번에 올릴 수 있습니다</div>
        <input ref={inputRef} type="file" accept={ACCEPT} multiple hidden data-testid="file-input"
          onChange={(e) => { if (e.target.files) upload(e.target.files); e.target.value = ""; }} />
      </div>

      {!!uploads.length && (
        <div className="uploads" data-testid="uploads">
          {uploads.map((u) => {
            const pct = u.total ? Math.round((u.loaded / u.total) * 100) : 0;
            return (
              <div key={u.key} className={`upload-row ${u.state}`} data-testid="upload-row" data-state={u.state}>
                <span className="upload-name">{u.name}</span>
                {u.state === "error" ? (
                  <span className="error">{u.error}</span>
                ) : (
                  <>
                    <div className="progress" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
                      <div style={{ width: `${pct}%` }} />
                    </div>
                    <span className="muted upload-pct">{u.state === "done" ? "완료" : `${pct}%`}</span>
                  </>
                )}
                {u.state === "error" && (
                  <button className="icon-btn" aria-label="닫기" onClick={() => setUploads((x) => x.filter((y) => y.key !== u.key))}>✕</button>
                )}
              </div>
            );
          })}
        </div>
      )}

      {docs === null ? (
        <div className="grid" aria-busy="true" aria-label="불러오는 중">
          {[0, 1, 2].map((i) => <div key={i} className="skeleton skel-card" />)}
        </div>
      ) : docs.length === 0 ? (uploads.length ? null :
        <div className="empty" data-testid="empty-state">
          <h2>아직 올린 문서가 없습니다</h2>
          <ol>
            <li>위 상자에 PDF·한글·워드·엑셀 파일을 끌어다 놓으세요.</li>
            <li>잠시 기다리면 요약과 핵심어가 만들어집니다. (보통 몇십 초)</li>
            <li>문서를 열어 보거나, <Link href="/chat">대화</Link>에서 여러 문서에 한꺼번에 질문하세요.</li>
          </ol>
          <p className="muted">답에는 근거가 된 쪽 번호가 붙고, 누르면 원문 그 쪽으로 바로 이동합니다.</p>
        </div>
      ) : (
        <>
          <div className="toolbar" data-testid="doc-toolbar">
            <input type="search" placeholder="파일 이름으로 찾기" value={query} onChange={(e) => setQuery(e.target.value)}
              aria-label="파일 이름으로 찾기" data-testid="doc-search" />
            <select value={type} onChange={(e) => setType(e.target.value)} aria-label="파일 형식" data-testid="doc-type">
              <option value="all">모든 형식</option>
              {TYPES.map((t) => <option key={t} value={t}>{t.toUpperCase()}</option>)}
            </select>
            <select value={sort} onChange={(e) => setSort(e.target.value as Sort)} aria-label="정렬" data-testid="doc-sort">
              <option value="new">최근 올린 순</option>
              <option value="old">오래된 순</option>
              <option value="name">이름순</option>
            </select>
            <label className="pick-all">
              <input type="checkbox" checked={allShownPicked} onChange={toggleAll} data-testid="pick-all" /> 전체 선택
            </label>
            {picked.size > 0 && (
              <button className="btn-danger" disabled={busy} onClick={removePicked} data-testid="bulk-delete">
                선택한 {picked.size}건 삭제
              </button>
            )}
          </div>
          {shown.length === 0 && <p className="muted">조건에 맞는 문서가 없습니다.</p>}
          <div className="grid">
            {shown.map((d) => {
              const stage = stageOf(d);
              return (
                <div key={d.id} className={`card doc-card${picked.has(d.id) ? " picked" : ""}`} data-testid="doc-card" data-status={d.status}>
                  <div className="doc-card-top">
                    <input type="checkbox" checked={picked.has(d.id)} onChange={() => togglePick(d.id)}
                      aria-label={`${d.filename} 선택`} data-testid="doc-pick" />
                    <span className={`badge type-${d.fileType}`}>{d.fileType.toUpperCase()}</span>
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
                  <h3 className="doc-title">
                    {d.status === "failed" ? d.filename : <Link href={`/docs/${d.id}`}>{d.filename}</Link>}
                  </h3>
                  <div className="doc-meta muted" data-testid="doc-meta">
                    {d.pageCount ? `${d.pageCount}쪽 · ` : ""}{formatBytes(d.sizeBytes)} · {formatDate(d.createdAt)}
                  </div>
                  {stage && (
                    <div className="stage" data-testid="doc-stage">
                      <span className="spinner" aria-hidden /> {stage}
                    </div>
                  )}
                  {d.status === "failed" && <p className="error" style={{ fontSize: 14 }}>{d.error}</p>}
                  {d.summary && <p className="doc-summary">{d.summary.split("\n")[0].replace(/^\s*(?:[-•*]|\d{1,2}[.)])\s+/, "")}</p>}
                  <div className="doc-actions">
                    {d.status !== "failed" && <Link className="btn" href={`/docs/${d.id}`}>열기</Link>}
                    {d.status === "failed" && <button onClick={() => retry(d)}>다시 시도</button>}
                    <button className="btn-danger" onClick={() => remove(d)}>삭제</button>
                  </div>
                </div>
              );
            })}
          </div>
        </>
      )}
    </main>
  );
}
