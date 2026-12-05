import { useCallback, useEffect, useState } from 'react';
import { getSourceFor } from './api.js';

/** Hash routes: #/ (overview), #/incidents?filters, #/incidents/:id */
export function parseHash(hash) {
  const raw = (hash || '').replace(/^#/, '') || '/';
  const [path, query = ''] = raw.split('?');
  return { path: path || '/', params: Object.fromEntries(new URLSearchParams(query)) };
}

export function buildHash(path, params = {}) {
  const query = new URLSearchParams(
    Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ''),
  ).toString();
  return `#${path}${query ? `?${query}` : ''}`;
}

export function navigate(path, params) {
  window.location.hash = buildHash(path, params);
}

export function useHashRoute() {
  const [route, setRoute] = useState(() => parseHash(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash));
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);
  return route;
}

/**
 * Run an async loader whenever deps change. Keeps the previous data while reloading so the
 * page does not flash; aborts stale requests.
 */
export function useAsync(loader, deps) {
  const [state, setState] = useState({ status: 'loading', data: null, error: null });
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setState((s) => ({ status: 'loading', data: s.data, error: null }));
    loader(controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setState({ status: 'success', data, error: null });
      })
      .catch((error) => {
        if (controller.signal.aborted || error?.name === 'AbortError') return;
        setState((s) => ({ status: 'error', data: s.data, error }));
      });
    return () => controller.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, nonce]);
  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return { ...state, reload };
}

/** Map source_id -> source ({kind, name, camera_label, ...}) for the given incidents. */
export function useSources(items) {
  const [sources, setSources] = useState({});
  const key = (items || []).map((i) => `${i.id}:${i.source_id}`).join(',');
  useEffect(() => {
    let active = true;
    const unique = new Map((items || []).map((i) => [i.source_id, i]));
    for (const incident of unique.values()) {
      getSourceFor(incident)
        .then((source) => active && setSources((s) => ({ ...s, [incident.source_id]: source })))
        .catch(() => active && setSources((s) => ({ ...s, [incident.source_id]: null })));
    }
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  return sources;
}
