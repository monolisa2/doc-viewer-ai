"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { ROUTES, type TargetType } from "@/lib/convert";
import type { FileType } from "@/lib/filetype";

type Conv = {
  id: string; filename: string; sourceType: FileType; targetType: TargetType; sizeBytes: number;
  status: string; error: string | null; resultBytes: number | null; createdAt: string;
};
type Pick = { key: number; file: File; type: FileType | null; target: TargetType | null; progress: number; state: "ready" | "uploading" | "error"; error?: string };

const ACCEPT = ".pdf,.docx,.xlsx,.hwp,.hwpx";
const BUTTON: Record<string, string> = { pdf: "PDF", docx: "워드", hwp: "한글(HWP)", hwpx: "한글(HWPX)" };
const SHORT: Record<string, string> = { pdf: "PDF", docx: "워드", xlsx: "엑셀", hwp: "HWP", hwpx: "HWPX" };
const STATUS: Record<string, string> = { queued: "대기 중", processing: "변환 중", ready: "완료", failed: "실패" };

const extOf = (name: string): FileType | null => {
  const e = name.toLowerCase().split(".").pop() ?? "";
  return (["pdf", "docx", "xlsx", "hwp", "hwpx"] as const).find((t) => t === e) ?? null;
};
function formatBytes(n: number) {
  if (n < 1024 * 1024) return `${Math.max(1, Math.round(n / 1024))}KB`;
  return `${(n / 1024 / 1024).toFixed(1)}MB`;
}
const resultName = (c: Conv) => c.filename.replace(/\.[^.]+$/, "") + "." + c.targetType;

function send(file: File, target: string, onProgress: (p: number) => void) {
  return new Promise<{ ok: boolean; error?: string }>((resolve) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", "/api/conversions");
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(Math.round((e.loaded / e.total) * 100));
    xhr.onload = () => {
      let body: { error?: string } = {};
      try { body = JSON.parse(xhr.responseText); } catch {}
      resolve({ ok: xhr.status >= 200 && xhr.status < 300, error: body.error ?? `변환 요청 실패 (${xhr.status})` });
    };
    xhr.onerror = () => resolve({ ok: false, error: "연결이 끊어졌습니다." });
    const fd = new FormData();
    fd.append("file", file);
    fd.append("target", target);
    xhr.send(fd);
  });
}

let seq = 0;

export default function ConvertClient() {
  const [picks, setPicks] = useState<Pick[]>([]);
  const [convs, setConvs] = useState<Conv[] | null>(null);
  const [left, setLeft] = useState<{ remaining: number; limit: number } | null>(null);
  const [guest, setGuest] = useState(false);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    const c = await fetch("/api/conversions");
    if (!c.ok) return;
    const body = await c.json();
    setConvs(body.conversions);
    setLeft(body.usage);
    setGuest(body.guest);
  }, []);
  useEffect(() => { load(); }, [load]);

  const pending = convs?.some((c) => c.status === "queued" || c.status === "processing");
  useEffect(() => {
    if (!pending) return;
    const t = setInterval(load, 1500);
    return () => clearInterval(t);
  }, [pending, load]);

  function add(list: FileList | File[]) {
    // FileList는 input을 비우면 같이 비므로, 상태 갱신 전에 배열로 복사해 둔다.
    const files = Array.from(list);
    setPicks((p) => [
      ...p,
      ...files.map((file) => {
        const type = extOf(file.name);
        return {
          key: ++seq, file, type, target: type ? ROUTES[type][0].target : null, progress: 0,
          state: type ? ("ready" as const) : ("error" as const),
          error: type ? undefined : "PDF·워드(DOCX)·엑셀(XLSX)·한글(HWP·HWPX)만 바꿀 수 있습니다.",
        };
      }),
    ]);
  }
  const patch = (key: number, p: Partial<Pick>) => setPicks((ps) => ps.map((x) => (x.key === key ? { ...x, ...p } : x)));

  async function start() {
    setBusy(true);
    for (const p of picks.filter((x) => x.state === "ready" && x.target)) {
      patch(p.key, { state: "uploading", progress: 0 });
      const r = await send(p.file, p.target!, (progress) => patch(p.key, { progress }));
      if (r.ok) setPicks((ps) => ps.filter((x) => x.key !== p.key));
      else patch(p.key, { state: "error", error: r.error });
      load();
    }
    setBusy(false);
  }

  async function remove(c: Conv) {
    await fetch(`/api/conversions/${c.id}`, { method: "DELETE" });
    load();
  }

  const readyCount = picks.filter((p) => p.state === "ready").length;

  return (
    <main className="container convert">
      <div className="page-head">
        <div>
          <h1>워드·PDF·한글 파일 바꾸기</h1>
          <p className="muted convert-sub">회원가입이나 로그인 없이 바로 쓸 수 있어요.</p>
        </div>
        {left && <span className="muted" data-testid="conv-usage">오늘 {left.remaining}건 더 바꿀 수 있어요</span>}
      </div>

      <ol className="steps" aria-label="사용 방법">
        <li><b>1</b><span>아래 상자에 파일을 끌어다 놓거나, 상자를 눌러 파일을 고릅니다.</span></li>
        <li><b>2</b><span>파일마다 어떤 형식으로 바꿀지 고르고 <em>변환하기</em>를 누릅니다.</span></li>
        <li><b>3</b><span>몇 초 뒤 아래 목록에 나오는 <em>내려받기</em>를 누르면 끝.</span></li>
      </ol>

      <div
        className={`dropzone${over ? " over" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files); }}
        onClick={() => inputRef.current?.click()}
        onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); inputRef.current?.click(); } }}
        role="button" tabIndex={0}
      >
        <div className="dropzone-icon" aria-hidden>⇄</div>
        <strong>여기에 파일을 끌어다 놓거나, 눌러서 고르세요</strong>
        <div className="muted">워드·한글·PDF·엑셀 파일 · 한 파일 50MB까지 · 여러 개를 한 번에 올려도 돼요</div>
        <input ref={inputRef} type="file" accept={ACCEPT} multiple hidden data-testid="convert-input"
          onChange={(e) => { if (e.target.files) add(e.target.files); e.target.value = ""; }} />
      </div>

      {!!picks.length && (
        <section className="card picks" data-testid="picks">
          {picks.map((p) => (
            <div key={p.key} className={`pick-row ${p.state}`} data-testid="pick-row">
              <div className="pick-file">
                {p.type && <span className={`badge type-${p.type}`}>{SHORT[p.type]}</span>}
                <span className="pick-name">{p.file.name}</span>
                <span className="muted">{formatBytes(p.file.size)}</span>
              </div>
              {p.type && p.state !== "error" ? (
                <div className="pick-target">
                  <span className="muted">→</span>
                  <div className="seg" role="radiogroup" aria-label={`${p.file.name} 바꿀 형식`}>
                    {ROUTES[p.type].map((r) => (
                      <button key={r.target} type="button" role="radio" aria-checked={p.target === r.target}
                        className={p.target === r.target ? "on" : ""} disabled={p.state === "uploading"}
                        onClick={() => patch(p.key, { target: r.target })} data-testid={`target-${r.target}`}>
                        {BUTTON[r.target]}
                      </button>
                    ))}
                  </div>
                </div>
              ) : <span className="error pick-err">{p.error}</span>}
              {p.state === "uploading" ? (
                <div className="progress pick-progress"><div style={{ width: `${p.progress}%` }} /></div>
              ) : (
                <button className="icon-btn" aria-label="빼기" onClick={() => setPicks((ps) => ps.filter((x) => x.key !== p.key))}>✕</button>
              )}
              {p.type && p.state === "ready" && ROUTES[p.type].find((r) => r.target === p.target)?.note && (
                <div className="pick-note">ⓘ {ROUTES[p.type].find((r) => r.target === p.target)!.note}</div>
              )}
            </div>
          ))}
          <div className="picks-foot">
            <button className="btn-primary btn-large" disabled={busy || !readyCount} onClick={start} data-testid="convert-start">
              {busy ? "보내는 중…" : `${readyCount}개 변환하기`}
            </button>
          </div>
        </section>
      )}

      <section className="card guide" data-testid="convert-guide">
        <h2>이렇게 바꿀 수 있어요</h2>
        <ul>
          <li><span className="badge type-docx">워드</span> → PDF, 한글</li>
          <li><span className="badge type-hwp">한글</span> → PDF, 워드</li>
          <li><span className="badge type-pdf">PDF</span> → 워드, 한글</li>
          <li><span className="badge type-xlsx">엑셀</span> → PDF</li>
        </ul>
        <p className="muted">
          한글 파일은 두 가지가 있어요. <b>HWP</b>는 흔히 쓰는 한글 파일이고, <b>HWPX</b>는 한글 2014부터 쓰는 새 형식입니다.
          어느 쪽인지 잘 모르겠으면 <b>HWP</b>를 고르세요. HWP와 HWPX끼리도 서로 바꿀 수 있습니다.
        </p>
        <p className="muted">
          PDF를 워드·한글로 바꾸거나 워드↔한글로 바꾸면, 모양은 원본과 비슷하지만 글이 상자 단위로 나뉘어 고치기는 불편할 수 있어요.
          스캔한 PDF(사진처럼 찍힌 문서)는 글자를 읽지 못해 그림으로만 옮겨집니다.
        </p>
      </section>

      <h2 className="section-title">최근 변환</h2>
      <p className="muted" style={{ marginTop: -6 }}>변환한 파일은 24시간 동안 내려받을 수 있고, 그 뒤 자동으로 지워집니다.{guest && " 로그인하지 않았으므로 기록은 이 브라우저에서만 보입니다."}</p>
      {convs === null ? (
        <div className="skeleton" style={{ height: 64 }} />
      ) : convs.length === 0 ? (
        <p className="muted">아직 변환한 파일이 없습니다.</p>
      ) : (
        <div className="conv-results" data-testid="conv-results">
          {convs.map((c) => (
            <div key={c.id} className="card conv-row" data-testid="conv-row" data-status={c.status}>
              <div className="conv-main">
                <div className="conv-types">
                  <span className={`badge type-${c.sourceType}`}>{SHORT[c.sourceType]}</span>
                  <span aria-hidden>→</span>
                  <span className={`badge type-${c.targetType}`}>{SHORT[c.targetType]}</span>
                </div>
                <div className="conv-name">{c.status === "ready" ? resultName(c) : c.filename}</div>
                <div className="muted conv-meta">
                  {c.status === "ready" && c.resultBytes ? `${formatBytes(c.resultBytes)} · ` : ""}
                  {new Date(c.createdAt).toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false })}
                </div>
                {c.status === "failed" && <div className="error conv-err">{c.error}</div>}
              </div>
              <div className="conv-actions-r">
                {c.status === "ready" ? (
                  <a className="btn btn-primary" href={`/api/conversions/${c.id}/file`} download={resultName(c)} data-testid="conv-download">내려받기</a>
                ) : c.status === "failed" ? (
                  <span className="badge failed">실패</span>
                ) : (
                  <span className="stage"><span className="spinner" aria-hidden /> {STATUS[c.status]}</span>
                )}
                <button className="icon-btn danger" aria-label="기록 지우기" onClick={() => remove(c)}>🗑</button>
              </div>
            </div>
          ))}
        </div>
      )}
    </main>
  );
}
