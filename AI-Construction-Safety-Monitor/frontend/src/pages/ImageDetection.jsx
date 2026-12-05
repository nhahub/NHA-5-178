import { useRef, useState } from 'react';
import { MAX_IMAGES_PER_SESSION, MAX_IMAGE_BYTES, MAX_IMAGE_MEGAPIXELS, detectImage, listIncidents, validateImageFile } from '../api.js';
import DebugView from '../components/DebugView.jsx';
import DetectionView from '../components/DetectionView.jsx';
import { AlertIcon, CheckIcon, ClockIcon, ImageIcon, RefreshIcon, ShieldIcon, UploadIcon, XIcon } from '../components/icons.jsx';
import { Alert, EmptyState, ProgressBar, Spinner, StatusBadge, TypeLabel } from '../components/ui.jsx';
import { PPE_CLASS_LABELS, PPE_STATUS_LABELS, formatBytes, formatConfidence, formatMs, pluralize } from '../format.js';
import { buildHash, useAsync } from '../hooks.js';

const ACCEPT = '.jpg,.jpeg,.png,image/jpeg,image/png';
const LIMITS = `JPG, JPEG or PNG · up to ${MAX_IMAGE_BYTES / (1024 * 1024)} MiB and ${MAX_IMAGE_MEGAPIXELS} megapixels each · up to ${MAX_IMAGES_PER_SESSION} images`;

/** The page's state lives in App so results survive navigating to an incident and back. */
export const EMPTY_IMAGE_SESSION = { items: [], save: true, cameraLabel: '', debug: false, running: false, runKeys: [], nextKey: 1, notice: null };

const STATE_LABELS = { ready: 'Ready', invalid: 'Cannot be analysed', waiting: 'Waiting', analysing: 'Analysing…', done: 'Done', failed: 'Failed' };
const STATE_TONES = { ready: 'queued', invalid: 'failed', waiting: 'queued', analysing: 'processing', done: 'completed', failed: 'failed' };
const STATE_ICONS = { ready: ClockIcon, invalid: AlertIcon, waiting: ClockIcon, analysing: RefreshIcon, done: CheckIcon, failed: AlertIcon };

function ImageStateBadge({ state }) {
  const Icon = STATE_ICONS[state];
  return (
    <span className={`badge job-badge job-badge--${STATE_TONES[state]}`}>
      <Icon size={13} className={state === 'analysing' ? 'spin' : ''} />{STATE_LABELS[state]}
    </span>
  );
}

const objectUrl = (file) => (typeof URL.createObjectURL === 'function' ? URL.createObjectURL(file) : '');
const revoke = (url) => { if (url && typeof URL.revokeObjectURL === 'function') URL.revokeObjectURL(url); };

function addFiles(session, files) {
  const room = MAX_IMAGES_PER_SESSION - session.items.length;
  const accepted = files.slice(0, Math.max(0, room));
  let key = session.nextKey;
  const items = accepted.map((file) => {
    const error = validateImageFile(file);
    return { key: key++, file, name: file.name, size: file.size, url: error ? '' : objectUrl(file),
      state: error ? 'invalid' : 'ready', error, result: null, failure: null, saveRequested: false };
  });
  const skipped = files.length - accepted.length;
  return { ...session, items: [...session.items, ...items], nextKey: key,
    notice: skipped > 0 ? `${pluralize(skipped, 'image')} not added: at most ${MAX_IMAGES_PER_SESSION} images per session.` : null };
}

const updateItem = (key, patch) => (s) => ({ ...s, items: s.items.map((it) => (it.key === key ? { ...it, ...patch } : it)) });

/** Run detection for the given items one at a time; a failed image never stops the others. */
async function runDetection(session, keys, setSession, onSaved) {
  const { save, cameraLabel, debug } = session;
  const files = new Map(session.items.map((it) => [it.key, it.file]));
  setSession((s) => ({ ...s, running: true, runKeys: keys, notice: null,
    items: s.items.map((it) => (keys.includes(it.key) ? { ...it, state: 'waiting', failure: null } : it)) }));
  for (const key of keys) {
    setSession(updateItem(key, { state: 'analysing' }));
    try {
      const result = await detectImage(files.get(key), { persist: save, cameraLabel: cameraLabel.trim() || undefined, debug: Boolean(debug) });
      setSession(updateItem(key, { state: 'done', result, saveRequested: save }));
      if (result.persistence?.created_incident_ids?.length) onSaved?.();
    } catch (error) {
      setSession(updateItem(key, { state: 'failed', failure: error }));
    }
  }
  setSession((s) => ({ ...s, running: false }));
}

function SelectedImage({ item, running, onRemove, onRetry, onShow }) {
  const [broken, setBroken] = useState(false); // the browser cannot display it (e.g. a corrupted file)
  return (
    <li className={`thumb ${item.state === 'invalid' ? 'thumb--invalid' : ''}`}>
      <div className="thumb__image">
        {item.url && !broken
          ? <img src={item.url} alt={`Preview of ${item.name}`} onError={() => setBroken(true)} />
          : (
            <span className="thumb__placeholder">
              <ImageIcon size={26} />{item.url && <span>Preview unavailable</span>}
            </span>
          )}
      </div>
      <div className="thumb__body">
        <span className="thumb__name" title={item.name}>{item.name}</span>
        <span className="thumb__meta">{formatBytes(item.size)}</span>
        <ImageStateBadge state={item.state} />
        {item.error && <span className="thumb__error">{item.error}</span>}
        {item.state === 'failed' && item.failure && (
          <span className="thumb__error" role="alert">
            {item.failure.message}{' '}
            <code>{item.failure.status ? `HTTP ${item.failure.status} · ` : ''}{item.failure.code}</code>
          </span>
        )}
      </div>
      <div className="thumb__actions">
        {item.state === 'done' && <button type="button" className="btn btn--ghost btn--sm" onClick={onShow}>View result</button>}
        {item.state === 'failed' && (
          <button type="button" className="btn btn--secondary btn--sm" onClick={onRetry} disabled={running}>
            <RefreshIcon size={14} /> Retry
          </button>
        )}
        <button type="button" className="btn btn--ghost btn--sm" onClick={onRemove}
          disabled={running} aria-label={`Remove ${item.name}`}>
          <XIcon size={14} /> Remove
        </button>
      </div>
    </li>
  );
}

function PpeStatus({ kind, person }) {
  const status = person[`${kind}_status`];
  const evidence = (person.associated_ppe || []).filter((d) => (kind === 'helmet' ? /Helmet$/ : /Vest$/).test(d.class_name));
  const reasons = person.explanations?.[kind] || [];
  return (
    <div className={`ppe-status ppe-status--${status.toLowerCase()}`}>
      <span className="ppe-status__label">{kind === 'helmet' ? 'Helmet' : 'Vest'}</span>
      <b>{PPE_STATUS_LABELS[status] || status}</b>
      {evidence.length > 0 && (
        <span className="ppe-status__detail">
          {evidence.map((d) => `${PPE_CLASS_LABELS[d.class_name]} ${formatConfidence(d.confidence)} (#${d.detection_id})`).join(', ')}
        </span>
      )}
      {status === 'UNKNOWN' && reasons.length > 0 && <span className="ppe-status__detail">{reasons.join('; ')}</span>}
    </div>
  );
}

function People({ people }) {
  if (!people.length) {
    return <p className="muted">No workers detected, so no PPE rule could be applied.</p>;
  }
  return (
    <ul className="people">
      {people.map((p) => (
        <li key={p.person_id} className="person-card">
          <div className="person-card__head">
            <b>Worker {p.person_id}</b>
            <span className="muted">person {formatConfidence(p.person_confidence)}</span>
          </div>
          <PpeStatus kind="helmet" person={p} />
          <PpeStatus kind="vest" person={p} />
        </li>
      ))}
    </ul>
  );
}

function Violations({ result, saveRequested, version }) {
  const { incidents = [], persistence } = result;
  const ids = persistence?.incident_ids || [];
  const sourceId = persistence?.source_id ?? null;
  const saved = useAsync((signal) => (sourceId ? listIncidents({ source_id: sourceId, page_size: 100 }, signal) : Promise.resolve(null)),
    [sourceId, version]);
  const statusById = Object.fromEntries((saved.data?.items || []).map((i) => [i.id, i.review_status]));
  const created = new Set(persistence?.created_incident_ids || []);

  if (!incidents.length) {
    return (
      <div className="violations violations--none">
        <ShieldIcon size={18} />
        <span>No missing helmet or vest detected. Workers with an <b>Unknown</b> status never create an incident.</span>
      </div>
    );
  }
  return (
    <div className="violations">
      <ul className="violation-list">
        {incidents.map((incident, i) => {
          const id = ids[i];
          const status = statusById[id] ?? (id ? undefined : null);
          return (
            <li key={`${incident.ppe_type}-${incident.person_id}`} className="violation">
              <TypeLabel type={`missing_${incident.ppe_type}`} />
              <span className="muted">Worker {incident.person_id} · {formatConfidence(incident.confidence)}</span>
              {id ? (
                <span className="violation__incident">
                  <a className="id-link" href={buildHash(`/incidents/${id}`)}>Incident #{id}</a>
                  {status ? <StatusBadge status={status} /> : saved.status === 'error'
                    ? <span className="muted">status unavailable</span> : <Spinner label="Loading review status" />}
                  {!created.has(id) && <span className="muted">already recorded</span>}
                </span>
              ) : <span className="muted">Not saved</span>}
            </li>
          );
        })}
      </ul>
      {persistence ? (
        <p className="violations__note">
          Saved for review: {pluralize(persistence.created_incident_ids.length, 'new incident')}
          {persistence.duplicate_incident_ids.length > 0 && `, ${persistence.duplicate_incident_ids.length} already recorded`}.{' '}
          {sourceId && <a href={buildHash('/incidents', { source_id: sourceId })}>Open in Incidents page →</a>}
        </p>
      ) : (
        <p className="violations__note muted">
          {saveRequested ? 'Nothing was saved.' : '“Save incidents for review” was off, so nothing was saved.'}
        </p>
      )}
    </div>
  );
}

function ImageResult({ item, version }) {
  const { result } = item;
  const [view, setView] = useState('standard');
  const debugView = view === 'debug' && result.debug;
  const unknown = result.people.filter((p) => p.helmet_status === 'UNKNOWN' || p.vest_status === 'UNKNOWN').length;
  return (
    <article className="panel image-result" id={`image-result-${item.key}`} aria-label={`Result for ${item.name}`}>
      <div className="panel__header image-result__header">
        <h2 className="job-title">{item.name}</h2>
        <span className="panel__meta">
          {result.image ? `${result.image.width}×${result.image.height}` : ''} · {formatBytes(item.size)} ·
          processed in <b>{formatMs(result.processing_ms)}</b>
        </span>
        {result.debug && (
          <div className="segmented image-result__views" role="group" aria-label={`Result view of ${item.name}`}>
            <button type="button" aria-pressed={!debugView} onClick={() => setView('standard')}>Standard view</button>
            <button type="button" aria-pressed={!!debugView} onClick={() => setView('debug')}>AI debug view</button>
          </div>
        )}
      </div>
      {debugView ? (
        <DebugView src={item.url} name={item.name} width={result.image?.width} height={result.image?.height} debug={result.debug} />
      ) : (
      <div className="image-result__grid">
        <DetectionView src={item.url} name={item.name} result={result} />
        <div className="image-result__side">
          <section aria-label="Violations">
            <h3>Violations</h3>
            <Violations result={result} saveRequested={item.saveRequested} version={version} />
          </section>
          <section aria-label="Workers and PPE">
            <h3>Workers and PPE <span className="muted">({result.person_count} {result.person_count === 1 ? 'worker' : 'workers'}, {pluralize(result.ppe_detection_count, 'PPE detection')})</span></h3>
            <People people={result.people} />
            {unknown > 0 && <p className="field__hint">{pluralize(unknown, 'worker')} with an Unknown status: the model was not confident enough to decide.</p>}
          </section>
        </div>
      </div>
      )}
    </article>
  );
}

function FailedResult({ item }) {
  return (
    <Alert kind="error" title={`${item.name}: ${item.failure?.status ? 'image rejected' : 'analysis failed'}`}>
      {item.failure?.message}{' '}
      {item.failure?.code && <code>{item.failure.status ? `HTTP ${item.failure.status} · ` : ''}{item.failure.code}</code>}
    </Alert>
  );
}

export default function ImageDetection({ session, setSession, version, onSaved }) {
  const [dragging, setDragging] = useState(false);
  const input = useRef(null);
  const { items, running, save, cameraLabel, debug, notice } = session;
  const ready = items.filter((it) => it.state === 'ready');
  const finished = items.filter((it) => it.state === 'done' || it.state === 'failed');
  const current = items.find((it) => it.state === 'analysing');
  const runItems = items.filter((it) => session.runKeys.includes(it.key));
  const runDone = runItems.filter((it) => it.state === 'done' || it.state === 'failed').length;
  const runPercent = runItems.length ? (100 * runDone) / runItems.length : 0;

  function choose(fileList) {
    const files = Array.from(fileList || []);
    if (files.length) setSession((s) => addFiles(s, files));
    if (input.current) input.current.value = '';
  }

  function remove(key) {
    setSession((s) => {
      const item = s.items.find((it) => it.key === key);
      revoke(item?.url);
      return { ...s, items: s.items.filter((it) => it.key !== key), notice: null };
    });
  }

  function clearAll() {
    items.forEach((it) => revoke(it.url));
    setSession((s) => ({ ...EMPTY_IMAGE_SESSION, save: s.save, cameraLabel: s.cameraLabel, debug: s.debug, nextKey: s.nextKey }));
  }

  const run = (keys) => runDetection(session, keys, setSession, onSaved);
  const show = (key) => document.getElementById(`image-result-${key}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });

  return (
    <div className="page">
      <header className="page__header">
        <div>
          <h1>Image detection</h1>
          <p className="page__subtitle">Upload construction-site photos to detect workers, helmets and vests and check them against the PPE rules. Results are model output and need human review.</p>
        </div>
      </header>

      <section className="panel upload-form" aria-label="Select images">
        <div className="panel__header"><h2>Images</h2><span className="panel__meta">{LIMITS}</span></div>
        <label
          className={`dropzone ${dragging ? 'dropzone--active' : ''} ${running ? 'dropzone--disabled' : ''}`}
          onDragOver={(e) => { e.preventDefault(); if (!running) setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => { e.preventDefault(); setDragging(false); if (!running) choose(e.dataTransfer.files); }}>
          <input ref={input} type="file" accept={ACCEPT} multiple disabled={running} className="dropzone__input"
            aria-label="Image files" onChange={(e) => choose(e.target.files)} />
          <span className="dropzone__icon"><UploadIcon size={24} /></span>
          <span className="dropzone__text"><b>Browse images</b> or drop them here</span>
          <span className="dropzone__hint">You can select several images at once</span>
        </label>
        {notice && <Alert kind="warning" onClose={() => setSession((s) => ({ ...s, notice: null }))}>{notice}</Alert>}

        {items.length > 0 && (
          <ul className="thumbs" aria-label="Selected images">
            {items.map((item) => (
              <SelectedImage key={item.key} item={item} running={running} onRemove={() => remove(item.key)}
                onRetry={() => run([item.key])} onShow={() => show(item.key)} />
            ))}
          </ul>
        )}

        <div className="image-options">
          <label className="switch">
            <input type="checkbox" checked={save} disabled={running}
              onChange={(e) => setSession((s) => ({ ...s, save: e.target.checked }))} />
            <span className="switch__track" aria-hidden="true" />
            <span><b>Save incidents for review</b>
              <span className="field__hint block">{save
                ? 'Missing helmet or vest violations are saved as “Needs review” incidents with an evidence image.'
                : 'Off: images are analysed but nothing is stored.'}</span>
            </span>
          </label>
          <label className="field">
            <span>Camera / location label <em>(optional, saved with incidents)</em></span>
            <input type="text" value={cameraLabel} maxLength={100} disabled={running || !save} placeholder="e.g. Gate 2, north scaffold"
              onChange={(e) => setSession((s) => ({ ...s, cameraLabel: e.target.value }))} />
          </label>
          <label className="switch">
            <input type="checkbox" checked={Boolean(debug)} disabled={running}
              onChange={(e) => setSession((s) => ({ ...s, debug: e.target.checked }))} />
            <span className="switch__track" aria-hidden="true" />
            <span><b>Collect AI debug data</b>
              <span className="field__hint block">{debug
                ? 'Adds the AI debug view: raw and rejected detections, associations and rule checks. Results are identical.'
                : 'Off: only the standard result is shown.'}</span>
            </span>
          </label>
        </div>

        {running && (
          <div className="upload-progress" aria-live="polite">
            <div className="upload-progress__head">
              <span>{current ? <>Analysing <b>{current.name}</b></> : 'Finishing…'} · {runDone} of {runItems.length} images done</span>
              <b>{Math.floor(runPercent)}%</b>
            </div>
            <ProgressBar percent={runPercent} label="Detection progress" />
          </div>
        )}

        <div className="upload-form__actions">
          <button type="button" className="btn btn--primary" disabled={running || ready.length === 0}
            onClick={() => run(ready.map((it) => it.key))}>
            <ShieldIcon size={16} /> Run detection{ready.length > 0 ? ` (${ready.length})` : ''}
          </button>
          {items.length > 0 && (
            <button type="button" className="btn btn--ghost" onClick={clearAll} disabled={running}>Clear all</button>
          )}
          {running && <Spinner label="Analysing images" />}
        </div>
      </section>

      <section className="image-results" aria-label="Detection results">
        {finished.length === 0 ? (
          <div className="panel">
            <EmptyState icon={ImageIcon} title={running ? 'Analysing…' : 'No results yet'}>
              {running ? 'Results appear here as each image is analysed.' : 'Select images and press Run detection. Each result shows the detection boxes, the workers with their helmet and vest status, and any violations.'}
            </EmptyState>
          </div>
        ) : (
          items.map((item) => (item.state === 'done' ? <ImageResult key={item.key} item={item} version={version} />
            : item.state === 'failed' ? <FailedResult key={item.key} item={item} /> : null))
        )}
      </section>
    </div>
  );
}
