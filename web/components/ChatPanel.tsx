"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";

export type Citation = {
  n: number; documentId?: string; filename?: string; fileType?: string;
  page?: number | null; locator?: string | null; snippet?: string; deleted?: boolean;
};
type Msg = { role: "user" | "assistant"; content: string; citations?: Citation[]; pending?: boolean; error?: boolean };

export const DISCLAIMER = "AI가 생성한 답변이며 틀릴 수 있습니다. 출처를 확인하세요";

function citationHref(c: Citation) {
  if (!c.documentId) return "#";
  return c.page ? `/docs/${c.documentId}?page=${c.page}` : `/docs/${c.documentId}`;
}
function citationLabel(c: Citation) {
  if (c.deleted) return `[${c.n}] 삭제된 문서`;
  const where = c.page ? `${c.page}쪽` : c.locator ?? "";
  return `[${c.n}] ${c.filename}${where ? " · " + where : ""}`;
}

export default function ChatPanel({
  documentIds, conversationId: initialConv, onConversation, placeholder,
}: {
  documentIds?: string[]; conversationId?: string | null; onConversation?: (id: string) => void; placeholder?: string;
}) {
  const [conversationId, setConversationId] = useState<string | null>(initialConv ?? null);
  const [messages, setMessages] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);

  // 다른 대화를 고르면 그 대화의 메시지를 불러온다.
  useEffect(() => {
    setConversationId(initialConv ?? null);
    if (!initialConv) return setMessages([]);
    fetch(`/api/conversations/${initialConv}`).then(async (r) => {
      if (!r.ok) return;
      const j = await r.json();
      setMessages(j.messages.map((m: Msg) => ({ role: m.role, content: m.content, citations: m.citations })));
    });
  }, [initialConv]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end" });
  }, [messages]);

  async function ask(e: React.FormEvent) {
    e.preventDefault();
    const question = input.trim();
    if (!question || busy) return;
    setInput("");
    setBusy(true);
    setMessages((m) => [...m, { role: "user", content: question }, { role: "assistant", content: "", pending: true }]);
    const patchLast = (f: (m: Msg) => Msg) => setMessages((ms) => [...ms.slice(0, -1), f(ms[ms.length - 1])]);
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ conversationId, question, documentIds }),
      });
      if (!res.ok || !res.body) {
        const j = await res.json().catch(() => ({}));
        patchLast((m) => ({ ...m, pending: false, error: true, content: j.error ?? "요청이 실패했습니다." }));
        return;
      }
      const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += value;
        let idx;
        while ((idx = buf.indexOf("\n\n")) >= 0) {
          const raw = buf.slice(0, idx);
          buf = buf.slice(idx + 2);
          const event = /^event: (.*)$/m.exec(raw)?.[1];
          const data = JSON.parse(/^data: (.*)$/m.exec(raw)?.[1] ?? "null");
          if (event === "meta" && data?.conversationId) {
            setConversationId(data.conversationId);
            onConversation?.(data.conversationId);
          } else if (event === "token") patchLast((m) => ({ ...m, content: m.content + data.t }));
          else if (event === "citations") patchLast((m) => ({ ...m, citations: data.citations }));
          else if (event === "error") patchLast((m) => ({ ...m, error: true, content: data.error }));
        }
      }
      patchLast((m) => ({ ...m, pending: false }));
    } catch {
      patchLast((m) => ({ ...m, pending: false, error: true, content: "연결이 끊어졌습니다." }));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="chat">
      {messages.map((m, i) => (
        <div key={i} className={`msg ${m.role}`} data-testid={`msg-${m.role}`}>
          {m.error ? <span className="error">{m.content}</span> : m.content || (m.pending ? "답을 찾는 중…" : "")}
          {m.role === "assistant" && !m.pending && !m.error && (
            <>
              {!!m.citations?.length && (
                <div className="chips">
                  {m.citations.map((c) =>
                    c.deleted ? (
                      <span key={c.n} className="chip muted">{citationLabel(c)}</span>
                    ) : (
                      <Link key={c.n} className="chip" href={citationHref(c)} title={c.snippet} data-testid="citation-chip">
                        {citationLabel(c)}
                      </Link>
                    ),
                  )}
                </div>
              )}
              <div className="disclaimer">{DISCLAIMER}</div>
            </>
          )}
        </div>
      ))}
      <div ref={endRef} />
      <form className="chat-form" onSubmit={ask}>
        <textarea
          value={input} onChange={(e) => setInput(e.target.value)} placeholder={placeholder ?? "문서에 대해 질문하세요"}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) ask(e);
          }}
          aria-label="질문"
        />
        <button className="btn-primary" type="submit" disabled={busy || !input.trim()}>질문</button>
      </form>
    </div>
  );
}
