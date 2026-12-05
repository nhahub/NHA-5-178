import { afterEach, describe, expect, it, vi } from 'vitest';
import { API_BASE_URL, ApiError, getVideoJob, listVideoJobs, retryVideoJob, uploadVideo, validateVideoFile } from './api.js';
import { formatBytes, formatDuration } from './format.js';
import { JOB_ID, fakeFile, installFakeXHR, json, mockFetch, videoJob } from './test/fakeApi.js';

afterEach(() => vi.unstubAllGlobals());

describe('video API client', () => {
  it('validates the file type and size before uploading', () => {
    expect(validateVideoFile(fakeFile('site.mp4'))).toBeNull();
    for (const name of ['a.MOV', 'b.avi', 'c.mkv']) expect(validateVideoFile(fakeFile(name))).toBeNull();
    expect(validateVideoFile(fakeFile('notes.txt'))).toMatch(/Unsupported file type/);
    expect(validateVideoFile(fakeFile('clip.webm'))).toMatch(/Unsupported file type/);
    expect(validateVideoFile(fakeFile('mp4'))).toMatch(/Unsupported file type/);
    expect(validateVideoFile(fakeFile('empty.mp4', 0))).toMatch(/empty/);
    expect(validateVideoFile(fakeFile('big.mp4', 200 * 1024 * 1024))).toBeNull();
    expect(validateVideoFile(fakeFile('big.mp4', 200 * 1024 * 1024 + 1))).toMatch(/200 MiB/);
    expect(validateVideoFile(null)).toMatch(/Choose/);
  });

  it('uploads multipart form data with progress and resolves with the queued job', async () => {
    const XHR = installFakeXHR();
    const progress = [];
    const promise = uploadVideo(fakeFile('site.mp4', 1000), { cameraLabel: 'Gate 1', onProgress: (p) => progress.push(p) });
    const xhr = XHR.instances[0];
    expect([xhr.method, xhr.url]).toEqual(['POST', `${API_BASE_URL}/videos`]);
    expect(xhr.body.get('file').name).toBe('site.mp4');
    expect(xhr.body.get('camera_label')).toBe('Gate 1');
    xhr.progress(400, 1200);
    xhr.progress(1200, 1200);
    xhr.respond(202, videoJob());
    await expect(promise).resolves.toMatchObject({ id: JOB_ID, status: 'queued' });
    expect(progress).toEqual([{ loaded: 400, total: 1200 }, { loaded: 1200, total: 1200 }]);
  });

  it('omits an empty camera label', () => {
    const XHR = installFakeXHR();
    uploadVideo(fakeFile('site.mp4', 10));
    expect(XHR.instances[0].body.has('camera_label')).toBe(false);
  });

  it('turns error responses and network failures into ApiError', async () => {
    const XHR = installFakeXHR();
    const rejected = uploadVideo(fakeFile('site.mp4', 10));
    XHR.instances[0].respond(422, { detail: 'The first video frame could not be decoded.', code: 'invalid_video' });
    await expect(rejected).rejects.toMatchObject({ status: 422, code: 'invalid_video', message: 'The first video frame could not be decoded.' });

    const offline = uploadVideo(fakeFile('site.mp4', 10));
    XHR.instances[1].fail();
    const error = await offline.catch((e) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect([error.status, error.code]).toEqual([0, 'network_error']);
    expect(error.message).toContain(API_BASE_URL);
  });

  it('aborts an upload through the signal', async () => {
    const XHR = installFakeXHR();
    const controller = new AbortController();
    const promise = uploadVideo(fakeFile('site.mp4', 10), { signal: controller.signal });
    controller.abort();
    expect(XHR.instances[0].aborted).toBe(true);
    await expect(promise).rejects.toMatchObject({ name: 'AbortError' });
  });

  it('reads jobs and retries with POST', async () => {
    const fetch = mockFetch((url, init) => json(init.method === 'POST' ? 202 : 200, url.pathname === '/videos' ? { items: [] } : videoJob()));
    await listVideoJobs({ page_size: 10 });
    await getVideoJob(JOB_ID);
    await retryVideoJob(JOB_ID);
    expect(fetch.mock.calls.map(([u, init]) => `${init.method || 'GET'} ${String(u).replace(API_BASE_URL, '')}`)).toEqual([
      'GET /videos?page_size=10', `GET /videos/${JOB_ID}`, `POST /videos/${JOB_ID}/retry`,
    ]);
  });

  it('formats sizes and durations', () => {
    expect([formatBytes(512), formatBytes(1536), formatBytes(24134881), formatBytes(undefined)]).toEqual(['512 B', '1.5 KiB', '23.0 MiB', '—']);
    expect([formatDuration(8.24), formatDuration(299.95), formatDuration(59.96), formatDuration(61.5), formatDuration(null)])
      .toEqual(['8.2 s', '5 min 0.0 s', '1 min 0.0 s', '1 min 1.5 s', '—']);
  });
});
