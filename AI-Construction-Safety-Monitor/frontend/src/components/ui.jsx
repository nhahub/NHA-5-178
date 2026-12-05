import { STATUS_HINTS, formatConfidence, jobStatusLabel, statusLabel, typeLabel } from '../format.js';
import { AlertIcon, CheckIcon, ClockIcon, HardHatIcon, ImageIcon, RefreshIcon, VestIcon, VideoIcon, XIcon } from './icons.jsx';

const STATUS_ICONS = { unverified_model_output: ClockIcon, confirmed: AlertIcon, dismissed: XIcon };

export function StatusBadge({ status, size }) {
  const Icon = STATUS_ICONS[status] || ClockIcon;
  return (
    <span className={`badge badge--${status} ${size === 'lg' ? 'badge--lg' : ''}`} title={STATUS_HINTS[status]}>
      <Icon size={size === 'lg' ? 16 : 13} />
      {statusLabel(status)}
    </span>
  );
}

export function TypeLabel({ type }) {
  const Icon = type === 'missing_helmet' ? HardHatIcon : VestIcon;
  return (
    <span className="type-label">
      <span className={`type-icon type-icon--${type}`}><Icon size={15} /></span>
      {typeLabel(type)}
    </span>
  );
}

export function Confidence({ value }) {
  const pct = typeof value === 'number' ? Math.max(0, Math.min(1, value)) * 100 : 0;
  return (
    <span className="confidence" title={`Model confidence ${formatConfidence(value)}`}>
      <span className="confidence__bar"><span style={{ width: `${pct}%` }} /></span>
      <span className="confidence__value">{formatConfidence(value)}</span>
    </span>
  );
}

export function SourceLabel({ source }) {
  if (source === undefined) return <span className="skeleton skeleton--text" aria-label="Loading source" />;
  if (source === null) return <span className="muted">Unavailable</span>;
  const Icon = source.kind === 'video' ? VideoIcon : ImageIcon;
  return (
    <span className="source-label">
      <Icon size={15} className="muted" />
      <span className="source-label__text">
        <span className="source-label__name" title={source.name}>{source.name}</span>
        {source.camera_label && <span className="source-label__camera">{source.camera_label}</span>}
      </span>
    </span>
  );
}

export function Spinner({ label = 'Loading' }) {
  return <span className="spinner" role="status" aria-label={label} />;
}

export function EmptyState({ icon: Icon = CheckIcon, title, children, action }) {
  return (
    <div className="state state--empty">
      <span className="state__icon"><Icon size={26} /></span>
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  );
}

export function ErrorState({ error, onRetry, title = 'Could not load data' }) {
  return (
    <div className="state state--error" role="alert">
      <span className="state__icon"><AlertIcon size={26} /></span>
      <h3>{title}</h3>
      <p>{error?.message || 'Unexpected error.'}</p>
      {error?.code && <code className="state__code">{error.status ? `HTTP ${error.status} · ` : ''}{error.code}</code>}
      {onRetry && (
        <button type="button" className="btn btn--secondary" onClick={onRetry}>
          <RefreshIcon size={16} /> Try again
        </button>
      )}
    </div>
  );
}

const JOB_ICONS = { queued: ClockIcon, processing: RefreshIcon, completed: CheckIcon, failed: AlertIcon };

/** Video processing job status: queued / processing / completed / failed. */
export function JobStatusBadge({ status, size }) {
  const Icon = JOB_ICONS[status] || ClockIcon;
  return (
    <span className={`badge job-badge job-badge--${status} ${size === 'lg' ? 'badge--lg' : ''}`}>
      <Icon size={size === 'lg' ? 16 : 13} className={status === 'processing' ? 'spin' : ''} />
      {jobStatusLabel(status)}
    </span>
  );
}

/** Determinate when `percent` is a number; otherwise an indeterminate bar (the total is unknown). */
export function ProgressBar({ percent, label, tone }) {
  const known = typeof percent === 'number' && Number.isFinite(percent);
  const value = known ? Math.max(0, Math.min(100, percent)) : undefined;
  return (
    <div className={`progress ${known ? '' : 'progress--indeterminate'} ${tone ? `progress--${tone}` : ''}`}
      role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={value}>
      <span className="progress__fill" style={known ? { width: `${value}%` } : undefined} />
    </div>
  );
}

export function Alert({ kind = 'info', title, children, onClose }) {
  const Icon = kind === 'success' ? CheckIcon : AlertIcon;
  return (
    <div className={`alert alert--${kind}`} role={kind === 'error' ? 'alert' : 'status'}>
      <Icon size={18} />
      <div className="alert__body">
        {title && <strong>{title}</strong>}
        {children && <div>{children}</div>}
      </div>
      {onClose && (
        <button type="button" className="alert__close" onClick={onClose} aria-label="Dismiss message">
          <XIcon size={16} />
        </button>
      )}
    </div>
  );
}
