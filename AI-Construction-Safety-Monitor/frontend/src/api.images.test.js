import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, MAX_IMAGE_BYTES, detectImage, validateImageFile } from './api.js';
import { detectionResult, fakeFile, json, mockFetch } from './test/fakeApi.js';

afterEach(() => vi.unstubAllGlobals());

describe('validateImageFile', () => {
  it('accepts JPG, JPEG and PNG (any case)', () => {
    for (const [name, type] of [['a.jpg', 'image/jpeg'], ['b.JPEG', 'image/jpeg'], ['c.Png', 'image/png'], ['d.jpg', '']]) {
      expect(validateImageFile(fakeFile(name, 1000, type))).toBeNull();
    }
  });

  it('rejects other types, empty and oversized files with clear messages', () => {
    expect(validateImageFile(fakeFile('a.gif', 1000, 'image/gif'))).toMatch(/Unsupported file type.*JPG, JPEG or PNG/);
    expect(validateImageFile(fakeFile('notes.txt', 1000, 'text/plain'))).toMatch(/Unsupported file type/);
    expect(validateImageFile(fakeFile('a.webp', 1000, 'image/webp'))).toMatch(/Unsupported file type/);
    expect(validateImageFile(fakeFile('fake.jpg', 1000, 'application/pdf'))).toMatch(/Unsupported file type \(application\/pdf\)/);
    expect(validateImageFile(fakeFile('empty.png', 0, 'image/png'))).toBe('The selected file is empty.');
    expect(validateImageFile(fakeFile('big.jpg', MAX_IMAGE_BYTES + 1, 'image/jpeg'))).toBe('The file is larger than the 10 MiB limit.');
    expect(validateImageFile(fakeFile('max.jpg', MAX_IMAGE_BYTES, 'image/jpeg'))).toBeNull();
  });
});

describe('detectImage', () => {
  it('posts the image as multipart with persist and camera label', async () => {
    const fetch = mockFetch(() => json(200, detectionResult({ persisted: true })));
    const body = await detectImage(fakeFile('crew.jpg', 2000, 'image/jpeg'), { persist: true, cameraLabel: 'Gate 4' });
    expect(body.persistence.incident_ids).toEqual([41, 42]);
    const [url, init] = fetch.mock.calls[0];
    const parsed = new URL(url);
    expect(parsed.pathname).toBe('/predict/image');
    expect(Object.fromEntries(parsed.searchParams)).toEqual({ persist: 'true', camera_label: 'Gate 4' });
    expect(init.method).toBe('POST');
    expect(init.body).toBeInstanceOf(FormData);
    expect(init.body.get('file').name).toBe('crew.jpg');
    expect(init.headers['Content-Type']).toBeUndefined(); // the browser sets the multipart boundary
  });

  it('sends no persistence parameters when saving is off', async () => {
    const fetch = mockFetch(() => json(200, detectionResult()));
    await detectImage(fakeFile('crew.png', 2000, 'image/png'), { persist: false, cameraLabel: 'ignored' });
    expect(new URL(fetch.mock.calls[0][0]).search).toBe('');
  });

  it('asks for the AI debug data only when requested', async () => {
    const fetch = mockFetch(() => json(200, detectionResult()));
    await detectImage(fakeFile('crew.png', 2000, 'image/png'), { debug: true });
    await detectImage(fakeFile('crew.png', 2000, 'image/png'), { persist: true, debug: true });
    await detectImage(fakeFile('crew.png', 2000, 'image/png'), { debug: false });
    expect(fetch.mock.calls.map(([u]) => new URL(u).search)).toEqual(['?debug=true', '?persist=true&debug=true', '']);
  });

  it('derives the MIME type from the extension when the browser gives none', async () => {
    const fetch = mockFetch(() => json(200, detectionResult()));
    await detectImage(fakeFile('photo.PNG', 2000, ''));
    expect(fetch.mock.calls[0][1].body.get('file').type).toBe('image/png');
  });

  it('rejects with the server code and message', async () => {
    mockFetch(() => json(400, { detail: 'Could not decode the uploaded image.', code: 'invalid_image' }));
    const error = await detectImage(fakeFile('bad.jpg', 10, 'image/jpeg')).catch((e) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect([error.status, error.code, error.message]).toEqual([400, 'invalid_image', 'Could not decode the uploaded image.']);
  });

  it('reports a network failure', async () => {
    mockFetch(() => { throw new TypeError('Failed to fetch'); });
    const error = await detectImage(fakeFile('a.jpg', 10, 'image/jpeg')).catch((e) => e);
    expect([error.status, error.code]).toEqual([0, 'network_error']);
  });
});
