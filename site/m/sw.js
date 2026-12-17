// 모아 모바일: 인터넷이 없어도 앱이 열리게 화면 파일만 넣어 둔다. 다른 주소(AI 서비스)는 건드리지 않는다.
const CACHE = "moa-m-3";
const FILES = ["./", "manifest.webmanifest", "icon.svg", "stt.js", "../Freesentation-4Regular.woff2", "../Freesentation-6SemiBold.woff2", "../Freesentation-8ExtraBold.woff2"];
self.addEventListener("install", (e) => { e.waitUntil(caches.open(CACHE).then((c) => c.addAll(FILES)).then(() => self.skipWaiting())); });
self.addEventListener("activate", (e) => { e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (e.request.method !== "GET" || u.origin !== location.origin) return;
  e.respondWith(fetch(e.request).then((r) => { if (r.ok) { const copy = r.clone(); caches.open(CACHE).then((c) => c.put(e.request, copy)); } return r; }).catch(() => caches.match(e.request, { ignoreSearch: true })));
});
