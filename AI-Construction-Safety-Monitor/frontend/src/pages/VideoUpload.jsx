import { useEffect, useRef, useState } from 'react';
import { ACTIVE_JOB_STATUSES, MAX_VIDEO_BYTES, VIDEO_EXTENSIONS, listVideoJobs, uploadVideo, validateVideoFile } from '../api.js';
import { UploadIcon, VideoIcon, XIcon } from '../components/icons.jsx';
import { Alert, EmptyState, ErrorState, JobStatusBadge, ProgressBar, Spinner } from '../components/ui.jsx';
import { formatBytes, formatDateTime, formatUtc } from '../format.js';
import { buildHash, navigate, useAsync } from '../hooks.js';

const ACCEPT = [...VIDEO_EXTENSIONS, 'video/mp4', 'video/quicktime', 'video/x-msvideo', 'video/x-matroska'].join(',');
const LIMITS = `${VIDEO_EXTENSIONS.map((e) => e.slice(1).toUpperCase()).join(', ')} · up to ${MAX_VIDEO_BYTES / (1024 * 1024)} MiB · up to 5 minutes · longest side up to 4096 px`;
export const JOBS_REFRESH_MS = 3000;

function UploadForm({ onUploaded }) {
  const [file, setFile] = useState(null);
  const [fileError, setFileError] = useState(null);
  const [cameraLabel, setCameraLabel] = useState('');
  const [phase, setPhase] = useState('idle'); // idle | uploading | validating
  const [progress, setProgress] = useState({ loaded: 0, total: 0 });
  const [serverError, setServerError] = useState(null);
  const [notice, setNotice] = useState(null);
  const [dragging, setDragging] = useState(false);
  const controller = useRef(null);
  const input = useRef(null);
  const busy = phase !== 'idle';

  useEffect(() => () => controller.current?.abort(), []);

  function choose(selected) {
    setServerError(null);
    setNotice(null);
    setFile(selected || null);
    setFileError(selected ? validateVideoFile(selected) : null);
  }

  function clear() {
    choose(null);
    if (input.current) input.current.value = '';
  }

  async function submit(event) {
    event.preventDefault();
    const problem = validateVideoFile(file);
    if (problem) {
      setFileError(problem);
      return;
    }
    controller.current = new AbortController();
    setServerError(null);
    setNotice(null);
    setProgress({ loaded: 0, total: file.size });
    setPhase('uploading');
    try {
      const job = await uploadVideo(file, {
        cameraLabel: cameraLabel.trim() || undefined,
        signal: controller.current.signal,
        onProgress: ({ loaded, total }) => {
          setProgress({ loaded, total });
          if (total && loaded >= total) setPhase('validating');
        },
      });
      setPhase('idle');
      onUploaded(job);
    } catch (error) {
      setPhase('idle');
      if (error?.name === 'AbortError') setNotice('Upload cancelled. Nothing was stored.');
      else setServerError(error);
    }
  }

  const percent = progress.total ? Math.floor((100 * progress.loaded) / progress.total) : 0;
  return (
    <form className="panel upload-form" onSubmit={submit} aria-label="Upload a video">
      <div className="panel__header"><h2>New upload</h2><span className="panel__meta">{LIMITS}</span></div>

      <label
        className={`dropzone ${dragging ? 'dropzone--active' : ''} ${busy ? 'dropzone--disabled' : ''}`}
        onDragOver={(e) => { e.preventDefault(); if (!busy) setDragging(true); }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => { e.preventDefault(); setDragging(false); if (!busy) choose(e.dataTransfer.files?.[0]); }}>
        <input ref={input} type="file" accept={ACCEPT} disabled={busy} className="dropzone__input"
          aria-label="Video file" onChange={(e) => choose(e.target.files?.[0])} />
        <span className="dropzone__icon"><UploadIcon size={24} /></span>
        <span className="dropzone__text"><b>Choose a video</b> or drop it here</span>
        <span className="dropzone__hint">MP4, MOV, AVI or MKV</span>
      </label>

      {file && (
        <div className={`file-card ${fileError ? 'file-card--invalid' : ''}`}>
          <VideoIcon size={20} className="muted" />
          <div className="file-card__text">
            <span className="file-card__name" title={file.name}>{file.name}</span>
            <span className="file-card__meta">{formatBytes(file.size)}</span>
          </div>
          <button type="button" className="btn btn--ghost btn--sm" onClick={clear} disabled={busy} aria-label="Remove selected file">
            <XIcon size={15} /> Remove
          </button>
        </div>
      )}
      {fileError && <Alert kind="error" title="This file cannot be uploaded">{fileError}</Alert>}

      <label className="field">
        <span>Camera / location label <em>(optional)</em></span>
        <input type="text" value={cameraLabel} maxLength={100} disabled={busy} placeholder="e.g. Gate 2, north scaffold"
          onChange={(e) => setCameraLabel(e.target.value)} />
        <span className="field__counter">{cameraLabel.length}/100</span>
      </label>

      {busy && (
        <div className="upload-progress" aria-live="polite">
          <div className="upload-progress__head">
            <span>{phase === 'validating' ? 'Upload complete. The server is checking the video…' : 'Uploading…'}</span>
            <b>{percent}%</b>
          </div>
          <ProgressBar percent={percent} label="Upload progress" />
          <span className="muted">{formatBytes(progress.loaded)} of {formatBytes(progress.total)}</span>
        </div>
      )}
      {serverError && (
        <Alert kind="error" title={serverError.status ? 'Upload rejected' : 'Upload failed'}>
          {serverError.message}
          {serverError.code && <> <code>{serverError.status ? `HTTP ${serverError.status} · ` : ''}{serverError.code}</code></>}
        </Alert>
      )}
      {notice && <Alert kind="info" onClose={() => setNotice(null)}>{notice}</Alert>}

      <div className="upload-form__actions">
        {busy ? (
          <button type="button" className="btn btn--secondary" onClick={() => controller.current?.abort()} disabled={phase === 'validating'}>
            Cancel upload
          </button>
        ) : (
          <button type="submit" className="btn btn--primary" disabled={!file || Boolean(fileError)}>
            <UploadIcon size={16} /> Upload and process
          </button>
        )}
        {busy && <Spinner label="Uploading" />}
      </div>
      <p className="field__hint">Processing uses the existing PPE models at 2 frames per second. Every incident it finds stays
        “Needs review” until a person confirms or dismisses it.</p>
    </form>
  );
}

function jobIncidents(job) {
  if (job.status !== 'completed') return <span className="muted">—</span>;
  return (
    <span>
      <b>{job.incidents_created}</b> new
      {job.incidents_already_recorded > 0 && <span className="muted"> · {job.incidents_already_recorded} already recorded</span>}
    </span>
  );
}

function jobFrames(job) {
  const active = ACTIVE_JOB_STATUSES.includes(job.status);
  return (
    <div className="job-frames">
      <span className="nowrap">{job.processed_frames} / {job.expected_frames ?? '?'}</span>
      {active && <ProgressBar percent={job.status === 'queued' ? 0 : job.progress_percent} label={`Progress of ${job.filename}`} />}
      {job.status === 'completed' && job.frame_errors > 0 && <span className="warn-text">{job.frame_errors} frame errors</span>}
    </div>
  );
}

export function RecentJobs({ version, refreshMs = JOBS_REFRESH_MS }) {
  const jobs = useAsync((signal) => listVideoJobs({ page_size: 10 }, signal), [version]);
  const items = jobs.data?.items || [];
  const anyActive = items.some((j) => ACTIVE_JOB_STATUSES.includes(j.status));

  // Keep the list current while a job is queued or processing.
  useEffect(() => {
    if (!anyActive || jobs.status === 'loading') return undefined;
    const timer = setTimeout(jobs.reload, refreshMs);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [anyActive, jobs.status, jobs.data]);

  return (
    <section className="panel panel--flush" aria-label="Recent video jobs">
      <div className="panel__header panel__header--padded">
        <h2>Recent uploads</h2>
        <span className="panel__meta">
          {jobs.data ? `${jobs.data.total} total` : ''}{anyActive ? ' · updating automatically' : ''}
          {jobs.status === 'loading' && jobs.data && <> <Spinner label="Updating" /></>}
        </span>
      </div>
      {jobs.status === 'error' && !jobs.data ? (
        <div className="state-wrap"><ErrorState error={jobs.error} onRetry={jobs.reload} title="Could not load video jobs" /></div>
      ) : !jobs.data ? (
        <div className="list-skeleton" aria-label="Loading video jobs">
          {[0, 1, 2].map((i) => <span key={i} className="skeleton skeleton--row" />)}
        </div>
      ) : items.length === 0 ? (
        <EmptyState icon={VideoIcon} title="No videos uploaded yet">Uploaded videos and their processing status appear here.</EmptyState>
      ) : (
        <>
          {jobs.status === 'error' && <div className="inline-error" role="alert">Refresh failed: {jobs.error.message}</div>}
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th scope="col">Video</th>
                  <th scope="col">Status</th>
                  <th scope="col">Frames</th>
                  <th scope="col">Incidents</th>
                  <th scope="col">Uploaded</th>
                </tr>
              </thead>
              <tbody>
                {items.map((job) => {
                  const href = buildHash(`/videos/${job.id}`);
                  return (
                    <tr key={job.id} className="row--link" onClick={() => { window.location.hash = href; }}>
                      <td data-label="Video">
                        <a href={href} className="job-link" onClick={(e) => e.stopPropagation()} title={job.filename}>{job.filename}</a>
                        <span className="job-link__meta">{formatBytes(job.size_bytes)}{job.camera_label ? ` · ${job.camera_label}` : ''}</span>
                      </td>
                      <td data-label="Status"><JobStatusBadge status={job.status} /></td>
                      <td data-label="Frames">{jobFrames(job)}</td>
                      <td data-label="Incidents">{jobIncidents(job)}</td>
                      <td data-label="Uploaded" title={formatUtc(job.created_at)}>{formatDateTime(job.created_at)}</td>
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

export default function VideoUpload({ version, onUploaded }) {
  return (
    <div className="page">
      <header className="page__header">
        <div>
          <h1>Video upload</h1>
          <p className="page__subtitle">Upload a construction-site video to detect missing helmets and vests. Results are model output and need human review.</p>
        </div>
      </header>
      <UploadForm onUploaded={(job) => { onUploaded?.(job); navigate(`/videos/${job.id}`); }} />
      <RecentJobs version={version} />
    </div>
  );
}
