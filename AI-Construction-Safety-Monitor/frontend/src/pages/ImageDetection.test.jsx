import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { debugResult, detectionResult, fakeFile, json, mockFetch, summary } from '../test/fakeApi.js';
import ImageDetection, { EMPTY_IMAGE_SESSION } from './ImageDetection.jsx';

/** Holds the session like App does, so the page can be unmounted and shown again. */
function Harness({ show = true, onSaved, version = 0 }) {
  const [session, setSession] = useState(EMPTY_IMAGE_SESSION);
  return show ? <ImageDetection session={session} setSession={setSession} version={version} onSaved={onSaved} /> : null;
}

const jpg = (name, size = 52000) => fakeFile(name, size, 'image/jpeg');
const page = (items) => ({ items, total: items.length, page: 1, page_size: 100, pages: 1 });
const select = (files) => fireEvent.change(screen.getByLabelText('Image files'), { target: { files } });
const runButton = () => screen.getByRole('button', { name: /Run detection/ });
const thumb = (name) => screen.getByText(name, { selector: '.thumb__name' }).closest('li');
const detectCalls = (fetch) => fetch.mock.calls.filter(([u]) => new URL(String(u)).pathname === '/predict/image');

let urls = 0;
beforeEach(() => {
  urls = 0;
  URL.createObjectURL = vi.fn(() => `blob:preview-${++urls}`);
  URL.revokeObjectURL = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  delete URL.createObjectURL;
  delete URL.revokeObjectURL;
});

/** Serve detections; incidents of source 7 come back with the given review statuses. */
function serve({ detect = () => json(200, detectionResult({ persisted: true })), statuses = { 41: 'unverified_model_output', 42: 'unverified_model_output' } } = {}) {
  return mockFetch((url, init) => {
    if (url.pathname === '/predict/image') return detect(url, init);
    if (url.pathname === '/incidents') {
      return json(200, page(Object.entries(statuses).map(([id, review_status]) => summary(Number(id), { review_status, source_id: 7 }))));
    }
    return json(404, { detail: 'Not Found', code: 'not_found' });
  });
}

describe('Image detection: selection', () => {
  it('shows the empty states before anything is selected', () => {
    render(<Harness />);
    expect(screen.getByText('No results yet')).toBeTruthy();
    expect(runButton().disabled).toBe(true);
    expect(screen.queryByRole('list', { name: 'Selected images' })).toBeNull();
  });

  it('previews several images with names and sizes and flags invalid files', () => {
    render(<Harness />);
    select([jpg('gate.jpg'), fakeFile('scaffold.png', 2 * 1024 * 1024, 'image/png'), fakeFile('plan.gif', 900, 'image/gif'),
      jpg('huge.jpg', 11 * 1024 * 1024)]);
    const list = within(screen.getByRole('list', { name: 'Selected images' }));
    expect(list.getAllByRole('listitem')).toHaveLength(4);
    expect(screen.getByAltText('Preview of gate.jpg').getAttribute('src')).toBe('blob:preview-1');
    expect(screen.getByAltText('Preview of scaffold.png').getAttribute('src')).toBe('blob:preview-2');
    expect(within(thumb('gate.jpg')).getByText('50.8 KiB')).toBeTruthy();
    expect(within(thumb('scaffold.png')).getByText('2.0 MiB')).toBeTruthy();
    expect(within(thumb('plan.gif')).getByText(/Unsupported file type/)).toBeTruthy();
    expect(within(thumb('plan.gif')).getByText('Cannot be analysed')).toBeTruthy();
    expect(within(thumb('huge.jpg')).getByText('The file is larger than the 10 MiB limit.')).toBeTruthy();
    expect(screen.queryByAltText('Preview of plan.gif')).toBeNull(); // invalid files get no preview
    expect(runButton().textContent).toContain('Run detection (2)');
  });

  it('shows a placeholder when the browser cannot display a selected file', () => {
    render(<Harness />);
    select([jpg('corrupt.jpg')]);
    fireEvent.error(screen.getByAltText('Preview of corrupt.jpg'));
    expect(screen.queryByAltText('Preview of corrupt.jpg')).toBeNull();
    expect(within(thumb('corrupt.jpg')).getByText('Preview unavailable')).toBeTruthy();
    expect(runButton().disabled).toBe(false); // the server decides whether the file is a valid image
  });

  it('removes an image before processing and releases its preview', () => {
    render(<Harness />);
    select([jpg('a.jpg'), jpg('b.jpg')]);
    fireEvent.click(screen.getByRole('button', { name: 'Remove a.jpg' }));
    expect(screen.queryByText('a.jpg')).toBeNull();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:preview-1');
    expect(runButton().textContent).toContain('(1)');
    fireEvent.click(screen.getByRole('button', { name: /Clear all/ }));
    expect(screen.queryByRole('list', { name: 'Selected images' })).toBeNull();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:preview-2');
  });

  it('limits a session to 20 images', () => {
    render(<Harness />);
    select(Array.from({ length: 22 }, (_, i) => jpg(`img${i}.jpg`)));
    expect(screen.getAllByRole('listitem')).toHaveLength(20);
    expect(screen.getByText('2 images not added: at most 20 images per session.')).toBeTruthy();
  });
});

describe('Image detection: processing', () => {
  it('analyses images one at a time and shows each state and the overall progress', async () => {
    const pending = [];
    const fetch = serve({ detect: (url, init) => new Promise((resolve) => pending.push(() => resolve(json(200, detectionResult({ filename: init.body.get('file').name })))) ) });
    render(<Harness />);
    select([jpg('first.jpg'), jpg('second.jpg')]);
    fireEvent.click(runButton());

    await waitFor(() => expect(pending).toHaveLength(1));
    expect(within(thumb('first.jpg')).getByText('Analysing…')).toBeTruthy();
    expect(within(thumb('second.jpg')).getByText('Waiting')).toBeTruthy();
    expect(screen.getByText(/0 of 2 images done/)).toBeTruthy();
    expect(screen.getByRole('progressbar', { name: 'Detection progress' }).getAttribute('aria-valuenow')).toBe('0');
    expect(runButton().disabled).toBe(true);
    expect(screen.getByRole('button', { name: 'Remove first.jpg' }).disabled).toBe(true);

    await act(async () => pending.shift()());
    await waitFor(() => expect(pending).toHaveLength(1));
    expect(within(thumb('first.jpg')).getByText('Done')).toBeTruthy();
    expect(within(thumb('second.jpg')).getByText('Analysing…')).toBeTruthy();
    expect(screen.getByText(/1 of 2 images done/)).toBeTruthy();

    await act(async () => pending.shift()());
    await waitFor(() => expect(within(thumb('second.jpg')).getByText('Done')).toBeTruthy());
    expect(screen.queryByRole('progressbar', { name: 'Detection progress' })).toBeNull();
    expect(detectCalls(fetch).map(([, init]) => init.body.get('file').name)).toEqual(['first.jpg', 'second.jpg']);
    expect(screen.getAllByRole('article')).toHaveLength(2);
  });

  it('keeps processing after a failed image and retries it on its own', async () => {
    let attempt = 0;
    const fetch = serve({
      detect: (url, init) => {
        if (init.body.get('file').name === 'broken.jpg' && attempt++ === 0) {
          return json(400, { detail: 'Could not decode the uploaded image.', code: 'invalid_image' });
        }
        return json(200, detectionResult({ persisted: true }));
      },
    });
    render(<Harness />);
    select([jpg('broken.jpg'), jpg('good.jpg')]);
    fireEvent.click(runButton());
    await waitFor(() => expect(within(thumb('good.jpg')).getByText('Done')).toBeTruthy());
    const failed = within(thumb('broken.jpg'));
    expect(failed.getByText('Failed')).toBeTruthy();
    expect(failed.getByText(/Could not decode the uploaded image/)).toBeTruthy();
    expect(failed.getByText('HTTP 400 · invalid_image')).toBeTruthy();
    expect(screen.getByText('broken.jpg: image rejected')).toBeTruthy();

    fireEvent.click(failed.getByRole('button', { name: /Retry/ }));
    await waitFor(() => expect(within(thumb('broken.jpg')).getByText('Done')).toBeTruthy());
    expect(detectCalls(fetch)).toHaveLength(3);
    expect(screen.getAllByRole('article')).toHaveLength(2);
  });

  it('reports an unreachable API', async () => {
    mockFetch(() => { throw new TypeError('Failed to fetch'); });
    render(<Harness />);
    select([jpg('a.jpg')]);
    fireEvent.click(runButton());
    expect(await screen.findByText('a.jpg: analysis failed')).toBeTruthy();
    expect(screen.getAllByText(/Cannot reach the API/).length).toBeGreaterThan(0);
    expect(screen.getAllByText('network_error').length).toBeGreaterThan(0);
  });
});

describe('Image detection: results', () => {
  async function analyse(options) {
    const fetch = serve(options);
    const onSaved = vi.fn();
    render(<Harness onSaved={onSaved} />);
    select([jpg('crew.jpg')]);
    fireEvent.click(runButton());
    const result = within(await screen.findByRole('article', { name: 'Result for crew.jpg' }));
    return { fetch, onSaved, result };
  }

  it('draws the detection boxes with class labels and confidences, and switches to the original image', async () => {
    const { result } = await analyse();
    const overlay = result.getByRole('img', { name: '8 detection boxes' });
    const kinds = [...overlay.querySelectorAll('.det-box')].map((g) => g.dataset.kind);
    expect(kinds).toEqual(['Person', 'Person', 'Person', 'NoHelmet', 'Vest', 'Helmet', 'NoVest', 'NoVest']);
    expect(overlay.getAttribute('viewBox')).toBe('0 0 640 240');
    expect([...overlay.querySelectorAll('text')].map((t) => t.textContent)).toEqual(
      ['Worker 1 90%', 'Worker 2 88%', 'Worker 3 80%', 'No helmet 90%', 'Vest 85%', 'Helmet 90%', 'No vest 80%', 'No vest 40%']);
    const colours = new Set([...overlay.querySelectorAll('.det-box > rect:first-child')].map((r) => r.getAttribute('stroke')));
    expect(colours.size).toBe(5); // one colour per class
    const legend = within(result.getByRole('list', { name: 'Detections by class' }));
    expect(legend.getByText('Person').querySelector('b').textContent).toBe('3');
    expect(legend.getByText('No vest').querySelector('b').textContent).toBe('2');
    expect(result.getByAltText('crew.jpg with detection boxes').getAttribute('src')).toBe('blob:preview-1');

    fireEvent.click(result.getByRole('button', { name: 'Original image' }));
    expect(result.queryByRole('img', { name: /detection boxes/ })).toBeNull();
    expect(result.getByAltText('crew.jpg')).toBeTruthy();
    expect(result.getByRole('button', { name: 'Original image' }).getAttribute('aria-pressed')).toBe('true');
    fireEvent.click(result.getByRole('button', { name: 'Detection result' }));
    expect(result.getByRole('img', { name: '8 detection boxes' })).toBeTruthy();
  });

  it('shows each worker with associated PPE, unknown reasons and the processing time', async () => {
    const { result } = await analyse();
    expect(result.getByText(/processed in/).textContent).toContain('412 ms');
    expect(result.getByText('640×240', { exact: false })).toBeTruthy();
    const people = within(result.getByRole('region', { name: 'Workers and PPE' }));
    const cards = people.getAllByRole('listitem');
    expect(cards).toHaveLength(3);
    expect(within(cards[0]).getByText('Missing')).toBeTruthy();
    expect(within(cards[0]).getByText('No helmet 90.0% (#1)')).toBeTruthy();
    expect(within(cards[0]).getByText('Vest 85.0% (#2)')).toBeTruthy();
    expect(within(cards[1]).getByText('No vest 80.0% (#4)')).toBeTruthy();
    expect(within(cards[2]).getAllByText('Unknown')).toHaveLength(2);
    expect(within(cards[2]).getByText('Detection 5 is below the confidence threshold')).toBeTruthy();
    expect(people.getByText(/1 worker with an Unknown status/)).toBeTruthy();
  });

  it('lists violations with their saved incident, review status and links', async () => {
    const { fetch, onSaved, result } = await analyse();
    const violations = within(result.getByRole('region', { name: 'Violations' }));
    const rows = violations.getAllByRole('listitem');
    expect(rows).toHaveLength(2); // the unknown worker never produces a violation
    expect(within(rows[0]).getByText('Missing helmet')).toBeTruthy();
    expect(within(rows[0]).getByText('Worker 1 · 90.0%')).toBeTruthy();
    expect(within(rows[0]).getByText('Incident #41').getAttribute('href')).toBe('#/incidents/41');
    expect(within(rows[1]).getByText('Missing safety vest')).toBeTruthy();
    expect(within(rows[1]).getByText('Incident #42').getAttribute('href')).toBe('#/incidents/42');
    await waitFor(() => expect(within(rows[0]).getByText('Needs review')).toBeTruthy());
    expect(violations.getByText('Open in Incidents page →').getAttribute('href')).toBe('#/incidents?source_id=7');
    expect(violations.getByText(/2 new incidents/)).toBeTruthy();
    const lookup = fetch.mock.calls.map(([u]) => new URL(String(u))).find((u) => u.pathname === '/incidents');
    expect(Object.fromEntries(lookup.searchParams)).toEqual({ source_id: '7', page_size: '100' });
    expect(onSaved).toHaveBeenCalledTimes(1);
    const detect = detectCalls(fetch)[0][0];
    expect(new URL(String(detect)).searchParams.get('persist')).toBe('true');
  });

  it('shows the current review of an already recorded incident', async () => {
    const duplicate = detectionResult({ persisted: true });
    duplicate.persistence = { ...duplicate.persistence, created_incident_ids: [], duplicate_incident_ids: [41, 42] };
    const { onSaved, result } = await analyse({ detect: () => json(200, duplicate), statuses: { 41: 'confirmed', 42: 'dismissed' } });
    const rows = within(result.getByRole('region', { name: 'Violations' })).getAllByRole('listitem');
    await waitFor(() => expect(within(rows[0]).getByText('Confirmed violation')).toBeTruthy());
    expect(within(rows[1]).getByText('Dismissed')).toBeTruthy();
    expect(within(rows[0]).getByText('already recorded')).toBeTruthy();
    expect(result.getByText(/0 new incidents, 2 already recorded/)).toBeTruthy();
    expect(onSaved).not.toHaveBeenCalled();
  });

  it('stores nothing when "Save incidents for review" is off', async () => {
    const fetch = serve({ detect: () => json(200, detectionResult()) });
    render(<Harness />);
    select([jpg('crew.jpg')]);
    const toggle = screen.getByRole('checkbox', { name: /Save incidents for review/ });
    expect(toggle.checked).toBe(true); // on by default
    fireEvent.click(toggle);
    expect(screen.getByText('Off: images are analysed but nothing is stored.')).toBeTruthy();
    fireEvent.click(runButton());
    const result = within(await screen.findByRole('article'));
    expect(result.getAllByText('Not saved')).toHaveLength(2);
    expect(result.getByText('“Save incidents for review” was off, so nothing was saved.')).toBeTruthy();
    expect(new URL(String(detectCalls(fetch)[0][0])).search).toBe('');
    expect(fetch.mock.calls.some(([u]) => new URL(String(u)).pathname === '/incidents')).toBe(false);
  });

  it('says so when no violation was found', async () => {
    const clean = detectionResult({ incidents: [], persistence: undefined });
    clean.persistence = { source_id: null, created_incident_ids: [], duplicate_incident_ids: [], incident_ids: [], review_status: 'unverified_model_output' };
    const { result } = await analyse({ detect: () => json(200, clean) });
    expect(result.getByText(/No missing helmet or vest detected/)).toBeTruthy();
  });

  it('keeps the results when the page is left and opened again', async () => {
    serve();
    const { rerender } = render(<Harness />);
    select([jpg('crew.jpg')]);
    fireEvent.click(runButton());
    await screen.findByRole('article', { name: 'Result for crew.jpg' });
    rerender(<Harness show={false} />);
    expect(screen.queryByRole('article')).toBeNull();
    rerender(<Harness show />);
    const result = within(screen.getByRole('article', { name: 'Result for crew.jpg' }));
    expect(result.getByText('Incident #41')).toBeTruthy();
    expect(within(thumb('crew.jpg')).getByText('Done')).toBeTruthy();
  });
});

describe('Image detection: AI debug view', () => {
  async function analyse(body, { debugOn = true } = {}) {
    const fetch = serve({ detect: () => json(200, body) });
    render(<Harness />);
    if (debugOn) fireEvent.click(screen.getByRole('checkbox', { name: /Collect AI debug data/ }));
    select([jpg('crew.jpg')]);
    fireEvent.click(runButton());
    const result = within(await screen.findByRole('article', { name: 'Result for crew.jpg' }));
    return { fetch, result };
  }

  it('requests debug data when switched on and opens in the unchanged standard view', async () => {
    const { fetch, result } = await analyse(debugResult({ persisted: true }));
    const url = new URL(String(detectCalls(fetch)[0][0]));
    expect(url.searchParams.get('debug')).toBe('true');
    expect(url.searchParams.get('persist')).toBe('true');
    expect(result.getByRole('button', { name: 'Standard view' }).getAttribute('aria-pressed')).toBe('true');
    expect(result.getByRole('img', { name: '9 detection boxes' })).toBeTruthy();
    expect(result.getByRole('region', { name: 'Violations' })).toBeTruthy();
    expect(result.queryByRole('img', { name: /debug boxes/ })).toBeNull();
  });

  it('switches between the standard and the AI debug view', async () => {
    const { result } = await analyse(debugResult());
    fireEvent.click(result.getByRole('button', { name: 'AI debug view' }));
    expect(result.getByRole('img', { name: /11 debug boxes/ })).toBeTruthy();
    expect(result.getByRole('table', { name: 'Raw detections' })).toBeTruthy();
    expect(result.queryByRole('region', { name: 'Violations' })).toBeNull();
    fireEvent.click(result.getByRole('button', { name: 'Standard view' }));
    expect(result.getByRole('img', { name: '9 detection boxes' })).toBeTruthy();
    expect(result.getByRole('region', { name: 'Violations' })).toBeTruthy();
  });

  it('is off by default: no debug flag is sent and no view switch is shown', async () => {
    const { fetch, result } = await analyse(detectionResult(), { debugOn: false });
    expect(screen.getByRole('checkbox', { name: /Collect AI debug data/ }).checked).toBe(false);
    expect(new URL(String(detectCalls(fetch)[0][0])).searchParams.has('debug')).toBe(false);
    expect(result.queryByRole('button', { name: 'AI debug view' })).toBeNull();
    expect(result.getByRole('img', { name: '8 detection boxes' })).toBeTruthy();
  });
});

describe('Image detection: standard view is unaffected by the binary debug display', () => {
  it('keeps Present / Missing / Unknown and shows no estimate in the standard view', async () => {
    serve({ detect: () => json(200, debugResult()) });
    render(<Harness />);
    fireEvent.click(screen.getByRole('checkbox', { name: /Collect AI debug data/ }));
    select([jpg('crew.jpg')]);
    fireEvent.click(runButton());
    const result = within(await screen.findByRole('article', { name: 'Result for crew.jpg' }));
    const cards = within(result.getByRole('region', { name: 'Workers and PPE' })).getAllByRole('listitem');
    expect(within(cards[2]).getAllByText('Unknown')).toHaveLength(2);
    expect(within(cards[0]).getByText('Missing')).toBeTruthy();
    expect(result.queryByText(/ESTIMATED|INCONCLUSIVE/)).toBeNull();
    expect(result.queryByText('MISSING')).toBeNull();
    expect(within(result.getByRole('region', { name: 'Violations' })).getAllByRole('listitem')).toHaveLength(2);
  });
});
