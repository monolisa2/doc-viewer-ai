// 모아 모바일: 인터넷이 없어도 앱이 열리게 화면 파일만 넣어 둔다. 다른 주소(AI 서비스)는 건드리지 않는다.
const CACHE = "moa-m-7";
const FILES = ["./", "manifest.webmanifest", "icon.svg", "icon-192.png", "stt.js", "../Freesentation-4Regular.woff2", "../Freesentation-6SemiBold.woff2", "../Freesentation-8ExtraBold.woff2"];
self.addEventListener("install", (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES)).then(() => self.skipWaiting())); });
self.addEventListener("activate", (e) => { e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  // 다른 앱(전화기의 음성 녹음 앱 등)에서 '공유 → 모아'로 보낸 녹음: 잠시 넣어 두고 앱을 연다
  if (e.request.method === "POST" && u.origin === location.origin && u.pathname.endsWith("/share")) {
    e.respondWith((async () => {
      try {
        const f = await e.request.formData(), file = f.getAll("audio").find((x) => x && x.size);
        if (file) await (await caches.open("moa-share")).put("shared-audio", new Response(file, { headers: { "Content-Type": file.type || "audio/mp4", "X-Name": encodeURIComponent(file.name || "공유한 녹음") } }));
      } catch { /* 못 받으면 그냥 앱을 연다 */ }
      return Response.redirect(new URL("./?shared=1", self.registration.scope).href, 303);
    })());
    return;
  }
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  if (u.pathname.startsWith("/__native/")) return;   // 안드로이드 앱이 직접 내주는 녹음 파일: 손대지 않는다
  if (u.pathname.startsWith("/api/") || u.pathname.startsWith("/v1/")) return;   // 허브 자료는 늘 새로(옛 응답을 보여 주면 메모가 되돌아간다)
  e.respondWith(fetch(e.request).then((r) => { if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); } return r; }).catch(() => caches.match(e.request, { ignoreSearch: true })));
});
