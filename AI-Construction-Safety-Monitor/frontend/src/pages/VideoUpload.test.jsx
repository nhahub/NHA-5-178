import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { JOB_ID, completedJob, fakeFile, installFakeXHR, json, mockFetch, videoJob } from '../test/fakeApi.js';
import VideoUpload, { RecentJobs } from './VideoUpload.jsx';

const list = (items) => ({ items, total: items.length, page: 1, page_size: 10, pages: items.length ? 1 : 0 });
const choose = (file) => fireEvent.change(screen.getByLabelText('Video file'), { target: { files: [file] } });
const uploadButton = () => screen.getByRole('button', { name: /Upload and process/ });

beforeEach(() => {
  window.location.hash = '#/videos';
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe('Video upload form', () => {
  it('shows the selected file, real upload progress, then opens the queued job', async () => {
    mockFetch(() => json(200, list([])));
    const XHR = installFakeXHR();
    render(<VideoUpload version={0} />);
    choose(fakeFile('north gate.mp4', 3 * 1024 * 1024));
    expect(screen.getByText('north gate.mp4')).toBeTruthy();
    expect(screen.getByText('3.0 MiB')).toBeTruthy();
    fireEvent.change(screen.getByPlaceholderText(/Gate 2/), { target: { value: ' Gate 7 ' } });

    fireEvent.click(uploadButton());
    const xhr = XHR.instances[0];
    expect(xhr.body.get('file').name).toBe('north gate.mp4');
    expect(xhr.body.get('camera_label')).toBe('Gate 7');
    expect(screen.getByText('Uploading…')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Cancel upload' })).toBeTruthy();

    act(() => xhr.progress(1.5 * 1024 * 1024, 3 * 1024 * 1024));
    expect(screen.getByText('50%')).toBeTruthy();
    expect(screen.getByText('1.5 MiB of 3.0 MiB')).toBeTruthy();
    expect(screen.getByRole('progressbar', { name: 'Upload progress' }).getAttribute('aria-valuenow')).toBe('50');

    act(() => xhr.progress(3 * 1024 * 1024, 3 * 1024 * 1024));
    expect(screen.getByText(/server is checking the video/)).toBeTruthy();
    await act(async () => xhr.respond(202, videoJob()));
    expect(window.location.hash).toBe(`#/videos/${JOB_ID}`);
  });

  it('rejects unsupported, empty and oversized files without uploading', () => {
    mockFetch(() => json(200, list([])));
    const XHR = installFakeXHR();
    render(<VideoUpload version={0} />);
    for (const [file, message] of [[fakeFile('notes.txt', 10, 'text/plain'), /Unsupported file type/],
      [fakeFile('clip.webm'), /Unsupported file type/], [fakeFile('empty.mp4', 0), /empty/],
      [fakeFile('huge.mov', 201 * 1024 * 1024), /200 MiB upload limit/]]) {
      choose(file);
      const alert = screen.getByRole('alert');
      expect(alert.textContent).toMatch(message);
      expect(uploadButton().disabled).toBe(true);
    }
    choose(fakeFile('ok.mkv'));
    expect(screen.queryByRole('alert')).toBeNull();
    expect(uploadButton().disabled).toBe(false);
    expect(XHR.instances).toHaveLength(0);
  });

  it('shows server validation errors with status and code', async () => {
    mockFetch(() => json(200, list([])));
    const XHR = installFakeXHR();
    render(<VideoUpload version={0} />);
    choose(fakeFile('corrupt.mp4', 4096));
    fireEvent.click(uploadButton());
    await act(async () => XHR.instances[0].respond(422, { detail: 'The first video frame could not be decoded. The file may be corrupted.', code: 'invalid_video' }));
    const alert = screen.getByRole('alert');
    expect(alert.textContent).toContain('Upload rejected');
    expect(alert.textContent).toContain('The first video frame could not be decoded.');
    expect(alert.textContent).toContain('HTTP 422 · invalid_video');
    expect(window.location.hash).toBe('#/videos');
    expect(uploadButton().disabled).toBe(false); // can try again
  });

  it('shows queue-full and network errors clearly', async () => {
    mockFetch(() => json(200, list([])));
    const XHR = installFakeXHR();
    render(<VideoUpload version={0} />);
    choose(fakeFile('site.mp4'));
    fireEvent.click(uploadButton());
    await act(async () => XHR.instances[0].respond(429, { detail: 'The processing queue is full (5 videos waiting or in progress).', code: 'queue_full' }));
    expect(screen.getByRole('alert').textContent).toContain('HTTP 429 · queue_full');

    fireEvent.click(uploadButton());
    await act(async () => XHR.instances[1].fail());
    expect(screen.getAllByRole('alert')).toHaveLength(1);
    expect(screen.getByRole('alert').textContent).toMatch(/Cannot reach the API at .*network_error/);
  });

  it('cancels an upload in progress', async () => {
    mockFetch(() => json(200, list([])));
    const XHR = installFakeXHR();
    render(<VideoUpload version={0} />);
    choose(fakeFile('site.mp4'));
    fireEvent.click(uploadButton());
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Cancel upload' })));
    expect(XHR.instances[0].aborted).toBe(true);
    expect(screen.getByText(/Upload cancelled/)).toBeTruthy();
    expect(screen.queryByRole('alert')).toBeNull();
  });
});

describe('Recent video jobs', () => {
  it('lists jobs with status, frames and incident counts, linking to each job', async () => {
    mockFetch(() => json(200, list([
      videoJob({ id: 'aaaaaaaa-0000-0000-0000-000000000001', status: 'processing', processed_frames: 5, progress_percent: 29, filename: 'a.mp4' }),
      completedJob({ id: 'aaaaaaaa-0000-0000-0000-000000000002', filename: 'b.mp4', incidents_created: 0, incidents_already_recorded: 1 }),
      completedJob({ id: 'aaaaaaaa-0000-0000-0000-000000000003', filename: 'c.mp4', frame_errors: 2, rules_status: 'partial' }),
      videoJob({ id: 'aaaaaaaa-0000-0000-0000-000000000004', status: 'failed', filename: 'd.mp4', error: 'boom' }),
    ])));
    render(<RecentJobs version={0} refreshMs={60000} />);
    const table = within(await screen.findByRole('table'));
    expect(table.getByText('Processing')).toBeTruthy();
    expect(table.getAllByText('Completed')).toHaveLength(2);
    expect(table.getByText('Failed')).toBeTruthy();
    expect(table.getByText('5 / 17')).toBeTruthy();
    expect(table.getByText('2 frame errors')).toBeTruthy();
    expect(table.getByText(/1 already recorded/)).toBeTruthy();
    expect(table.getByText('a.mp4').getAttribute('href')).toBe('#/videos/aaaaaaaa-0000-0000-0000-000000000001');
    expect(screen.getByText(/updating automatically/)).toBeTruthy();
    // Every cell carries a label for the stacked mobile layout.
    for (const cell of table.getAllByRole('cell')) expect(cell.getAttribute('data-label')).toBeTruthy();
  });

  it('refreshes automatically while a job is active and stops when all are finished', async () => {
    let calls = 0;
    const fetch = mockFetch(() => {
      calls += 1;
      return json(200, list([calls === 1 ? videoJob({ status: 'processing', processed_frames: 3 }) : completedJob()]));
    });
    render(<RecentJobs version={0} refreshMs={20} />);
    expect(await screen.findByText('Completed')).toBeTruthy();
    const settled = fetch.mock.calls.length;
    await new Promise((r) => setTimeout(r, 120));
    expect(fetch.mock.calls.length).toBe(settled);
    expect(screen.queryByText(/updating automatically/)).toBeNull();
  });

  it('shows the empty state', async () => {
    mockFetch(() => json(200, list([])));
    render(<RecentJobs version={0} />);
    expect(await screen.findByText('No videos uploaded yet')).toBeTruthy();
  });

  it('shows API-unavailable errors and recovers with Try again', async () => {
    let fail = true;
    mockFetch(() => {
      if (fail) throw new TypeError('Failed to fetch');
      return json(200, list([completedJob()]));
    });
    render(<RecentJobs version={0} />);
    expect(await screen.findByText('Could not load video jobs')).toBeTruthy();
    expect(screen.getByText(/Cannot reach the API/)).toBeTruthy();
    expect(screen.getByText('network_error')).toBeTruthy();
    fail = false;
    fireEvent.click(screen.getByRole('button', { name: /Try again/ }));
    expect(await screen.findByText('site.mp4')).toBeTruthy();
  });

  it('explains when video processing is not set up on the server', async () => {
    mockFetch(() => json(503, { detail: 'Video processing is not set up for this database: the video_jobs table does not exist (run src/db/manage.py init).', code: 'video_jobs_unavailable' }));
    render(<RecentJobs version={0} />);
    expect(await screen.findByText(/video_jobs table does not exist/)).toBeTruthy();
    expect(screen.getByText('HTTP 503 · video_jobs_unavailable')).toBeTruthy();
  });
});
