import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { JOB_ID, completedJob, json, mockFetch, summary, videoJob } from '../test/fakeApi.js';
import VideoJob from './VideoJob.jsx';

const page = (items) => ({ items, total: items.length, page: 1, page_size: 100, pages: 1 });
const jobPath = `/videos/${JOB_ID}`;

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** Serve job states in order (the last one repeats) and the incidents of source 4. */
function serve(states, { incidents = [summary(5, { source_id: 4 })], retry } = {}) {
  let n = 0;
  return mockFetch((url, init) => {
    if (url.pathname === jobPath) return json(200, states[Math.min(n++, states.length - 1)]);
    if (url.pathname === `${jobPath}/retry` && init.method === 'POST') return retry ? retry() : json(202, videoJob());
    if (url.pathname === '/incidents') return json(200, page(incidents));
    return json(404, { detail: 'Not Found', code: 'not_found' });
  });
}
const jobCalls = (fetch) => fetch.mock.calls.filter(([u, init]) => new URL(String(u)).pathname === jobPath && (init?.method || 'GET') === 'GET').length;

describe('Video job page', () => {
  it('polls queued -> processing -> completed, then stops and shows the generated incidents', async () => {
    const onChanged = vi.fn();
    const states = [
      videoJob(),
      videoJob({ status: 'processing', processed_frames: 5, progress_percent: 29, started_at: '2026-12-02T22:55:57Z', attempts: 1 }),
      completedJob(),
    ];
    const pending = []; // each job poll waits until the test releases the next state
    let served = 0;
    const fetch = mockFetch((url) => {
      if (url.pathname === jobPath) return new Promise((resolve) => pending.push(() => resolve(json(200, states[served++]))));
      return json(200, page([summary(5, { source_id: 4 })]));
    });
    const release = async () => {
      await waitFor(() => expect(pending.length).toBe(1));
      await act(async () => pending.shift()());
    };
    render(<VideoJob id={JOB_ID} version={0} onChanged={onChanged} pollMs={10} />);
    await release();
    expect(screen.getByText('Queued')).toBeTruthy();
    expect(screen.getByText(/Waiting in the queue/)).toBeTruthy();
    await release();
    expect(screen.getByText('Processing')).toBeTruthy();
    expect(screen.getByText('29%')).toBeTruthy();
    expect(onChanged).not.toHaveBeenCalled();
    await release();
    expect(await screen.findByText('Processing complete')).toBeTruthy();
    expect(screen.getByText('Completed')).toBeTruthy();
    expect(screen.getByText('100%')).toBeTruthy();
    expect(onChanged).toHaveBeenCalledTimes(1);

    const panel = within(await screen.findByRole('region', { name: 'Incidents from this video' }));
    expect(panel.getByText('#5').getAttribute('href')).toBe('#/incidents/5');
    expect(panel.getByText('Needs review')).toBeTruthy();
    expect(panel.getByText('Frame 0 · 00:00.00')).toBeTruthy();
    expect(panel.getByText('Open in Incidents page →').getAttribute('href')).toBe('#/incidents?source_id=4');
    const incidentsCall = fetch.mock.calls.map(([u]) => new URL(String(u))).find((u) => u.pathname === '/incidents');
    expect(Object.fromEntries(incidentsCall.searchParams)).toEqual({ source_id: '4', page_size: '100' });

    const settled = jobCalls(fetch);
    expect(settled).toBe(3);
    await new Promise((r) => setTimeout(r, 80));
    expect(jobCalls(fetch)).toBe(settled); // no polling after a terminal state
  });

  it('shows processing progress from the real counts', async () => {
    serve([videoJob({ status: 'processing', processed_frames: 5, progress_percent: 29, attempts: 1 })]);
    render(<VideoJob id={JOB_ID} version={0} pollMs={60000} />);
    expect(await screen.findByText('Processing')).toBeTruthy();
    expect(screen.getByText('29%')).toBeTruthy();
    expect(screen.getByText(/Detecting workers and PPE/)).toBeTruthy();
    const counts = within(screen.getByRole('region', { name: 'Processing progress' }));
    expect(counts.getByText('Processed frames').nextSibling.textContent).toBe('5');
    expect(counts.getByText('Expected frames').nextSibling.textContent).toBe('17');
    expect(counts.getByRole('progressbar').getAttribute('aria-valuenow')).toBe('29');
    expect(screen.getByText('Results appear when processing finishes')).toBeTruthy();
  });

  it('says when all frames are analysed and incidents are being saved', async () => {
    serve([videoJob({ status: 'processing', processed_frames: 17, progress_percent: 99 })]);
    render(<VideoJob id={JOB_ID} version={0} pollMs={60000} />);
    expect(await screen.findByText(/Saving incidents and evidence images/)).toBeTruthy();
  });

  it('shows an indeterminate bar when the total frame count is unknown', async () => {
    serve([videoJob({ status: 'processing', processed_frames: 3, expected_frames: null, progress_percent: null })]);
    render(<VideoJob id={JOB_ID} version={0} pollMs={60000} />);
    expect(await screen.findByText('Progress unknown')).toBeTruthy();
    expect(screen.getByText('Unknown')).toBeTruthy();
    expect(screen.getByText(/does not report its frame count/)).toBeTruthy();
    expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBeNull();
  });

  it('shows a partial-processing warning', async () => {
    serve([completedJob({ frame_errors: 2, rules_status: 'partial' })]);
    render(<VideoJob id={JOB_ID} version={0} pollMs={10} />);
    expect(await screen.findByText('Partially processed')).toBeTruthy();
    expect(screen.getByText(/2 frames could not be read or analysed/)).toBeTruthy();
    expect(screen.queryByText('Processing complete')).toBeNull();
  });

  it('reports re-processed videos as already recorded', async () => {
    serve([completedJob({ incidents_created: 0, incidents_already_recorded: 1 })]);
    render(<VideoJob id={JOB_ID} version={0} pollMs={10} />);
    expect(await screen.findByText(/No new incidents recorded · 1 already recorded/)).toBeTruthy();
    const counts = within(screen.getByRole('region', { name: 'Processing progress' }));
    expect(counts.getByText('Already recorded').nextSibling.textContent).toBe('1');
    expect(counts.getByText('New incidents').nextSibling.textContent).toBe('0');
  });

  it('shows the empty state when a completed video has no incidents', async () => {
    serve([completedJob({ incidents_detected: 0, incidents_created: 0, source_id: null })]);
    render(<VideoJob id={JOB_ID} version={0} pollMs={10} />);
    expect(await screen.findByText('No PPE incidents detected')).toBeTruthy();
  });

  it('shows a failed job and retries it', async () => {
    const fetch = serve([
      videoJob({ status: 'failed', error: 'No sampled frame could be processed (17 frame error(s)).', processed_frames: 17, frame_errors: 17, attempts: 1 }),
      videoJob({ status: 'queued', attempts: 1 }),
    ]);
    render(<VideoJob id={JOB_ID} version={0} pollMs={60000} />);
    expect(await screen.findByText('Processing failed')).toBeTruthy();
    expect(screen.getByText(/No sampled frame could be processed/)).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: /Retry processing/ }));
    expect(await screen.findByText('Queued')).toBeTruthy();
    expect(screen.queryByText('Processing failed')).toBeNull();
    const posts = fetch.mock.calls.filter(([, init]) => init?.method === 'POST').map(([u]) => new URL(String(u)).pathname);
    expect(posts).toEqual([`${jobPath}/retry`]);
  });

  it('shows a rejected retry once', async () => {
    serve([videoJob({ status: 'failed', error: 'boom' })], {
      retry: () => json(429, { detail: 'The processing queue is full (5 videos waiting or in progress).', code: 'queue_full' }),
    });
    render(<VideoJob id={JOB_ID} version={0} pollMs={60000} />);
    fireEvent.click(await screen.findByRole('button', { name: /Retry processing/ }));
    expect(await screen.findByText('Retry not possible')).toBeTruthy();
    expect(screen.getAllByText(/processing queue is full/)).toHaveLength(1);
    expect(screen.getByText('HTTP 429 · queue_full')).toBeTruthy();
  });

  it('shows not found for an unknown job', async () => {
    mockFetch(() => json(404, { detail: 'Video job not found.', code: 'job_not_found' }));
    render(<VideoJob id={JOB_ID} version={0} />);
    expect(await screen.findByText('Video job not found')).toBeTruthy();
  });

  it('shows API-unavailable on first load and recovers with Try again', async () => {
    let fail = true;
    mockFetch((url) => {
      if (fail) throw new TypeError('Failed to fetch');
      return url.pathname === jobPath ? json(200, completedJob({ source_id: null, incidents_created: 0 })) : json(200, page([]));
    });
    render(<VideoJob id={JOB_ID} version={0} pollMs={10} />);
    expect(await screen.findByText('Could not load the video job')).toBeTruthy();
    expect(screen.getByText(/Cannot reach the API/)).toBeTruthy();
    fail = false;
    fireEvent.click(screen.getByRole('button', { name: /Try again/ }));
    expect(await screen.findByText('Completed')).toBeTruthy();
  });

  it('keeps the last status during a connection loss and resumes polling', async () => {
    let n = 0;
    mockFetch((url) => {
      n += 1;
      if (n === 2) throw new TypeError('Failed to fetch');
      if (url.pathname === '/incidents') return json(200, page([]));
      return json(200, n === 1 ? videoJob({ status: 'processing', processed_frames: 4, progress_percent: 23 }) : completedJob({ source_id: null }));
    });
    render(<VideoJob id={JOB_ID} version={0} pollMs={10} />);
    expect(await screen.findByText('Connection to the API lost')).toBeTruthy();
    expect(screen.getByText('23%')).toBeTruthy(); // last known state stays visible
    expect(await screen.findByText('Completed')).toBeTruthy();
    expect(screen.queryByText('Connection to the API lost')).toBeNull();
  });
});
