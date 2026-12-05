export const STATUS_LABELS = {
  unverified_model_output: 'Needs review',
  confirmed: 'Confirmed violation',
  dismissed: 'Dismissed',
};

export const STATUS_HINTS = {
  unverified_model_output: 'Unverified model output — not a confirmed violation',
  confirmed: 'A reviewer confirmed this is a real PPE violation',
  dismissed: 'A reviewer rejected this model output',
};

export const TYPE_LABELS = {
  missing_helmet: 'Missing helmet',
  missing_vest: 'Missing safety vest',
};

export const statusLabel = (status) => STATUS_LABELS[status] || status;
export const typeLabel = (type) => TYPE_LABELS[type] || type;

export function formatConfidence(value) {
  return typeof value === 'number' && Number.isFinite(value) ? `${(value * 100).toFixed(1)}%` : '—';
}

/** Backend datetimes are UTC ISO strings ending in "Z". */
export function formatDateTime(iso) {
  if (!iso) return '—';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(date);
}

export function formatUtc(iso) {
  if (!iso) return '';
  return `${iso.replace('T', ' ').replace(/Z$/, '')} UTC`;
}

export function formatOffset(seconds) {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds)) return '';
  const m = Math.floor(seconds / 60);
  const s = seconds - m * 60;
  return `${String(m).padStart(2, '0')}:${s.toFixed(2).padStart(5, '0')}`;
}

/** Frame text: video sources have a frame number and time offset; still images do not. */
export function frameText(incident, source) {
  if (source?.kind === 'image') return 'Still image';
  if (incident.frame_index === null || incident.frame_index === undefined) return '—';
  const offset = formatOffset(incident.timestamp_seconds);
  return `Frame ${incident.frame_index}${source?.kind === 'video' && offset ? ` · ${offset}` : ''}`;
}

export function pluralize(n, word) {
  return `${n} ${word}${n === 1 ? '' : 's'}`;
}

export const JOB_STATUS_LABELS = {
  queued: 'Queued',
  processing: 'Processing',
  completed: 'Completed',
  failed: 'Failed',
};

export const jobStatusLabel = (status) => JOB_STATUS_LABELS[status] || status;

/** Bytes in binary units, matching the backend's "200 MiB" limit wording. */
export function formatBytes(bytes) {
  if (typeof bytes !== 'number' || !Number.isFinite(bytes) || bytes < 0) return '—';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KiB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)} MiB`;
  return `${(bytes / 1024 ** 3).toFixed(2)} GiB`;
}

export function formatDuration(seconds) {
  if (typeof seconds !== 'number' || !Number.isFinite(seconds)) return '—';
  const tenths = Math.round(seconds * 10); // round first so 59.96 s never shows as "60.0 s"
  const m = Math.floor(tenths / 600);
  const s = (tenths - m * 600) / 10;
  return m ? `${m} min ${s.toFixed(1)} s` : `${s.toFixed(1)} s`;
}

// ---- Image detection (P4)
export const PPE_CLASS_LABELS = { Person: 'Person', Helmet: 'Helmet', NoHelmet: 'No helmet', Vest: 'Vest', NoVest: 'No vest' };
export const PPE_STATUS_LABELS = { PRESENT: 'Present', MISSING: 'Missing', UNKNOWN: 'Unknown' };

export function formatMs(ms) {
  if (typeof ms !== 'number' || !Number.isFinite(ms)) return '—';
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2)} s`;
}
