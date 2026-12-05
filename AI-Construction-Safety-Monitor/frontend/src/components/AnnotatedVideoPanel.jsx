import { useEffect, useState } from 'react';
import { annotatedVideoUrl, getAnnotatedVideo, startAnnotatedVideo } from '../api.js';
import { RefreshIcon, VideoIcon } from './icons.jsx';
import { Alert, ProgressBar } from './ui.jsx';
import { formatBytes } from '../format.js';

/*
 * Annotated Video (M6): a separate, optional feature of a COMPLETED video job.
 * It has its own status, its own polling and its own actions; it never reads or changes the job's status,
 * results or incidents. The video shows the job's existing detections (no new analysis).
 */

const ACTIVE = ['queued', 'rendering'];
const MAX_BACKOFF_MS = 10000;
const LABELS = { none: 'Not generated', queued: 'Waiting', rendering: 'Rendering', ready: 'Ready', failed: 'Generation failed', disabled: 'Disabled' };

function useAnnotationStatus(jobId, pollMs, restart) {
  const [state, setState] = useState({ data: null, error: null });
  useEffect(() => {
    let active = true;
    let timer = null;
    let controller = null;
    let failures = 0;
    let rendering = false; // retry failed polls only while a generation is in progress
    async function poll() {
      controller = new AbortController();
      try {
        const data = await getAnnotatedVideo(jobId, controller.signal);
        if (!active) return;
        failures = 0;
        setState({ data, error: null });
        rendering = ACTIVE.includes(data?.status);
        if (rendering) timer = setTimeout(poll, pollMs);
      } catch (error) {
        if (!active || error?.name === 'AbortError') return;
        failures += 1;
        setState((s) => ({ data: s.data, error }));
        if (rendering) timer = setTimeout(poll, Math.min(MAX_BACKOFF_MS, pollMs * 2 ** failures));
      }
    }
    poll();
    return () => {
      active = false;
      clearTimeout(timer);
      controller?.abort();
    };
  }, [jobId, pollMs, restart]);
  return state;
}

function Progress({ data }) {
  const total = data.frames_total;
  const done = data.frames_done ?? 0;
  const percent = data.status === 'rendering' && total ? Math.min(100, Math.floor((done / total) * 100)) : 0;
  return (
    <div className="annot__progress">
      <div className="job-progress__head">
        <span>{data.status === 'queued' ? 'Waiting to start…' : `Drawing results on the video… ${total ? `frame ${done} of ${total}` : ''}`}</span>
        <b>{data.status === 'rendering' && total ? `${percent}%` : ''}</b>
      </div>
      <ProgressBar percent={percent} label="Annotated video progress" />
    </div>
  );
}

function Ready({ jobId, data }) {
  const out = data.output || {};
  const version = data.finished_at;
  const rows = [
    ['Resolution', out.width && out.height ? `${out.width} × ${out.height}` : '—'],
    ['Frame rate', out.fps ? `${Number(out.fps.toFixed(3))} fps (${out.frames} frames, original rate)` : '—'],
    ['Analysed / held / not analysed', out.frames ? `${out.analysed_frames} / ${out.held_frames} / ${out.not_analysed_frames}` : '—'],
    ['File size', out.bytes ? formatBytes(out.bytes) : '—'],
    ['Audio', 'None'],
  ];
  return (
    <>
      <video className="annot__player" controls preload="metadata" src={annotatedVideoUrl(jobId, { version })}
        aria-label="Annotated video">
        Your browser cannot play this video. Use Download instead.
      </video>
      <p className="annot__legend">
        Boxes are the job&apos;s existing AI results, drawn at the frames where they were analysed
        (<b>ANALYSED</b>). Between analysed frames the last result is repeated with thinner boxes and a{' '}
        <b>HELD from t=…</b> label; frames with no valid result say <b>NOT ANALYSED</b> and show no boxes.
        Dashed boxes are No helmet / No vest. Unverified model output: it requires human review.
      </p>
      <dl className="facts facts--compact annot__facts">
        {rows.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
      <div className="annot__actions">
        <a className="btn btn--secondary btn--sm" href={annotatedVideoUrl(jobId, { download: true, version })} download>
          Download MP4
        </a>
      </div>
    </>
  );
}

export default function AnnotatedVideoPanel({ jobId, pollMs = 1000 }) {
  const [restart, setRestart] = useState(0);
  const [start, setStart] = useState({ busy: false, error: null });
  const { data, error } = useAnnotationStatus(jobId, pollMs, restart);
  const status = data?.status;

  async function generate() {
    setStart({ busy: true, error: null });
    try {
      await startAnnotatedVideo(jobId);
      setStart({ busy: false, error: null });
    } catch (err) {
      setStart({ busy: false, error: err });
    }
    setRestart((n) => n + 1);
  }

  const generateButton = (label) => (
    <button type="button" className="btn btn--primary btn--sm" onClick={generate} disabled={start.busy}>
      {start.busy ? <RefreshIcon size={15} className="spin" /> : <VideoIcon size={15} />} {start.busy ? 'Requesting…' : label}
    </button>
  );

  let body;
  if (!data && !error) {
    body = <div className="skeleton skeleton--row" aria-label="Loading annotated video status" />;
  } else if (!data || !LABELS[status]) {
    body = (
      <Alert kind="warning" title="Annotated video status unavailable">
        {error?.message || 'The server returned an unexpected answer.'}
        <div className="alert__actions">
          <button type="button" className="btn btn--secondary btn--sm" onClick={() => setRestart((n) => n + 1)}>Try again</button>
        </div>
      </Alert>
    );
  } else if (status === 'disabled') {
    body = <p className="muted">Annotated video is not enabled on this server. It is optional and off by default.</p>;
  } else if (status === 'none') {
    body = (
      <>
        <p className="muted">
          Create a playable copy of this video with the existing detections drawn on it. No new analysis is run,
          and this job, its results and its incidents are not changed.
        </p>
        <div className="annot__actions">{generateButton('Generate annotated video')}</div>
      </>
    );
  } else if (ACTIVE.includes(status)) {
    body = <Progress data={data} />;
  } else if (status === 'failed') {
    body = (
      <Alert kind="error" title="Annotated video could not be generated">
        {data.error || 'Generation failed.'} The video job and its results are not affected.
        <div className="alert__actions">{generateButton('Generate again')}</div>
      </Alert>
    );
  } else {
    body = <Ready jobId={jobId} data={data} />;
  }

  return (
    <section className="panel annot" aria-label="Annotated video">
      <div className="panel__header">
        <h2>Annotated video <span className="annot__tag">optional</span></h2>
        {LABELS[status] && <span className={`annot__status annot__status--${status}`}>{LABELS[status]}</span>}
      </div>
      {error && data && <p className="field__hint warn-text">Connection problem: {error.message}</p>}
      {start.error && (
        <Alert kind="error" title="Request not accepted" onClose={() => setStart({ busy: false, error: null })}>
          {start.error.message} {start.error.code && <code>{start.error.status ? `HTTP ${start.error.status} · ` : ''}{start.error.code}</code>}
        </Alert>
      )}
      {body}
    </section>
  );
}
