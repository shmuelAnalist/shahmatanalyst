/* ShahmatAnalyst – a tiny service worker. It only lets the phone install the app;
   it does not keep copies of files, so every update on GitHub reaches the phone at once. */
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  if (e.request.mode !== 'navigate') return;          // engine, Python, chess.com etc. go straight to the network
  e.respondWith(fetch(e.request).catch(() => new Response(
    '<meta charset="utf-8"><meta name="viewport" content="width=device-width"><p dir="rtl" style="font:18px system-ui;padding:30px;text-align:center">אין חיבור לאינטרנט.<br>התחבר ונסה שוב.</p>',
    { headers: { 'Content-Type': 'text/html; charset=utf-8' } })));
});
