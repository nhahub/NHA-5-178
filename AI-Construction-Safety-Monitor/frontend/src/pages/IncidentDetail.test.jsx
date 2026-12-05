import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { API_BASE_URL } from '../api.js';
import { detail, json, mockFetch } from '../test/fakeApi.js';
import IncidentDetail, { ANONYMOUS_REVIEWER } from './IncidentDetail.jsx';

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

function setup(state) {
  const posts = [];
  const fetch = mockFetch((url, init) => {
    if (init.method === 'POST') {
      posts.push({ url: url.pathname, body: JSON.parse(init.body) });
      return state.post(url, JSON.parse(init.body));
    }
    return json(200, state.current);
  });
  return { fetch, posts };
}

function reviewed(id, status, reviewer, note) {
  const d = detail(id, { review_status: status });
  d.review = { status, reviewed_by: reviewer, reviewed_at: '2026-12-02T22:00:00Z', note };
  return d;
}

describe('Incident detail and review', () => {
  it('shows evidence image, detection facts and source', async () => {
    setup({ current: detail(3, { source_id: 2, confidence: 0.6171 }) });
    render(<IncidentDetail id={3} version={0} onReviewed={() => {}} />);
    const image = await screen.findByAltText(/Evidence for incident 3/);
    expect(image.getAttribute('src')).toBe(`${API_BASE_URL}/incidents/3/evidence-image`);
    expect(screen.getAllByText('61.7%').length).toBeGreaterThan(0);
    expect(screen.getByText('clip.mp4')).toBeTruthy();
    expect(screen.getByText('Frame 0')).toBeTruthy();
    expect(screen.getByText('Needs review')).toBeTruthy();
  });

  it('confirms after a second click, posts once, and refreshes', async () => {
    const state = { current: detail(4) };
    state.post = (url, body) => {
      state.current = reviewed(4, 'confirmed', body.reviewer, body.note);
      return new Promise((resolve) => setTimeout(() => resolve(json(200, state.current)), 30));
    };
    const { posts } = setup(state);
    const onReviewed = vi.fn();
    render(<IncidentDetail id={4} version={0} onReviewed={onReviewed} />);
    fireEvent.change(await screen.findByLabelText(/Reviewer name/), { target: { value: 'Site Lead' } });
    fireEvent.change(screen.getByLabelText(/Review note/), { target: { value: 'No vest visible.' } });
    fireEvent.click(screen.getByRole('button', { name: /Confirm violation/ }));
    expect(posts).toHaveLength(0); // first click only asks for confirmation
    const yes = screen.getByRole('button', { name: /Yes, confirm violation/ });
    fireEvent.click(yes);
    fireEvent.click(yes); // double click while saving
    expect(await screen.findByText('Review saved')).toBeTruthy();
    expect(posts).toEqual([{ url: '/incidents/4/confirm', body: { reviewer: 'Site Lead', note: 'No vest visible.' } }]);
    expect(onReviewed).toHaveBeenCalledTimes(1);
    expect(window.localStorage.getItem('safety-monitor.reviewer')).toBe('Site Lead');
  });

  it('records a blank reviewer as the anonymous dashboard reviewer and can cancel', async () => {
    const state = { current: detail(5) };
    state.post = (url, body) => json(200, reviewed(5, 'dismissed', body.reviewer, null));
    const { posts } = setup(state);
    render(<IncidentDetail id={5} version={0} onReviewed={() => {}} />);
    fireEvent.click(await screen.findByRole('button', { name: /^Dismiss$/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('button', { name: /Yes, dismiss/ })).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /^Dismiss$/ }));
    fireEvent.click(screen.getByRole('button', { name: /Yes, dismiss/ }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toEqual({ url: '/incidents/5/dismiss', body: { reviewer: ANONYMOUS_REVIEWER } });
  });

  it('shows a 409 conflict clearly and reloads the current state', async () => {
    const state = { current: detail(6) };
    state.post = () => json(409, { detail: 'Incident 6 was already reviewed (dismissed).', code: 'already_reviewed' });
    setup(state);
    const onReviewed = vi.fn();
    render(<IncidentDetail id={6} version={0} onReviewed={onReviewed} />);
    fireEvent.click(await screen.findByRole('button', { name: /Confirm violation/ }));
    fireEvent.click(screen.getByRole('button', { name: /Yes, confirm violation/ }));
    expect(await screen.findByText(/already reviewed \(dismissed\)/)).toBeTruthy();
    expect(screen.getByText(/already_reviewed/)).toBeTruthy();
    expect(onReviewed).toHaveBeenCalledTimes(1);
  });

  it('shows the stored review instead of the form for reviewed incidents', async () => {
    setup({ current: reviewed(7, 'confirmed', 'Safety Officer', 'Worker without helmet visible.') });
    render(<IncidentDetail id={7} version={0} onReviewed={() => {}} />);
    expect(await screen.findByText('Confirmed as a PPE violation')).toBeTruthy();
    expect(screen.getByText('Safety Officer')).toBeTruthy();
    expect(screen.getByText('Worker without helmet visible.')).toBeTruthy();
    expect(screen.queryByRole('button', { name: /Confirm violation/ })).toBeNull();
  });

  it('handles a missing incident and an unreachable API', async () => {
    mockFetch(() => json(404, { detail: 'Incident 99 not found.', code: 'incident_not_found' }));
    render(<IncidentDetail id={99} version={0} onReviewed={() => {}} />);
    expect(await screen.findByText('Incident #99 does not exist')).toBeTruthy();
    cleanup();
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch'); }));
    render(<IncidentDetail id={8} version={0} onReviewed={() => {}} />);
    expect(await screen.findByText('Could not load incident #8')).toBeTruthy();
    expect(screen.getByText(/Cannot reach the API/)).toBeTruthy();
  });
});
