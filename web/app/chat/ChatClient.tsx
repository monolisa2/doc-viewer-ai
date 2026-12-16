"use client";
import { useEffect, useState } from "react";
import ChatPanel from "@/components/ChatPanel";

type Conv = { id: string; title: string };
type Doc = { id: string; filename: string; status: string; searchable: boolean | null };

export default function ChatClient() {
  const [convs, setConvs] = useState<Conv[]>([]);
  const [docs, setDocs] = useState<Doc[]>([]);
  const [current, setCurrent] = useState<string | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [key, setKey] = useState(0);

  const loadConvs = () => fetch("/api/conversations").then(async (r) => r.ok && setConvs((await r.json()).conversations));
  useEffect(() => {
    loadConvs();
    fetch("/api/documents").then(async (r) => r.ok && setDocs((await r.json()).documents));
  }, []);

  const usable = docs.filter((d) => d.status === "ready" && d.searchable !== false);

  return (
    <div className="chat-layout">
      <aside className="card" style={{ alignSelf: "start" }}>
        <button className="btn-primary" style={{ width: "100%", justifyContent: "center" }}
          onClick={() => { setCurrent(null); setKey((k) => k + 1); }}>새 대화</button>
        <h3 style={{ fontSize: 14, margin: "14px 0 6px" }}>대화</h3>
        <div className="list">
          {convs.map((c) => (
            <button key={c.id} className={c.id === current ? "active" : ""} onClick={() => setCurrent(c.id)}>{c.title}</button>
          ))}
          {!convs.length && <span className="muted">아직 대화가 없습니다.</span>}
        </div>
        <h3 style={{ fontSize: 14, margin: "14px 0 6px" }}>질문할 문서</h3>
        <p className="muted" style={{ margin: "0 0 6px", fontSize: 13 }}>고르지 않으면 내 문서 전체에서 찾습니다.</p>
        <div className="list">
          {usable.map((d) => (
            <label key={d.id} style={{ display: "flex", gap: 6, fontSize: 14, wordBreak: "break-all" }}>
              <input type="checkbox" checked={selected.includes(d.id)}
                onChange={(e) => setSelected((s) => (e.target.checked ? [...s, d.id] : s.filter((x) => x !== d.id)))} />
              {d.filename}
            </label>
          ))}
        </div>
      </aside>
      <section className="card">
        <ChatPanel
          key={`${current ?? "new"}-${key}`}
          conversationId={current}
          documentIds={selected.length ? selected : undefined}
          onConversation={(id) => { if (!convs.some((c) => c.id === id)) loadConvs(); }}
          placeholder={selected.length ? `선택한 문서 ${selected.length}건에 질문하세요` : "내 문서 전체에 질문하세요"}
        />
      </section>
    </div>
  );
}
