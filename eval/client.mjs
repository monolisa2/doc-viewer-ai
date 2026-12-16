// 테스트·평가 스크립트용 HTTP 클라이언트(쿠키 유지). Node 22 내장 fetch 만 쓴다.
// 로그인: AUTH_DEV_LOGIN=1 인 서버면 이메일로 로그인하고, 아니면 SESSION_COOKIE 환경 변수
// (브라우저에서 복사한 authjs.session-token=... 값)를 그대로 쓴다.
export class Client {
  constructor(base = process.env.BASE_URL || "http://localhost:3000", sessionCookie = process.env.SESSION_COOKIE) {
    this.base = base.replace(/\/$/, "");
    this.cookies = new Map();
    this.presetSession = Boolean(sessionCookie);
    if (sessionCookie) {
      for (const kv of sessionCookie.split(/;\s*/)) {
        const i = kv.indexOf("=");
        if (i > 0) this.cookies.set(kv.slice(0, i), kv.slice(i + 1));
      }
    }
  }

  cookieHeader() {
    return [...this.cookies].map(([k, v]) => `${k}=${v}`).join("; ");
  }

  store(res) {
    for (const c of res.headers.getSetCookie?.() ?? []) {
      const [kv] = c.split(";");
      const i = kv.indexOf("=");
      const k = kv.slice(0, i), v = kv.slice(i + 1);
      if (v === "" || /Max-Age=0/i.test(c)) this.cookies.delete(k);
      else this.cookies.set(k, v);
    }
  }

  async req(path, init = {}) {
    const res = await fetch(this.base + path, {
      redirect: "manual",
      ...init,
      headers: { ...(init.headers || {}), cookie: this.cookieHeader() },
    });
    this.store(res);
    return res;
  }

  async json(path, init) {
    const res = await this.req(path, init);
    const text = await res.text();
    let body = null;
    try { body = JSON.parse(text); } catch { body = text; }
    return { status: res.status, body };
  }

  async login(email) {
    if (this.presetSession) {
      const s = await this.json("/api/auth/session");
      if (!s.body?.user?.id) throw new Error("SESSION_COOKIE 로 로그인되지 않았습니다.");
      this.userId = s.body.user.id;
      return;
    }
    const { body } = await this.json("/api/auth/csrf");
    const form = new URLSearchParams({ csrfToken: body.csrfToken, email, callbackUrl: this.base + "/docs" });
    const res = await this.req("/api/auth/callback/dev", {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: form,
    });
    const s = await this.json("/api/auth/session");
    if (!s.body?.user?.id) throw new Error(`login failed (${res.status}); is AUTH_DEV_LOGIN=1 set on the server?`);
    this.userId = s.body.user.id;
  }

  async upload(name, bytes) {
    const fd = new FormData();
    fd.append("file", new Blob([bytes]), name);
    return this.json("/api/documents", { method: "POST", body: fd });
  }

  async waitReady(id, timeoutMs = 180_000) {
    const t0 = Date.now();
    for (;;) {
      const r = await this.json(`/api/documents/${id}`);
      if (r.status !== 200) return r;
      if (r.body.document.status === "ready" || r.body.document.status === "failed") return { ...r, ms: Date.now() - t0 };
      if (Date.now() - t0 > timeoutMs) throw new Error(`timeout waiting for ${id}`);
      await new Promise((r) => setTimeout(r, 1000));
    }
  }

  /** /api/chat SSE 를 끝까지 읽어 { status, answer, citations, conversationId, error } 로 돌려준다. */
  async chat(question, { documentIds, conversationId, regenerate } = {}) {
    const res = await this.req("/api/chat", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ question, documentIds, conversationId, regenerate }),
    });
    if (!res.headers.get("content-type")?.includes("text/event-stream")) {
      return { status: res.status, error: (await res.json().catch(() => ({}))).error };
    }
    const out = { status: res.status, answer: "", citations: [], tokens: 0 };
    const text = await res.text();
    for (const raw of text.split("\n\n")) {
      const ev = /^event: (.*)$/m.exec(raw)?.[1];
      const data = /^data: (.*)$/m.exec(raw)?.[1];
      if (!ev || !data) continue;
      const d = JSON.parse(data);
      if (ev === "token") { out.answer += d.t; out.tokens++; }
      else if (ev === "citations") out.citations = d.citations;
      else if (ev === "meta") out.conversationId = d.conversationId;
      else if (ev === "retrieved") out.retrieved = d.sources;
      else if (ev === "error") out.error = d.error;
    }
    return out;
  }
}
