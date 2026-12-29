// Never store vehicle records or authenticated responses in the offline cache.
// stamp-sw.mjs writes a hash of this build into the marker after Vite runs.
const CACHE = "touareg-shell-__BUILD_ID__";
self.addEventListener("install", (e) =>
  e.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE);
      const html = await fetch("/", { cache: "reload" });
      const paths = [
        ...(await html.clone().text()).matchAll(
          /(?:src|href)="(\/assets\/[^"]+)"/g,
        ),
      ].map((m) => m[1]);
      await cache.addAll([
        ...paths,
        "/touareg-cr.webp",
        "/icon.svg",
        "/vw.svg",
        "/manifest.webmanifest",
        "/192.png",
        "/512.png",
        "/vw-180.png",
        "/vw-192.png",
        "/vw-512.png",
        "/vw-maskable-512.png",
      ]);
      await cache.put("/", html);
      await self.skipWaiting();
    })(),
  ),
);
self.addEventListener("activate", (e) => {
  e.waitUntil(
    (async () => {
      for (const key of await caches.keys())
        if (key.startsWith("touareg-shell-") && key !== CACHE)
          await caches.delete(key);
      await self.clients.claim();
    })(),
  );
});
self.addEventListener("fetch", (e) => {
  const u = new URL(e.request.url);
  if (
    u.origin !== location.origin ||
    u.pathname.startsWith("/api/") ||
    e.request.method !== "GET"
  )
    return;
  e.respondWith(
    fetch(e.request).catch(() =>
      caches.match(e.request.mode === "navigate" ? "/" : e.request),
    ),
  );
});

function decodePushKey(value) {
  const padding = "=".repeat((4 - (value.length % 4)) % 4);
  const raw = atob(
    (value + padding).replace(/-/g, "+").replace(/_/g, "/"),
  );
  return Uint8Array.from(raw, (char) => char.charCodeAt(0));
}

self.addEventListener("push", (e) => {
  let payload = { title: "云·途锐", body: "车辆有新的提醒", url: "/" };
  if (e.data) {
    try {
      payload = { ...payload, ...e.data.json() };
    } catch {
      payload.body = e.data.text() || payload.body;
    }
  }
  e.waitUntil(
    self.registration.showNotification(payload.title || "云·途锐", {
      body: payload.body || "车辆有新的提醒",
      icon: "/vw-192.png",
      badge: "/vw-192.png",
      tag: typeof payload.tag === "string" ? payload.tag : undefined,
      data: { url: typeof payload.url === "string" ? payload.url : "/" },
    }),
  );
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  let target;
  try {
    target = new URL(
      e.notification.data?.url || "/",
      self.location.origin,
    ).href;
  } catch {
    target = self.location.origin + "/";
  }
  e.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({
        type: "window",
        includeUncontrolled: true,
      });
      const existing =
        windows.find((client) => client.url === target) ||
        windows.find(
          (client) => new URL(client.url).origin === self.location.origin,
        );
      if (existing) return existing.focus();
      return self.clients.openWindow(target);
    })(),
  );
});

self.addEventListener("pushsubscriptionchange", (e) => {
  e.waitUntil(
    (async () => {
      try {
        const statusResponse = await fetch("/api/push/status", {
          cache: "no-store",
        });
        if (!statusResponse.ok) return;
        const status = await statusResponse.json();
        if (!status.configured || !status.publicKey) return;
        let subscription =
          await self.registration.pushManager.getSubscription();
        if (subscription) {
          try {
            await subscription.unsubscribe();
          } catch {
            // The push service may already have invalidated it.
          }
        }
        subscription = await self.registration.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: decodePushKey(status.publicKey),
        });
        const data = subscription.toJSON();
        await fetch("/api/push/subscribe", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            endpoint: data.endpoint,
            keys: data.keys,
          }),
        });
      } catch {
        // The page will offer to re-enable notifications on the next visit.
      }
    })(),
  );
});
