// 도구 화면: 화면 캡처(꾸미기·녹화), PDF 도구, 압축, 메모. 서버(127.0.0.1)와만 통신한다.
(() => {
  const { TOKEN, $, api, esc, toast, openFile, fmtDate, fmtSize, hooks } = window.Moa;
  const K = encodeURIComponent(TOKEN);
  const postRaw = async (path, body, headers = {}) => (await fetch(path, { method: "POST", headers: { "X-Token": TOKEN, ...headers }, body })).json();
  document.querySelectorAll("[data-outdir]").forEach((b) => b.addEventListener("click", async () => { const r = await api("/api/outdir/open", {}); if (!r.ok) toast(r.error || "폴더를 열지 못했습니다."); }));

  // ═════════════ 화면 캡처
  const cap = { items: [], version: -1, waitNew: false, cur: null, busy: false };
  const fileUrl = (it) => `/api/capture/file?name=${encodeURIComponent(it.name)}&k=${K}&v=${Math.round(it.mtime * 1000)}`;
  const isGif = (it) => /\.(gif|mp4)$/i.test(it.name);
  const isVideo = (it) => /\.mp4$/i.test(it.name);

  async function loadCaptures() {
    const r = await api("/api/capture/list");
    const firstBefore = cap.items[0]?.name;
    cap.items = r.items || []; cap.version = r.version;
    const g = $("capGrid"); g.innerHTML = "";
    if (!cap.items.length) g.innerHTML = `<div class="no-result"><strong>아직 찍은 그림이 없어요</strong>위의 단추로 화면을 찍어 보세요.</div>`;
    cap.items.forEach((it) => {
      const el = document.createElement("button"); el.className = "cap-item card"; el.setAttribute("data-testid", "cap-item");
      el.innerHTML = `<span class="cap-thumb">${isVideo(it) ? `<video muted preload="metadata" src="${fileUrl(it)}#t=0.1"></video>` : `<img loading="lazy" alt="" src="${fileUrl(it)}">`}${isGif(it) ? `<i>${isVideo(it) ? "동영상" : "GIF"}</i>` : ""}</span><span class="cap-name">${esc(it.name)}</span><span class="cap-meta">${fmtSize(it.size)} · ${fmtDate(it.mtime)}</span>`;
      el.addEventListener("click", () => openEditor(it));
      g.appendChild(el);
    });
    if (cap.openNewRec) {
      cap.openNewRec = false;
      if (cap.items[0] && cap.items[0].name !== firstBefore && isGif(cap.items[0])) { openEditor(cap.items[0]); toast("녹화를 저장했어요."); }
    }
    if (cap.waitNew && cap.items[0] && cap.items[0].name !== firstBefore) {
      cap.waitNew = false;
      if ((await api("/api/settings")).afterCapture === "clip") toast("찍어서 클립보드에 넣었어요."); else openEditor(cap.items[0]);
    }
  }

  async function shoot(mode) {
    if (cap.busy) return;
    cap.busy = true;
    const tile = { region: "capRegion", full: "capFull", window: "capWindow", scroll: "capScroll" }[mode];
    $(tile)?.classList.add("busy");
    try {
      const r = await api("/api/capture/shot", { mode, delay: Number($("capDelay").value) });
      if (!r.ok) return toast(r.error || "찍지 못했습니다.");
      if (r.pending) { cap.waitNew = true; return; }
      await loadCaptures();
      if (!r.crop && (await api("/api/settings")).afterCapture === "clip") return toast(r.copied ? "찍어서 클립보드에 넣었어요." : "찍어서 저장했어요.");
      await openEditor(r.item, r.crop ? "crop" : null);
      toast(r.crop ? "쓸 부분을 끌어서 잘라 주세요." : r.copied ? "찍어서 클립보드에도 넣었어요." : "찍었어요.");
    } finally { cap.busy = false; $(tile)?.classList.remove("busy"); }
  }
  $("capRegion").addEventListener("click", () => shoot("region"));
  $("capFull").addEventListener("click", () => shoot("full"));
  $("capWindow").addEventListener("click", () => shoot("window"));
  $("capScroll").addEventListener("click", () => shoot("scroll"));
  $("capFolder").addEventListener("click", async () => { const r = await api("/api/open", { path: `${window.Moa.state.status.outDir}`, reveal: false }); if (!r.ok) toast(r.error); });
  // 녹화: 누르면 3·2·1 을 세고 시작한다(창이 숨기 때문에 무슨 일이 일어날지 먼저 알려 준다).
  const secsText = () => $("capSecs").selectedOptions[0].textContent;
  function countdown(title, text, n = 3) {
    return new Promise((done) => {
      const box = $("countdown"); box.hidden = false;
      $("countTitle").textContent = title; $("countText").textContent = text; $("countNum").textContent = n;
      const end = (ok) => { clearInterval(t); box.hidden = true; $("countCancel").onclick = null; done(ok); };
      const t = setInterval(() => { n -= 1; if (n <= 0) end(true); else $("countNum").textContent = n; }, 1000);
      $("countCancel").onclick = () => end(false);
    });
  }
  $("capRec").addEventListener("click", async () => {
    const rec = window.Moa.state.status?.capture.rec;
    if (rec?.saving || cap.counting) return;
    if (rec?.running) { await api("/api/record/stop", {}); return window.Moa.refresh(); }
    $("capRecErr").hidden = true;
    const hk = (window.Moa.state.status?.hotkeys || []).find((h) => h.includes("녹화 멈춤"))?.split(" ")[0];
    cap.counting = true;
    const go = await countdown("곧 화면 전체를 녹화해요", `이 창은 숨고, 화면 맨 위 가운데에 ‘녹화 중 · 멈추기’ 줄이 뜹니다. ${secsText()} 뒤 자동으로 끝나요.${hk ? ` (멈추기: ${hk})` : ""}`);
    cap.counting = false;
    if (!go) return;
    const r = await api("/api/record/start", { seconds: Number($("capSecs").value), kind: $("capKind").value, sound: $("capSound").checked });
    if (!r.ok) { $("capRecErr").textContent = r.error || "녹화하지 못했습니다."; $("capRecErr").hidden = false; return; }
    cap.waitRec = true; cap.recVer = window.Moa.state.status?.capture.version; window.Moa.refresh();
  });
  const syncRecOpts = () => { $("capSoundRow").hidden = $("capKind").value !== "mp4"; };
  $("capKind").addEventListener("change", syncRecOpts); syncRecOpts();
  hooks.status.push((s) => {
    const rec = s.capture.rec;
    $("recCard").classList.toggle("live", rec.running); $("recCard").classList.toggle("saving", rec.saving);
    $("capRecLabel").textContent = rec.running ? `멈추기 · ${Math.ceil(rec.left)}초 남음` : rec.saving ? "저장하는 중…" : "녹화 시작";
    $("capRec").disabled = rec.saving;
    ["capKind", "capSecs", "capSound"].forEach((id) => ($(id).disabled = rec.running || rec.saving));
    const hkStop = s.hotkeys.find((h) => h.includes("녹화 멈춤"))?.split(" ")[0];
    $("capRecSub").textContent = rec.running ? "녹화하고 있어요. 끝나면 결과가 바로 열립니다." : rec.saving ? "녹화를 파일로 만들고 있어요. 길게 찍었으면 조금 걸립니다."
      : `누르면 3초 뒤 화면 전체를 녹화합니다. 녹화하는 동안 이 창은 숨고, 화면 위쪽에 ‘녹화 중 · 멈추기’ 줄이 떠요.${hkStop ? ` 멈추기: ${hkStop}` : ""}`;
    document.querySelectorAll("kbd[data-hk]").forEach((k) => { const h = s.hotkeys.find((x) => x.includes(k.dataset.hk)); k.hidden = !h; k.textContent = h ? h.split(" ")[0] : ""; });
    const win = s.platform === "win32";
    $("capWindow").hidden = !win; $("capScroll").hidden = !(win && s.window); $("edOcr").hidden = !win || !cap.cur || isGif(cap.cur);
    $("capKind").querySelector("[value=mp4]").disabled = !win;
    if (rec.error && rec.error !== cap.recErr) { $("capRecErr").textContent = rec.error; $("capRecErr").hidden = false; toast(rec.error); }
    cap.recErr = rec.error;
    if (cap.waitRec && !rec.running && !rec.saving && s.capture.version !== cap.recVer) { cap.waitRec = false; cap.openNewRec = true; window.Moa.show("capture"); }
    const hkQuick = s.hotkeys.find((h) => h.includes("빠른 찾기"));
    $("capHotkeys").hidden = !hkQuick;
    $("capHotkeys").textContent = "단축키는 ‘설정’에서 바꿀 수 있어요.";
    if (s.capture.version !== cap.version && !$("view-capture").hidden && $("capEdit").hidden) loadCaptures();
    else if (s.capture.version !== cap.version && cap.waitNew) { window.Moa.show("capture"); }
  });
  hooks.show.push((v) => { if (v === "capture" && $("capEdit").hidden) loadCaptures(); if (v === "notes") loadNotes(); });

  // ───────── 꾸미기
  const TOOLS = [["rect", "네모"], ["arrow", "화살표"], ["pen", "펜"], ["hl", "형광펜"], ["text", "글자"], ["mosaic", "모자이크"], ["crop", "자르기"]];
  const COLORS = ["#e5252a", "#ff9f0a", "#ffd60a", "#12a150", "#3b5bfd", "#171a21", "#ffffff"];
  const ed = { tool: "rect", color: COLORS[0], undo: [], dirty: false, start: null, pts: [], textAt: null };
  const cv = $("edCanvas"), ov = $("edOver"), cx = cv.getContext("2d"), ox = ov.getContext("2d");
  $("edTools").innerHTML = TOOLS.map(([k, l]) => `<button type="button" class="chip" role="radio" data-tool="${k}">${l}</button>`).join("");
  $("edColors").innerHTML = COLORS.map((c) => `<button type="button" class="swatch" role="radio" aria-label="색 ${c}" data-color="${c}" style="background:${c}"></button>`).join("");
  function syncBar() {
    document.querySelectorAll("#edTools .chip").forEach((b) => { b.classList.toggle("on", b.dataset.tool === ed.tool); b.setAttribute("aria-checked", b.dataset.tool === ed.tool); });
    document.querySelectorAll("#edColors .swatch").forEach((b) => { b.classList.toggle("on", b.dataset.color === ed.color); b.setAttribute("aria-checked", b.dataset.color === ed.color); });
    $("edUndo").disabled = !ed.undo.length;
  }
  $("edTools").addEventListener("click", (e) => { const b = e.target.closest("[data-tool]"); if (b) { commitText(); ed.tool = b.dataset.tool; syncBar(); } });
  $("edColors").addEventListener("click", (e) => { const b = e.target.closest("[data-color]"); if (b) { ed.color = b.dataset.color; syncBar(); } });

  async function openEditor(it, tool) {
    cap.cur = it; ed.undo = []; ed.dirty = false; ed.tool = tool || "rect";
    $("edName").value = it.name.replace(/\.[^.]+$/, "");
    $("capHome").hidden = true; $("capEdit").hidden = false;
    const gif = isGif(it);
    $("edWrap").hidden = gif; $("edGif").hidden = !gif || isVideo(it); $("edVideo").hidden = !isVideo(it); $("ocrBox").hidden = true;
    $("edOcr").hidden = gif || window.Moa.state.status?.platform !== "win32";
    if (isVideo(it)) { $("edVideo").src = fileUrl(it); return; }
    ["edTools", "edColors", "edSize", "edUndo", "edSave", "edCopy"].forEach((id) => ($(id).hidden = gif));
    if (gif) { $("edGif").src = fileUrl(it); return; }
    const img = new Image();
    await new Promise((ok, no) => { img.onload = ok; img.onerror = no; img.src = fileUrl(it); }).catch(() => toast("그림을 열지 못했습니다."));
    if (!img.naturalWidth) return closeEditor(true);
    cv.width = ov.width = img.naturalWidth; cv.height = ov.height = img.naturalHeight;
    cx.drawImage(img, 0, 0);
    syncBar();
  }
  function closeEditor(force) {
    if (!force && ed.dirty && !confirm("저장하지 않은 꾸미기가 있어요. 저장하지 않고 나갈까요?")) return;
    $("edText").hidden = true; ed.textAt = null; $("edVideo").pause(); $("edVideo").removeAttribute("src");
    $("capEdit").hidden = true; $("capHome").hidden = false; cap.cur = null;
    loadCaptures();
  }
  $("edBack").addEventListener("click", () => closeEditor(false));
  async function renameCur() {
    const inp = $("edName"), cur = cap.cur;
    if (!cur) return;
    const want = inp.value.trim(), now = cur.name.replace(/\.[^.]+$/, "");
    if (!want || want === now) { inp.value = now; return; }
    const r = await api("/api/file/rename", { path: cur.path, name: want });
    if (!r.ok) { toast(r.error || "이름을 바꾸지 못했습니다."); inp.value = now; return; }
    if (cap.cur === cur) { cap.cur = r.item; inp.value = r.item.name.replace(/\.[^.]+$/, ""); }
    toast("이름을 바꿨어요.");
  }
  $("edName").addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") { e.preventDefault(); $("edName").blur(); } if (e.key === "Escape") { $("edName").value = cap.cur ? cap.cur.name.replace(/\.[^.]+$/, "") : ""; $("edName").blur(); } });
  $("edName").addEventListener("change", renameCur);

  const scale = () => Math.max(1, cv.width / 1200);
  const lw = () => Number($("edSize").value) * scale();
  const pos = (e) => { const r = ov.getBoundingClientRect(); return { x: (e.clientX - r.left) * ov.width / r.width, y: (e.clientY - r.top) * ov.height / r.height }; };
  const box = (a, b) => ({ x: Math.round(Math.min(a.x, b.x)), y: Math.round(Math.min(a.y, b.y)), w: Math.round(Math.abs(a.x - b.x)), h: Math.round(Math.abs(a.y - b.y)) });
  function snapshot() {
    const c = document.createElement("canvas"); c.width = cv.width; c.height = cv.height; c.getContext("2d").drawImage(cv, 0, 0);
    ed.undo.push(c); if (ed.undo.length > 15) ed.undo.shift();
    ed.dirty = true; syncBar();
  }
  function undo() {
    const c = ed.undo.pop(); if (!c) return;
    cv.width = ov.width = c.width; cv.height = ov.height = c.height; cx.drawImage(c, 0, 0); syncBar();
  }
  $("edUndo").addEventListener("click", undo);

  function stroke(ctx, tool, a, b, pts) {
    ctx.save();
    ctx.strokeStyle = ctx.fillStyle = ed.color; ctx.lineWidth = lw(); ctx.lineCap = ctx.lineJoin = "round";
    if (tool === "rect") { const r = box(a, b); ctx.lineJoin = "miter"; ctx.strokeRect(r.x, r.y, r.w, r.h); }
    else if (tool === "arrow") {
      const ang = Math.atan2(b.y - a.y, b.x - a.x), head = Math.max(12 * scale(), lw() * 3.2);
      const end = { x: b.x - Math.cos(ang) * head * 0.8, y: b.y - Math.sin(ang) * head * 0.8 };
      ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(end.x, end.y); ctx.stroke();
      ctx.beginPath(); ctx.moveTo(b.x, b.y);
      ctx.lineTo(b.x - head * Math.cos(ang - 0.45), b.y - head * Math.sin(ang - 0.45));
      ctx.lineTo(b.x - head * Math.cos(ang + 0.45), b.y - head * Math.sin(ang + 0.45));
      ctx.closePath(); ctx.fill();
    } else if (tool === "pen" || tool === "hl") {
      if (tool === "hl") { ctx.globalAlpha = 0.35; ctx.lineWidth = lw() * 4; ctx.lineCap = "butt"; }
      ctx.beginPath(); ctx.moveTo(pts[0].x, pts[0].y); pts.slice(1).forEach((p) => ctx.lineTo(p.x, p.y)); ctx.stroke();
    } else { // 모자이크·자르기: 범위만 보여 준다
      const r = box(a, b);
      if (tool === "crop") { ctx.fillStyle = "rgba(10,14,30,.45)"; ctx.fillRect(0, 0, ov.width, ov.height); ctx.clearRect(r.x, r.y, r.w, r.h); }
      ctx.setLineDash([6 * scale(), 4 * scale()]); ctx.lineWidth = 1.5 * scale(); ctx.strokeStyle = "#7262d0"; ctx.strokeRect(r.x, r.y, r.w, r.h);
    }
    ctx.restore();
  }
  function mosaic(r) {
    const cell = Math.max(8, Math.round(12 * scale())), w = Math.max(1, Math.round(r.w / cell)), h = Math.max(1, Math.round(r.h / cell));
    const t = document.createElement("canvas"); t.width = w; t.height = h;
    t.getContext("2d").drawImage(cv, r.x, r.y, r.w, r.h, 0, 0, w, h);
    cx.save(); cx.imageSmoothingEnabled = false; cx.drawImage(t, 0, 0, w, h, r.x, r.y, r.w, r.h); cx.restore();
  }
  ov.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    if (ed.tool === "text") { commitText(); return startText(e); }
    ov.setPointerCapture(e.pointerId); ed.start = pos(e); ed.pts = [ed.start];
  });
  ov.addEventListener("pointermove", (e) => {
    if (!ed.start) return;
    const p = pos(e); ed.pts.push(p);
    ox.clearRect(0, 0, ov.width, ov.height); stroke(ox, ed.tool, ed.start, p, ed.pts);
  });
  ov.addEventListener("pointerup", (e) => {
    if (!ed.start) return;
    const a = ed.start, b = pos(e), r = box(a, b); ed.start = null;
    ox.clearRect(0, 0, ov.width, ov.height);
    const moved = r.w > 3 || r.h > 3;
    if (ed.tool === "pen" || ed.tool === "hl") { if (ed.pts.length > 1) { snapshot(); stroke(cx, ed.tool, a, b, ed.pts); } return; }
    if (!moved) return;
    if (ed.tool === "mosaic") { if (r.w > 3 && r.h > 3) { snapshot(); mosaic(r); } return; }
    if (ed.tool === "crop") {
      if (r.w < 8 || r.h < 8) return;
      snapshot();
      const t = document.createElement("canvas"); t.width = r.w; t.height = r.h; t.getContext("2d").drawImage(cv, r.x, r.y, r.w, r.h, 0, 0, r.w, r.h);
      cv.width = ov.width = r.w; cv.height = ov.height = r.h; cx.drawImage(t, 0, 0);
      ed.tool = "rect"; syncBar(); return;
    }
    snapshot(); stroke(cx, ed.tool, a, b, ed.pts);
  });
  function startText(e) {
    const r = $("edWrap").getBoundingClientRect(), t = $("edText");
    ed.textAt = pos(e);
    const px = (Number($("edSize").value) * 3 + 12), z = Number(document.body.style.zoom) || 1;
    Object.assign(t.style, { left: `${(e.clientX - r.left) / z}px`, top: `${(e.clientY - r.top) / z - px * 0.7}px`, color: ed.color, fontSize: `${px}px` });
    t.value = ""; t.hidden = false; setTimeout(() => t.focus(), 0);
  }
  function commitText() {
    const t = $("edText"); if (t.hidden || !ed.textAt) return;
    const text = t.value.trim(), at = ed.textAt; t.hidden = true; ed.textAt = null;
    if (!text) return;
    snapshot();
    const r = ov.getBoundingClientRect(), px = (Number($("edSize").value) * 3 + 12) * ov.width / r.width;
    cx.save(); cx.font = `600 ${px}px Freesentation, "Malgun Gothic", sans-serif`; cx.textBaseline = "middle";
    cx.lineWidth = px / 6; cx.lineJoin = "round"; cx.strokeStyle = ed.color === "#ffffff" ? "#171a21" : "#ffffff";
    cx.strokeText(text, at.x, at.y); cx.fillStyle = ed.color; cx.fillText(text, at.x, at.y); cx.restore();
  }
  $("edText").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); commitText(); } if (e.key === "Escape") { e.stopPropagation(); $("edText").hidden = true; ed.textAt = null; } });
  $("edText").addEventListener("blur", commitText);
  document.addEventListener("keydown", (e) => {
    if ($("capEdit").hidden || $("view-capture").hidden || e.target === $("edText") || e.target === $("edName")) return;
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z") { e.preventDefault(); undo(); }
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); save(); }
    if (e.key === "Escape") closeEditor(false);
  });

  const toBlob = () => new Promise((ok) => cv.toBlob(ok, "image/png"));
  async function save(quiet) {
    commitText();
    if (!cap.cur || isGif(cap.cur)) return false;
    const r = await postRaw(`/api/capture/save?name=${encodeURIComponent(cap.cur.name)}`, await toBlob(), { "Content-Type": "image/png" });
    if (!r.ok) { toast(r.error || "저장하지 못했습니다."); return false; }
    cap.cur = r.item; ed.dirty = false;
    if (!quiet) toast("저장했어요.");
    return true;
  }
  $("edSave").addEventListener("click", () => save());
  $("edCopy").addEventListener("click", async () => {
    commitText();
    if (window.Moa.state.status?.platform === "win32") {
      if (ed.dirty && !(await save(true))) return;
      const r = await api("/api/capture/copy", { name: cap.cur.name });
      return toast(r.ok ? "클립보드에 복사했어요. 붙여넣기(Ctrl+V) 하면 됩니다." : "복사하지 못했습니다.");
    }
    try { await navigator.clipboard.write([new ClipboardItem({ "image/png": await toBlob() })]); toast("클립보드에 복사했어요."); }
    catch { toast("이 환경에서는 복사할 수 없어요. 저장한 뒤 파일을 써 주세요."); }
  });
  $("edOcr").addEventListener("click", async () => {
    if (!cap.cur) return;
    if (ed.dirty && !(await save(true))) return;
    $("edOcr").disabled = true; $("edOcr").textContent = "읽는 중…";
    const r = await api("/api/capture/ocr", { name: cap.cur.name });
    $("edOcr").disabled = false; $("edOcr").textContent = "글자 읽기";
    if (!r.ok) return toast(r.error || "글자를 읽지 못했습니다.");
    $("ocrText").value = r.text || ""; $("ocrBox").hidden = false;
    $("ocrNote").textContent = r.text ? (r.lang && !/^ko/i.test(r.lang) ? "한국어 인식기가 없어 영어로 읽었어요" : "틀린 글자가 있을 수 있어요") : "읽을 글자를 찾지 못했어요";
    $("ocrBox").scrollIntoView({ block: "nearest", behavior: "smooth" });
  });
  const copyText = async (text) => { try { await navigator.clipboard.writeText(text); } catch { const t = $("ocrText"); t.select(); document.execCommand("copy"); } toast("복사했어요."); };
  $("ocrCopy").addEventListener("click", () => copyText($("ocrText").value));
  $("ocrClose").addEventListener("click", () => ($("ocrBox").hidden = true));
  $("edReveal").addEventListener("click", () => cap.cur && openFile(cap.cur.path, true));
  $("edDelete").addEventListener("click", async () => {
    if (!cap.cur || !confirm("이 그림을 지울까요?")) return;
    await api("/api/capture/delete", { name: cap.cur.name }); toast("지웠어요."); closeEditor(true);
  });

  // ═════════════ 파일 작업(PDF·압축): 파일을 넣고 → 할 일을 고르고 → 실행하면 결과 폴더에 저장된다
  const PDF_EXT = ["pdf"], IMG_EXT = ["png", "jpg", "jpeg", "gif", "bmp", "webp"];
  const extOf = (n) => (n.includes(".") ? n.split(".").pop().toLowerCase() : "");
  function jobPanel(root, ops) {
    const st = { op: ops[0], files: [], running: false };
    const ico = (o) => `<span class="op-ico" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="${o.icon}"/></svg></span>`;
    root.innerHTML = `<div class="job-pick">
        <h3 class="sec">무엇을 할까요?</h3>
        <div class="op-grid" role="list">${ops.map((o) => `<button type="button" class="op-tile" role="listitem" data-op="${o.id}">${ico(o)}<strong>${o.label}</strong><span>${o.tip}</span></button>`).join("")}</div>
      </div>
      <div class="job-work" hidden>
      <div class="job-head"><button type="button" class="btn" data-back>← 다른 작업</button><span class="job-title"></span></div>
      <div class="card job-body">
        <p class="job-desc"></p>
        <div class="drop" tabindex="0"><span class="drop-ico" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M12 15V4M8 8l4-4 4 4M4 15v4h16v-4"/></svg></span><strong>여기에 파일을 끌어다 놓으세요</strong><span class="drop-sub"></span>
          <div class="drop-btns"><button type="button" class="btn" data-pick="files">파일 고르기</button><button type="button" class="btn" data-pick="folder" hidden>폴더 고르기</button></div>
          <input type="file" multiple hidden data-in="files"><input type="file" webkitdirectory hidden data-in="folder"></div>
        <ul class="job-files" data-testid="job-files"></ul>
        <div class="job-opts"></div>
        <div class="job-run"><button type="button" class="btn primary big" data-run data-testid="job-run"></button><button type="button" class="btn" data-clear>비우기</button><span class="muted job-state"></span></div>
        <p class="error" hidden></p>
      </div>
      <div class="card job-result" hidden data-testid="job-result"></div>
      </div>`;
    const q = (sel) => root.querySelector(sel);
    const err = (m) => { q(".error").hidden = !m; q(".error").textContent = m || ""; };

    function render() {
      q(".job-title").innerHTML = `${ico(st.op)}<strong>${st.op.label}</strong>`;
      q(".job-desc").textContent = st.op.desc;
      q("[data-run]").title = st.files.length ? "" : "먼저 파일을 넣어 주세요";
      const nameIn = q(".job-opts [name=name]");
      if (nameIn) { const multi = st.op.perFile && st.files.length > 1; nameIn.disabled = multi; nameIn.placeholder = multi ? "파일이 여러 개면 알아서 정해요" : "비워 두면 알아서 정해요"; }
      q(".drop-sub").textContent = st.op.accept ? `${st.op.accept.map((x) => x.toUpperCase()).join(", ")} 파일` : "어떤 파일이든";
      q("[data-pick=folder]").hidden = !st.op.folder;
      q("[data-in=files]").accept = st.op.accept ? st.op.accept.map((x) => "." + x).join(",") : "";
      q("[data-run]").textContent = st.running ? "하는 중…" : st.op.run;
      q("[data-run]").disabled = st.running || !st.files.length;
      q("[data-clear]").hidden = !st.files.length;
      const ul = q(".job-files"); ul.innerHTML = "";
      st.files.forEach((f, i) => {
        const li = document.createElement("li");
        li.innerHTML = `<span class="num">${i + 1}</span><span class="jf-name" title="${esc(f.rel)}">${esc(f.rel)}</span><span class="muted">${fmtSize(f.file.size)}</span>
          ${st.op.order ? `<button type="button" class="icon" data-mv="-1" aria-label="위로" ${i ? "" : "disabled"}>↑</button><button type="button" class="icon" data-mv="1" aria-label="아래로" ${i < st.files.length - 1 ? "" : "disabled"}>↓</button>` : ""}
          <button type="button" class="icon" data-rm aria-label="빼기">✕</button>`;
        li.addEventListener("click", (e) => {
          const mv = e.target.closest("[data-mv]");
          if (mv) { const j = i + Number(mv.dataset.mv); [st.files[i], st.files[j]] = [st.files[j], st.files[i]]; render(); }
          if (e.target.closest("[data-rm]")) { st.files.splice(i, 1); render(); }
        });
        ul.appendChild(li);
      });
    }
    function setOp(id) {
      st.op = ops.find((o) => o.id === id) || ops[0];
      q(".job-opts").innerHTML = (st.op.opts || "") + `<label class="opt-name">저장할 이름<input name="name" autocomplete="off" spellcheck="false"></label>`;
      const before = st.files.length;
      if (st.op.accept) st.files = st.files.filter((f) => st.op.accept.includes(extOf(f.file.name)));
      if (st.files.length < before) toast("이 작업에 맞지 않는 파일은 뺐어요.");
      err(""); render();
    }
    function add(list) {
      let skipped = 0;
      list.forEach(({ file, rel }) => {
        if (st.op.accept && !st.op.accept.includes(extOf(file.name))) return void skipped++;
        if (!st.files.some((f) => f.rel === rel && f.file.size === file.size)) st.files.push({ file, rel });
      });
      if (skipped) toast(`${st.op.accept.map((x) => x.toUpperCase()).join("·")} 파일만 넣을 수 있어요. ${skipped}개는 뺐어요.`);
      err(""); q(".job-result").hidden = true; render();
    }
    const step = (work) => { q(".job-pick").hidden = work; q(".job-work").hidden = !work; };
    q(".op-grid").addEventListener("click", (e) => { const b = e.target.closest("[data-op]"); if (b) { q(".job-result").hidden = true; setOp(b.dataset.op); step(true); } });
    q("[data-back]").addEventListener("click", () => { if (!st.running) step(false); });
    root.querySelectorAll("[data-pick]").forEach((b) => b.addEventListener("click", () => q(`[data-in=${b.dataset.pick}]`).click()));
    root.querySelectorAll("[data-in]").forEach((inp) => inp.addEventListener("change", () => {
      add(Array.from(inp.files).map((f) => ({ file: f, rel: f.webkitRelativePath || f.name }))); inp.value = "";
    }));
    const drop = q(".drop");
    ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("over"); }));
    ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, () => drop.classList.remove("over")));
    drop.addEventListener("drop", async (e) => {
      e.preventDefault();
      const entries = Array.from(e.dataTransfer.items || []).map((i) => i.webkitGetAsEntry?.()).filter(Boolean);
      if (!entries.length) return add(Array.from(e.dataTransfer.files).map((f) => ({ file: f, rel: f.name })));
      const out = [];
      const walk = async (en, prefix) => {
        if (en.isFile) { const f = await new Promise((ok, no) => en.file(ok, no)).catch(() => null); if (f) out.push({ file: f, rel: prefix + en.name }); return; }
        if (!st.op.folder) return;
        const rd = en.createReader();
        for (;;) { const batch = await new Promise((ok) => rd.readEntries(ok, () => ok([]))); if (!batch.length) break; for (const c of batch) await walk(c, `${prefix}${en.name}/`); }
      };
      for (const en of entries) await walk(en, "");
      add(out);
    });
    q("[data-clear]").addEventListener("click", () => { st.files = []; q(".job-result").hidden = true; err(""); render(); });
    q("[data-run]").addEventListener("click", async () => {
      if (st.running || !st.files.length) return;
      st.running = true; err(""); q(".job-result").hidden = true; render();
      const state = q(".job-state");
      try {
        const opts = {};
        root.querySelectorAll(".job-opts [name]").forEach((el) => (opts[el.name] = el.value));
        const { job } = await api("/api/job/new", {});
        for (let i = 0; i < st.files.length; i++) {
          const f = st.files[i];
          const say = (t) => (state.textContent = `${t} ${i + 1}/${st.files.length}`);
          say("파일 준비");
          // prep: 서버에 보내기 전에 화면에서 먼저 해 둘 일(한글 문서 읽기 등)
          const up = st.op.prep ? await st.op.prep(f, opts, say) : { blob: f.file, name: f.file.name, rel: f.rel };
          const r = await postRaw(`/api/job/upload?job=${job}`, up.blob, { "X-Name": encodeURIComponent(up.name), "X-Rel": encodeURIComponent(up.rel || up.name), "Content-Type": "application/octet-stream" });
          if (!r.ok) throw new Error(r.error || "파일을 읽지 못했습니다.");
        }
        state.textContent = "처리하는 중…";
        const r = await api("/api/job/run", { job, op: st.op.serverOp || st.op.id, opts });
        if (!r.ok) throw new Error(r.error || "처리하지 못했습니다.");
        showResult(r);
        st.files = [];
      } catch (e) { err(e.message || "처리하지 못했습니다."); }
      st.running = false; state.textContent = ""; render();
    });
    function showResult(r) {
      const box = q(".job-result"); box.hidden = false;
      box.innerHTML = `<div class="jr-head"><strong>✓ 다 됐어요</strong><span class="muted">${r.count}개 · ${esc(r.folder)}</span><button type="button" class="btn small" data-folder>폴더 열기</button></div><ul></ul>`;
      box.querySelector("[data-folder]").addEventListener("click", () => openFile(r.folder, false));
      const ul = box.querySelector("ul");
      r.outputs.slice(0, 30).forEach((o) => {
        const li = document.createElement("li");
        li.innerHTML = `<span class="jf-name">${o.dir ? "📁 " : ""}${esc(o.name)}</span>${o.dir ? "" : `<span class="muted">${fmtSize(o.size)}</span>`}<button type="button" class="btn small primary" data-a="open">열기</button><button type="button" class="btn small" data-a="rename">이름 바꾸기</button><button type="button" class="btn small" data-a="reveal">폴더에서 보기</button>`;
        li.addEventListener("click", async (e) => {
          const a = e.target.closest("[data-a]")?.dataset.a;
          if (!a) return;
          if (a !== "rename") return openFile(o.path, a === "reveal");
          const nameEl = li.querySelector(".jf-name");
          const inp = document.createElement("input"); inp.className = "rename-in"; inp.value = o.dir ? o.name : o.name.replace(/\.[^.]+$/, "");
          nameEl.replaceChildren(inp); inp.focus(); inp.select();
          let done = false;
          const finish = async (apply) => {
            if (done) return; done = true;
            if (apply && inp.value.trim()) {
              const rr = await api("/api/file/rename", { path: o.path, name: inp.value.trim() });
              if (rr.ok) { o.path = rr.item.path; o.name = rr.item.name; toast("이름을 바꿨어요."); } else toast(rr.error || "이름을 바꾸지 못했습니다.");
            }
            nameEl.textContent = (o.dir ? "📁 " : "") + o.name;
          };
          inp.addEventListener("keydown", (ev) => { if (ev.key === "Enter") finish(true); if (ev.key === "Escape") finish(false); });
          inp.addEventListener("blur", () => finish(true));
        });
        ul.appendChild(li);
      });
      if (r.count > 30) { const li = document.createElement("li"); li.className = "muted"; li.textContent = `… 그 밖에 ${r.count - 30}개`; ul.appendChild(li); }
      box.scrollIntoView({ block: "nearest", behavior: "smooth" });
    }
    setOp(ops[0].id);
  }

  const pagesOpt = (label, hint) => `<label>${label}<input name="pages" placeholder="예: 1-3, 5, 8-" autocomplete="off"></label><span class="muted">${hint}</span>`;
  jobPanel($("pdfJob"), [
    { id: "pdf.merge", icon: "M4 4h6v7H4zM14 4h6v7h-6zM7 11v3h10v-3M12 14v2M7 16h10v4H7z", tip: "여러 PDF를 하나로", label: "합치기", run: "하나로 합치기", accept: PDF_EXT, order: true, desc: "여러 PDF를 위에서부터 순서대로 하나로 붙입니다. 화살표로 순서를 바꿀 수 있어요." },
    { id: "pdf.extract", icon: "M6 3h8l4 4v14H6zM14 3v4h4M9 14h6M13 11.5l2.5 2.5-2.5 2.5", tip: "필요한 쪽만 새 PDF로", perFile: true, label: "쪽 뽑기", run: "뽑아서 저장", accept: PDF_EXT, desc: "필요한 쪽만 골라 새 PDF로 만듭니다.", opts: pagesOpt("뽑을 쪽", "‘8-’은 8쪽부터 끝까지") },
    { id: "pdf.split", icon: "M4 4h6v16H4zM14 4h6v16h-6zM12 3v2M12 8v2M12 13v2M12 18v3", tip: "여러 PDF로 쪼개기", perFile: true, label: "나누기", run: "나누기", accept: PDF_EXT, desc: "정한 쪽 수마다 잘라 여러 PDF로 나눕니다.", opts: `<label>몇 쪽씩<input name="every" type="number" min="1" value="1"></label>` },
    { id: "pdf.rotate", icon: "M20 12a8 8 0 1 1-2.4-5.7M20 4v5h-5", tip: "누운 쪽 바로 세우기", perFile: true, label: "돌리기", run: "돌려서 저장", accept: PDF_EXT, desc: "누워 있는 쪽을 바로 세웁니다.", opts: `<label>방향<select name="degrees"><option value="90">오른쪽으로 90도</option><option value="270">왼쪽으로 90도</option><option value="180">거꾸로(180도)</option></select></label>${pagesOpt("돌릴 쪽", "비워 두면 모든 쪽")}` },
    { id: "pdf.delete", icon: "M6 3h8l4 4v14H6zM14 3v4h4M9.5 12l5 5M14.5 12l-5 5", tip: "필요 없는 쪽 빼기", perFile: true, label: "쪽 지우기", run: "지우고 저장", accept: PDF_EXT, desc: "필요 없는 쪽을 빼고 새 PDF로 만듭니다. 원본은 그대로 둡니다.", opts: pagesOpt("지울 쪽", "예: 2, 5-7") },
    { id: "pdf.compress", icon: "M12 3v6M9 6l3 3 3-3M12 21v-6M9 18l3-3 3 3M4 12h16", tip: "파일을 가볍게", perFile: true, label: "용량 줄이기", run: "줄여서 저장", accept: PDF_EXT, desc: "안에 든 사진을 줄여 파일을 가볍게 만듭니다. 글자는 그대로예요. 사진이 없는 문서는 거의 줄지 않습니다.", opts: `<label>사진 품질<select name="quality"><option value="75">좋게 (조금 줄임)</option><option value="60" selected>보통</option><option value="40">작게 (많이 줄임)</option></select></label>` },
    { id: "pdf.lock", icon: "M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3M12 14.5v2", tip: "열 때 암호 묻기", perFile: true, label: "암호 걸기", run: "암호 걸어 저장", accept: PDF_EXT, desc: "열 때 암호를 물어보는 PDF로 만듭니다. 암호를 잊으면 되찾을 방법이 없어요.", opts: `<label>암호<input name="password" type="password" placeholder="4글자 이상" autocomplete="new-password"></label>` },
    { id: "pdf.unlock", icon: "M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 6.7-1.4M12 14.5v2", tip: "암호 없이 열리게", perFile: true, label: "암호 풀기", run: "암호 없이 저장", accept: PDF_EXT, desc: "암호를 아는 PDF를, 암호 없이 열리는 PDF로 다시 저장합니다.", opts: `<label>지금 암호<input name="password" type="password" autocomplete="off"></label>` },
    { id: "pdf.images", icon: "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4M8.5 9h.01", tip: "PDF를 그림 파일로", perFile: true, label: "그림으로", run: "그림으로 저장", accept: PDF_EXT, desc: "쪽마다 그림 파일 한 장으로 저장합니다.", opts: `<label>형식<select name="format"><option value="png">PNG (선명)</option><option value="jpg">JPG (작은 용량)</option></select></label><label>선명도<select name="dpi"><option value="100">화면용</option><option value="150" selected>보통</option><option value="300">인쇄용</option></select></label>` },
    { id: "pdf.fromimages", icon: "M8 4h12v11H8zM4 8v12h13M8 12l4-4 4 4 2-2 2 2", tip: "그림 여러 장을 PDF로", label: "그림 → PDF", run: "PDF로 만들기", accept: IMG_EXT, order: true, desc: "그림 여러 장을 위에서부터 순서대로 PDF 한 개로 묶습니다." },
    { id: "pdf.text", icon: "M5 5h14M12 5v14M9 19h6", tip: "글자만 텍스트로", perFile: true, label: "글자 뽑기", run: "글자만 저장", accept: PDF_EXT, desc: "PDF 안의 글자만 텍스트 파일(.txt)로 저장합니다. 스캔한 PDF는 글자가 없어 안 됩니다." },
  ]);
  // ═════════════ 문서 변환. 한글 문서는 화면 안에서 rhwp(함께 들어 있는 엔진)가 읽는다.
  let rhwpP = null;
  const rhwp = () => (rhwpP = rhwpP || (async () => {
    const cvx = document.createElement("canvas").getContext("2d");
    globalThis.measureTextWidth = (font, text) => { cvx.font = font; return cvx.measureText(text).width; };
    const mod = await import("/vendor/rhwp/rhwp.js");
    await mod.default({ module_or_path: "/vendor/rhwp/rhwp_bg.wasm" });
    return mod;
  })().catch((e) => { rhwpP = null; throw new Error("한글 문서를 다루는 부분을 불러오지 못했습니다."); }));
  const breathe = () => new Promise((ok) => setTimeout(ok, 20));   // 화면이 멈춘 듯 보이지 않게 글자를 그릴 틈을 준다
  const HWP = ["hwp", "hwpx"];
  async function hwpToPages(f, opts, say) {
    if (!HWP.includes(extOf(f.file.name))) return { blob: f.file, name: f.file.name, rel: f.rel };
    say("한글 문서 읽는 중"); await breathe();
    const mod = await rhwp();
    let doc;
    try { doc = new mod.HwpDocument(new Uint8Array(await f.file.arrayBuffer())); }
    catch { throw new Error(`한글 문서를 읽지 못했습니다: ${f.file.name} (손상되었거나 암호·보안이 걸린 문서일 수 있어요)`); }
    try {
      const n = doc.pageCount();
      if (n > 500) throw new Error(`500쪽이 넘는 문서는 바꾸지 못합니다: ${f.file.name}`);
      const svgs = [];
      for (let i = 0; i < n; i++) { svgs.push(doc.renderPageSvg(i)); if (i % 5 === 4) { say(`쪽 그리는 중 ${i + 1}/${n} ·`); await breathe(); } }
      return { blob: new Blob([JSON.stringify(svgs)]), name: f.file.name + ".svgpages" };
    } finally { try { doc.free(); } catch {} }
  }
  async function pdfToHwp(f, opts, say) {
    say("PDF 읽는 중"); await breathe();
    const mod = await rhwp();
    let doc;
    try { doc = mod.HwpDocument.importPdf(new Uint8Array(await f.file.arrayBuffer()), {}); }
    catch { throw new Error(`이 PDF는 한글로 바꾸지 못했습니다: ${f.file.name} (암호가 걸렸거나 손상된 파일일 수 있어요)`); }
    try {
      const hwp = opts.format === "hwp";
      return { blob: new Blob([hwp ? doc.exportHwp() : doc.exportHwpx()]), name: f.file.name.replace(/\.pdf$/i, "") + (hwp ? ".hwp" : ".hwpx") };
    } finally { try { doc.free(); } catch {} }
  }
  window.Moa.hwp = { rhwp, hwpToPages, pdfToHwp, postRaw, breathe };
  const boxNote = `<span class="muted">모양은 비슷하게 옮기지만, 글이 글상자로 나뉘어 고치기 불편할 수 있어요. 스캔한 PDF는 그림으로만 옮겨집니다.</span>`;
  jobPanel($("convJob"), [
    { id: "conv.topdf", icon: "M6 3h8l4 4v14H6zM14 3v4h4M9 13h6M9 17h6", tip: "한글·워드·엑셀·파워포인트 → PDF", perFile: true, label: "PDF로 바꾸기", run: "PDF로 바꾸기", accept: ["hwp", "hwpx", "doc", "docx", "xls", "xlsx", "ppt", "pptx"], prep: hwpToPages,
      desc: "한글 문서는 모아가 직접 바꿉니다. 워드·엑셀·파워포인트는 이 PC에 깔린 MS Office(없으면 LibreOffice)를 써서 바꿉니다." },
    { id: "conv.pdf2docx", icon: "M4 5h7v14H4zM13 9h7M13 13h7M13 17h5M6.5 9l1 5 1-3 1 3 1-5", tip: "PDF를 고칠 수 있는 워드로", perFile: true, label: "PDF → 워드", run: "워드로 바꾸기", accept: PDF_EXT,
      desc: "PDF를 워드(DOCX) 문서로 바꿉니다. 이 PC에 깔린 MS 워드(없으면 LibreOffice)를 씁니다.", opts: boxNote },
    { id: "conv.pdf2hwp", serverOp: "conv.save", icon: "M4 5h7v14H4zM13 9h7M13 13h7M13 17h5M6 9v6M9 9v6M6 12h3", tip: "PDF를 한글 문서로", perFile: true, label: "PDF → 한글", run: "한글로 바꾸기", accept: PDF_EXT, prep: pdfToHwp,
      desc: "PDF를 한글 문서로 바꿉니다.", opts: `<label>형식<select name="format"><option value="hwpx">HWPX (새 형식)</option><option value="hwp">HWP</option></select></label>${boxNote}` },
  ]);

  jobPanel($("zipJob"), [
    { id: "zip.make", icon: "M4 8h16v12H4zM3 4h18v4H3zM10 12h4", tip: "파일·폴더를 하나로 묶기", label: "압축하기", run: "ZIP으로 묶기", folder: true, desc: "파일이나 폴더를 압축 파일 하나로 묶습니다. 암호를 걸려면 형식을 7z로 골라 주세요.", opts: `<label>형식<select name="format"><option value="zip">ZIP</option><option value="7z">7z</option></select></label><label>암호<input name="password" type="password" placeholder="7z일 때만" autocomplete="new-password"></label>` },
    { id: "zip.extract", icon: "M4 12v8h16v-8M12 15V4M8 8l4-4 4 4", tip: "ZIP·7z·RAR 풀기", perFile: true, label: "풀기", run: "압축 풀기", accept: ["zip", "7z", "rar", "tar", "gz", "tgz", "bz2", "tbz2", "xz", "txz", "iso", "cab", "lzh", "arj"], desc: "ZIP·7z·RAR·TAR·ISO 파일을 같은 이름의 폴더로 풉니다. (알집 ALZ·EGG는 풀지 못합니다.)", opts: `<label>암호<input name="password" type="password" placeholder="암호가 있을 때만" autocomplete="off"></label>` },
  ]);

  // ═════════════ 동영상 받기
  const vid = { shown: null };
  $("videoForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    $("videoError").hidden = true; $("videoDone").hidden = true; vid.shown = null;
    const r = await api("/api/video/start", { url: $("videoUrl").value.trim(), quality: $("videoQuality").value });
    if (!r.ok) { $("videoError").textContent = r.error; $("videoError").hidden = false; return; }
    vid.started = true; window.Moa.refresh();
  });
  $("videoCancel").addEventListener("click", () => api("/api/video/cancel", {}));
  hooks.status.push((s) => {
    const v = s.video;
    $("videoProg").hidden = !v.running; $("videoGo").disabled = v.running;
    if (v.running) { $("videoTitle").textContent = v.title || "받을 준비를 하는 중…"; $("videoPct").textContent = `${v.percent}%${v.speed ? " · " + v.speed : ""}`; $("videoBar").style.width = `${v.percent}%`; return; }
    if (!vid.started) return;
    if (v.error) { $("videoError").textContent = v.error; $("videoError").hidden = false; vid.started = false; }
    else if (v.file && vid.shown !== v.file.path) {
      vid.shown = v.file.path; vid.started = false; $("videoUrl").value = "";
      const box = $("videoDone"); box.hidden = false;
      box.innerHTML = `<div class="jr-head"><strong>✓ 다 받았어요</strong><span class="muted">${esc(v.file.name)} · ${fmtSize(v.file.size)}</span><button type="button" class="btn small primary" data-a="open">열기</button><button type="button" class="btn small" data-a="reveal">폴더에서 보기</button></div>`;
      box.onclick = (e) => { const a = e.target.closest("[data-a]")?.dataset.a; if (a) openFile(v.file.path, a === "reveal"); };
    }
  });

  // ═════════════ 파일 정리
  const clean = { tab: "large", picked: new Set(), loadedDupes: false };
  const cleanRow = (f, checked) => `<label class="clean-row"><input type="checkbox" data-path="${esc(f.path)}" ${checked ? "checked" : ""}><span class="jf-name" title="${esc(f.path)}"><b>${esc(f.name)}</b><em>${esc(f.path.replace(/[\\/][^\\/]*$/, ""))}</em></span><span class="muted">${fmtSize(f.size)} · ${fmtDate(f.mtime)}</span><button type="button" class="btn small" data-a="open">열기</button><button type="button" class="btn small" data-a="reveal">폴더에서 보기</button></label>`;
  function syncPicked() {
    clean.picked = new Set(Array.from(document.querySelectorAll("#cleanList input:checked")).map((i) => i.dataset.path));
    const win = window.Moa.state.status?.platform === "win32";
    $("cleanRecycle").disabled = !clean.picked.size || !win;
    $("cleanRecycle").textContent = clean.picked.size ? `고른 파일 ${clean.picked.size}개 휴지통으로` : "고른 파일 휴지통으로";
    $("cleanRecycle").title = win ? "" : "Windows 에서만 됩니다";
  }
  async function loadClean() {
    document.querySelectorAll("#cleanTabs .tab").forEach((b) => b.classList.toggle("on", b.dataset.tab === clean.tab));
    $("dupeStart").hidden = clean.tab !== "dupes";
    const list = $("cleanList");
    if (clean.tab === "large") {
      const r = await api("/api/clean/large");
      $("cleanState").textContent = r.files.length ? "큰 순서대로 100개까지 보여 줘요." : "";
      list.innerHTML = r.files.length ? `<div class="card clean-group">${r.files.map((f) => cleanRow(f, false)).join("")}</div>` : `<div class="no-result"><strong>아직 살펴본 파일이 없어요</strong>‘내 폴더’에서 폴더를 추가해 주세요.</div>`;
    } else {
      const r = await api("/api/clean/dupes");
      if (r.running) { $("cleanState").textContent = `내용을 비교하는 중 ${r.done}/${r.total}`; list.innerHTML = ""; return; }
      if (!r.groups) { $("cleanState").textContent = ""; list.innerHTML = `<div class="no-result"><strong>내용이 똑같은 파일을 찾아볼까요?</strong>크기가 같은 파일끼리 내용을 끝까지 비교합니다. 파일이 많으면 시간이 걸려요.</div>`; return; }
      const waste = r.groups.reduce((a, g) => a + g.size * (g.files.length - 1), 0);
      $("cleanState").textContent = r.groups.length ? `${r.groups.length}묶음 · 정리하면 ${fmtSize(waste)} 비울 수 있어요. 묶음마다 가장 오래된 하나만 남기도록 골라 두었어요.` : "";
      list.innerHTML = r.groups.length ? r.groups.map((g) => `<div class="card clean-group"><div class="cg-head">똑같은 파일 ${g.files.length}개 · 하나에 ${fmtSize(g.size)}</div>${g.files.map((f, i) => cleanRow(f, i > 0)).join("")}</div>`).join("") : `<div class="no-result"><strong>똑같은 파일이 없어요</strong>깔끔합니다.</div>`;
    }
    syncPicked();
  }
  $("cleanTabs").addEventListener("click", (e) => { const b = e.target.closest("[data-tab]"); if (b) { clean.tab = b.dataset.tab; loadClean(); } });
  $("dupeStart").addEventListener("click", async () => { const r = await api("/api/clean/dupes", {}); if (!r.ok) toast(r.error); clean.wait = true; window.Moa.refresh(); loadClean(); });
  $("cleanList").addEventListener("change", syncPicked);
  $("cleanList").addEventListener("click", (e) => {
    const a = e.target.closest("[data-a]"); if (!a) return;
    e.preventDefault(); openFile(a.closest(".clean-row").querySelector("input").dataset.path, a.dataset.a === "reveal");
  });
  $("cleanRecycle").addEventListener("click", async () => {
    const paths = Array.from(clean.picked);
    if (!paths.length || !confirm(`파일 ${paths.length}개를 휴지통으로 보낼까요?\n휴지통에서 되살릴 수 있습니다.`)) return;
    const r = await api("/api/clean/recycle", { paths });
    toast(r.ok ? `${r.count}개를 휴지통으로 보냈어요.` : r.error || "보내지 못했습니다.");
    if (r.ok && clean.tab === "dupes") { await api("/api/clean/dupes", {}); clean.wait = true; window.Moa.refresh(); }
    loadClean();
  });
  hooks.status.push((s) => {
    if ($("view-clean").hidden || clean.tab !== "dupes") return;
    if (s.dupes.running) $("cleanState").textContent = `내용을 비교하는 중 ${s.dupes.done}/${s.dupes.total}`;
    else if (clean.wait) { clean.wait = false; loadClean(); }
  });

  // ═════════════ 설정
  async function loadSettings(r) {
    r = r || await api("/api/settings");
    $("setOut").textContent = r.outDir;
    $("setAuto").checked = r.autostart; $("setAuto").disabled = !r.canAutostart;
    $("setTray").checked = r.closeToTray; $("setTray").disabled = !r.tray;
    $("setAfter").value = r.afterCapture;
    document.querySelectorAll("#setScale button").forEach((b) => { const on = Number(b.dataset.v) === r.uiScale; b.classList.toggle("on", on); b.setAttribute("aria-checked", on); b.setAttribute("role", "radio"); });
    window.Moa.scale(r.uiScale);
    $("setOcr").checked = r.ocrScans && r.canOcr; $("setOcr").disabled = !r.canOcr;
    $("setOcrImg").checked = r.ocrImages && r.canOcr; $("setOcrImg").disabled = !r.canOcr;
    $("keyList").innerHTML = Object.entries(r.hotkeyNames).map(([k, name]) => `<label>${esc(name)}<span>Ctrl+Alt+</span><input data-key="${k}" maxlength="1" value="${esc(r.hotkeys[k])}" ${r.canHotkeys ? "" : "disabled"} aria-label="${esc(name)} 글쇠"></label>`).join("");
    $("setOutBtn").hidden = r.outDirLocked;
    $("setNote").textContent = r.canAutostart ? "" : "자동 시작과 트레이는 설치한 Windows 프로그램에서만 켤 수 있어요.";
  }
  const setOpt = async (body) => { const r = await api("/api/settings", body); if (!r.ok) toast(r.error); loadSettings(r); };
  $("setAuto").addEventListener("change", () => setOpt({ autostart: $("setAuto").checked }));
  $("setTray").addEventListener("change", () => setOpt({ closeToTray: $("setTray").checked }));
  $("noticesBox").addEventListener("toggle", async () => { if ($("noticesBox").open && !$("noticesText").textContent) $("noticesText").textContent = (await api("/api/notices")).text; });
  $("setScale").addEventListener("click", (e) => { const b = e.target.closest("[data-v]"); if (b) setOpt({ uiScale: Number(b.dataset.v) }); });
  $("setAfter").addEventListener("change", () => setOpt({ afterCapture: $("setAfter").value }));
  $("setOcr").addEventListener("change", () => setOpt({ ocrScans: $("setOcr").checked }));
  $("setOcrImg").addEventListener("change", () => setOpt({ ocrImages: $("setOcrImg").checked }));
  $("keyList").addEventListener("change", async (e) => {
    const inp = e.target.closest("[data-key]"); if (!inp) return;
    const r = await api("/api/settings", { hotkeys: { [inp.dataset.key]: inp.value } });
    $("keyError").hidden = r.ok; $("keyError").textContent = r.error || "";
    if (r.ok) toast("단축키를 바꿨어요.");
    loadSettings(r); window.Moa.refresh();
  });
  $("setOutBtn").addEventListener("click", async () => {
    const s = await api("/api/settings");
    const path = s.canPick ? "pick" : prompt("결과를 저장할 폴더 경로", s.outDir);
    if (path) setOpt({ outDir: path });
  });
  hooks.show.push((v) => { if (v === "clean") loadClean(); if (v === "settings") loadSettings(); });

  // ═════════════ 메모
  const note = { id: null, pinned: false, timer: null, saving: null, q: "", grp: null, speech: "idle" };
  async function loadNotes() {
    const r = await api(`/api/notes?q=${encodeURIComponent(note.q)}${note.grp != null ? `&grp=${encodeURIComponent(note.grp)}` : ""}`);
    const gs = r.groups || [];
    if (note.grp != null && !gs.includes(note.grp)) { note.grp = null; return loadNotes(); }
    $("noteGroups").hidden = !gs.length;
    $("noteGroups").innerHTML = [`<button type="button" class="chip${note.grp == null ? " on" : ""}" data-g="">전체</button>`].concat(gs.map((g) => `<button type="button" class="chip${note.grp === g ? " on" : ""}" data-g="${esc(g)}">${esc(g)}</button>`)).join("");
    $("noteGrpList").innerHTML = gs.map((g) => `<option value="${esc(g)}">`).join("");
    const list = $("noteList"); list.innerHTML = "";
    if (!(r.notes || []).length) list.innerHTML = `<p class="muted notes-none">${note.q ? "찾는 메모가 없어요." : "아직 메모가 없어요."}</p>`;
    (r.notes || []).forEach((n) => {
      const el = document.createElement("button"); el.className = "note-item" + (n.id === note.id ? " on" : ""); el.setAttribute("data-testid", "note-item");
      const lines = n.head.split("\n").filter((x) => x.trim());
      el.innerHTML = `<strong>${n.pinned ? "📌 " : ""}${n.alarm ? "⏰ " : ""}${esc(n.title || lines[0] || "제목 없음")}</strong><span>${esc((n.title ? lines[0] : lines[1]) || "")}</span><em>${fmtDate(n.updated)}</em>`;
      el.addEventListener("click", () => openNote(n.id));
      list.appendChild(el);
    });
  }
  async function flushNote() {
    clearTimeout(note.timer); note.timer = null;
    if (note.id == null) return;
    const al = $("noteAlarm").value ? new Date($("noteAlarm").value).getTime() / 1000 : 0;
    const body = { id: note.id, title: $("noteTitle").value, body: $("noteBody").value, pinned: note.pinned, grp: $("noteGrp").value, alarm: al > 0 ? al : 0 };
    note.saving = api("/api/note/save", body);
    const r = await note.saving;
    const d = new Date();
    $("noteState").textContent = r.ok ? `저장됨 ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}` : "저장하지 못했습니다.";
  }
  const touchNote = () => { $("noteState").textContent = "적는 중…"; clearTimeout(note.timer); note.timer = setTimeout(async () => { await flushNote(); loadNotes(); }, 500); };
  async function openNote(id) {
    if (note.timer) await flushNote();
    const r = await api(`/api/note?id=${id}`);
    if (!r.ok) return toast("메모를 찾을 수 없습니다.");
    note.id = id; note.pinned = !!r.note.pinned;
    $("noteTitle").value = r.note.title; $("noteBody").value = r.note.body; $("noteGrp").value = r.note.grp || "";
    const ad = r.note.alarm ? new Date(r.note.alarm * 1000) : null;
    $("noteAlarm").value = ad ? new Date(ad.getTime() - ad.getTimezoneOffset() * 60000).toISOString().slice(0, 16) : "";
    $("notePin").textContent = note.pinned ? "고정 풀기" : "고정"; $("noteState").textContent = "";
    const au = $("noteAudio"); au.pause(); au.hidden = !r.note.hub_audio;
    if (r.note.hub_audio) au.src = `/api/hub/audio?uid=${encodeURIComponent(r.note.uid)}&k=${encodeURIComponent(TOKEN)}`; else au.removeAttribute("src");
    $("noteEdit").hidden = false; $("noteEmpty").hidden = true;
    loadNotes();
  }
  window.Moa.openNote = openNote;
  $("noteNew").addEventListener("click", async () => {
    if (note.timer) await flushNote();
    const r = await api("/api/note/save", { title: "", body: "", pinned: false, grp: note.grp || "" });
    await openNote(r.id); $("noteBody").focus();
  });
  $("noteExport").addEventListener("click", async () => {
    if (note.timer) await flushNote();
    const r = await api("/api/notes/export", {});
    if (!r.ok) return toast(r.error);
    toast(`메모 ${r.count}개를 텍스트 파일로 저장했어요.`); openFile(r.folder, false);
  });
  $("noteGroups").addEventListener("click", (e) => { const b = e.target.closest("[data-g]"); if (!b) return; note.grp = b.dataset.g || null; loadNotes(); });
  $("noteGrp").addEventListener("change", async () => { await flushNote(); loadNotes(); });
  $("noteAlarm").addEventListener("change", async () => {
    if ($("noteAlarm").value && new Date($("noteAlarm").value) < new Date()) { $("noteAlarm").value = ""; toast("지난 시각에는 알림을 걸 수 없어요."); }
    await flushNote(); loadNotes(); if ($("noteAlarm").value) toast("그 시각에 알려 드릴게요. 모아가 켜져 있어야 합니다.");
  });
  // AI로 요약·회의록·다듬기: 결과는 새 메모로 만든다(원래 메모는 그대로)
  $("noteAi").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-ai]"); if (!b || note.id == null) return;
    if (note.timer) await flushNote();
    const all = $("noteAi").querySelectorAll("button"), label = b.textContent;
    all.forEach((x) => (x.disabled = true)); b.textContent = "만드는 중…"; $("noteState").textContent = "AI가 글을 읽고 있어요. 길면 1분쯤 걸립니다.";
    const r = await api("/api/note/ai", { id: note.id, kind: b.dataset.ai });
    all.forEach((x) => (x.disabled = false)); b.textContent = label; $("noteState").textContent = "";
    if (!r.ok) return toast(r.error || "만들지 못했습니다.");
    await openNote(r.id); toast("새 메모로 만들었어요. 원래 메모는 그대로 있습니다.");
  });
  // 녹음 받아쓰기
  $("speechPick").addEventListener("click", () => $("speechFile").click());
  $("speechFile").addEventListener("change", async () => {
    const f = $("speechFile").files[0]; $("speechFile").value = ""; if (!f) return;
    $("speechBox").hidden = false; $("speechText").textContent = "파일을 넣는 중…"; $("speechBar").style.width = "3%";
    const r = await postRaw("/api/speech/upload", f, { "X-Name": encodeURIComponent(f.name), "Content-Type": "application/octet-stream" }).catch(() => ({ ok: false, error: "파일을 넣지 못했습니다." }));
    if (!r.ok) { $("speechBox").hidden = true; return toast(r.error); }
    note.speech = "work"; window.Moa.refresh();
  });
  $("speechRec").addEventListener("click", async () => {
    const on = !$("speechRec").classList.contains("on");
    const r = await api("/api/speech/rec", { on });
    if (!r.ok) toast(r.error || "녹음하지 못했습니다."); else if (!on) { note.speech = "work"; toast("녹음을 저장했어요. 이제 글로 받아씁니다."); }
    window.Moa.refresh();
  });
  hooks.status.push((s) => {
    const sp = s.speech; if (!sp) return;
    $("speechRec").classList.toggle("on", !!sp.rec); $("speechRec").textContent = sp.rec ? `■ 녹음 멈추기 ${Math.floor(sp.recSec / 60)}:${String(sp.recSec % 60).padStart(2, "0")}` : "● 지금 녹음";
    const busy = ["download", "load", "work"].includes(sp.state);
    $("speechPick").disabled = busy; $("speechRec").disabled = busy && !sp.rec;
    if (busy) {
      $("speechBox").hidden = false; note.speech = "work";
      $("speechText").textContent = sp.state === "download" ? `받아쓰기 준비 중(처음 한 번만, 약 460MB) ${sp.pct}%` : sp.state === "load" ? "받아쓰기를 시작하는 중…" : `글로 받아쓰는 중 ${sp.pct}%`;
      $("speechBar").style.width = `${Math.max(3, sp.pct)}%`;
    } else if (note.speech === "work") {
      note.speech = "idle"; $("speechBox").hidden = true;
      if (sp.state === "done" && sp.result?.note) { toast("받아쓰기가 끝났어요. 메모로 만들었습니다."); window.Moa.show("notes"); openNote(sp.result.note); }
      else if (sp.state === "error") toast(sp.error);
    }
    (s.alarms || []).forEach((a) => { toast(a.text || `⏰ 알림: ${a.title}`); });
    if ((s.alarms || []).some((a) => a.text) && !$("view-notes").hidden) loadNotes();
  });
  $("noteTitle").addEventListener("input", touchNote);
  $("noteBody").addEventListener("input", touchNote);
  $("notePin").addEventListener("click", async () => { note.pinned = !note.pinned; $("notePin").textContent = note.pinned ? "고정 풀기" : "고정"; await flushNote(); loadNotes(); });
  $("noteDelete").addEventListener("click", async () => {
    if (note.id == null || !confirm("이 메모를 지울까요?")) return;
    clearTimeout(note.timer); note.timer = null;
    await api("/api/note/delete", { id: note.id });
    note.id = null; $("noteEdit").hidden = true; $("noteEmpty").hidden = false; toast("메모를 지웠어요."); loadNotes();
  });
  let nq;
  $("noteSearch").addEventListener("input", () => { clearTimeout(nq); nq = setTimeout(() => { note.q = $("noteSearch").value.trim(); loadNotes(); }, 200); });
  addEventListener("beforeunload", () => { if (note.timer) flushNote(); });
})();
