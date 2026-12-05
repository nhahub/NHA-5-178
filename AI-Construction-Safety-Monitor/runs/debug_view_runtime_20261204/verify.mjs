// Runtime verification of the AI Debug View on the real dashboard (:5173) and backend (:8000, safety_monitor_test).
// Headless Chrome via the DevTools protocol. "Save incidents for review" is switched OFF before every run.
// Usage: node verify.mjs <chrome.exe> <outDir> <width> <image> [<image> ...]
import { spawn } from 'node:child_process';
import { mkdirSync, writeFileSync } from 'node:fs';
import { basename } from 'node:path';

const [, , chrome, outDir, widthArg, ...images] = process.argv;
const width = Number(widthArg);
mkdirSync(outDir, { recursive: true });
const port = 9334;
const proc = spawn(chrome, ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${outDir}/../.chrome-profile-${width}`,
  '--no-first-run', '--disable-gpu', 'about:blank'], { stdio: 'ignore' });
process.on('exit', () => proc.kill());
process.on('unhandledRejection', (e) => { console.error('FAIL', e?.message || e); process.exit(1); });
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

let target;
for (let i = 0; i < 50 && !target; i++) {
  try { target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: 'PUT' })).json(); } catch { await wait(200); }
}
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener('open', r));
let id = 0; const pending = new Map(); const responses = []; const consoleErrors = [];
ws.addEventListener('message', (e) => {
  const m = JSON.parse(e.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
  if (m.method === 'Network.responseReceived' && m.params.response.url.includes('/predict/image')) {
    responses.push({ requestId: m.params.requestId, url: m.params.response.url, status: m.params.response.status });
  }
  if (m.method === 'Runtime.exceptionThrown') consoleErrors.push(m.params.exceptionDetails.text);
  if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') consoleErrors.push(m.params.args.map((a) => a.value).join(' '));
});
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const evaluate = async (expr) => (await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value;
const until = async (expr, ms = 120000) => { const t = Date.now(); while (Date.now() - t < ms) { if (await evaluate(expr)) return; await wait(250); } throw new Error(`timeout: ${expr}`); };
const click = (js) => evaluate(`(() => { const el = ${js}; if (!el) return false; el.click(); return true; })()`);
const shot = async (name, selector) => {
  const box = await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (!el) return null; const r = el.getBoundingClientRect();
    return { x: r.left + scrollX, y: r.top + scrollY, width: r.width, height: r.height }; })()`);
  if (!box) throw new Error(`no element for screenshot ${name}: ${selector}`);
  const res = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true, clip: { ...box, scale: 1 } });
  writeFileSync(`${outDir}/${name}.png`, Buffer.from(res.result.data, 'base64'));
};
const lastBody = async () => {
  const r = responses[responses.length - 1];
  const body = await send('Network.getResponseBody', { requestId: r.requestId });
  return { ...r, json: JSON.parse(body.result.body) };
};
const switchInput = (text) => `[...document.querySelectorAll('label.switch')].find(l => l.textContent.includes(${JSON.stringify(text)})).querySelector('input')`;
const setSwitch = async (text, on) => { if ((await evaluate(`${switchInput(text)}.checked`)) !== on) await click(switchInput(text)); };
const button = (text) => `[...document.querySelectorAll('button')].find(b => b.textContent.trim() === ${JSON.stringify(text)})`;
// Overlay alignment: the SVG must cover exactly the displayed image and its viewBox must equal the analysed size.
const alignment = (scope) => evaluate(`(() => { const fig = document.querySelector(${JSON.stringify(scope)} + ' figure.det-figure');
  const img = fig.querySelector('img'), svg = fig.querySelector('svg'); const a = img.getBoundingClientRect(), b = svg.getBoundingClientRect();
  return { viewBox: svg.getAttribute('viewBox'), natural: img.naturalWidth + 'x' + img.naturalHeight,
    maxEdgeDiffPx: Math.max(Math.abs(a.left - b.left), Math.abs(a.top - b.top), Math.abs(a.right - b.right), Math.abs(a.bottom - b.bottom)) }; })()`);

async function upload(file) {
  const { root } = (await send('DOM.getDocument')).result;
  const { nodeId } = (await send('DOM.querySelector', { nodeId: root.nodeId, selector: 'input[aria-label="Image files"]' })).result;
  await send('DOM.setFileInputFiles', { nodeId, files: [file] });
  await until(`[...document.querySelectorAll('button')].some(b => b.textContent.trim().startsWith('Run detection') && !b.disabled)`);
  const before = responses.length;
  await click(`[...document.querySelectorAll('button')].find(b => b.textContent.trim().startsWith('Run detection'))`);
  await until(`!!document.querySelector('article.image-result') && ![...document.querySelectorAll('.thumb')].some(t => /Analysing|Waiting/.test(t.textContent))`);
  for (let i = 0; i < 40 && responses.length === before; i++) await wait(100);
  await until(`[...document.querySelectorAll('article.image-result img')].every(i => i.complete && i.naturalWidth > 0)`);
  await wait(400);
  return lastBody();
}

await send('Page.enable'); await send('DOM.enable'); await send('Runtime.enable'); await send('Network.enable');
await send('Emulation.setDeviceMetricsOverride', { width, height: 1000, deviceScaleFactor: 1, mobile: width < 700 });
await send('Page.navigate', { url: 'http://127.0.0.1:5173/#/images' });
await until(`!!document.querySelector('input[aria-label="Image files"]')`);

const report = { width, images: [] };
const COMPARE = ['status', 'person_count', 'ppe_detection_count', 'people', 'ppe_detections', 'incidents', 'image', 'note'];
for (const image of images) {
  const name = basename(image).replace(/\.[^.]+$/, '');
  const r = { image: basename(image), checks: {} };
  // --- A: Standard view, debug OFF, save OFF
  await setSwitch('Save incidents', false); await setSwitch('Collect AI debug', false);
  const plain = await upload(image);
  r.plainUrl = new URL(plain.url).search || '(no query)';
  r.checks.plain_has_no_debug = !('debug' in plain.json);
  r.checks.plain_not_persisted = !('persistence' in plain.json);
  r.checks.plain_no_view_switch = !(await evaluate(`!!${button('AI debug view')}`));
  r.checks.standard_alignment_plain = await alignment('article.image-result');
  if (width >= 700) await shot(`${name}_1_standard_debug_off`, 'article.image-result');
  await click(button('Clear all')); await wait(200);
  // --- B: debug ON, save OFF
  await setSwitch('Save incidents', false); await setSwitch('Collect AI debug', true);
  const dbg = await upload(image);
  r.debugUrl = new URL(dbg.url).search;
  r.checks.debug_not_persisted = !('persistence' in dbg.json);
  r.checks.identical_to_standard = Object.fromEntries(COMPARE.map((k) => [k, JSON.stringify(plain.json[k]) === JSON.stringify(dbg.json[k])]));
  r.checks.standard_view_default = await evaluate(`${button('Standard view')}?.getAttribute('aria-pressed') === 'true'`);
  if (!dbg.json.debug) { console.log("DIAG", JSON.stringify({ plainUrl: plain.url, debugUrl: dbg.url, responses: responses.map(x => x.url), keys: Object.keys(dbg.json), debugSwitch: await evaluate(`${switchInput("Collect AI debug")}.checked`) })); process.exit(1); }
  const d = dbg.json.debug;
  r.debug = {
    raw_capture: d.raw_capture,
    ppe: d.detections.map((x) => `${x.id} ${x.class_name}(${x.class_id}) ${(x.confidence * 100).toFixed(1)}% ${x.stage}${x.association?.outcome ? ' ' + x.association.outcome + (x.association.person_id ? ':W' + x.association.person_id : '') : ''}`),
    persons: d.person_detections.map((x) => `${x.id} ${(x.confidence * 100).toFixed(1)}% ${x.stage}`),
    people: d.people.map((p) => ({ W: p.person_id, helmet: `${p.ppe.helmet.assessment} [${p.ppe.helmet.rule?.result}/${p.ppe.helmet.rule?.reason}] ${p.ppe.helmet.findings.map((f) => f.code).join(',')}`,
      vest: `${p.ppe.vest.assessment} [${p.ppe.vest.rule?.result}/${p.ppe.vest.rule?.reason}] ${p.ppe.vest.findings.map((f) => f.code).join(',')}`, violation: p.outcome.violation_reported })),
    unmatched: d.unmatched_detection_ids,
    leaks_path: /[A-Za-z]:[\\/]|\/home\/|\/Users\/|\.venv|mysql|pymysql|password/i.test(JSON.stringify(d)),
  };
  if (width >= 700) await shot(`${name}_2_standard_debug_on`, 'article.image-result');
  await click(button('AI debug view')); await until(`!!document.querySelector('.dbg')`); await wait(300);
  const boxes = await evaluate(`[...document.querySelectorAll('.dbg-box')].map(g => g.dataset.id)`);
  r.checks.all_backend_boxes_drawn = JSON.stringify(boxes) === JSON.stringify([...d.person_detections, ...d.detections].map((x) => x.id));
  r.checks.table_rows = await evaluate(`document.querySelectorAll('table[aria-label="Raw detections"] tbody tr').length`);
  r.checks.links_drawn = await evaluate(`document.querySelectorAll('.dbg-link').length`);
  r.checks.links_expected = d.detections.filter((x) => x.stage === 'accepted' && x.association?.outcome === 'associated').length
    + d.detections.filter((x) => x.stage === 'accepted' && x.association?.outcome === 'ambiguous').reduce((n, x) => n + (x.association.competitors || []).length, 0);
  r.checks.debug_alignment = await alignment('.dbg');
  // first box position check: SVG rect equals backend box
  r.checks.box_coords_match = await evaluate(`(() => { const want = ${JSON.stringify(Object.fromEntries([...d.person_detections, ...d.detections].map((x) => [x.id, x.box])))};
    return [...document.querySelectorAll('.dbg-box')].every(g => { const r = g.querySelector('rect'), b = want[g.dataset.id];
      return Math.abs(+r.getAttribute('x') - b[0]) < 1e-6 && Math.abs(+r.getAttribute('y') - b[1]) < 1e-6
        && Math.abs(+r.getAttribute('width') - (b[2] - b[0])) < 1e-6 && Math.abs(+r.getAttribute('height') - (b[3] - b[1])) < 1e-6; }); })()`);
  await shot(`${name}_3_debug_all_workers`, 'article.image-result');
  // Worker selection: every worker once; screenshot the first Uncertain and the first violation worker
  const people = d.people.map((p) => p.person_id);
  r.checks.worker_selection = {};
  const snapFor = new Set([d.people.find((p) => ['UNKNOWN'].includes(p.ppe.helmet.status) || p.ppe.vest.status === 'UNKNOWN')?.person_id,
    d.people.find((p) => p.outcome.violation_reported)?.person_id].filter((x) => x !== undefined));
  for (const pid of people) {
    await click(`[...document.querySelectorAll('.dbg-person')].find(b => b.textContent.startsWith('W${pid} '))`); await wait(150);
    const ok = await evaluate(`(() => { const det = document.querySelector('section[aria-label="Worker ${pid} details"]'); if (!det) return 'no detail';
      const steps = [...det.querySelectorAll('.dbg-trace li b')].map(b => b.textContent).join('>');
      const rules = [...det.querySelectorAll('.dbg-rule')].map(p => p.dataset.result).join(',');
      const links = [...document.querySelectorAll('.dbg-link')].every(l => l.dataset.person === '${pid}');
      const regions = document.querySelectorAll('.dbg-region').length;
      return { steps, rules, onlyOwnLinks: links, regions }; })()`);
    r.checks.worker_selection[`W${pid}`] = ok;
    if (snapFor.has(pid)) await shot(`${name}_4_worker_W${pid}`, 'article.image-result');
  }
  await click(`document.querySelector('.dbg-person')`); await wait(150);
  // Filters: rejected only, then each class off, then person detector off
  const check = (label) => `[...document.querySelectorAll('.dbg-check')].find(l => l.textContent.trim().startsWith(${JSON.stringify(label)})).querySelector('input')`;
  await click(check('Accepted')); await wait(150);
  r.checks.filter_rejected_only = await evaluate(`[...document.querySelectorAll('.dbg-box')].every(g => g.dataset.stage === 'rejected') && document.querySelectorAll('.dbg-link').length === 0`);
  if (width >= 700) await shot(`${name}_5_filter_rejected_only`, '.dbg .det-view');
  await click(check('Accepted')); await click(check('Rejected')); await wait(150);
  r.checks.filter_accepted_only = await evaluate(`[...document.querySelectorAll('.dbg-box')].every(g => g.dataset.stage === 'accepted')`);
  await click(check('Rejected'));
  const classes = {};
  for (const cls of ['Person', 'Helmet', 'Vest', 'No helmet', 'No vest']) {
    await click(check(cls)); await wait(100);
    const kind = { 'No helmet': 'NoHelmet', 'No vest': 'NoVest' }[cls] || cls;
    classes[cls] = await evaluate(`![...document.querySelectorAll('.dbg-box')].some(g => g.dataset.kind === '${kind}')
      && ![...document.querySelectorAll('table[aria-label="Raw detections"] tbody tr')].some(tr => tr.querySelector('code').textContent === '${d.detections.find((x) => x.class_name === kind)?.id ?? '__none__'}')`);
    await click(check(cls)); await wait(100);
  }
  r.checks.filter_class_toggles = classes;
  await click(check('Person detector')); await wait(100);
  r.checks.filter_person_detector_off = await evaluate(`![...document.querySelectorAll('.dbg-box')].some(g => g.dataset.kind === 'Person')`);
  await click(check('Person detector'));
  await click(check('PPE detector')); await wait(100);
  r.checks.filter_ppe_detector_off = await evaluate(`[...document.querySelectorAll('.dbg-box')].every(g => g.dataset.kind === 'Person') && document.querySelectorAll('.dbg-link').length === 0`);
  await click(check('PPE detector')); await wait(150);
  if (width >= 700) await shot(`${name}_6_detection_table`, 'section[aria-label="Detection table"]');
  r.checks.horizontal_overflow_px = await evaluate(`document.documentElement.scrollWidth - document.documentElement.clientWidth`);
  // back to standard view: unchanged
  await click(button('Standard view')); await wait(200);
  r.checks.standard_view_restored = await evaluate(`!!document.querySelector('article.image-result section[aria-label="Violations"]') && !document.querySelector('.dbg')`);
  await click(button('Clear all')); await wait(200);
  report.images.push(r);
}
report.consoleErrors = consoleErrors;
report.requests = responses.map((r) => `${r.status} ${new URL(r.url).search || '(no query)'}`);
writeFileSync(`${outDir}/report_${width}.json`, JSON.stringify(report, null, 1));
console.log(JSON.stringify(report, null, 1));
ws.close();
process.exit(0);
