// AI에게 묻기: 대화 화면과 설정. 답의 [n] 은 출처 칩으로 바꾸고, 누르면 그 문서의 그 쪽을 연다.
(() => {
  const { TOKEN, $, api, esc, toast, show, openFile, hooks, fmtSize } = window.Moa;
  const ai = { conv: null, cfg: null, poll: null, busyNeed: null, shown: "" };
  const thread = $("aiThread");

  // ───────── 답 그리기. 모델이 쓴 글은 모두 escape 한 뒤 굵게·줄바꿈·출처만 바꾼다.
  function rich(text, cites) {
    const by = new Map((cites || []).map((c) => [c.n, c]));
    return esc(text).replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>").replace(/\[(\d+)\]/g, (m, n) => {
      const c = by.get(Number(n)); if (!c) return "";
      return `<button type="button" class="cite" data-n="${c.n}" title="${esc(c.text)}">${esc(c.name)}${c.loc ? ` · ${esc(c.loc)}` : ""}</button>`;
    });
  }
  function bubble(m) {
    const el = document.createElement("div"); el.className = `ai-msg ${m.role}${m.error ? " err" : ""}`;
    if (m.role === "user") { el.textContent = m.text; return el; }
    el.innerHTML = `<div class="ai-text">${rich(m.text, m.cites)}</div>`;
    (m.outputs || []).forEach((o) => {
      const c = document.createElement("div"); c.className = "ai-file";
      c.innerHTML = `<span class="ai-file-ico" aria-hidden="true">📄</span><span class="jf-name"></span><span class="muted">${fmtSize(o.size || 0)}</span><button type="button" class="btn small primary" data-a="open">열기</button><button type="button" class="btn small" data-a="reveal">폴더에서 보기</button>`;
      c.querySelector(".jf-name").textContent = o.name;
      c.addEventListener("click", (e) => { const a = e.target.closest("[data-a]")?.dataset.a; if (a) openFile(o.path, a === "reveal"); });
      el.appendChild(c);
    });
    if ((m.tools || []).length) {
      const d = document.createElement("details"); d.className = "ai-tools";
      d.innerHTML = `<summary>한 일 ${m.tools.length}가지</summary><ul>${m.tools.map((t) => `<li>${t.ok ? "✓" : "✕"} ${esc(t.label)}${t.file ? ` · ${esc(t.file)}` : ""}</li>`).join("")}</ul>`;
      el.appendChild(d);
    }
    if (!m.error) {
      const b = document.createElement("button"); b.type = "button"; b.className = "link ai-keep"; b.textContent = "메모로 저장";
      b.addEventListener("click", async () => { const r = await api("/api/note/save", { title: (m.q || "AI 답변").slice(0, 80), body: m.text.replace(/\[(\d+)\]/g, "") + ((m.cites || []).length ? "\n\n출처: " + [...new Set(m.cites.map((c) => c.name + (c.loc ? ` ${c.loc}` : "")))].join(", ") : "") }); toast(r.ok ? "메모에 저장했어요." : "저장하지 못했습니다."); });
      el.appendChild(b);
    }
    el.addEventListener("click", (e) => {
      const n = e.target.closest(".cite")?.dataset.n; if (!n) return;
      const c = (m.cites || []).find((x) => x.n === Number(n)); if (!c) return;
      if (c.note) { show("notes"); return window.Moa.openNote?.(c.note); }
      window.Moa.openDoc({ id: c.file_id, name: c.name, kind: (c.name.split(".").pop() || "").toLowerCase(), path: "" }, c.text);
    });
    return el;
  }
  function render(s) {
    const key = JSON.stringify([s.messages.length, s.running, s.steps]);
    if (key === ai.shown) return; ai.shown = key;
    const stick = thread.scrollHeight - thread.scrollTop - thread.clientHeight < 80;
    thread.innerHTML = "";
    if (!s.messages.length) thread.innerHTML = `<div class="ai-hello"><div class="empty-art" aria-hidden="true">✦</div><h2>무엇이든 물어보세요</h2><div class="examples">${["계약 기간이 언제까지야?", "지난 회의에서 정한 것 정리해 줘", "취업규칙에서 휴가 조항 찾아서 그 쪽만 PDF로 줘"].map((x) => `<button type="button" class="example">${esc(x)}</button>`).join("")}</div></div>`;
    let lastQ = "";
    s.messages.forEach((m) => { if (m.role === "user") lastQ = m.text; else m.q = lastQ; thread.appendChild(bubble(m)); });
    if (s.running) {
      const w = document.createElement("div"); w.className = "ai-msg assistant wait"; w.setAttribute("data-testid", "ai-wait");
      w.innerHTML = `<span class="ai-dots"><i></i><i></i><i></i></span><span>${esc(s.steps[s.steps.length - 1] || "생각하는 중")}…</span>`;
      thread.appendChild(w);
    }
    if (stick || s.running) thread.scrollTop = thread.scrollHeight;
    $("aiSend").disabled = s.running;
  }
  thread.addEventListener("click", (e) => { const b = e.target.closest(".example"); if (b) ask(b.textContent); });

  // 한글 문서는 화면이 그려서 PDF로 만든다(서버가 부탁하면).
  async function fulfil(need) {
    if (ai.busyNeed === need.id) return; ai.busyNeed = need.id;
    let result;
    try {
      const res = await fetch(`/api/doc/raw?id=${need.file_id}`, { headers: { "X-Token": TOKEN } });
      if (!res.ok) throw new Error("파일을 읽지 못했습니다.");
      const up = await window.Moa.hwp.hwpToPages({ file: new File([await res.blob()], need.name) }, {}, () => {});
      let svgs = JSON.parse(await up.blob.text()), opts = {};
      if (need.pages) {
        const want = [];
        need.pages.split(",").forEach((part) => { const m = /^\s*(\d+)\s*(?:[-~]\s*(\d+))?\s*$/.exec(part); if (m) for (let i = Number(m[1]); i <= Number(m[2] || m[1]); i++) want.push(i); });
        if (!want.length || want.some((n) => n < 1 || n > svgs.length)) throw new Error(`이 문서는 1쪽부터 ${svgs.length}쪽까지 있습니다.`);
        svgs = want.map((n) => svgs[n - 1]); opts.name = `${need.name.replace(/\.[^.]+$/, "")} ${need.pages}쪽`;
      }
      const { job } = await api("/api/job/new", {});
      const u = await window.Moa.hwp.postRaw(`/api/job/upload?job=${job}`, new Blob([JSON.stringify(svgs)]), { "X-Name": encodeURIComponent(need.name + ".svgpages"), "X-Rel": encodeURIComponent(need.name), "Content-Type": "application/octet-stream" });
      if (!u.ok) throw new Error(u.error || "파일을 준비하지 못했습니다.");
      result = await api("/api/job/run", { job, op: "conv.topdf", opts });
    } catch (e) { result = { ok: false, error: e.message || "한글 문서를 바꾸지 못했습니다." }; }
    await api("/api/ai/fulfil", { conv: ai.conv, id: need.id, result });
  }

  async function tick() {
    clearTimeout(ai.poll);
    if (!ai.conv) return render({ messages: [], running: false, steps: [] });
    const s = await api(`/api/ai/state?conv=${ai.conv}`);
    render(s);
    if (s.need) fulfil(s.need);
    if (s.running) ai.poll = setTimeout(tick, 600); else loadConvs();
  }
  async function ask(text) {
    text = (text || "").trim(); if (!text) return $("aiText").focus();
    if (!ai.cfg?.ready) return toast("먼저 설정에서 AI를 연결해 주세요.");
    const r = await api("/api/ai/ask", { conv: ai.conv, text });
    if (!r.ok) return toast(r.error || "보내지 못했습니다.");
    ai.conv = r.conv; $("aiText").value = ""; grow(); ai.shown = ""; tick();
  }
  const grow = () => { const t = $("aiText"); t.style.height = "auto"; t.style.height = Math.min(160, t.scrollHeight) + "px"; };
  $("aiText").addEventListener("input", grow);
  $("aiText").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); ask($("aiText").value); } });
  $("aiForm").addEventListener("submit", (e) => { e.preventDefault(); ask($("aiText").value); });
  $("aiNew").addEventListener("click", () => { ai.conv = null; ai.shown = ""; $("aiConvs").value = ""; tick(); $("aiText").focus(); });
  async function loadConvs() {
    const r = await api("/api/ai/convs");
    $("aiConvs").innerHTML = `<option value="">지난 대화</option>` + (r.convs || []).map((c) => `<option value="${esc(c.conv)}">${esc(c.title)}</option>`).join("");
    $("aiConvs").hidden = !(r.convs || []).length; $("aiConvs").value = ai.conv || "";
  }
  $("aiConvs").addEventListener("change", () => { ai.conv = $("aiConvs").value || null; ai.shown = ""; tick(); });

  // ───────── 설정
  async function loadCfg() {
    const c = (ai.cfg = await api("/api/ai/config"));
    const sel = $("aiProvider");
    if (sel.options.length === 1) Object.entries(c.providers).forEach(([k, v]) => sel.add(new Option(v.label, k)));
    if (document.activeElement !== sel) sel.value = c.provider;
    form(false);
    $("aiSetup").hidden = c.ready; $("aiForm").hidden = !c.ready; thread.hidden = !c.ready;
    $("aiWho").textContent = c.ready ? `${c.providers[c.provider].label}${c.providers[c.provider].external ? " · 질문과 찾은 문서 조각이 전송됩니다" : " · 이 PC 안에서만"}` : "";
    const ext = c.ready && c.providers[c.provider].external;
    $("offlineNote").lastElementChild.textContent = ext ? "AI에게 물을 때만 찾은 조각 전송" : "이 PC 안에서만 동작"; $("offlineNote").title = ext ? `질문과 검색된 문서 조각만 ${ext} 서버로 보냅니다. 찾기·보기·변환은 PC 안에서만 합니다.` : "";
    return c;
  }
  function form(keep) {
    const c = ai.cfg, p = $("aiProvider").value, v = c.providers[p];
    $("aiModelBox").hidden = !p || p === "hub"; $("aiKeyBox").hidden = !v?.key || p === "hub"; $("aiBaseBox").hidden = p !== "ollama";
    if (!keep && p) { $("aiModel").value = v.saved; $("aiBase").value = c.base; $("aiKey").value = ""; }
    if (p) { $("aiModel").placeholder = v.model || "예: qwen2.5:7b"; $("aiKey").placeholder = v.hasKey ? "저장되어 있어요 (바꾸려면 새로 입력)" : "키를 붙여 넣어 주세요"; }
    $("aiKeyClear").hidden = !(v?.key && v.hasKey) || p === "hub";
    $("aiNotice").hidden = !v; if (v && p === "hub") $("aiNotice").textContent = v.hasKey ? "모아 허브가 가진 키로 DeepSeek 를 씁니다. 질문과 검색된 문서 조각이 허브를 거쳐 DeepSeek 로 전송됩니다." : "먼저 위의 ‘모아 허브’에 연결해 주세요."; else if (v) $("aiNotice").textContent = v.external ? `질문과 검색된 문서 조각이 ${v.external} 서버로 전송됩니다. 문서 전체나 색인은 보내지 않습니다.` : "내 PC에서 도는 모델을 씁니다. 아무것도 PC 밖으로 나가지 않아요. Ollama가 깔려 있고 켜져 있어야 합니다.";
  }
  $("aiProvider").addEventListener("change", () => form(false));
  const save = async (extra) => {
    const r = await api("/api/ai/config", { provider: $("aiProvider").value, model: $("aiModel").value, base: $("aiBase").value, key: $("aiKey").value, ...extra });
    if (!r.ok) { toast(r.error || "저장하지 못했습니다."); return null; }
    await loadCfg(); return r;
  };
  $("aiSave").addEventListener("click", async () => { if (await save()) { $("aiSetState").textContent = "저장했어요."; } });
  $("aiKeyClear").addEventListener("click", async () => { if (await save({ clearKey: true, key: "" })) $("aiSetState").textContent = "키를 지웠어요."; });
  $("aiTest").addEventListener("click", async () => {
    if (!(await save())) return;
    $("aiSetState").textContent = "연결해 보는 중…";
    const r = await api("/api/ai/test", {});
    $("aiSetState").textContent = r.ok ? "✓ 연결됐어요" : `✕ ${r.error}`;
  });
  $("aiGoSet").addEventListener("click", () => { show("settings"); $("setAi").scrollIntoView({ block: "start" }); $("aiProvider").focus(); });

  // ───────── 모아 허브
  const ago = (t) => { const m = Math.round((Date.now() / 1000 - t) / 60); return m < 1 ? "방금" : m < 60 ? `${m}분 전` : `${Math.round(m / 60)}시간 전`; };
  async function loadHub() {
    const h = await api("/api/hub");
    $("setHub").hidden = !!h.off; if (h.off) return h;
    $("hubOff").hidden = h.connected; $("hubOn").hidden = !h.connected;
    if (!h.connected && !$("hubUrl").value) $("hubUrl").value = h.url || "";
    $("hubState").textContent = h.connected ? `✓ 연결됨 · ${h.url.replace(/^https:\/\//, "")}${h.last ? ` · ${ago(h.last)} 맞춤` : ""}${h.error ? ` · ✕ ${h.error}` : ""}` : "";
    return h;
  }
  $("hubGo").addEventListener("click", async () => {
    $("hubMsg").textContent = "연결하는 중…";
    const r = await api("/api/hub/connect", { url: $("hubUrl").value, password: $("hubPass").value, code: $("hubCode").value, deepseek: $("hubKey").value });
    if (r.first) $("hubFirst").hidden = false;
    $("hubMsg").textContent = r.ok ? "" : `✕ ${r.error}`;
    if (r.ok) { $("hubPass").value = $("hubCode").value = $("hubKey").value = ""; toast("모아 허브에 연결했어요. AI도 허브로 씁니다."); await api("/api/hub/sync", {}); await loadHub(); await loadCfg(); }
  });
  $("hubSync").addEventListener("click", async () => { $("hubState").textContent = "맞추는 중…"; const r = await api("/api/hub/sync", {}); await loadHub(); toast(r.ok ? (r.new ? `새로 ${r.new}개를 받았어요.` : "맞췄어요.") : r.error); });
  $("hubOut").addEventListener("click", async () => { if (!confirm("이 PC를 모아 허브에서 끊을까요? 이 PC의 메모는 그대로 남습니다.")) return; await api("/api/hub/disconnect", {}); await loadHub(); await loadCfg(); toast("연결을 끊었어요."); });

  hooks.show.push((v) => { if (v === "settings") loadHub(); });
  hooks.show.push((v) => { if (v === "ai") { loadCfg().then(() => { loadConvs(); tick(); $("aiText").focus(); }); } if (v === "settings") loadCfg(); });
  window.Moa.askAi = (text) => { loadCfg().then((c) => { if (text && c.ready) ask(text); else if (text) $("aiText").value = text; }); };
  loadCfg();
})();
