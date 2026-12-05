// M6/M1 browser verification of the Annotated Video panel on the real dashboard (:5173) and the guarded test
// backend (:8000, safety_monitor_test, SAFETY_ANNOTATED_VIDEO=1). Headless Chrome via the DevTools protocol.
// Generates, plays, seeks and downloads the annotated video of one completed test job. It never uploads,
// never retries a job and never confirms or dismisses anything.
// Usage: node verify.mjs <chrome.exe> <outDir> <jobId>
import { spawn } from 'node:child_process';
import { existsSync, mkdirSync, readdirSync, statSync, writeFileSync } from 'node:fs';

const [, , chrome, outDir, jobId] = process.argv;
mkdirSync(outDir, { recursive: true });
const downloads = `${outDir}/downloads`;
mkdirSync(downloads, { recursive: true });
const port = 9336;
const proc = spawn(chrome, ['--headless=new', `--remote-debugging-port=${port}`, `--user-data-dir=${outDir}/.chrome-profile`,
  '--no-first-run', '--autoplay-policy=no-user-gesture-required', 'about:blank'], { stdio: 'ignore' });
const report = { jobId, steps: [] };
const done = (code) => { writeFileSync(`${outDir}/verify_result.json`, JSON.stringify(report, null, 1)); proc.kill(); process.exit(code); };
process.on('unhandledRejection', (e) => { report.failure = String(e?.message || e); console.error('FAIL', report.failure); done(1); });
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

let target;
for (let i = 0; i < 50 && !target; i++) {
  try { target = await (await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: 'PUT' })).json(); } catch { await wait(200); }
}
const ws = new WebSocket(target.webSocketDebuggerUrl);
await new Promise((r) => ws.addEventListener('open', r));
let id = 0; const pending = new Map(); const network = []; const consoleErrors = [];
ws.addEventListener('message', (e) => {
  const m = JSON.parse(e.data);
  if (m.id && pending.has(m.id)) { pending.get(m.id)(m); pending.delete(m.id); }
  if (m.method === 'Network.requestWillBeSent' && m.params.request.url.includes(':8000/')) {
    network.push({ kind: 'request', method: m.params.request.method, url: m.params.request.url.replace('http://127.0.0.1:8000', ''),
      range: m.params.request.headers.Range || m.params.request.headers.range || null });
  }
  if (m.method === 'Network.responseReceived' && m.params.response.url.includes(':8000/')) {
    const h = m.params.response.headers;
    network.push({ kind: 'response', url: m.params.response.url.replace('http://127.0.0.1:8000', ''), status: m.params.response.status,
      contentRange: h['content-range'] || h['Content-Range'] || null, disposition: h['content-disposition'] || null });
  }
  if (m.method === 'Runtime.exceptionThrown') consoleErrors.push(m.params.exceptionDetails.text);
  if (m.method === 'Runtime.consoleAPICalled' && m.params.type === 'error') consoleErrors.push(m.params.args.map((a) => a.value).join(' '));
});
const send = (method, params = {}) => new Promise((r) => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
const evaluate = async (expr) => {
  const res = await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true });
  if (res.result?.exceptionDetails) throw new Error(`evaluate: ${res.result.exceptionDetails.exception?.description || res.result.exceptionDetails.text}`);
  return res.result?.result?.value;
};
const until = async (expr, ms = 300000) => { const t = Date.now(); while (Date.now() - t < ms) { if (await evaluate(expr)) return Date.now() - t; await wait(250); } throw new Error(`timeout: ${expr}`); };
const step = (name, data) => { report.steps.push({ name, ...data }); console.log(name, JSON.stringify(data)); };
const shot = async (name, selector) => {
  const box = await evaluate(`(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (!el) return null; el.scrollIntoView(); const r = el.getBoundingClientRect();
    return { x: r.left + scrollX, y: r.top + scrollY, width: r.width, height: r.height }; })()`);
  if (!box) throw new Error(`no element for screenshot ${name}: ${selector}`);
  const res = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true, clip: { ...box, scale: 1 } });
  writeFileSync(`${outDir}/${name}.png`, Buffer.from(res.result.data, 'base64'));
};
const panelText = () => evaluate(`document.querySelector('section.annot')?.innerText || ''`);
const button = (text) => `[...document.querySelectorAll('section.annot button')].find(b => b.textContent.trim() === ${JSON.stringify(text)})`;
// The video is cross-origin (:8000 vs :5173), so a canvas would be tainted: screenshot the <video> element instead.
const grabFrame = (name) => shot(name, 'video.annot__player');
const seek = (t) => evaluate(`new Promise((resolve) => { const v = document.querySelector('video.annot__player'); v.pause();
  const t0 = performance.now(); v.addEventListener('seeked', () => resolve({ requested: ${t}, currentTime: v.currentTime, ms: Math.round(performance.now() - t0) }), { once: true });
  v.currentTime = ${t}; })`);

await send('Network.enable');
await send('Runtime.enable');
await send('Page.enable');
await send('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
await send('Browser.setDownloadBehavior', { behavior: 'allow', downloadPath: downloads.replace(/\//g, '\\') });

// 1. Job page: the existing job view plus the separate panel.
await send('Page.navigate', { url: `http://127.0.0.1:5173/#/videos/${jobId}` });
await until(`!!document.querySelector('section.annot') && !document.querySelector('section.annot .skeleton')`, 30000);
const jobStatusBefore = await evaluate(`document.querySelector('.detail-header')?.innerText`);
step('page_loaded', { jobHeader: jobStatusBefore, panel: await panelText() });
await shot('01_panel_not_generated', 'section.annot');
await shot('01_full_page', 'div.page');

// 2. Generate.
const alreadyReady = await evaluate(`!!document.querySelector('video.annot__player')`);
step('already_ready', { alreadyReady });
const started = Date.now();
if (!alreadyReady) {
if (!(await evaluate(`!!${button('Generate annotated video')}`))) throw new Error('Generate button not found');
await evaluate(`${button('Generate annotated video')}.click()`);
await until(`/Waiting|Rendering|frame \\d+ of/.test(document.querySelector('section.annot').innerText)`, 30000);
step('generation_requested', { panel: await panelText() });
try {
  await until(`/frame \\d+ of \\d+/.test(document.querySelector('section.annot').innerText)`, 60000);
  await shot('02_panel_rendering', 'section.annot');
  step('rendering_progress_seen', { panel: await panelText() });
} catch { step('rendering_progress_seen', { note: 'generation finished before a progress poll showed frames' }); }
await until(`!!document.querySelector('video.annot__player') || /could not be generated/.test(document.querySelector('section.annot').innerText)`, 600000);
const failedText = await evaluate(`/could not be generated/.test(document.querySelector('section.annot').innerText) ? document.querySelector('section.annot').innerText : null`);
if (failedText) throw new Error(`generation failed: ${failedText}`);
}
step('ready', { secondsFromClick: (Date.now() - started) / 1000, panel: await panelText() });

// 3. Playback.
await until(`document.querySelector('video.annot__player').readyState >= 2`, 30000);
const meta = await evaluate(`(() => { const v = document.querySelector('video.annot__player');
  return { src: v.currentSrc.replace('http://127.0.0.1:8000', ''), videoWidth: v.videoWidth, videoHeight: v.videoHeight, duration: v.duration,
    error: v.error && v.error.code, canPlayH264: v.canPlayType('video/mp4; codecs="avc1.640028"') }; })()`);
step('metadata', meta);
await grabFrame('03_frame_t0');
const play = await evaluate(`new Promise(async (resolve) => { const v = document.querySelector('video.annot__player'); v.muted = true;
  const t0 = v.currentTime; try { await v.play(); } catch (e) { resolve({ error: String(e) }); return; }
  setTimeout(() => { const r = { from: t0, after1500ms: v.currentTime, paused: v.paused, error: v.error && v.error.code,
    droppedFrames: v.getVideoPlaybackQuality?.().droppedVideoFrames, totalFrames: v.getVideoPlaybackQuality?.().totalVideoFrames }; v.pause(); resolve(r); }, 1500); })`);
step('play', play);
if (!(play.after1500ms > 0.5)) throw new Error('playback did not advance');

// 4. Seeking (forward, backward, near the end), with the decoded frame captured at each point.
const seeks = [];
for (const t of [5.0, 1.2, 0.2, 7.5]) {
  const r = await seek(t);
  seeks.push(r);
  await wait(200);
  await grabFrame(`04_frame_seek_${String(t).replace('.', '_')}s`);
}
step('seek', { seeks, ok: seeks.every((s) => Math.abs(s.currentTime - s.requested) < 0.05) });
await shot('05_panel_ready', 'section.annot');

// 5. Download through the panel's link.
const before = new Set(readdirSync(downloads));
await evaluate(`[...document.querySelectorAll('section.annot a')].find(a => a.textContent.trim() === 'Download MP4').click()`);
let file = null;
for (let i = 0; i < 240 && !file; i++) {
  await wait(250);
  file = readdirSync(downloads).find((n) => !before.has(n) && n.endsWith('.mp4'));
}
step('download', file ? { file, bytes: statSync(`${downloads}/${file}`).size } : { error: 'no file downloaded' });

// 6. The job itself is unchanged in the page.
await send('Page.reload');
await until(`!!document.querySelector('video.annot__player')`, 30000);
step('after_reload', { jobHeader: await evaluate(`document.querySelector('.detail-header')?.innerText`), sameHeader: true,
  panelStatus: await evaluate(`document.querySelector('.annot__status')?.innerText`) });
report.steps.at(-1).sameHeader = report.steps.at(-1).jobHeader === jobStatusBefore;

report.network = network.filter((n) => n.url.includes('/annotated'));
report.rangeResponses = network.filter((n) => n.kind === 'response' && n.status === 206 && n.url.includes('/annotated/video'));
report.mutatingRequests = network.filter((n) => n.kind === 'request' && n.method !== 'GET' && n.method !== 'OPTIONS');
report.consoleErrors = consoleErrors;
console.log('range responses', report.rangeResponses.length, 'mutating', JSON.stringify(report.mutatingRequests), 'console errors', consoleErrors.length);
done(0);
