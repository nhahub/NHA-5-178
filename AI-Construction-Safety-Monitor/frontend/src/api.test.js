import { afterEach, describe, expect, it, vi } from 'vitest';
import { API_BASE_URL, ApiError, evidenceImageUrl, getHealth, getStats, listIncidents, reviewIncident, toQuery } from './api.js';
import { frameText, formatConfidence, formatOffset } from './format.js';
import { json, mockFetch } from './test/fakeApi.js';

afterEach(() => vi.unstubAllGlobals());

describe('api client', () => {
  it('builds query strings without empty values', () => {
    expect(toQuery({ status: 'confirmed', type: '', page: 2, date_from: null })).toBe('?status=confirmed&page=2');
    expect(toQuery({})).toBe('');
  });

  it('calls the configured backend and returns JSON', async () => {
    const fetch = mockFetch(() => json(200, { items: [], total: 0, page: 1, page_size: 20, pages: 0 }));
    await listIncidents({ status: 'dismissed', page: 1 });
    expect(String(fetch.mock.calls[0][0])).toBe(`${API_BASE_URL}/incidents?status=dismissed&page=1`);
    expect(evidenceImageUrl(7)).toBe(`${API_BASE_URL}/incidents/7/evidence-image`);
  });

  it('maps backend error bodies to ApiError', async () => {
    mockFetch(() => json(409, { detail: 'Incident 1 was already reviewed (confirmed).', code: 'already_reviewed' }));
    const error = await reviewIncident(1, 'confirm', { reviewer: 'a' }).catch((e) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect([error.status, error.code, error.message]).toEqual([409, 'already_reviewed', 'Incident 1 was already reviewed (confirmed).']);
  });

  it('reports an unreachable backend as a network error', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch'); }));
    const error = await listIncidents({}).catch((e) => e);
    expect([error.status, error.code]).toEqual([0, 'network_error']);
    expect(error.message).toContain(API_BASE_URL);
  });

  it('sends reviewer and optional note to the review endpoint', async () => {
    const fetch = mockFetch(() => json(200, {}));
    await reviewIncident(3, 'dismiss', { reviewer: 'Lead', note: '' });
    const [url, init] = fetch.mock.calls[0];
    expect(String(url)).toBe(`${API_BASE_URL}/incidents/3/dismiss`);
    expect([init.method, JSON.parse(init.body)]).toEqual(['POST', { reviewer: 'Lead' }]);
    expect(() => reviewIncident(3, 'delete', { reviewer: 'x' })).toThrow();
  });

  it('returns the unhealthy body of a 503 health check', async () => {
    mockFetch(() => json(503, { status: 'unhealthy', detail: 'Database is unavailable.', code: 'service_unavailable' }));
    expect((await getHealth()).status).toBe('unhealthy');
  });

  it('aggregates statistics from filtered totals', async () => {
    const counts = { 'missing_helmet|confirmed': 1, 'missing_vest|dismissed': 1, 'missing_vest|unverified_model_output': 2 };
    mockFetch((url) => {
      const key = `${url.searchParams.get('type')}|${url.searchParams.get('status')}`;
      const total = url.searchParams.has('type') ? counts[key] || 0 : 4;
      expect(url.searchParams.get('page_size')).toBe('1');
      return json(200, { items: [], total, page: 1, page_size: 1, pages: total });
    });
    const stats = await getStats();
    expect(stats.total).toBe(4);
    expect(stats.byStatus).toEqual({ unverified_model_output: 2, confirmed: 1, dismissed: 1 });
    expect(stats.byType.missing_vest).toEqual({ total: 3, unverified_model_output: 2, confirmed: 0, dismissed: 1 });
  });
});

describe('formatting', () => {
  it('formats confidence, offsets and frames', () => {
    expect(formatConfidence(0.61709)).toBe('61.7%');
    expect(formatConfidence(undefined)).toBe('—');
    expect(formatOffset(65.5)).toBe('01:05.50');
    expect(frameText({ frame_index: 12, timestamp_seconds: 0.48 }, { kind: 'video' })).toBe('Frame 12 · 00:00.48');
    expect(frameText({ frame_index: 0 }, { kind: 'image' })).toBe('Still image');
  });
});
