// Measures horizontal page overflow on the empty page, Standard view and AI debug view, and names the widest elements.
import { spawn } from 'node:child_process';
const [, , chrome, image, profile, ...widths] = process.argv;
const proc = spawn(chrome, ['--headless=new', '--remote-debugging-port=9335', `--user-data-dir=${profile}`, '--no-first-run', '--disable-gpu', 'about:blank'], { stdio: 'ignore' });
process.on('exit', () => proc.kill());
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
let t; for (let i = 0; i < 50 && !t; i++) { try { t = await (await fetch('http://127.0.0.1:9335/json/new?about:blank', { method: 'PUT' })).json(); } catch { await wait(200); } }
const ws = new WebSocket(t.webSocketDebuggerUrl); await new Promise((r) => ws.addEventListener('open', r));
let id = 0; const pend = new Map(); ws.addEventListener('message', (e) => { const m = JSON.parse(e.data); if (m.id) { pend.get(m.id)?.(m); } });
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pend.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const ev = async (x) => (await send('Runtime.evaluate', { expression: x, awaitPromise: true, returnByValue: true })).result?.result?.value;
const until = async (x) => { for (let i = 0; i < 480; i++) { if (await ev(x)) return; await wait(250); } throw new Error('timeout ' + x); };
const measure = `(() => { const vw = document.documentElement.clientWidth; const over = document.documentElement.scrollWidth - vw;
  const wide = [...document.querySelectorAll('body *')].map(el => ({ el, r: el.getBoundingClientRect() })).filter(o => o.r.right > vw + 1 && o.r.width > 0)
    .map(o => (o.el.tagName.toLowerCase() + (o.el.className && typeof o.el.className === 'string' ? '.' + o.el.className.trim().split(/\s+/).join('.') : '') + ' right=' + Math.round(o.r.right)));
  return { over, firstOffenders: [...new Set(wide)].slice(0, 6) }; })()`;
await send('Page.enable'); await send('DOM.enable'); await send('Runtime.enable');
for (const w of widths.map(Number)) {
  await send('Emulation.setDeviceMetricsOverride', { width: w, height: 1000, deviceScaleFactor: 1, mobile: w < 700 });
  await send('Page.navigate', { url: 'http://127.0.0.1:5173/#/images' }); await wait(300);
  await until(`!!document.querySelector('input[aria-label="Image files"]')`);
  const empty = await ev(measure);
  for (const [txt, on] of [['Save incidents', false], ['Collect AI debug', true]]) {
    await ev(`(() => { const i = [...document.querySelectorAll('label.switch')].find(l => l.textContent.includes('${txt}')).querySelector('input'); if (i.checked !== ${on}) i.click(); })()`);
  }
  const { root } = (await send('DOM.getDocument')).result;
  const { nodeId } = (await send('DOM.querySelector', { nodeId: root.nodeId, selector: 'input[aria-label="Image files"]' })).result;
  await send('DOM.setFileInputFiles', { nodeId, files: [image] });
  await until(`[...document.querySelectorAll('button')].some(b => b.textContent.trim().startsWith('Run detection') && !b.disabled)`);
  await ev(`[...document.querySelectorAll('button')].find(b => b.textContent.trim().startsWith('Run detection')).click()`);
  await until(`!!document.querySelector('article.image-result')`); await wait(500);
  const standard = await ev(measure);
  await ev(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'AI debug view').click()`); await wait(400);
  const debug = await ev(measure);
  console.log(JSON.stringify({ width: w, empty, standard, debug }, null, 1));
  await ev(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Clear all')?.click()`); await wait(200);
}
process.exit(0);
