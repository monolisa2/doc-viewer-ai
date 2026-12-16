"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import ChatPanel from "@/components/ChatPanel";

type Conv = { id: string; title: string; createdAt: string };
type Doc = { id: string; filename: string; status: string; searchable: boolean | null };

export default function ChatClient() {
  const [convs, setConvs] = useState<Conv[] | null>(null);
  const [docs, setDocs] = useState<Doc[]>([]);
  const [current, setCurrent] = useState<string | null>(null); // 불러올 대화(바뀌면 대화창을 새로 연다)
  const [active, setActive] = useState<string | null>(null); // 목록에서 강조할 대화(새 대화가 저장되면 바뀐다)
  const [selected, setSelected] = useState<string[]>([]);
  const [key, setKey] = useState(0);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [error, setError] = useState<string | null>(null);
  // 좁은 화면에서는 대화 목록·문서 선택을 접어 두고 하나씩 펼친다(넓은 화면에서는 항상 보임).
  const [panel, setPanel] = useState<"convs" | "docs" | null>(null);
  const togglePanel = (p: "convs" | "docs") => setPanel((cur) => (cur === p ? null : p));

  const loadConvs = () => fetch("/api/conversations").then(async (r) => r.ok && setConvs((await r.json()).conversations));
  useEffect(() => {
    loadConvs();
    fetch("/api/documents").then(async (r) => r.ok && setDocs((await r.json()).documents));
  }, []);

  const usable = docs.filter((d) => d.status === "ready" && d.searchable !== false);

  function startNew() {
    setCurrent(null);
    setActive(null);
    setKey((k) => k + 1);
    setPanel(null);
  }

  async function rename(c: Conv) {
    const title = draft.trim();
    setEditing(null);
    if (!title || title === c.title) return;
    const r = await fetch(`/api/conversations/${c.id}`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title }),
    });
    if (!r.ok) setError((await r.json().catch(() => ({}))).error ?? "이름을 바꾸지 못했습니다.");
    else setConvs((cs) => cs?.map((x) => (x.id === c.id ? { ...x, title } : x)) ?? null);
  }

  async function remove(c: Conv) {
    if (!confirm(`"${c.title}" 대화를 삭제할까요? 질문과 답이 모두 지워집니다.`)) return;
    const r = await fetch(`/api/conversations/${c.id}`, { method: "DELETE" });
    if (!r.ok && r.status !== 404) return setError("대화를 삭제하지 못했습니다.");
    setConvs((cs) => cs?.filter((x) => x.id !== c.id) ?? null);
    if (active === c.id) startNew();
  }

  return (
    <div className="chat-layout">
      <aside className="card chat-side">
        <div className="chat-side-bar">
          <button className="btn-primary new-conv" onClick={startNew}>＋ 새 대화</button>
          <button className={`side-toggle${panel === "convs" ? " on" : ""}`} aria-expanded={panel === "convs"}
            data-testid="toggle-convs" onClick={() => togglePanel("convs")}>
            지난 대화{convs ? ` ${convs.length}` : ""} <span aria-hidden>{panel === "convs" ? "▴" : "▾"}</span>
          </button>
          <button className={`side-toggle${panel === "docs" ? " on" : ""}`} aria-expanded={panel === "docs"}
            data-testid="toggle-docs" onClick={() => togglePanel("docs")}>
            {selected.length ? `문서 ${selected.length}건` : "문서 전체"} <span aria-hidden>{panel === "docs" ? "▴" : "▾"}</span>
          </button>
        </div>
        {error && <p className="error" style={{ fontSize: 13 }}>{error}</p>}
        <div className={`side-section${panel === "convs" ? " open" : ""}`}>
        <h3 className="side-title">대화</h3>
        <div className="conv-list" data-testid="conv-list">
          {convs === null && <span className="muted">불러오는 중…</span>}
          {convs?.map((c) => (
            <div key={c.id} className={`conv-item${c.id === active ? " active" : ""}`} data-testid="conv-item">
              {editing === c.id ? (
                <input
                  autoFocus value={draft} maxLength={100} aria-label="대화 이름"
                  onChange={(e) => setDraft(e.target.value)}
                  onBlur={() => rename(c)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.nativeEvent.isComposing) rename(c);
                    if (e.key === "Escape") setEditing(null);
                  }}
                />
              ) : (
                <button className="conv-title" title={c.title} onClick={() => { setCurrent(c.id); setActive(c.id); setPanel(null); }}>
                  <span className="conv-name">{c.title}</span>
                  <span className="conv-date">{new Date(c.createdAt).toLocaleDateString("ko-KR")}</span>
                </button>
              )}
              <div className="conv-actions">
                <button className="icon-btn" title="이름 바꾸기" aria-label="이름 바꾸기" data-testid="conv-rename"
                  onClick={() => { setEditing(c.id); setDraft(c.title); }}>✎</button>
                <button className="icon-btn danger" title="삭제" aria-label="대화 삭제" data-testid="conv-delete"
                  onClick={() => remove(c)}>🗑</button>
              </div>
            </div>
          ))}
          {convs?.length === 0 && <span className="muted">아직 대화가 없습니다. 오른쪽(모바일은 아래) 입력란에 첫 질문을 적어 보세요.</span>}
        </div>
        </div>
        <div className={`side-section${panel === "docs" ? " open" : ""}`}>
        <h3 className="side-title">질문할 문서</h3>
        <p className="muted" style={{ margin: "0 0 6px", fontSize: 13 }}>고르지 않으면 내 문서 전체에서 찾습니다.</p>
        <div className="list">
          {usable.map((d) => (
            <label key={d.id} style={{ display: "flex", gap: 6, fontSize: 14, wordBreak: "break-all" }}>
              <input type="checkbox" checked={selected.includes(d.id)}
                onChange={(e) => setSelected((s) => (e.target.checked ? [...s, d.id] : s.filter((x) => x !== d.id)))} />
              {d.filename}
            </label>
          ))}
          {!usable.length && (
            <span className="muted" style={{ fontSize: 13 }}>
              질문할 수 있는 문서가 없습니다. <Link href="/docs">문서를 먼저 올리세요.</Link>
            </span>
          )}
        </div>
        </div>
      </aside>
      <section className="card chat-main">
        <ChatPanel
          key={`${current ?? "new"}-${key}`}
          conversationId={current}
          documentIds={selected.length ? selected : undefined}
          onConversation={(id) => {
            if (!convs?.some((c) => c.id === id)) loadConvs();
            setActive(id);
          }}
          placeholder={selected.length ? `선택한 문서 ${selected.length}건에 질문하세요`
            : docs.length && !usable.length ? "문서가 준비되면 질문할 수 있습니다" : "내 문서 전체에 질문하세요"}
        />
      </section>
    </div>
  );
}
