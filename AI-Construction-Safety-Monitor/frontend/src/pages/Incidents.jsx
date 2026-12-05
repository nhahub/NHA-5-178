import { useEffect, useState } from 'react';
import { INCIDENT_TYPES, REVIEW_STATUSES, listIncidents } from '../api.js';
import { ChevronLeftIcon, ChevronRightIcon, FilterIcon, SearchIcon, ShieldIcon, VideoIcon, XIcon } from '../components/icons.jsx';
import { Confidence, EmptyState, ErrorState, SourceLabel, Spinner, StatusBadge, TypeLabel } from '../components/ui.jsx';
import { formatDateTime, formatUtc, frameText, statusLabel, typeLabel } from '../format.js';
import { buildHash, navigate, useAsync, useSources } from '../hooks.js';

const PAGE_SIZES = [10, 20, 50, 100];
// source_id is set by "Open in Incidents page" on a video job; it has no form field, only a removable chip.
const FILTER_KEYS = ['status', 'type', 'date_from', 'date_to', 'source_id'];

/** The list's current query, so the detail page can link back to the same filtered page. */
export let lastListParams = {};

function positiveInt(value, fallback) {
  const n = Number.parseInt(value, 10);
  return Number.isFinite(n) && n > 0 ? n : fallback;
}

function readParams(params) {
  const pageSize = positiveInt(params.page_size, 20);
  return {
    status: REVIEW_STATUSES.includes(params.status) ? params.status : '',
    type: INCIDENT_TYPES.includes(params.type) ? params.type : '',
    date_from: /^\d{4}-\d{2}-\d{2}$/.test(params.date_from || '') ? params.date_from : '',
    date_to: /^\d{4}-\d{2}-\d{2}$/.test(params.date_to || '') ? params.date_to : '',
    source_id: /^[1-9]\d{0,9}$/.test(params.source_id || '') ? params.source_id : '',
    page: positiveInt(params.page, 1),
    page_size: PAGE_SIZES.includes(pageSize) ? pageSize : 20,
  };
}

function matches(item, source, needle) {
  if (!needle) return true;
  const text = needle.toLowerCase();
  if (/^#?\d+$/.test(text)) return String(item.id) === text.replace('#', '');
  const haystack = [typeLabel(item.incident_type), statusLabel(item.review_status),
    source?.name, source?.camera_label, source?.kind].filter(Boolean).join(' ').toLowerCase();
  return haystack.includes(text);
}

function Filters({ query, onChange }) {
  const active = FILTER_KEYS.some((k) => query[k]);
  return (
    <form className="filters" onSubmit={(e) => e.preventDefault()} aria-label="Incident filters">
      <label className="field">
        <span>Review status</span>
        <select value={query.status} onChange={(e) => onChange({ status: e.target.value })}>
          <option value="">All statuses</option>
          {REVIEW_STATUSES.map((s) => <option key={s} value={s}>{statusLabel(s)}</option>)}
        </select>
      </label>
      <label className="field">
        <span>Violation type</span>
        <select value={query.type} onChange={(e) => onChange({ type: e.target.value })}>
          <option value="">All types</option>
          {INCIDENT_TYPES.map((t) => <option key={t} value={t}>{typeLabel(t)}</option>)}
        </select>
      </label>
      <label className="field">
        <span>From (UTC date)</span>
        <input type="date" value={query.date_from} max={query.date_to || undefined}
          onChange={(e) => onChange({ date_from: e.target.value })} />
      </label>
      <label className="field">
        <span>To (UTC date)</span>
        <input type="date" value={query.date_to} min={query.date_from || undefined}
          onChange={(e) => onChange({ date_to: e.target.value })} />
      </label>
      <button type="button" className="btn btn--ghost filters__reset" disabled={!active}
        onClick={() => onChange(Object.fromEntries(FILTER_KEYS.map((k) => [k, ''])))}>
        Clear filters
      </button>
    </form>
  );
}

function Pagination({ page, pages, total, pageSize, shown, onPage, onPageSize, busy }) {
  const first = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const last = Math.min(total, (page - 1) * pageSize + shown);
  return (
    <nav className="pagination" aria-label="Pagination">
      <span className="pagination__info">
        {total === 0 ? 'No results' : <>Showing <b>{first}–{last}</b> of <b>{total}</b></>}
        {busy && <Spinner label="Updating" />}
      </span>
      <label className="pagination__size">
        Rows
        <select value={pageSize} onChange={(e) => onPageSize(Number(e.target.value))}>
          {PAGE_SIZES.map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
      </label>
      <div className="pagination__buttons">
        <button type="button" className="btn btn--icon" onClick={() => onPage(page - 1)} disabled={page <= 1} aria-label="Previous page">
          <ChevronLeftIcon />
        </button>
        <span className="pagination__page">Page {Math.min(page, Math.max(pages, 1))} of {Math.max(pages, 1)}</span>
        <button type="button" className="btn btn--icon" onClick={() => onPage(page + 1)} disabled={page >= pages} aria-label="Next page">
          <ChevronRightIcon />
        </button>
      </div>
    </nav>
  );
}

function SkeletonRows({ count = 6 }) {
  return Array.from({ length: count }, (_, i) => (
    <tr key={i} className="row--skeleton">
      {Array.from({ length: 7 }, (__, j) => <td key={j}><span className="skeleton skeleton--text" /></td>)}
    </tr>
  ));
}

export default function Incidents({ params, version }) {
  const query = readParams(params);
  const [search, setSearch] = useState('');
  const invalidRange = query.date_from && query.date_to && query.date_from > query.date_to;
  lastListParams = { ...query, page: query.page === 1 ? '' : query.page, page_size: query.page_size === 20 ? '' : query.page_size };

  const list = useAsync(
    (signal) => (invalidRange ? Promise.resolve(null) : listIncidents(query, signal)),
    [query.status, query.type, query.date_from, query.date_to, query.source_id, query.page, query.page_size, version],
  );
  const items = list.data?.items || [];
  const sources = useSources(items);
  const visible = items.filter((item) => matches(item, sources[item.source_id], search.trim()));

  // A page past the end (e.g. after filters shrink the result) snaps back to the last page.
  useEffect(() => {
    if (list.data && list.data.pages > 0 && query.page > list.data.pages) update({ page: list.data.pages });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [list.data]);

  function update(changes) {
    const next = { ...query, ...changes };
    if (!('page' in changes)) next.page = 1;
    navigate('/incidents', {
      ...next,
      page: next.page === 1 ? '' : next.page,
      page_size: next.page_size === 20 ? '' : next.page_size,
    });
  }

  const filtersActive = FILTER_KEYS.some((k) => query[k]);
  const searchedId = /^#?\d+$/.test(search.trim()) ? search.trim().replace('#', '') : null;
  const firstLoad = list.status === 'loading' && !list.data;

  return (
    <div className="page">
      <header className="page__header">
        <div>
          <h1>Incidents</h1>
          <p className="page__subtitle">Filter, search and open incident candidates for review.</p>
        </div>
      </header>

      <section className="panel panel--flush">
        <div className="toolbar">
          <div className="toolbar__title"><FilterIcon size={16} /> Filters</div>
          <Filters query={query} onChange={update} />
        </div>
        <div className="searchbar">
          <label className="search">
            <SearchIcon size={16} />
            <input type="search" value={search} onChange={(e) => setSearch(e.target.value)}
              placeholder="Search this page: ID, type, source, camera…" aria-label="Search loaded incidents" />
          </label>
          {searchedId && (
            <a className="btn btn--secondary btn--sm" href={buildHash(`/incidents/${searchedId}`)}>Open incident #{searchedId}</a>
          )}
          {query.source_id && (
            <span className="source-chip">
              <VideoIcon size={14} /> Source #{query.source_id}
              <button type="button" onClick={() => update({ source_id: '' })} aria-label={`Remove source #${query.source_id} filter`}>
                <XIcon size={13} />
              </button>
            </span>
          )}
        </div>

        {invalidRange ? (
          <div className="state-wrap"><ErrorState title="Invalid date range" error={{ message: '“From” must be on or before “To”.' }} /></div>
        ) : list.status === 'error' && !list.data ? (
          <div className="state-wrap"><ErrorState error={list.error} onRetry={list.reload} title="Could not load incidents" /></div>
        ) : (
          <>
            {list.status === 'error' && (
              <div className="inline-error" role="alert">Refresh failed: {list.error.message}</div>
            )}
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">ID</th>
                    <th scope="col">Violation</th>
                    <th scope="col">Confidence</th>
                    <th scope="col">Detected</th>
                    <th scope="col">Source</th>
                    <th scope="col">Frame</th>
                    <th scope="col">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {firstLoad ? <SkeletonRows count={Math.min(query.page_size, 6)} /> : visible.map((item) => {
                    const href = buildHash(`/incidents/${item.id}`);
                    return (
                      <tr key={item.id} className="row--link" onClick={() => { window.location.hash = href; }}>
                        <td data-label="ID"><a href={href} className="id-link" onClick={(e) => e.stopPropagation()}>#{item.id}</a></td>
                        <td data-label="Violation"><TypeLabel type={item.incident_type} /></td>
                        <td data-label="Confidence"><Confidence value={item.confidence} /></td>
                        <td data-label="Detected" title={formatUtc(item.detected_at)}>{formatDateTime(item.detected_at)}</td>
                        <td data-label="Source"><SourceLabel source={sources[item.source_id]} /></td>
                        <td data-label="Frame" className="nowrap">{frameText(item, sources[item.source_id])}</td>
                        <td data-label="Status"><StatusBadge status={item.review_status} /></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            {!firstLoad && items.length === 0 && (
              filtersActive ? (
                <EmptyState icon={FilterIcon} title="No incidents match these filters"
                  action={<button type="button" className="btn btn--secondary" onClick={() => update(Object.fromEntries(FILTER_KEYS.map((k) => [k, ''])))}>Clear filters</button>}>
                  Try another status, type or date range.
                </EmptyState>
              ) : (
                <EmptyState icon={ShieldIcon} title="No incidents recorded yet">
                  Incidents appear after images or videos are analysed with persistence enabled.
                </EmptyState>
              )
            )}
            {!firstLoad && items.length > 0 && visible.length === 0 && (
              <EmptyState icon={SearchIcon} title={`Nothing on this page matches “${search.trim()}”`}
                action={<button type="button" className="btn btn--secondary" onClick={() => setSearch('')}>Clear search</button>}>
                Search covers the {items.length} incidents loaded on this page; use the filters to search all incidents.
              </EmptyState>
            )}
            {list.data && (
              <Pagination page={query.page} pages={list.data.pages} total={list.data.total} pageSize={query.page_size}
                shown={items.length} busy={list.status === 'loading'}
                onPage={(page) => update({ page })} onPageSize={(page_size) => update({ page_size })} />
            )}
          </>
        )}
      </section>
    </div>
  );
}
