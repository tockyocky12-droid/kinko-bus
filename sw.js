// きんこうバスナビ（錦江町のバス）：オフラインでも開けるようにするための仕組み（錦江町森林ナビの sw.js を元にしている）
// 更新のたびに VER を上げる（index.html の APP_VER と必ず同じにする）
const VER='v66';
const BASE=new URL(self.registration.scope).pathname; // 例：/kinko-bus/
const PFX='bus';                                       // 同じサイトにある森林ナビ・防災ナビの保存分と分けるための名前の頭
const SHELL=PFX+'-shell-'+VER;
const STATIC=PFX+'-static-v1';  // 地図の部品（Leaflet）：版番号つきのフォルダなので、アプリを更新しても消さない
const TILES=PFX+'-tiles-v1';    // 一度見た背景の地図画像
const SAVED='gsi-saved-v1';     // 森林ナビの「地図を端末に保存」で保存した画像（読むだけ。ここでは消さない）
const SHELL_FILES=['./','./index.html','./data/timetable.js','./data/stops.js','./data/fares.js','./data/special.js','./manifest.webmanifest','./icon-192.png','./icon-512.png'];
const STATIC_FILES=['./lib/leaflet-1.9.4/leaflet.css','./lib/leaflet-1.9.4/leaflet.js'];
const TILE_MAX=2000;            // 背景の地図画像を覚えておく枚数の上限

// 本体は、同じ版のファイルが全部そろったときだけ入れ替える（v64〜）。1つでも取れなければ失敗にして、前の版をそのまま使う（次に開いたときにやり直す）
async function installShell(){
  const got=await Promise.all(SHELL_FILES.map(async u=>{const r=await fetch(u+'?v='+VER,{cache:'reload',credentials:'same-origin'});if(!r.ok)throw new Error(u+' '+r.status);return [u,r]}));
  for(const [u,r] of got)if(u==='./index.html'&&!(await r.clone().text()).includes("APP_VER='"+VER+"'"))throw new Error('版がそろっていない');
  const c=await caches.open(SHELL);await Promise.all(got.map(([u,r])=>c.put(u,r)));
}
self.addEventListener('install',e=>{
  e.waitUntil(Promise.all([installShell(),
    caches.open(STATIC).then(c=>Promise.all(STATIC_FILES.map(async u=>{if(!(await c.match(u)))await c.add(u)})))
  ]).then(()=>self.skipWaiting()));
});
self.addEventListener('activate',e=>{
  e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k.startsWith(PFX+'-')&&![SHELL,STATIC,TILES].includes(k)).map(k=>caches.delete(k))))
    .then(()=>self.clients.claim()));
});

// 本体：保存してある版をすぐに出す（電波が弱くても待たせない）。新しい版は sw.js の更新で裏でまとめて取り、そろったら画面側で読み直す（v64〜）
async function shellFirst(req){
  const c=await caches.open(SHELL),m=(await c.match(req,{ignoreSearch:true}))||(req.mode==='navigate'?await c.match('./index.html'):null);
  return m||fetch(req);
}
// 地図画像：保存分を先に使う。中身の見えない形（opaque）は保存しない（Chromeは1件を約7MBとして数え、容量不足の原因になる）
async function cacheFirst(req,cacheName,max){
  const c=await caches.open(cacheName);
  let m=await c.match(req);
  if(!m&&cacheName===TILES){try{if(await caches.has(SAVED))m=await (await caches.open(SAVED)).match(req.url)}catch(_){}} // 無いときに空の保存場所を作らない
  if(m&&m.type==='opaque'){c.delete(req).catch(()=>{});m=null}
  if(m)return m;
  const r=await fetch(req);

  // 404（海の上など、地図画像のない場所）も覚えておき、毎回問い合わせない（通信量の節約）。画面は粗い画像で代わりに出す
  if(r&&r.type!=='opaque'&&(r.ok||(cacheName===TILES&&r.status===404))){c.put(req,r.clone()).then(()=>{if(max)trimCache(c,max)}).catch(()=>{})}
  return r;
}
let trimming=false;
async function trimCache(c,max){
  if(trimming)return;trimming=true;
  try{const keys=await c.keys();if(keys.length>max){for(const k of keys.slice(0,keys.length-max))await c.delete(k)}}finally{trimming=false}
}

self.addEventListener('fetch',e=>{
  const req=e.request;if(req.method!=='GET')return;
  const u=new URL(req.url);
  if(u.origin===location.origin){
    if(req.mode==='navigate'||u.pathname===BASE||u.pathname===BASE+'index.html'||u.pathname===BASE+'manifest.webmanifest'){e.respondWith(shellFirst(req));return}
    if(u.pathname.startsWith(BASE+'lib/')){e.respondWith(cacheFirst(req,STATIC));return}
    if(u.pathname.startsWith(BASE)){e.respondWith(shellFirst(req));return}
    return;
  }
  if(u.hostname==='cyberjapandata.gsi.go.jp'&&req.mode==='cors'){e.respondWith(cacheFirst(req,TILES,TILE_MAX));return}
  // それ以外（中身の見えない形で読むときなど）は、そのまま通す
});
