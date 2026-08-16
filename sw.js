// 材料价格库 · Service Worker（满足 PWA 可安装 + 静态资源缓存）
const CACHE = "mpa-v1";
const ASSETS = ["icon.svg", "icon-180.png", "icon-192.png", "icon-512.png", "manifest.webmanifest"];

self.addEventListener("install", (e) => {
  e.waitUntil(
    caches.open(CACHE).then((c) => c.addAll(ASSETS).catch(() => {})).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (u.origin !== location.origin) return;        // 跨域(如 tesseract CDN) 不处理
  if (e.request.method !== "GET") return;
  if (u.pathname.startsWith("/api/")) return;       // 接口永远走网络，保证数据最新
  // 同源静态资源：缓存优先，缺失则联网并写入缓存（离线也能打开壳）
  e.respondWith(
    caches.match(e.request).then((r) => {
      if (r) return r;
      return fetch(e.request).then((resp) => {
        if (resp && resp.ok) {
          const cp = resp.clone();
          caches.open(CACHE).then((c) => c.put(e.request, cp));
        }
        return resp;
      });
    })
  );
});
