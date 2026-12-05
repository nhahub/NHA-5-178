// Drives headless Chrome over the DevTools protocol: upload an image (save OFF, debug ON) to the demo
// build on :4175 (temporary backend :8001, no database), open the AI debug view and take screenshots.
import { spawn } from 'node:child_process';
import { writeFileSync, mkdirSync } from 'node:fs';

const [, , chrome, image, outDir, width = '1440'] = process.argv;
mkdirSync(outDir, { recursive: true });
const port = 9333;
const proc = spawn(chrome, ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${outDir}/profile`,
  '--no-first-run', '--disable-gpu', `--window-size=${width},1000`, 'about:blank'], { stdio: 'ignore' });
process.on('exit', () => proc.kill());
process.on('unhandledRejection', (e) => { console.error(e?.message || e); process.exit(1); });
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

let target;
for (let i = 0; i < 50 && !target; i++) {
  try { target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: 'PUT' })).json(); }
  catch { await wait(200); }
}
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener('open', r));
let id = 0; const pending = new Map();
ws.addEventListener('message', (e) => { const m = JSON.parse(e.data); if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); } });
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const evaluate = async (expr) => (await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value;
const until = async (expr, ms = 60000) => { const t = Date.now(); while (Date.now() - t < ms) { if (await evaluate(expr)) return true; await wait(250); } throw new Error(`timeout: ${expr}`); };
const shot = async (name, selector) => {
  const box = await evaluate(`(() => { const r = document.querySelector(${JSON.stringify(selector)}).getBoundingClientRect();
    return { x: r.left + scrollX, y: r.top + scrollY, width: r.width, height: r.height }; })()`);
  const res = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true, clip: { ...box, scale: 1 } });
  writeFileSync(`${outDir}/${name}.png`, Buffer.from(res.result.data, 'base64'));
  console.log('saved', name, Math.round(box.width), 'x', Math.round(box.height));
};
const click = (js) => evaluate(`(${js})?.click(), true`);

await send('Page.enable'); await send('DOM.enable'); await send('Runtime.enable');
await send('Emulation.setDeviceMetricsOverride', { width: Number(width), height: 1000, deviceScaleFactor: 1, mobile: false });
await send('Page.navigate', { url: 'http://127.0.0.1:4175/#/images' });
await until(`!!document.querySelector('input[aria-label="Image files"]')`);
// Save OFF (nothing stored; the demo backend has no database anyway), debug ON.
await click(`[...document.querySelectorAll('label.switch')].find(l => l.textContent.includes('Save incidents')).querySelector('input')`);
await click(`[...document.querySelectorAll('label.switch')].find(l => l.textContent.includes('Collect AI debug')).querySelector('input')`);
const { root } = (await send('DOM.getDocument')).result;
const { nodeId } = (await send('DOM.querySelector', { nodeId: root.nodeId, selector: 'input[aria-label="Image files"]' })).result;
await send('DOM.setFileInputFiles', { nodeId, files: [image] });
await until(`[...document.querySelectorAll('button')].some(b => b.textContent.trim().startsWith('Run detection') && !b.disabled)`);
await click(`[...document.querySelectorAll('button')].find(b => b.textContent.trim().startsWith('Run detection'))`);
await until(`!!document.querySelector('article.image-result')`, 120000);
await until(`[...document.querySelectorAll('article.image-result img')].every(i => i.complete)`);
await wait(300);
await shot('1_standard_view', 'article.image-result');
await click(`[...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'AI debug view')`);
await until(`!!document.querySelector('.dbg')`); await wait(300);
await shot('2_debug_all_workers', 'article.image-result');
const workers = await evaluate(`[...document.querySelectorAll('.dbg-person')].map(b => b.textContent)`);
console.log('workers:', JSON.stringify(workers));
// Select the first Uncertain worker if any, otherwise the first worker.
const pick = workers.findIndex((t, i) => i > 0 && t.includes('Uncertain'));
await click(`document.querySelectorAll('.dbg-person')[${pick > 0 ? pick : 1}]`); await wait(300);
await shot('3_debug_selected_worker', 'article.image-result');
const violation = workers.findIndex((t, i) => i > 0 && t.includes('Violation reported'));
if (violation > 0 && violation !== pick) { await click(`document.querySelectorAll('.dbg-person')[${violation}]`); await wait(300); await shot('4_debug_violation_worker', '.dbg-detail'); }
await click(`document.querySelectorAll('.dbg-person')[0]`);
await click(`[...document.querySelectorAll('.dbg-check')].find(l => l.textContent.trim().startsWith('Accepted')).querySelector('input')`); await wait(300);
await shot('5_debug_rejected_only', '.dbg .det-view');
await shot('6_detection_table', 'section[aria-label="Detection table"]');
const summary = await evaluate(`({ boxes: document.querySelectorAll('.dbg-box').length, rows: document.querySelectorAll('table[aria-label="Raw detections"] tbody tr').length,
  notice: document.querySelector('.dbg-notice')?.textContent || null, errors: document.querySelectorAll('[role=alert]').length })`);
console.log('summary', JSON.stringify(summary));
ws.close(); proc.kill();
