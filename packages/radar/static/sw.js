// Always try the network first. The saved copy is only for when there is none.
const NAME='radar-1',SHELL=['./','icon-192.png','manifest.webmanifest'];
self.addEventListener('install',e=>{self.skipWaiting();e.waitUntil(caches.open(NAME).then(c=>c.addAll(SHELL)).catch(()=>{}))});
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(n=>n!==NAME).map(n=>caches.delete(n)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',e=>{
  if(e.request.mode!=='navigate')return;
  e.respondWith((async()=>{
    const cache=await caches.open(NAME);
    try{const r=await fetch(e.request,{cache:'no-cache',signal:AbortSignal.timeout(12000)});if(r.ok)cache.put('./',r.clone());return r}
    catch(err){return await cache.match('./')||Response.error()}
  })());
});
