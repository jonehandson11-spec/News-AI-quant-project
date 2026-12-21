// GitHub Pages carries a checked-in snapshot. The service accepts only signed
// exports. A small metadata request avoids downloading a large unchanged chart.
const origin = 'https://news-price-query-en.onrender.com/api/board-';
const folders = {backtest:'gvs04', predict:'predict'};
async function get(url, timeout) {
  const controller = new AbortController();
  const id = setTimeout(() => controller.abort(), timeout);
  try {
    const r = await fetch(url, {cache:'no-store', credentials:'omit', referrerPolicy:'no-referrer',
                                redirect:'error', signal:controller.signal});
    if (!r.ok) throw Error('Feed unavailable');
    return await r.json();
  } finally { clearTimeout(id); }
}
function check(data, name) {
  const q = data?.queries;
  const valid = name === 'predict'
    ? q?.paper?.rows?.length && !q.walk && !q.hours && q.paper.rows.every(r =>
        r.known && r.known <= data.at && r.actual != null && r.target <= r.known)
    : q?.walk?.rows?.length && q?.hours?.rows?.length && !q.paper;
  if (!data.history?.checked || !Number.isFinite(Date.parse(data.at)) || !valid)
    throw Error('Unexpected snapshot');
  return data;
}
async function decode(doc, name) {
  if (doc.schema !== 1 || doc.monitor !== name || doc.payload.length > 8388608)
    throw Error('Unexpected feed');
  const bytes = Uint8Array.from(atob(doc.payload), s=>s.charCodeAt(0));
  const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
  const raw = await new Response(stream).arrayBuffer();
  const digest = new Uint8Array(await crypto.subtle.digest('SHA-256', raw));
  if (Array.from(digest, b=>b.toString(16).padStart(2,'0')).join('') !== doc.sha256)
    throw Error('Digest mismatch');
  const data = check(JSON.parse(new TextDecoder().decode(raw)), name);
  if (data.at !== doc.at) throw Error('Clock mismatch');
  return data;
}
export function watch(name, draw) {
  if (!Object.hasOwn(folders, name)) throw Error('Unknown monitor');
  const url = origin + name;
  let latest = null, currentHash = '', state = '', polling = false, closed = false, missed = false;
  function show(data, next) {
    if (closed || (latest === data && state === next)) return;
    if (latest && (!data || latest.at > data.at ||
        (latest.at === data.at && latest.history.checked > data.history.checked))) return;
    latest = data;
    state = next;
    draw(data, next);
  }
  async function poll() {
    if (closed || polling) return;
    polling = true;
    try {
      const m = await get(url+'?meta=1', 14000);
      if (m.monitor !== name || m.schema !== 1 || !m.sha256 || (latest && latest.at > m.at))
        throw Error('Stale feed');
      if (latest && m.sha256 === currentHash) { show(latest,'online'); return; }
      const doc = await get(url, 30000);
      const data = await decode(doc,name);
      if (latest && (latest.at > data.at || (latest.at === data.at && latest.history.checked > data.history.checked)))
        throw Error('Stale feed');
      currentHash = doc.sha256;
      show(data, 'online');
    } catch {
      if (latest || missed) show(latest, latest ? 'cached' : 'offline');
      missed = true;
    } finally { polling = false; }
  }
  get(new URL('./'+folders[name]+'/results.json', import.meta.url), 25000)
    .then(snap => { if (!latest) show(check(snap,name),'cached'); })
    .catch(() => { if (!latest && missed) show(null,'offline'); missed = true; });
  const visible = () => { if (!document.hidden) poll(); };
  const id = setInterval(visible,60000);
  document.addEventListener('visibilitychange', visible);
  window.addEventListener('online', visible);
  poll();
  return () => {
    closed = true; clearInterval(id);
    document.removeEventListener('visibilitychange',visible);
    window.removeEventListener('online', visible);
  };
}
