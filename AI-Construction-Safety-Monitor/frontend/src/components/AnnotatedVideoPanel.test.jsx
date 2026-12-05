import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { JOB_ID, completedJob, json, mockFetch, videoJob } from '../test/fakeApi.js';
import VideoJob from '../pages/VideoJob.jsx';
import AnnotatedVideoPanel from './AnnotatedVideoPanel.jsx';

const path = `/videos/${JOB_ID}/annotated`;
const OUTPUT = { width: 1280, height: 720, source_width: 3840, source_height: 2160, fps: 25, frames: 206, frames_readback: 206,
  analysed_frames: 18, held_frames: 188, not_analysed_frames: 0, bytes: 21 * 1024 * 1024, has_audio: false };
const status = (s, extra = {}) => ({ job_id: JOB_ID, enabled: s !== 'disabled', status: s, ...extra });

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** Serve annotation states in order (the last one repeats); POST answers with `post`. */
function serve(states, { post = () => json(202, status('queued')) } = {}) {
  let n = 0;
  return mockFetch((url, init) => {
    if (url.pathname === path && init?.method === 'POST') return post();
    if (url.pathname === path) return json(200, states[Math.min(n++, states.length - 1)]);
    return json(404, { detail: 'Not Found', code: 'not_found' });
  });
}
const posts = (fetch) => fetch.mock.calls.filter(([, init]) => init?.method === 'POST').map(([u]) => new URL(String(u)).pathname);
const panel = () => within(screen.getByRole('region', { name: 'Annotated video' }));

describe('Annotated video panel', () => {
  it('disabled on the server: says so and offers no action', async () => {
    const fetch = serve([status('disabled')]);
    render(<AnnotatedVideoPanel jobId={JOB_ID} pollMs={10} />);
    expect(await screen.findByText(/not enabled on this server/)).toBeTruthy();
    expect(panel().queryByRole('button')).toBeNull();
    expect(posts(fetch)).toEqual([]);
  });

  it('generate -> waiting -> rendering progress -> ready with player and download', async () => {
    const fetch = serve([status('none'), status('queued'), status('rendering', { frames_done: 103, frames_total: 206 }),
      status('ready', { finished_at: '2026-12-04T10:00:00Z', output: OUTPUT })]);
    render(<AnnotatedVideoPanel jobId={JOB_ID} pollMs={10} />);
    fireEvent.click(await screen.findByRole('button', { name: /Generate annotated video/ }));
    const video = await screen.findByLabelText('Annotated video', { selector: 'video' });
    expect(posts(fetch)).toEqual([path]);
    expect(video.getAttribute('src')).toBe(`http://127.0.0.1:8000${path}/video?v=2026-12-04T10%3A00%3A00Z`);
    expect(video.getAttribute('preload')).toBe('metadata');
    const download = panel().getByRole('link', { name: 'Download MP4' });
    expect(download.getAttribute('href')).toBe(`http://127.0.0.1:8000${path}/video?download=1&v=2026-12-04T10%3A00%3A00Z`);
    expect(panel().getByText('1280 × 720')).toBeTruthy();
    expect(panel().getByText('18 / 188 / 0')).toBeTruthy();
    expect(panel().getByText(/HELD from t=/)).toBeTruthy();
    expect(panel().getByText('Ready')).toBeTruthy();
    const calls = fetch.mock.calls.length;
    await new Promise((r) => setTimeout(r, 50));
    expect(fetch.mock.calls.length).toBe(calls); // polling stopped
  });

  it('shows rendering progress while generating', async () => {
    serve([status('rendering', { frames_done: 103, frames_total: 206 })]);
    render(<AnnotatedVideoPanel jobId={JOB_ID} pollMs={10} />);
    expect(await screen.findByText(/frame 103 of 206/)).toBeTruthy();
    expect(panel().getByText('50%')).toBeTruthy();
  });

  it('a failed generation shows its error, says the job is unaffected, and can be retried', async () => {
    const fetch = serve([status('failed', { error: 'The H.264 encoder (Windows Media Foundation) is not available on this server.' }), status('queued')]);
    render(<AnnotatedVideoPanel jobId={JOB_ID} pollMs={10} />);
    expect(await screen.findByText(/H.264 encoder/)).toBeTruthy();
    expect(panel().getByText(/job and its results are not affected/)).toBeTruthy();
    fireEvent.click(panel().getByRole('button', { name: /Generate again/ }));
    await waitFor(() => expect(posts(fetch)).toEqual([path]));
  });

  it('a refused request is shown with its code', async () => {
    serve([status('none')], { post: () => json(409, { detail: 'The annotated video for this job is already being generated.', code: 'annotation_in_progress' }) });
    render(<AnnotatedVideoPanel jobId={JOB_ID} pollMs={10} />);
    fireEvent.click(await screen.findByRole('button', { name: /Generate annotated video/ }));
    expect(await screen.findByText('Request not accepted')).toBeTruthy();
    expect(panel().getByText('HTTP 409 · annotation_in_progress')).toBeTruthy();
  });

  it('an unavailable status endpoint is reported without breaking the page', async () => {
    mockFetch(() => json(404, { detail: 'Not Found', code: 'not_found' }));
    render(<AnnotatedVideoPanel jobId={JOB_ID} pollMs={10} />);
    expect(await screen.findByText('Annotated video status unavailable')).toBeTruthy();
  });
});

describe('Annotated video on the video job page', () => {
  function servePage(job) {
    return mockFetch((url) => {
      if (url.pathname === `/videos/${JOB_ID}`) return json(200, job);
      if (url.pathname === path) return json(200, status('none'));
      if (url.pathname === '/incidents') return json(200, { items: [], total: 0, page: 1, page_size: 100, pages: 1 });
      return json(404, { detail: 'Not Found', code: 'not_found' });
    });
  }

  it('appears for a completed job, separate from its results, without changing the job', async () => {
    const fetch = servePage(completedJob());
    render(<VideoJob id={JOB_ID} version={0} pollMs={10} />);
    expect(await screen.findByRole('button', { name: /Generate annotated video/ })).toBeTruthy();
    expect(screen.getByText('Processing complete')).toBeTruthy();
    expect(posts(fetch)).toEqual([]);
  });

  it('is not shown (and not requested) before the job has completed', async () => {
    const fetch = servePage(videoJob());
    render(<VideoJob id={JOB_ID} version={0} pollMs={10} />);
    expect(await screen.findByText(/Waiting in the queue/)).toBeTruthy();
    expect(screen.queryByRole('region', { name: 'Annotated video' })).toBeNull();
    expect(fetch.mock.calls.some(([u]) => new URL(String(u)).pathname === path)).toBe(false);
  });
});
