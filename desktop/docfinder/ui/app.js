// 모아 화면. 서버(127.0.0.1)와만 통신한다. 문서에서 온 글자는 항상 textContent/escape 로 넣는다.
(() => {
  const TOKEN = document.querySelector('meta[name=token]').content;
  const $ = (id) => document.getElementById(id);
  const api = async (path, body) => {
    const res = await fetch(path, {
      method: body ? "POST" : "GET",
      headers: { "X-Token": TOKEN, ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
    return res.json();
  };
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const KIND = { pdf: "PDF", hwp: "한글", hwpx: "한글", docx: "워드", doc: "워드", xlsx: "엑셀", xls: "엑셀", pptx: "PPT", ppt: "PPT", mail: "메일", html: "웹문서", txt: "텍스트", image: "그림" };
  const FILTERS = [["", "전체"], ["hwp", "한글"], ["pdf", "PDF"], ["word", "워드"], ["excel", "엑셀"], ["ppt", "파워포인트"], ["mail", "메일"], ["image", "그림"], ["txt", "텍스트"]];
  const PERIODS = [[0, "기간 전체"], [7, "최근 1주"], [30, "최근 1달"], [365, "최근 1년"]];
  const EXAMPLES = ["계약 기간이 언제까지야?", "연차 휴가는 며칠", "올해 부서별 예산", "지난 회의에서 정한 것"];

  let state = { kind: "", days: 0, mode: "content", terms: [], status: null, sel: null, lastQuery: "" };
  const fmtSize = (n) => n < 1024 ? `${n}B` : n < 1048576 ? `${(n / 1024).toFixed(0)}KB` : n < 1073741824 ? `${(n / 1048576).toFixed(1)}MB` : `${(n / 1073741824).toFixed(2)}GB`;
  const hooks = { status: [], show: [] };

  // 낱말 강조: 글자 사이 공백을 허용해 "2026년"이 "2026 년"에도 걸리게 한다.
  function highlight(text, terms) {
    const safe = esc(text);
    const pats = terms.filter((t) => t.length >= 2 || /\d/.test(t))
      .map((t) => Array.from(t).map((ch) => esc(ch).replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("\\s*"));
    if (!pats.length) return safe;
    return safe.replace(new RegExp(`(${pats.join("|")})`, "gi"), "<mark>$1</mark>");
  }
  const fmtDate = (t) => { const d = new Date(t * 1000); return `${d.getFullYear()}.${String(d.getMonth() + 1).padStart(2, "0")}.${String(d.getDate()).padStart(2, "0")}`; };
  const badge = (kind) => `<span class="badge k-${esc(kind)}">${esc(KIND[kind] || kind)}</span>`;
  const folderOf = (p) => p.replace(/[\\/][^\\/]*$/, "");

  function toast(msg) {
    const t = $("toast"); t.textContent = msg; t.hidden = false;
    clearTimeout(toast.t); toast.t = setTimeout(() => (t.hidden = true), 2600);
  }

  // ───────── 화면 전환
  document.querySelectorAll(".nav").forEach((b) => b.addEventListener("click", () => show(b.dataset.view)));
  const TOOLS = ["capture", "pdf", "convert", "zip", "video", "clean"];
  let lastView = "find";
  function show(view) {
    if (view !== "doc") lastView = view;
    const navOf = view === "doc" ? "find" : TOOLS.includes(view) ? "tools" : view;
    document.querySelectorAll(".nav").forEach((b) => b.classList.toggle("on", b.dataset.view === navOf));
    document.querySelectorAll(".view").forEach((v) => (v.hidden = v.id !== `view-${view}`));
    if (view === "find") $("q").focus();
    hooks.show.forEach((f) => f(view));
  }
  // 도구 모음: 타일을 누르면 그 도구로, 각 도구 위에는 돌아가는 단추
  $("toolHub").addEventListener("click", (e) => { const b = e.target.closest("[data-go]"); if (b) show(b.dataset.go); });
  TOOLS.forEach((v) => {
    const head = document.querySelector(`#view-${v} .page-head`); if (!head) return;
    const b = document.createElement("button"); b.className = "link back"; b.type = "button"; b.textContent = "← 도구"; b.addEventListener("click", () => show("tools"));
    head.parentNode.insertBefore(b, head);
  });
  $("modes").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    if (b.dataset.mode === "ai") { const t = $("q").value.trim(); show("ai"); return window.Moa.askAi?.(t); }   // 적어 둔 말을 그대로 AI에게
    state.mode = b.dataset.mode;
    $("modes").querySelectorAll("button").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-checked", x === b); });
    $("kinds").hidden = state.mode === "name";
    $("q").placeholder = state.mode === "name" ? "파일 이름의 일부를 적어 보세요. 예: 견적서 2026" : "예: 용역 계약 기간이 언제까지야?";
    $("hero-sub").textContent = state.mode === "name" ? "고른 폴더 안의 모든 파일을 이름으로 바로 찾아요. 사진·압축 파일도 됩니다." : "문서 안의 내용까지 찾아서 정리해 드려요. 문장으로 물어봐도 됩니다.";
    if (state.lastQuery) search(state.lastQuery); else $("q").focus();
  });

  // ───────── 찾기
  $("kinds").innerHTML = FILTERS.map(([k, label]) => `<button type="button" class="chip${k === "" ? " on" : ""}" role="radio" aria-checked="${k === ""}" data-kind="${k}">${label}</button>`).join("")
    + `<span class="chip-sep"></span><select id="period" class="chip-select" aria-label="고친 기간">${PERIODS.map(([d, l]) => `<option value="${d}">${l}</option>`).join("")}</select>`;
  $("kinds").addEventListener("click", (e) => {
    const b = e.target.closest(".chip"); if (!b) return;
    state.kind = b.dataset.kind;
    document.querySelectorAll("#kinds .chip").forEach((c) => { c.classList.toggle("on", c === b); c.setAttribute("aria-checked", c === b); });
    if (state.lastQuery) search(state.lastQuery);
  });
  $("period").addEventListener("change", () => { state.days = Number($("period").value); if (state.lastQuery) search(state.lastQuery); });
  async function loadHistory() {
    const r = await api("/api/history");
    const box = $("history"); box.hidden = !(r.items || []).length;
    box.innerHTML = `<span class="label">최근에 찾은 것</span>` + (r.items || []).map((x) => `<button type="button" class="example solid">${esc(x)}</button>`).join("") + `<button type="button" class="link" data-clear>지우기</button>`;
  }
  $("history").addEventListener("click", async (e) => {
    if (e.target.closest("[data-clear]")) { await api("/api/history/clear", {}); return loadHistory(); }
    const b = e.target.closest(".example"); if (b) { $("q").value = b.textContent; search(b.textContent); }
  });
  $("examples").innerHTML = `<span class="label">이렇게 물어보세요</span>` + EXAMPLES.map((x) => `<button type="button" class="example">${esc(x)}</button>`).join("");
  $("examples").addEventListener("click", (e) => { const b = e.target.closest(".example"); if (b) { $("q").value = b.textContent; search(b.textContent); } });
  $("searchForm").addEventListener("submit", (e) => { e.preventDefault(); search($("q").value); });
  $("q").addEventListener("input", () => { if (!$("q").value.trim()) reset(); });

  function reset() {
    state.lastQuery = "";
    $("view-find").classList.remove("searched");
    $("results").hidden = true;
    closePreview();
    refreshOnboard();
    loadHistory();
  }

  let seq = 0;
  async function search(q) {
    q = q.trim();
    if (!q) return reset();
    state.lastQuery = q;
    const mine = ++seq;
    $("view-find").classList.add("searched");
    $("onboard").hidden = true;
    $("results").hidden = false;
    $("summary").hidden = true; $("nameHits").hidden = true; $("noteHits").hidden = true; $("resultMeta").textContent = ""; $("exportBtn").hidden = true;
    $("fileList").innerHTML = `<div class="skeleton"></div><div class="skeleton"></div><div class="skeleton"></div>`;
    closePreview();
    if (state.mode === "name") {
      const r = await api(`/api/names?q=${encodeURIComponent(q)}`);
      if (mine === seq) renderNames(q, r.files || []);
      return;
    }
    const args = `q=${encodeURIComponent(q)}&kind=${encodeURIComponent(state.kind)}&since=${state.days ? Math.floor(Date.now() / 1000) - state.days * 86400 : 0}`;
    const [r, n] = await Promise.all([api(`/api/search?${args}&sum=0`), api(`/api/notes?q=${encodeURIComponent(q)}`)]);
    if (mine !== seq) return; // 더 새 검색이 있으면 버린다
    state.terms = r.terms || [];
    render(r);
    // 정리 문장은 파일 목록을 먼저 보여 준 뒤 채운다(찾기 시간의 대부분이 여기라서)
    if ((r.files || []).length) api(`/api/search/summary?${args}`).then((s) => { if (mine === seq) renderSummary(r, s.summary || []); }).catch(() => {});
    const nl = $("noteHitList"); nl.innerHTML = "";
    (n.notes || []).slice(0, 5).forEach((x) => {
      const el = document.createElement("div"); el.className = "name-hit card";
      el.innerHTML = `<span class="badge k-note">메모</span><span class="file-name">${esc(x.title || x.head.split("\n")[0] || "제목 없음")}</span><span class="file-date">${fmtDate(x.updated)}</span>`;
      el.addEventListener("click", () => { show("notes"); window.Moa.openNote?.(x.id); });
      nl.appendChild(el);
    });
    $("noteHits").hidden = !(n.notes || []).length;
  }

  // 이름으로 찾기: 내용은 보지 않고 파일 이름만 본다(문서가 아닌 파일도 나온다).
  function renderNames(q, files) {
    const terms = q.split(/\s+/).filter(Boolean);
    const list = $("fileList"); list.innerHTML = "";
    if (!files.length) list.innerHTML = `<div class="no-result"><strong>그런 이름의 파일이 없어요</strong>낱말을 줄이거나, ‘내 폴더’에 찾을 폴더가 들어 있는지 확인해 주세요.</div>`;
    files.forEach((f) => {
      const el = document.createElement("div"); el.className = "name-row card"; el.setAttribute("data-testid", "name-row");
      el.innerHTML = `<span class="badge k-${esc(KIND[f.ext] ? f.ext : "txt")}">${esc((f.ext || "파일").toUpperCase().slice(0, 5))}</span>
        <div class="name-main"><div class="file-name">${highlight(f.name, terms)}</div><div class="file-path" title="${esc(f.path)}">&lrm;${esc(folderOf(f.path))}</div></div>
        <span class="file-date">${fmtSize(f.size)} · ${fmtDate(f.mtime)}</span>
        <button class="btn small primary" data-act="open">열기</button><button class="btn small" data-act="reveal">폴더에서 보기</button>`;
      el.addEventListener("click", (e) => { const act = e.target.closest("[data-act]")?.dataset.act; if (act) openFile(f.path, act === "reveal"); });
      el.addEventListener("dblclick", () => openFile(f.path, false));
      list.appendChild(el);
    });
    $("exportBtn").hidden = true;
    $("resultMeta").textContent = files.length ? `파일 ${files.length}개${files.length >= 200 ? " (처음 200개만 보여 줘요)" : ""}` : "";
  }

  function render(r) {
    renderSummary(r, r.summary || []);
    renderFiles(r);
  }
  function renderSummary(r, summary) {
    const sl = $("summaryList"); sl.innerHTML = "";
    summary.forEach((s, i) => {
      const li = document.createElement("li");
      li.innerHTML = `<span class="num">${i + 1}</span><div><div class="s-text">${highlight(s.text, state.terms)}</div>
        <div class="s-src">${badge((s.name.split(".").pop() || "").toLowerCase())}<span>${esc(s.name)}</span>${s.loc ? `<span class="loc">${esc(s.loc)}</span>` : ""}</div></div>`;
      li.addEventListener("click", () => { const f = (r.files || []).find((x) => x.path === s.path); if (f) openPreview(f, s.text); });
      sl.appendChild(li);
    });
    $("summary").hidden = !summary.length;
  }
  function renderFiles(r) {
    // 파일 목록
    const list = $("fileList"); list.innerHTML = "";
    if (!(r.files || []).length) {
      const st = state.status?.stats;
      list.innerHTML = `<div class="no-result"><strong>내용에서 찾지 못했어요</strong>${st && !st.ok ? "아직 읽어 둔 문서가 없습니다. 왼쪽 ‘내 폴더’에서 폴더를 추가해 주세요." : "다른 말로 물어보거나, 낱말을 줄여 보세요."}</div>`;
    }
    (r.files || []).forEach((f) => {
      const el = document.createElement("article");
      el.className = "file card"; el.dataset.id = f.id; el.setAttribute("data-testid", "file");
      el.innerHTML = `<div class="file-top">${badge(f.kind)}<span class="file-name">${highlight(f.name, state.terms)}</span><span class="file-date">${fmtDate(f.mtime)}</span></div>
        <div class="file-path" title="${esc(f.path)}">&lrm;${esc(folderOf(f.path))}</div>
        ${f.snippets.map((s) => `<div class="snip">${s.loc ? `<span class="loc">${esc(s.loc)}</span>` : ""}<span>${highlight(s.text, state.terms)}</span></div>`).join("")}
        <div class="file-actions"><button class="btn small primary" data-act="open">파일 열기</button><button class="btn small" data-act="reveal">폴더에서 보기</button><button class="btn small star${f.fav ? " on" : ""}" data-act="fav" data-testid="fav" aria-pressed="${!!f.fav}">${f.fav ? "★ 즐겨찾기" : "☆ 즐겨찾기"}</button></div>`;
      el.addEventListener("click", async (e) => {
        const btn = e.target.closest("[data-act]"), act = btn?.dataset.act;
        if (act === "fav") {
          f.fav = !f.fav; const r = await api("/api/fav", { path: f.path, on: f.fav });
          if (!r.ok) { f.fav = !f.fav; return toast(r.error); }
          btn.classList.toggle("on", f.fav); btn.textContent = f.fav ? "★ 즐겨찾기" : "☆ 즐겨찾기"; btn.setAttribute("aria-pressed", f.fav); favFor = -1;
          return toast(f.fav ? "즐겨찾기에 넣었어요. 첫 화면에서 바로 열 수 있어요." : "즐겨찾기에서 뺐어요.");
        }
        if (act) return openFile(f.path, act === "reveal");
        openPreview(f, f.snippets[0]?.text);
      });
      list.appendChild(el);
    });
    $("resultMeta").textContent = (r.files || []).length ? `문서 ${r.files.length}개에서 찾았어요 · ${(r.ms / 1000).toFixed(2)}초` : "";
    $("exportBtn").hidden = !(r.files || []).length;

    // 이름만 맞는 파일(내용 결과에 이미 있는 것은 뺀다)
    const shown = new Set((r.files || []).map((f) => f.id));
    const names = (r.names || []).filter((n) => !shown.has(n.id));
    const nl = $("nameList"); nl.innerHTML = "";
    names.forEach((n) => {
      const el = document.createElement("div");
      el.className = "name-hit card";
      el.innerHTML = `${badge(n.kind)}<span class="file-name">${highlight(n.name, state.terms)}</span><span class="file-date">${fmtDate(n.mtime)}</span>`;
      el.addEventListener("click", () => openPreview(n));
      nl.appendChild(el);
    });
    $("nameHits").hidden = !names.length;
  }

  async function openFile(path, reveal) {
    const r = await api("/api/open", { path, reveal });
    if (!r.ok) toast(r.error || "열지 못했습니다.");
  }

  // ───────── 미리보기
  function openPreview(f, focusText) { return window.Moa.openDoc(f, focusText, state.terms); }
  function closePreview() { $("preview").hidden = true; state.sel = null; document.querySelectorAll(".file.sel").forEach((el) => el.classList.remove("sel")); }
  $("pvClose").addEventListener("click", closePreview);
  $("pvOpen").addEventListener("click", () => state.sel && openFile(state.sel.path, false));
  $("pvReveal").addEventListener("click", () => state.sel && openFile(state.sel.path, true));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("view-doc").hidden) return show(lastView);
    if (e.key === "Escape" && !$("view-find").hidden) { if (!$("preview").hidden) closePreview(); else { $("q").value = ""; reset(); $("q").focus(); } }
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k") { e.preventDefault(); show("find"); $("q").select(); }
  });

  // ───────── 내 폴더
  async function addFolder(path) {
    const r = await api("/api/folders/add", { path: path || null });
    if (!r.ok) return r;
    toast("폴더를 추가했어요. 문서를 읽기 시작합니다.");
    await refresh();
    return r;
  }
  async function startAdd() {
    if (state.status?.canPick) { const r = await addFolder(null); if (!r.ok && r.error && !/고르지/.test(r.error)) toast(r.error); return; }
    show("folders"); $("pathForm").hidden = false; $("pathInput").focus();
  }
  $("addFolder").addEventListener("click", startAdd);
  $("onboardAdd").addEventListener("click", startAdd);
  $("pathForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const r = await addFolder($("pathInput").value.trim());
    $("pathError").hidden = r.ok; $("pathError").textContent = r.error || "";
    if (r.ok) { $("pathInput").value = ""; $("pathForm").hidden = true; }
  });
  $("reindex").addEventListener("click", async () => { await api("/api/reindex", {}); toast("바뀐 파일을 다시 읽는 중이에요."); setTimeout(refresh, 400); });

  function refreshOnboard() {
    const s = state.status;
    $("onboard").hidden = !(s && !s.folders.length) || $("view-find").classList.contains("searched");
  }

  let errorsLoadedFor = -1;
  async function refresh() {
    const s = (state.status = await api("/api/status"));
    if (state.scale !== s.uiScale) scale((state.scale = s.uiScale));
    const ix = s.index, st = s.stats;
    state.inbox = s.inbox; $("inboxPath").textContent = s.inbox + (s.inboxOn ? "" : " (지금은 찾을 폴더에서 빠져 있어요. 파일을 넣으면 다시 등록됩니다)");
    // 왼쪽 아래 상태
    $("indexState").innerHTML = ix.running
      ? (ix.phase === "scan" ? `폴더를 살펴보는 중…` : ix.phase === "ocr" ? `스캔 문서 읽는 중 <b>${ix.done}/${ix.total}</b>` : ix.phase === "embed" ? `뜻 분석 중 <b>${ix.done.toLocaleString()}/${ix.total.toLocaleString()}</b><div class="mini-bar"><div style="width:${ix.total ? (ix.done / ix.total) * 100 : 0}%"></div></div><span class="mini-note">낱말로는 벌써 찾을 수 있어요</span>` : `문서 읽는 중 <b>${ix.done}/${ix.total}</b><div class="mini-bar"><div style="width:${ix.total ? (ix.done / ix.total) * 100 : 0}%"></div></div>`)
      : `읽어 둔 문서 <b>${st.ok.toLocaleString()}개</b>${ix.paused ? `<span class="mini-note">읽기를 멈춰 둔 상태예요</span>` : ""}`;
    // 내 폴더 화면
    $("stats").innerHTML = [[st.ok, st.found > st.files ? `읽어 둔 문서 (찾은 ${st.found.toLocaleString()}개 중)` : "읽어 둔 문서"], [st.chunks, "찾을 수 있는 조각"], [st.errors, "읽지 못한 파일"]]
      .map(([n, label]) => `<div class="stat card"><b>${Number(n).toLocaleString()}</b><span>${label}</span></div>`).join("");
    $("progressCard").hidden = !ix.running;
    if (ix.running) {
      const left = (() => { const sec = (Date.now() / 1000 - ix.started), d = ix.done; if (!ix.started || d < 20 || sec < 8) return ""; const m = Math.ceil((ix.total - d) / (d / sec) / 60); return m > 90 ? ` · 약 ${Math.round(m / 60)}시간 남음` : ` · 약 ${m}분 남음`; })();
      $("progressText").textContent = ix.phase === "scan" ? "폴더를 살펴보는 중…"
        : ix.phase === "embed" ? `뜻 분석 중 ${ix.done.toLocaleString()}/${ix.total.toLocaleString()}${left} · 낱말로는 벌써 찾을 수 있어요`
        : ix.phase === "ocr" ? `스캔한 문서의 글자 읽는 중 ${ix.done.toLocaleString()}/${ix.total.toLocaleString()}${left}`
        : `문서 읽는 중 ${ix.done.toLocaleString()}/${ix.total.toLocaleString()}${left}`;
      $("progressFile").textContent = ix.current || "";
      $("progressBar").style.width = `${ix.total ? (ix.done / ix.total) * 100 : 5}%`;
    }
    const fl = $("folderList"); fl.innerHTML = "";
    if (!s.folders.length) fl.innerHTML = `<div class="no-result"><strong>아직 폴더가 없어요</strong>오른쪽 위 ‘폴더 추가’를 눌러 문서가 있는 폴더를 알려 주세요.</div>`;
    s.folders.forEach((p) => {
      const el = document.createElement("div"); el.className = "folder card"; el.setAttribute("data-testid", "folder");
      el.innerHTML = `<span class="folder-ico" aria-hidden="true">📁</span><span class="folder-path" title="${esc(p)}">${esc(p)}</span><button class="btn small danger">빼기</button>`;
      el.querySelector("button").addEventListener("click", async () => { await api("/api/folders/remove", { path: p }); toast("폴더를 뺐어요. 그 폴더의 색인도 지웠습니다."); refresh(); });
      fl.appendChild(el);
    });
    $("indexError").hidden = !ix.error; $("indexError").textContent = ix.error || "";
    $("cloudNote").hidden = !ix.cloud;
    if (ix.cloud) $("cloudNote").textContent = `클라우드(OneDrive 등)에만 있고 이 PC에 내려받지 않은 파일 ${ix.cloud.toLocaleString()}개는 건너뛰었어요. 탐색기에서 폴더를 오른쪽 클릭 → "이 장치에 항상 유지"를 하면 다음에 읽습니다.`;
    $("errorsBox").hidden = !st.errors;
    if (st.errors && errorsLoadedFor !== st.errors) {
      errorsLoadedFor = st.errors;
      const e = await api("/api/errors");
      $("errorsTitle").textContent = `읽지 못한 파일 ${st.errors}개`;
      const ul = $("errorsList"); ul.innerHTML = "";
      e.errors.forEach((x) => { const li = document.createElement("li"); li.textContent = x.name; const sp = document.createElement("span"); sp.textContent = x.error; li.appendChild(sp); ul.appendChild(li); });
    }
    refreshOnboard();
    refreshRecent(st.ok); refreshFavs();
    $("pauseBtn").textContent = ix.paused ? "다시 시작" : "잠시 멈춤"; $("pauseBtn").classList.toggle("primary", !!ix.paused);
    if (document.activeElement !== $("excludeText") && !$("excludeText").dataset.touched) $("excludeText").value = s.exclude;
    document.querySelectorAll(".nav, .hub-tile").forEach((b) => { if (s.disabled.includes(b.dataset.view || b.dataset.go)) b.hidden = true; });
    if (s.ask) { show("find"); $("q").value = s.ask; search(s.ask); }
    hooks.status.forEach((f) => f(s));
    return s;
  }

  let favFor = -1;
  async function refreshFavs() {
    if (favFor === 1) return;
    favFor = 1;
    const r = await api("/api/favs");
    const g = $("favGrid"); g.innerHTML = "";
    (r.files || []).forEach((f) => {
      const el = document.createElement("div"); el.className = "recent-item card";
      el.innerHTML = `${badge(f.kind)}<span class="file-name">${esc(f.name)}</span><span class="file-date">★</span>`;
      el.title = f.path;
      el.addEventListener("click", () => window.Moa.openDoc(f));
      g.appendChild(el);
    });
    $("favs").hidden = !(r.files || []).length;
  }
  $("excludeText").addEventListener("input", () => { $("excludeText").dataset.touched = "1"; });
  $("exportBtn").addEventListener("click", async () => {
    const r = await api("/api/search/export", { q: state.lastQuery, kind: state.kind, since: state.days ? Math.floor(Date.now() / 1000) - state.days * 86400 : 0 });
    if (!r.ok) return toast(r.error);
    toast(`문서 ${r.count}개의 결과를 표(엑셀에서 열림)로 저장했어요.`); openFile(r.file, true);
  });
  $("pauseBtn").addEventListener("click", async () => { const r = await api("/api/pause", { on: !state.status?.index.paused }); toast(r.paused ? "문서 읽기를 멈췄어요. 다시 누르면 이어서 읽습니다." : "다시 읽기 시작했어요."); refresh(); });
  $("excludeSave").addEventListener("click", async () => { await api("/api/exclude", { text: $("excludeText").value }); toast("저장했어요. 빼 둔 것은 색인에서도 사라집니다."); setTimeout(refresh, 500); });

  // 첫 화면의 "최근에 고친 문서"(읽어 둔 문서 수가 바뀌었을 때만 다시 받는다)
  let recentFor = -1;
  async function refreshRecent(count) {
    if (recentFor === count) return;
    recentFor = count;
    const r = await api("/api/recent");
    const g = $("recentGrid"); g.innerHTML = "";
    (r.files || []).forEach((f) => {
      const el = document.createElement("div"); el.className = "recent-item card";
      el.innerHTML = `${badge(f.kind)}<span class="file-name">${esc(f.name)}</span><span class="file-date">${fmtDate(f.mtime)}</span>`;
      el.title = f.path;
      el.addEventListener("click", () => window.Moa.openDoc(f));
      g.appendChild(el);
    });
    $("recent").hidden = !(r.files || []).length;
  }

  // ───────── 보관함: 창에 파일을 끌어다 놓거나 '파일 넣기'
  const dropOk = (e) => Array.from(e.dataTransfer?.types || []).includes("Files") && !e.target.closest?.(".drop") && ["find", "folders"].some((v) => !$(`view-${v}`).hidden);
  let veilN = 0;
  async function inboxAdd(list) {
    if (!list.length) return;
    let ok = 0, unread = 0, fail = "";
    for (const { file, rel } of list.slice(0, 500)) {
      toast(`보관함에 넣는 중… ${ok + 1}/${list.length}`);
      try {
        const r = await (await fetch("/api/inbox/upload", { method: "POST", headers: { "X-Token": TOKEN, "X-Name": encodeURIComponent(file.name), "X-Rel": encodeURIComponent(rel || file.name) }, body: file })).json();
        if (r.ok) { ok++; if (!r.readable) unread++; } else fail = r.error;
      } catch { fail = "보관함에 넣지 못했습니다."; }
    }
    toast(fail && !ok ? fail : `보관함에 ${ok}개를 넣었어요. 곧 찾을 수 있습니다.${unread ? ` (${unread}개는 내용을 읽지 못하는 형식이라 이름으로만 찾아져요)` : ""}`);
    setTimeout(refresh, 600);
  }
  async function dropped(e) {
    const entries = Array.from(e.dataTransfer.items || []).map((i) => i.webkitGetAsEntry?.()).filter(Boolean);
    if (!entries.length) return Array.from(e.dataTransfer.files).map((f) => ({ file: f, rel: f.name }));
    const out = [];
    const walk = async (en, prefix) => {
      if (en.isFile) { const f = await new Promise((ok, no) => en.file(ok, no)).catch(() => null); if (f) out.push({ file: f, rel: prefix + en.name }); return; }
      const rd = en.createReader();
      for (;;) { const batch = await new Promise((ok) => rd.readEntries(ok, () => ok([]))); if (!batch.length) break; for (const c of batch) await walk(c, `${prefix}${en.name}/`); }
    };
    for (const en of entries) await walk(en, "");
    return out;
  }
  window.addEventListener("dragenter", (e) => { if (dropOk(e)) { veilN++; $("dropVeil").hidden = false; } });
  window.addEventListener("dragleave", () => { if (veilN && --veilN === 0) $("dropVeil").hidden = true; });
  window.addEventListener("dragover", (e) => { if (!e.target.closest?.(".drop")) e.preventDefault(); });
  window.addEventListener("drop", async (e) => {
    if (e.target.closest?.(".drop")) return;
    e.preventDefault(); veilN = 0; const was = !$("dropVeil").hidden; $("dropVeil").hidden = true;
    if (was) inboxAdd(await dropped(e));
  });
  $("inboxPick").addEventListener("click", () => $("inboxFiles").click());
  $("inboxFiles").addEventListener("change", () => { inboxAdd(Array.from($("inboxFiles").files).map((f) => ({ file: f, rel: f.name }))); $("inboxFiles").value = ""; });
  $("inboxOpen").addEventListener("click", () => openFile(state.inbox, false));

  // 글자 크기: 화면 전체를 같은 비율로 키운다.
  function scale(pct) { const z = (pct || 110) / 100; document.body.style.zoom = z; document.documentElement.style.setProperty("--zoom", z); }
  window.Moa = { TOKEN, $, api, esc, toast, show, openFile, fmtDate, fmtSize, hooks, state, refresh, scale, highlight, KIND, back: () => show(lastView) };

  // 색인·녹화·영역 선택 중에는 자주, 아닐 때는 가끔 상태를 본다.
  (async function loop() {
    try {
      const s = await refresh();
      const busy = s.index.running || s.speech.rec || ["download", "load", "work"].includes(s.speech.state) || s.capture.rec.running || s.capture.rec.saving || s.capture.pending || s.video.running || s.dupes.running;
      setTimeout(loop, busy ? 700 : document.querySelector("#view-capture:not([hidden])") ? 1500 : 5000);
    } catch { setTimeout(loop, 3000); }
  })();
  $("q").focus();
  loadHistory();
})();
