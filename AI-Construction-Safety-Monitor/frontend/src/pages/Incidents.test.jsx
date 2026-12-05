import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { clearSourceCache } from '../api.js';
import { detail, json, mockFetch, summary } from '../test/fakeApi.js';
import Incidents from './Incidents.jsx';

beforeEach(() => {
  clearSourceCache();
  window.location.hash = '#/incidents';
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const page = (items, total = items.length, pageSize = 20) => ({ items, total, page: 1, page_size: pageSize, pages: Math.ceil(total / pageSize) });

describe('Incidents page', () => {
  it('shows rows from the API with source and frame information', async () => {
    mockFetch((url) => {
      if (url.pathname === '/incidents') return json(200, page([summary(3, { source_id: 2, incident_type: 'missing_vest', frame_index: 0 }), summary(1, { incident_type: 'missing_helmet', review_status: 'confirmed' })], 3));
      if (url.pathname === '/incidents/3') return json(200, detail(3, { source_id: 2 }));
      if (url.pathname === '/incidents/1') return json(200, detail(1));
      return json(404, {});
    });
    render(<Incidents params={{}} version={0} />);
    expect(await screen.findByText('#3')).toBeTruthy();
    const table = within(screen.getByRole('table'));
    expect(table.getByText('Missing helmet')).toBeTruthy();
    expect(table.getByText('Confirmed violation')).toBeTruthy();
    expect(await screen.findByText('clip.mp4')).toBeTruthy();
    expect(screen.getByText('Frame 0 · 00:00.00')).toBeTruthy();
    expect(await screen.findByText('Still image')).toBeTruthy();
    expect(screen.getByText(/Showing/).textContent).toContain('of 3');
  });

  it('passes filters and pagination to the backend', async () => {
    const fetch = mockFetch(() => json(200, page([])));
    render(<Incidents params={{ status: 'confirmed', type: 'missing_vest', date_from: '2026-12-01', date_to: '2026-12-02', page: '2', page_size: '50' }} version={0} />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    const url = new URL(String(fetch.mock.calls[0][0]));
    expect(Object.fromEntries(url.searchParams)).toEqual({ status: 'confirmed', type: 'missing_vest', date_from: '2026-12-01', date_to: '2026-12-02', page: '2', page_size: '50' });
  });

  it('changing a filter updates the URL and resets to page 1', async () => {
    mockFetch(() => json(200, page([])));
    render(<Incidents params={{ page: '3' }} version={0} />);
    fireEvent.change(screen.getByLabelText('Review status'), { target: { value: 'dismissed' } });
    expect(window.location.hash).toBe('#/incidents?status=dismissed');
  });

  it('shows the filtered empty state', async () => {
    mockFetch(() => json(200, page([])));
    render(<Incidents params={{ status: 'dismissed' }} version={0} />);
    expect(await screen.findByText('No incidents match these filters')).toBeTruthy();
  });

  it('rejects an inverted date range without calling the API', async () => {
    const fetch = mockFetch(() => json(200, page([])));
    render(<Incidents params={{ date_from: '2026-12-05', date_to: '2026-12-01' }} version={0} />);
    expect(await screen.findByText('Invalid date range')).toBeTruthy();
    expect(fetch).not.toHaveBeenCalled();
  });

  it('shows API errors with a retry that reloads', async () => {
    let fail = true;
    mockFetch(() => (fail ? json(503, { detail: 'Database is unavailable.', code: 'database_unavailable' }) : json(200, page([]))));
    render(<Incidents params={{}} version={0} />);
    expect(await screen.findByText('Database is unavailable.')).toBeTruthy();
    expect(screen.getByText('HTTP 503 · database_unavailable')).toBeTruthy();
    fail = false;
    fireEvent.click(screen.getByText('Try again'));
    expect(await screen.findByText('No incidents recorded yet')).toBeTruthy();
  });

  it('searches the loaded page by id and source', async () => {
    mockFetch((url) => (url.pathname === '/incidents'
      ? json(200, page([summary(5), summary(6, { source_id: 2 })]))
      : json(200, detail(Number(url.pathname.split('/')[2]), { source_id: url.pathname.endsWith('6') ? 2 : 1 }))));
    render(<Incidents params={{}} version={0} />);
    await screen.findByText('clip.mp4');
    const search = screen.getByLabelText('Search loaded incidents');
    fireEvent.change(search, { target: { value: 'clip' } });
    expect(screen.queryByText('#5')).toBeNull();
    expect(screen.getByText('#6')).toBeTruthy();
    fireEvent.change(search, { target: { value: '#5' } });
    expect(screen.getByText('#5')).toBeTruthy();
    expect(screen.getByText('Open incident #5')).toBeTruthy();
    fireEvent.change(search, { target: { value: 'zzz' } });
    expect(screen.getByText(/Nothing on this page matches/)).toBeTruthy();
  });

  it('filters by the source of an uploaded video and lets the filter be removed', async () => {
    const fetch = mockFetch((url) => {
      if (url.pathname === '/incidents') return json(200, page([summary(5, { source_id: 4 })]));
      return json(200, detail(5, { source_id: 2 }));
    });
    render(<Incidents params={{ source_id: '4', status: 'unverified_model_output' }} version={0} />);
    expect(await screen.findByText('#5')).toBeTruthy();
    const url = new URL(String(fetch.mock.calls[0][0]));
    expect(Object.fromEntries(url.searchParams)).toEqual({ status: 'unverified_model_output', source_id: '4', page: '1', page_size: '20' });
    expect(screen.getByText('Source #4')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Remove source #4 filter' }));
    expect(window.location.hash).toBe('#/incidents?status=unverified_model_output');
  });

  it('ignores an invalid source filter', async () => {
    const fetch = mockFetch(() => json(200, page([])));
    render(<Incidents params={{ source_id: '../1' }} version={0} />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(new URL(String(fetch.mock.calls[0][0])).searchParams.has('source_id')).toBe(false);
    expect(screen.queryByText(/Source #/)).toBeNull();
  });
});
