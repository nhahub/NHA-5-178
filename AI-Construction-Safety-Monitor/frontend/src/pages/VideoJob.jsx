import { useEffect, useRef, useState } from 'react';
import { ACTIVE_JOB_STATUSES, getVideoJob, listIncidents, retryVideoJob } from '../api.js';
import AnnotatedVideoPanel from '../components/AnnotatedVideoPanel.jsx';
import { ChevronLeftIcon, RefreshIcon, ShieldIcon, VideoIcon } from '../components/icons.jsx';
import { Alert, Confidence, EmptyState, ErrorState, JobStatusBadge, ProgressBar, StatusBadge, TypeLabel } from '../components/ui.jsx';
import { formatBytes, formatDateTime, formatDuration, formatOffset, formatUtc, pluralize } from '../format.js';
import { buildHash, useAsync } from '../hooks.js';

export const POLL_MS = 1000;
const MAX_BACKOFF_MS = 10000;

/**
 * Poll GET /videos/{id} while the job is queued or processing; stop when it is completed or failed.
 * A failed poll after the first success keeps the last known state and retries with backoff.
 */
function useJobPolling(id, pollMs, restart) {
  const [state, setState] = useState({ status: 'loading', job: null, error: null, connectionLost: false });
  useEffect(() => {
    let active = true;
    let timer = null;
    let controller = null;
    let failures = 0;
    let known = false;
    async function poll() {
      controller = new AbortController();
      try {
        const job = await getVideoJob(id, controller.signal);
        if (!active) return;
        failures = 0;
        known = true;
        setState({ status: 'success', job, error: null, connectionLost: false });
        if (ACTIVE_JOB_STATUSES.includes(job.status)) timer = setTimeout(poll, pollMs);
      } catch (error) {
        if (!active || error?.name === 'AbortError') return;
        if (!known || error.status === 404) {
          setState({ status: 'error', job: null, error, connectionLost: false });
          return;
        }
        failures += 1;
        setState((s) => ({ ...s, connectionLost: true, error }));
        timer = setTimeout(poll, Math.min(MAX_BACKOFF_MS, pollMs * 2 ** failures));
      }
    }
    setState((s) => ({ ...s, status: s.job ? s.status : 'loading', error: null }));
    poll();
    return () => {
      active = false;
      clearTimeout(timer);
      controller?.abort();
    };
  }, [id, pollMs, restart]);
  return state;
}

function stageText(job) {
  if (job.status === 'queued') return 'Waiting in the queue. Videos are processed one at a time, oldest first.';
  if (job.status === 'processing') {
    if (job.expected_frames && job.processed_frames >= job.expected_frames) return 'All frames analysed. Saving incidents and evidence images…';
    return 'Detecting workers and PPE in sampled frames…';
  }
  if (job.status === 'completed') return 'Processing finished.';
  return 'Processing failed.';
}

function JobProgress({ job }) {
  const active = ACTIVE_JOB_STATUSES.includes(job.status);
  const percent = job.status === 'queued' ? 0 : job.progress_percent;
  const tone = job.status === 'failed' ? 'failed' : job.status === 'completed' ? 'done' : undefined;
  return (
    <section className="panel job-progress" aria-label="Processing progress">
      <div className="job-progress__head">
        <span>{stageText(job)}</span>
        <b>{typeof percent === 'number' ? `${percent}%` : active ? 'Progress unknown' : ''}</b>
      </div>
      <ProgressBar percent={job.status === 'failed' ? job.progress_percent ?? 0 : percent} label="Processing progress" tone={tone} />
      <div className="job-counts">
        <div><span>Processed frames</span><b>{job.processed_frames}</b></div>
        <div><span>Expected frames</span><b>{job.expected_frames ?? 'Unknown'}</b></div>
        <div><span>Frame errors</span><b className={job.frame_errors ? 'warn-text' : ''}>{job.frame_errors}</b></div>
        <div><span>New incidents</span><b>{job.incidents_created ?? '—'}</b></div>
        <div><span>Already recorded</span><b>{job.incidents_already_recorded ?? '—'}</b></div>
      </div>
      {job.expected_frames == null && active && (
        <p className="field__hint">The video does not report its frame count, so a percentage cannot be calculated.</p>
      )}
    </section>
  );
}

function JobIncidents({ job, version }) {
  const list = useAsync(
    (signal) => listIncidents({ source_id: job.source_id, page_size: 100 }, signal),
    [job.source_id, job.status, version],
  );
  const allHref = buildHash('/incidents', { source_id: job.source_id });
  const items = list.data?.items || [];
  return (
    <section className="panel" aria-label="Incidents from this video">
      <div className="panel__header">
        <h2>Incidents from this video</h2>
        <a className="panel__link" href={allHref}>Open in Incidents page →</a>
      </div>
      {list.status === 'error' && !list.data ? (
        <ErrorState error={list.error} onRetry={list.reload} title="Could not load incidents" />
      ) : !list.data ? (
        <div className="list-skeleton">{[0, 1].map((i) => <span key={i} className="skeleton skeleton--row" />)}</div>
      ) : items.length === 0 ? (
        <EmptyState icon={ShieldIcon} title="No PPE incidents detected">The models found no missing helmet or vest that meets the incident rules.</EmptyState>
      ) : (
        <>
          <p className="muted job-incidents__note">
            {pluralize(list.data.total, 'incident')} for this video (source #{job.source_id}), including any recorded by earlier uploads of the same file.
          </p>
          <div className="table-wrap">
            <table className="table table--compact">
              <thead>
                <tr><th scope="col">ID</th><th scope="col">Violation</th><th scope="col">Confidence</th><th scope="col">Frame</th><th scope="col">Status</th></tr>
              </thead>
              <tbody>
                {items.map((item) => {
                  const href = buildHash(`/incidents/${item.id}`);
                  return (
                    <tr key={item.id} className="row--link" onClick={() => { window.location.hash = href; }}>
                      <td data-label="ID"><a className="id-link" href={href} onClick={(e) => e.stopPropagation()}>#{item.id}</a></td>
                      <td data-label="Violation"><TypeLabel type={item.incident_type} /></td>
                      <td data-label="Confidence"><Confidence value={item.confidence} /></td>
                      <td data-label="Frame" className="nowrap">Frame {item.frame_index} · {formatOffset(item.timestamp_seconds)}</td>
                      <td data-label="Status"><StatusBadge status={item.review_status} /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}
    </section>
  );
}

function Facts({ job }) {
  const v = job.video || {};
  const rows = [
    ['File size', formatBytes(job.size_bytes)],
    ['Resolution', v.width && v.height ? `${v.width} × ${v.height}` : '—'],
    ['Duration', formatDuration(v.duration_seconds)],
    ['Video frame rate', v.fps ? `${Number(v.fps.toFixed(3))} fps (${v.reported_frames} frames)` : '—'],
    ['Sampling', `${job.sample_fps} frames per second`],
    ['Decoded frames', job.decoded_frames ?? '—'],
    ['Attempts', job.attempts],
    ['Uploaded', <span title={formatUtc(job.created_at)}>{formatDateTime(job.created_at)}</span>],
    ['Started', job.started_at ? <span title={formatUtc(job.started_at)}>{formatDateTime(job.started_at)}</span> : '—'],
    ['Finished', job.finished_at ? <span title={formatUtc(job.finished_at)}>{formatDateTime(job.finished_at)}</span> : '—'],
  ];
  return (
    <section className="panel" aria-label="Video details">
      <div className="panel__header"><h2>Video</h2></div>
      <dl className="facts facts--compact">
        {rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
    </section>
  );
}

export default function VideoJob({ id, version, onChanged, pollMs = POLL_MS }) {
  const [restart, setRestart] = useState(0);
  const [retry, setRetry] = useState({ busy: false, error: null });
  const { status, job, error, connectionLost } = useJobPolling(id, pollMs, restart);
  const previous = useRef(null);

  // When the job finishes, refresh the app-wide counts (sidebar badge, overview).
  useEffect(() => {
    if (job && previous.current && ACTIVE_JOB_STATUSES.includes(previous.current) && !ACTIVE_JOB_STATUSES.includes(job.status)) onChanged?.();
    previous.current = job?.status ?? null;
  }, [job?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  async function doRetry() {
    setRetry({ busy: true, error: null });
    try {
      await retryVideoJob(id);
      setRetry({ busy: false, error: null });
      setRestart((n) => n + 1);
    } catch (err) {
      setRetry({ busy: false, error: err });
      setRestart((n) => n + 1); // show the job's current state
    }
  }

  const back = <a className="back-link" href="#/videos"><ChevronLeftIcon size={16} /> Video uploads</a>;
  if (status === 'loading' && !job) {
    return <div className="page">{back}<div className="skeleton skeleton--title" /><div className="skeleton skeleton--panel" aria-label="Loading video job" /></div>;
  }
  if (!job) {
    return (
      <div className="page">{back}
        {error?.status === 404 ? (
          <EmptyState icon={VideoIcon} title="Video job not found" action={<a className="btn btn--secondary" href="#/videos">Back to video uploads</a>}>
            No processing job with this ID exists.
          </EmptyState>
        ) : (
          <ErrorState error={error} onRetry={() => setRestart((n) => n + 1)} title="Could not load the video job" />
        )}
      </div>
    );
  }

  const partial = job.status === 'completed' && (job.frame_errors > 0 || job.rules_status === 'partial');
  return (
    <div className="page">
      {back}
      <header className="page__header detail-header">
        <div>
          <p className="eyebrow">Video processing job</p>
          <h1 className="job-title" title={job.filename}>{job.filename}</h1>
          <p className="page__subtitle">{job.camera_label ? `${job.camera_label} · ` : ''}Job {job.id}</p>
        </div>
        <JobStatusBadge status={job.status} size="lg" />
      </header>

      {connectionLost && (
        <Alert kind="warning" title="Connection to the API lost">
          Showing the last known status; reconnecting automatically. ({error?.message})
        </Alert>
      )}
      {job.status === 'failed' && (
        <Alert kind="error" title="Processing failed">
          {job.error || 'The job failed without an error message.'}
          <div className="alert__actions">
            <button type="button" className="btn btn--dark btn--sm" onClick={doRetry} disabled={retry.busy}>
              <RefreshIcon size={15} className={retry.busy ? 'spin' : ''} /> {retry.busy ? 'Retrying…' : 'Retry processing'}
            </button>
          </div>
        </Alert>
      )}
      {retry.error && (
        <Alert kind="error" title="Retry not possible" onClose={() => setRetry({ busy: false, error: null })}>
          {retry.error.message} {retry.error.code && <code>{retry.error.status ? `HTTP ${retry.error.status} · ` : ''}{retry.error.code}</code>}
        </Alert>
      )}
      {partial && (
        <Alert kind="warning" title="Partially processed">
          {pluralize(job.frame_errors, 'frame')} could not be read or analysed. Incident continuity was reset around those
          frames, so violations in that part of the video may be missing or counted again.
        </Alert>
      )}
      {job.status === 'completed' && !partial && (
        <Alert kind="success" title="Processing complete">
          {job.incidents_created ? `${pluralize(job.incidents_created, 'new incident')} recorded` : 'No new incidents recorded'}
          {job.incidents_already_recorded ? ` · ${job.incidents_already_recorded} already recorded from an earlier upload of this video` : ''}.
          New incidents need human review.
        </Alert>
      )}

      <JobProgress job={job} />
      <div className="job-grid">
        {job.status === 'completed' && job.source_id ? (
          <JobIncidents job={job} version={version} />
        ) : job.status === 'completed' ? (
          <section className="panel"><EmptyState icon={ShieldIcon} title="No PPE incidents detected">
            The models found no missing helmet or vest that meets the incident rules in this video.
          </EmptyState></section>
        ) : (
          <section className="panel"><EmptyState icon={VideoIcon} title={job.status === 'failed' ? 'No results' : 'Results appear when processing finishes'}>
            {job.status === 'failed' ? 'Retry the job, or upload the video again.' : 'This page updates automatically.'}
          </EmptyState></section>
        )}
        <Facts job={job} />
      </div>
      {job.status === 'completed' && <AnnotatedVideoPanel jobId={job.id} pollMs={pollMs} />}
    </div>
  );
}
