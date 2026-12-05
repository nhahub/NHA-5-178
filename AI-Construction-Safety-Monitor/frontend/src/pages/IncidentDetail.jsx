import { useRef, useState } from 'react';
import { ApiError, evidenceImageUrl, getIncident, reviewIncident } from '../api.js';
import { AlertIcon, CheckIcon, ChevronLeftIcon, ExternalIcon, ImageIcon, ShieldIcon, XIcon } from '../components/icons.jsx';
import { Alert, Confidence, EmptyState, ErrorState, SourceLabel, Spinner, StatusBadge, TypeLabel } from '../components/ui.jsx';
import { formatConfidence, formatDateTime, formatOffset, formatUtc, typeLabel } from '../format.js';
import { buildHash, useAsync } from '../hooks.js';
import { lastListParams } from './Incidents.jsx';

export const ANONYMOUS_REVIEWER = 'Unnamed reviewer (dashboard)';
const REVIEWER_KEY = 'safety-monitor.reviewer';
const NOTE_MAX = 1000;
const REVIEWER_MAX = 100;

function storedReviewer() {
  try {
    return window.localStorage.getItem(REVIEWER_KEY) || '';
  } catch {
    return '';
  }
}

function EvidenceImage({ incident }) {
  const [state, setState] = useState('loading');
  if (!incident.has_evidence_image) {
    return <EmptyState icon={ImageIcon} title="No evidence image stored">This incident was saved without a frame image.</EmptyState>;
  }
  const url = evidenceImageUrl(incident.id);
  return (
    <figure className={`evidence evidence--${state}`}>
      {state === 'loading' && <div className="evidence__placeholder"><Spinner label="Loading evidence image" /></div>}
      {state === 'error' ? (
        <EmptyState icon={AlertIcon} title="Evidence image could not be loaded">
          The file may be missing on the server or the API is unreachable.
        </EmptyState>
      ) : (
        <img src={url} alt={`Evidence for incident ${incident.id}: ${typeLabel(incident.incident_type)}`}
          onLoad={() => setState('loaded')} onError={() => setState('error')} />
      )}
      <figcaption>
        <span><span className="legend-swatch legend-swatch--person" /> Person</span>
        <span><span className="legend-swatch legend-swatch--evidence" /> Missing-PPE detection</span>
        {state === 'loaded' && (
          <a href={url} target="_blank" rel="noreferrer" className="evidence__open">Full size <ExternalIcon size={14} /></a>
        )}
      </figcaption>
    </figure>
  );
}

function ReviewRecord({ incident }) {
  const { review } = incident;
  return (
    <div className={`review-record review-record--${review.status}`}>
      <div className="review-record__head">
        {review.status === 'confirmed' ? <AlertIcon size={18} /> : <XIcon size={18} />}
        <strong>{review.status === 'confirmed' ? 'Confirmed as a PPE violation' : 'Dismissed by reviewer'}</strong>
      </div>
      <dl className="facts facts--compact">
        <div><dt>Reviewer</dt><dd>{review.reviewed_by || '—'}</dd></div>
        <div><dt>Reviewed</dt><dd title={formatUtc(review.reviewed_at)}>{formatDateTime(review.reviewed_at)}</dd></div>
        <div className="facts__wide"><dt>Note</dt><dd>{review.note ? <q>{review.note}</q> : <span className="muted">No note</span>}</dd></div>
      </dl>
    </div>
  );
}

function ReviewForm({ incident, onDone }) {
  const [reviewer, setReviewer] = useState(storedReviewer);
  const [note, setNote] = useState('');
  const [pending, setPending] = useState(null); // 'confirm' | 'dismiss' awaiting a second click
  const [submitting, setSubmitting] = useState(null);
  const [error, setError] = useState(null);
  const inFlight = useRef(false);

  async function submit(action) {
    if (inFlight.current) return; // guards double clicks before React re-renders
    inFlight.current = true;
    setSubmitting(action);
    setError(null);
    const name = reviewer.trim() || ANONYMOUS_REVIEWER;
    try {
      const updated = await reviewIncident(incident.id, action, { reviewer: name, note: note.trim() });
      try {
        if (reviewer.trim()) window.localStorage.setItem(REVIEWER_KEY, reviewer.trim());
      } catch { /* storage unavailable */ }
      onDone(updated, action);
    } catch (err) {
      if (err instanceof ApiError && (err.status === 409 || err.status === 404)) {
        // The incident changed on the server (reviewed elsewhere or removed): the page shows the
        // error and reloads the current state, which replaces this form.
        onDone(null, null, err);
      } else {
        setError(err instanceof ApiError ? err : new ApiError(0, 'unexpected_error', String(err?.message || err)));
      }
    } finally {
      inFlight.current = false;
      setSubmitting(null);
      setPending(null);
    }
  }

  const busy = submitting !== null;
  return (
    <form className="review-form" onSubmit={(e) => e.preventDefault()}>
      <p className="review-form__intro">
        Look at the evidence image and decide whether this model output shows a real PPE violation.
      </p>
      <label className="field">
        <span>Reviewer name <em>(optional)</em></span>
        <input type="text" value={reviewer} maxLength={REVIEWER_MAX} disabled={busy}
          onChange={(e) => setReviewer(e.target.value)} placeholder={ANONYMOUS_REVIEWER} autoComplete="name" />
      </label>
      <label className="field">
        <span>Review note <em>(optional)</em></span>
        <textarea value={note} maxLength={NOTE_MAX} rows={3} disabled={busy}
          onChange={(e) => setNote(e.target.value)} placeholder="What did you see? e.g. worker clearly without a vest" />
        <small className="field__counter">{note.length}/{NOTE_MAX}</small>
      </label>
      {!reviewer.trim() && <p className="field__hint">Without a name the review is recorded as “{ANONYMOUS_REVIEWER}”.</p>}

      {error && (
        <Alert kind="error" title={error.status === 409 ? 'Already reviewed' : 'Review was not saved'} onClose={() => setError(null)}>
          {error.message} {error.code && <code>{error.status ? `HTTP ${error.status} · ` : ''}{error.code}</code>}
          {error.errors?.length > 0 && (
            <ul>{error.errors.map((e, i) => <li key={i}>{e.loc?.slice(1).join('.')}: {e.msg}</li>)}</ul>
          )}
        </Alert>
      )}

      {pending ? (
        <div className={`confirm-step confirm-step--${pending}`} role="group" aria-label="Confirm review decision">
          <p>
            {pending === 'confirm'
              ? <>Record incident <b>#{incident.id}</b> as a <b>confirmed violation</b>?</>
              : <>Dismiss incident <b>#{incident.id}</b> as <b>not a violation</b>?</>}
            <span className="muted"> A review can only be recorded once.</span>
          </p>
          <div className="confirm-step__actions">
            <button type="button" className={`btn ${pending === 'confirm' ? 'btn--danger' : 'btn--dark'}`}
              onClick={() => submit(pending)} disabled={busy} aria-busy={busy}>
              {busy ? <Spinner label="Saving" /> : pending === 'confirm' ? <CheckIcon size={16} /> : <XIcon size={16} />}
              {busy ? 'Saving…' : pending === 'confirm' ? 'Yes, confirm violation' : 'Yes, dismiss'}
            </button>
            <button type="button" className="btn btn--ghost" onClick={() => setPending(null)} disabled={busy}>Cancel</button>
          </div>
        </div>
      ) : (
        <div className="review-form__actions">
          <button type="button" className="btn btn--danger" onClick={() => setPending('confirm')} disabled={busy}>
            <AlertIcon size={16} /> Confirm violation
          </button>
          <button type="button" className="btn btn--secondary" onClick={() => setPending('dismiss')} disabled={busy}>
            <XIcon size={16} /> Dismiss
          </button>
        </div>
      )}
    </form>
  );
}

export default function IncidentDetail({ id, version, onReviewed }) {
  const [message, setMessage] = useState(null);
  const detail = useAsync((signal) => getIncident(id, signal), [id, version]);
  const incident = detail.data?.id === id ? detail.data : null;
  const backHref = buildHash('/incidents', lastListParams);

  function handleDone(updated, action, error) {
    if (updated) {
      setMessage({ kind: 'success', title: 'Review saved', text: action === 'confirm'
        ? `Incident #${id} was confirmed as a violation. Statistics have been updated.`
        : `Incident #${id} was dismissed. Statistics have been updated.` });
    } else if (error) {
      setMessage({ kind: 'error', title: 'Review was not saved', text: `${error.message} (HTTP ${error.status} · ${error.code}). Showing the current state from the server.` });
    }
    onReviewed(); // reload this incident, the list and the statistics from the backend
  }

  return (
    <div className="page">
      <a className="back-link" href={backHref}><ChevronLeftIcon size={16} /> All incidents</a>

      {detail.status === 'error' && !incident ? (
        detail.error?.status === 404
          ? <EmptyState icon={ShieldIcon} title={`Incident #${id} does not exist`}
            action={<a className="btn btn--secondary" href={backHref}>Back to incidents</a>} />
          : <ErrorState error={detail.error} onRetry={detail.reload} title={`Could not load incident #${id}`} />
      ) : !incident ? (
        <div className="detail-skeleton">
          <span className="skeleton skeleton--title" />
          <div className="detail-grid">
            <span className="skeleton skeleton--image" />
            <span className="skeleton skeleton--panel" />
          </div>
        </div>
      ) : (
        <>
          <header className="page__header detail-header">
            <div>
              <p className="eyebrow">Incident #{incident.id}</p>
              <h1><TypeLabel type={incident.incident_type} /></h1>
              <p className="page__subtitle" title={formatUtc(incident.detected_at)}>
                Detected {formatDateTime(incident.detected_at)}
              </p>
            </div>
            <StatusBadge status={incident.review_status} size="lg" />
          </header>

          {message && <Alert kind={message.kind} title={message.title} onClose={() => setMessage(null)}>{message.text}</Alert>}
          {detail.status === 'error' && <div className="inline-error" role="alert">Refresh failed: {detail.error.message}</div>}

          <div className="detail-grid">
            <section className="panel panel--image" aria-label="Evidence image">
              <EvidenceImage key={incident.id} incident={incident} />
            </section>

            <div className="detail-side">
              <section className="panel">
                <header className="panel__header"><h2>Detection</h2></header>
                <dl className="facts">
                  <div><dt>Violation</dt><dd>{typeLabel(incident.incident_type)} <span className="muted">({incident.decision})</span></dd></div>
                  <div><dt>Model confidence</dt><dd><Confidence value={incident.confidence} /></dd></div>
                  <div><dt>Detected at</dt><dd>{formatDateTime(incident.detected_at)}<small className="muted block">{formatUtc(incident.detected_at)}</small></dd></div>
                  <div><dt>Source</dt><dd><SourceLabel source={incident.source} /><small className="muted block">{incident.source.kind === 'video' ? 'Video file' : 'Uploaded image'} · source #{incident.source.id}</small></dd></div>
                  <div><dt>Frame</dt><dd>{incident.source.kind === 'video'
                    ? <>Frame {incident.frame_index} <span className="muted">at {formatOffset(incident.timestamp_seconds)} into the video</span></>
                    : <span className="muted">Single image (no frame number)</span>}</dd></div>
                  <div><dt>Person</dt><dd>Person {incident.person_id} <span className="muted">· detector confidence {formatConfidence(incident.person_confidence)}</span></dd></div>
                </dl>
                {incident.evidence.length > 0 && (
                  <table className="table table--compact evidence-table">
                    <caption>Supporting detections</caption>
                    <thead><tr><th scope="col">Class</th><th scope="col">Confidence</th><th scope="col">Region overlap</th></tr></thead>
                    <tbody>
                      {incident.evidence.map((e) => (
                        <tr key={e.id}>
                          <td data-label="Class"><code>{e.class_name}</code></td>
                          <td data-label="Confidence">{formatConfidence(e.confidence)}</td>
                          <td data-label="Region overlap">{e.region_overlap == null ? '—' : formatConfidence(e.region_overlap)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </section>

              <section className="panel">
                <header className="panel__header"><h2>Human review</h2></header>
                {incident.review_status === 'unverified_model_output'
                  ? <ReviewForm key={incident.id} incident={incident} onDone={handleDone} />
                  : <ReviewRecord incident={incident} />}
              </section>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
