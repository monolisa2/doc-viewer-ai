// 문서 보기: 찾은 문서를 모아 안에서 바로 본다. PDF는 서버가 쪽을 그림으로, 한글은 화면 안의 rhwp 가 그린다.
// 위쪽 단추로 보던 문서를 바로 바꾼다(PDF·워드·한글, 이 쪽만 뽑기). 원본은 건드리지 않고 결과 폴더에 새로 만든다.
(() => {
  const { TOKEN, $, api, esc, toast, show, openFile, highlight, KIND, fmtSize } = window.Moa;
  const K = encodeURIComponent(TOKEN);
  const doc = { f: null, info: null, page: 1, pages: 0, svgs: null, seq: 0, busy: false, urls: [] };
  const pagesBox = $("docPages");

  const btn = (id, label, title, primary) => `<button class="btn${primary ? " primary" : ""}" data-do="${id}" title="${esc(title || "")}" data-testid="doc-${id}">${label}</button>`;
  function tools() {
    const i = doc.info, paged = i.view === "pdf" || (i.view === "hwp" && doc.svgs);
    const conv = [];
    if (i.view === "hwp" || i.office) conv.push(btn("topdf", "PDF로 바꾸기", "이 문서를 PDF로 저장합니다"));
    if (i.ext === "pdf") conv.push(btn("toword", "워드로 바꾸기", "고칠 수 있는 워드(DOCX)로 저장합니다"), btn("tohwp", "한글로 바꾸기", "한글(HWPX) 문서로 저장합니다"));
    const page = paged ? [btn("page-pdf", "이 쪽만 PDF로", "지금 보고 있는 쪽만 PDF로 저장합니다")] : [];
    if (i.view === "pdf") page.push(btn("page-img", "이 쪽을 그림으로", "지금 보고 있는 쪽을 그림(PNG)으로 저장합니다"));
    $("docTools").innerHTML = [btn("open", "파일 열기", "원래 프로그램으로 엽니다", true) + btn("reveal", "폴더에서 보기"), conv.join(""), page.join("")]
      .filter(Boolean).map((g) => `<span class="doc-group">${g}</span>`).join("") + `<span class="doc-state muted" id="docState"></span>`;
  }
  const say = (t) => { const s = $("docState"); if (s) s.textContent = t || ""; };

  function setPage(n) {
    doc.page = Math.max(1, Math.min(doc.pages || 1, n));
    $("docPageNo").hidden = !doc.pages;
    $("docPageNo").textContent = `${doc.page} / ${doc.pages} 쪽`;
  }
  function goPage(n) {
    const el = pagesBox.querySelector(`[data-p="${n}"]`);
    if (el) { pagesBox.scrollTop = el.offsetTop - 12; setPage(n); }
  }
  pagesBox.addEventListener("scroll", () => {
    if (!doc.pages) return;
    const mid = pagesBox.scrollTop + pagesBox.clientHeight / 3;
    let cur = 1;
    for (const el of pagesBox.querySelectorAll("[data-p]")) { if (el.offsetTop <= mid) cur = Number(el.dataset.p); else break; }
    if (cur !== doc.page) setPage(cur);
  }, { passive: true });

  function sheet(n, ratio) {
    const d = document.createElement("div"); d.className = "doc-sheet"; d.dataset.p = n;
    if (ratio) d.style.aspectRatio = `1 / ${ratio}`;
    return d;
  }

  // 오른쪽: 문서의 글. 찾은 낱말을 칠하고, 누르면 그 쪽으로 간다.
  function side(parts, terms, focusText) {
    const box = $("docParts"); box.innerHTML = "";
    const flat = (s) => s.replace(/\s+/g, "");
    const needle = focusText ? flat(focusText.replace(/…/g, "")).slice(0, 40) : "";
    let target = null, lastLoc = null;
    parts.forEach((p) => {
      if (p.loc && p.loc !== lastLoc) { const l = document.createElement("div"); l.className = "pv-loc"; l.textContent = p.loc; box.appendChild(l); lastLoc = p.loc; }
      const d = document.createElement("div"); d.className = "pv-part";
      d.innerHTML = highlight(p.text, terms || []);
      const m = /^(\d+)쪽/.exec(p.loc || "");
      if (m && doc.pages) { d.classList.add("jump"); d.title = `${m[1]}쪽으로 가기`; d.addEventListener("click", () => goPage(Number(m[1]))); }
      if (!target && needle && flat(p.text).includes(needle)) { d.classList.add("hit"); target = { el: d, page: m ? Number(m[1]) : 0 }; }
      box.appendChild(d);
    });
    return target;
  }

  async function open(f, focusText, terms) {
    const mine = ++doc.seq;
    doc.urls.forEach((u) => URL.revokeObjectURL(u));
    Object.assign(doc, { f, info: null, page: 1, pages: 0, svgs: null, urls: [], busy: false });
    $("docKind").className = `badge k-${f.kind}`; $("docKind").textContent = KIND[f.kind] || f.kind;
    $("docName").textContent = f.name; $("docName").title = f.path;
    $("docTools").innerHTML = ""; $("docResult").hidden = true; $("docPageNo").hidden = true; $("docSide").hidden = true;
    pagesBox.innerHTML = `<div class="doc-wait">문서를 여는 중…</div>`; pagesBox.scrollTop = 0;
    show("doc");
    const [info, pv] = await Promise.all([api(`/api/doc/info?id=${f.id}`), api(`/api/preview?id=${f.id}`)]);
    if (mine !== doc.seq) return;
    if (!info.ok) { pagesBox.innerHTML = `<div class="no-result"><strong>문서를 열지 못했어요</strong>${esc(info.error || "")}</div>`; return; }
    doc.info = info; f = doc.f = { ...f, ...info.file };
    $("docKind").className = `badge k-${f.kind}`; $("docKind").textContent = KIND[f.kind] || f.kind; $("docName").title = f.path;
    const parts = pv.parts || [];
    let target = null;
    if (info.view === "pdf") {
      doc.pages = info.pages; pagesBox.innerHTML = "";
      for (let n = 1; n <= info.pages; n++) {
        const d = sheet(n, info.ratio);
        d.innerHTML = `<img loading="lazy" alt="${n}쪽" src="/api/doc/page?id=${f.id}&p=${n}&k=${K}&v=${Math.round(f.mtime || 0)}">`;
        pagesBox.appendChild(d);
      }
      target = side(parts, terms, focusText);
      $("docSide").hidden = !parts.length;
    } else if (info.view === "hwp") {
      target = side(parts, terms, focusText);
      $("docSide").hidden = !parts.length;
      await hwp(f, mine);
      if (mine !== doc.seq) return;
    } else {
      text(parts, terms, focusText, info.note);
    }
    setPage(1); tools();
    if (target) { target.el.scrollIntoView({ block: "center" }); if (target.page) goPage(target.page); }
  }

  // 글만 있는 문서(워드·엑셀·텍스트 등): 종이 한 장에 글을 그대로 보여 준다.
  function text(parts, terms, focusText, note) {
    pagesBox.innerHTML = "";
    const d = document.createElement("div"); d.className = "doc-sheet doc-text";
    if (note) { const n = document.createElement("p"); n.className = "muted"; n.textContent = note; d.appendChild(n); }
    if (!parts.length) d.insertAdjacentHTML("beforeend", `<p class="muted">이 문서에서 읽어 둔 글이 없어요. ‘파일 열기’로 원래 프로그램에서 열어 보세요.</p>`);
    const flat = (s) => s.replace(/\s+/g, "");
    const needle = focusText ? flat(focusText.replace(/…/g, "")).slice(0, 40) : "";
    let lastLoc = null, target = null;
    parts.forEach((p) => {
      if (p.loc && p.loc !== lastLoc) { const l = document.createElement("div"); l.className = "pv-loc"; l.textContent = p.loc; d.appendChild(l); lastLoc = p.loc; }
      const e = document.createElement("div"); e.className = "pv-part"; e.innerHTML = highlight(p.text, terms || []);
      if (!target && needle && flat(p.text).includes(needle)) { e.classList.add("hit"); target = e; }
      d.appendChild(e);
    });
    pagesBox.appendChild(d);
    (target || d.querySelector("mark"))?.scrollIntoView({ block: "center" });
  }

  // 한글 문서: 파일을 받아 rhwp 로 쪽마다 그린다. 그린 쪽은 PDF로 바꿀 때 다시 쓴다.
  async function hwp(f, mine) {
    const wait = pagesBox.querySelector(".doc-wait");
    try {
      const res = await fetch(`/api/doc/raw?id=${f.id}`, { headers: { "X-Token": TOKEN } });
      if (!res.ok) throw new Error("파일을 읽지 못했습니다.");
      const bytes = new Uint8Array(await res.arrayBuffer());
      const mod = await window.Moa.hwp.rhwp();
      if (mine !== doc.seq) return;
      const d = new mod.HwpDocument(bytes);
      try {
        const n = Math.min(d.pageCount(), 500);
        doc.pages = n; const svgs = [];
        pagesBox.innerHTML = "";
        for (let i = 0; i < n; i++) {
          if (mine !== doc.seq) return;
          const svg = d.renderPageSvg(i); svgs.push(svg);
          // 그림(img)으로 넣는다: 문서에서 온 SVG 안의 스크립트나 바깥 주소는 그림 안에서는 동작하지 않는다.
          const url = URL.createObjectURL(new Blob([svg], { type: "image/svg+xml" })); doc.urls.push(url);
          const el = sheet(i + 1); el.innerHTML = `<img alt="${i + 1}쪽" src="${url}">`;
          pagesBox.appendChild(el);
          if (i === 0) setPage(1);
          if (i % 3 === 2) { $("docPageNo").textContent = `${i + 1} / ${n} 쪽 그리는 중`; await window.Moa.hwp.breathe(); }
        }
        doc.svgs = svgs;
      } finally { try { d.free(); } catch {} }
    } catch (e) {
      if (mine !== doc.seq) return;
      doc.pages = 0; doc.svgs = null;
      const pv = await api(`/api/preview?id=${f.id}`);
      if (mine !== doc.seq) return;
      $("docSide").hidden = true;
      text(pv.parts || [], [], "", "이 한글 문서는 쪽 모양으로 보여 드리지 못해 글만 보여 드려요.");
      if (wait) wait.remove();
    }
  }

  function result(r) {
    const box = $("docResult"); box.hidden = false;
    const o = r.outputs[0];
    box.innerHTML = `<strong>✓ 저장했어요</strong><span class="jf-name"></span><span class="muted">${fmtSize(o.size || 0)}</span><button class="btn small primary" data-a="open">열기</button><button class="btn small" data-a="reveal">폴더에서 보기</button><button class="icon" data-a="x" aria-label="닫기">✕</button>`;
    box.querySelector(".jf-name").textContent = o.name;
    box.onclick = (e) => { const a = e.target.closest("[data-a]")?.dataset.a; if (a === "x") box.hidden = true; else if (a) openFile(o.path, a === "reveal"); };
  }
  async function upload(op, blob, name, opts) {
    const { job } = await api("/api/job/new", {});
    const u = await window.Moa.hwp.postRaw(`/api/job/upload?job=${job}`, blob, { "X-Name": encodeURIComponent(name), "X-Rel": encodeURIComponent(name), "Content-Type": "application/octet-stream" });
    if (!u.ok) throw new Error(u.error || "파일을 준비하지 못했습니다.");
    return api("/api/job/run", { job, op, opts: opts || {} });
  }
  const stem = (n) => n.replace(/\.[^.]+$/, "");

  $("docTools").addEventListener("click", async (e) => {
    const id = e.target.closest("[data-do]")?.dataset.do, f = doc.f, i = doc.info;
    if (!id || !f) return;
    if (id === "open" || id === "reveal") return openFile(f.path, id === "reveal");
    if (doc.busy) return;
    doc.busy = true; $("docResult").hidden = true;
    document.querySelectorAll("#docTools [data-do]").forEach((b) => (b.disabled = true));
    say("바꾸는 중… 잠시만요");
    try {
      let r;
      if (id === "topdf" && i.view === "hwp") {
        if (!doc.svgs) throw new Error("이 한글 문서는 모아가 그리지 못해 PDF로 바꿀 수 없어요.");
        r = await upload("conv.topdf", new Blob([JSON.stringify(doc.svgs)]), f.name + ".svgpages");
      } else if (id === "topdf") r = await api("/api/doc/act", { id: f.id, op: "conv.topdf" });
      else if (id === "toword") r = await api("/api/doc/act", { id: f.id, op: "conv.pdf2docx" });
      else if (id === "tohwp") {
        const res = await fetch(`/api/doc/raw?id=${f.id}`, { headers: { "X-Token": TOKEN } });
        if (!res.ok) throw new Error("파일을 읽지 못했습니다.");
        const up = await window.Moa.hwp.pdfToHwp({ file: new File([await res.blob()], f.name) }, { format: "hwpx" }, say);
        r = await upload("conv.save", up.blob, up.name);
      } else if (id === "page-pdf" && i.view === "hwp") {
        r = await upload("conv.topdf", new Blob([JSON.stringify([doc.svgs[doc.page - 1]])]), f.name + ".svgpages", { name: `${stem(f.name)} ${doc.page}쪽` });
      } else if (id === "page-pdf") r = await api("/api/doc/act", { id: f.id, op: "pdf.extract", opts: { pages: String(doc.page), name: `${stem(f.name)} ${doc.page}쪽` } });
      else if (id === "page-img") r = await api("/api/doc/act", { id: f.id, op: "pdf.pageimage", opts: { pages: String(doc.page) } });
      if (!r || !r.ok) throw new Error(r?.error || "바꾸지 못했습니다.");
      result(r);
    } catch (err) { toast(err.message || "바꾸지 못했습니다."); }
    doc.busy = false; say("");
    document.querySelectorAll("#docTools [data-do]").forEach((b) => (b.disabled = false));
  });
  $("docBack").addEventListener("click", () => window.Moa.back());
  window.Moa.openDoc = open;
})();
