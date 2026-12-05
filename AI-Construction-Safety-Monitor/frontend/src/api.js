// Client for the FastAPI backend. Every value shown in the dashboard comes from these calls.

export const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000').replace(/\/+$/, '');

export const REVIEW_STATUSES = ['unverified_model_output', 'confirmed', 'dismissed'];
export const INCIDENT_TYPES = ['missing_helmet', 'missing_vest'];

export class ApiError extends Error {
  constructor(status, code, message, errors = []) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.errors = errors;
  }
}

export function toQuery(params = {}) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') query.set(key, String(value));
  }
  const text = query.toString();
  return text ? `?${text}` : '';
}

async function request(path, { method = 'GET', body, signal } = {}) {
  let response;
  // FormData bodies (image uploads) are sent as multipart; the browser sets their Content-Type.
  const json = body !== undefined && !(body instanceof FormData);
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      signal,
      headers: json ? { Accept: 'application/json', 'Content-Type': 'application/json' } : { Accept: 'application/json' },
      body: json ? JSON.stringify(body) : body,
    });
  } catch (error) {
    if (error?.name === 'AbortError') throw error;
    throw new ApiError(0, 'network_error', `Cannot reach the API at ${API_BASE_URL}. Check that the backend is running.`);
  }
  let data = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  if (!response.ok) {
    const message = typeof data?.detail === 'string' ? data.detail : `Request failed (HTTP ${response.status}).`;
    throw new ApiError(response.status, data?.code || 'http_error', message, data?.errors || []);
  }
  return data;
}

export function listIncidents(params, signal) {
  return request(`/incidents${toQuery(params)}`, { signal });
}

export function getIncident(id, signal) {
  return request(`/incidents/${encodeURIComponent(id)}`, { signal });
}

export function reviewIncident(id, action, { reviewer, note }) {
  if (action !== 'confirm' && action !== 'dismiss') throw new Error(`Unknown review action: ${action}`);
  return request(`/incidents/${encodeURIComponent(id)}/${action}`, {
    method: 'POST',
    body: { reviewer, ...(note ? { note } : {}) },
  });
}

export function evidenceImageUrl(id) {
  return `${API_BASE_URL}/incidents/${encodeURIComponent(id)}/evidence-image`;
}

/** /health answers 503 with a JSON body when unhealthy; return that body instead of throwing. */
export async function getHealth(signal) {
  try {
    return await request('/health', { signal });
  } catch (error) {
    if (error instanceof ApiError && error.status === 503) {
      return { status: 'unhealthy', detail: error.message };
    }
    throw error;
  }
}

/**
 * Counts per review status and incident type, read from the `total` field of filtered
 * /incidents queries (page_size=1). Status and type sets are fixed by the database schema.
 */
export async function getStats(signal) {
  const count = (params) => listIncidents({ ...params, page: 1, page_size: 1 }, signal).then((r) => r.total);
  const [cells, total] = await Promise.all([
    Promise.all(INCIDENT_TYPES.flatMap((type) => REVIEW_STATUSES.map((status) => count({ type, status }).then((n) => ({ type, status, n }))))),
    count({}),
  ]);
  const byStatus = Object.fromEntries(REVIEW_STATUSES.map((s) => [s, 0]));
  const byType = Object.fromEntries(INCIDENT_TYPES.map((t) => [t, { total: 0, ...Object.fromEntries(REVIEW_STATUSES.map((s) => [s, 0])) }]));
  for (const { type, status, n } of cells) {
    byStatus[status] += n;
    byType[type][status] = n;
    byType[type].total += n;
  }
  return { total, byStatus, byType };
}

// Source details (name, kind, camera) are part of the incident detail response. Sources never
// change, so one detail request per source id is cached for the session.
const sourceCache = new Map();

export function getSourceFor(incident) {
  if (!sourceCache.has(incident.source_id)) {
    const promise = getIncident(incident.id).then((detail) => detail.source);
    promise.catch(() => sourceCache.delete(incident.source_id));
    sourceCache.set(incident.source_id, promise);
  }
  return sourceCache.get(incident.source_id);
}

export function clearSourceCache() {
  sourceCache.clear();
}

// ---- Video uploads and processing jobs (P3). Limits mirror the backend, which stays authoritative.

export const VIDEO_EXTENSIONS = ['.mp4', '.mov', '.avi', '.mkv'];
export const MAX_VIDEO_BYTES = 200 * 1024 * 1024;
export const JOB_STATUSES = ['queued', 'processing', 'completed', 'failed'];
export const ACTIVE_JOB_STATUSES = ['queued', 'processing'];

/** Client-side check before uploading; returns an error message or null. */
export function validateVideoFile(file) {
  if (!file) return 'Choose a video file.';
  const dot = file.name.lastIndexOf('.');
  const ext = dot > 0 ? file.name.slice(dot).toLowerCase() : '';
  if (!VIDEO_EXTENSIONS.includes(ext)) return `Unsupported file type. Allowed: ${VIDEO_EXTENSIONS.join(', ')}.`;
  if (file.size === 0) return 'The selected file is empty.';
  if (file.size > MAX_VIDEO_BYTES) return `The file is larger than the ${MAX_VIDEO_BYTES / (1024 * 1024)} MiB upload limit.`;
  return null;
}

/**
 * POST /videos with real upload progress (fetch cannot report it, so this uses XMLHttpRequest).
 * onProgress({ loaded, total }) receives bytes sent. Resolves with the queued job; rejects with ApiError,
 * or with an AbortError when `signal` aborts.
 */
export function uploadVideo(file, { cameraLabel, onProgress, signal } = {}) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${API_BASE_URL}/videos`);
    xhr.setRequestHeader('Accept', 'application/json');
    xhr.upload.onprogress = (event) => {
      onProgress?.({ loaded: event.loaded, total: event.lengthComputable ? event.total : file.size });
    };
    xhr.onload = () => {
      let data = null;
      try {
        data = JSON.parse(xhr.responseText);
      } catch {
        data = null;
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(data);
      else {
        const message = typeof data?.detail === 'string' ? data.detail : `Upload failed (HTTP ${xhr.status}).`;
        reject(new ApiError(xhr.status, data?.code || 'http_error', message, data?.errors || []));
      }
    };
    xhr.onerror = () => reject(new ApiError(0, 'network_error', `Cannot reach the API at ${API_BASE_URL}. Check that the backend is running.`));
    xhr.onabort = () => reject(new DOMException('Upload cancelled', 'AbortError'));
    if (signal) {
      if (signal.aborted) {
        reject(new DOMException('Upload cancelled', 'AbortError'));
        return;
      }
      signal.addEventListener('abort', () => xhr.abort(), { once: true });
    }
    const form = new FormData();
    form.append('file', file, file.name);
    if (cameraLabel) form.append('camera_label', cameraLabel);
    xhr.send(form);
  });
}

export function listVideoJobs(params, signal) {
  return request(`/videos${toQuery(params)}`, { signal });
}

export function getVideoJob(id, signal) {
  return request(`/videos/${encodeURIComponent(id)}`, { signal });
}

export function retryVideoJob(id) {
  return request(`/videos/${encodeURIComponent(id)}/retry`, { method: 'POST' });
}

// ---- Annotated video (M6): a separate, optional feature of completed jobs. It never changes the job.

export function getAnnotatedVideo(id, signal) {
  return request(`/videos/${encodeURIComponent(id)}/annotated`, { signal });
}

export function startAnnotatedVideo(id) {
  return request(`/videos/${encodeURIComponent(id)}/annotated`, { method: 'POST' });
}

export function annotatedVideoUrl(id, { download = false, version } = {}) {
  return `${API_BASE_URL}/videos/${encodeURIComponent(id)}/annotated/video${toQuery({ download: download ? '1' : undefined, v: version })}`;
}

// ---- Image detection (P4): POST /predict/image, one request per image. Limits mirror the backend.

export const IMAGE_EXTENSIONS = ['.jpg', '.jpeg', '.png'];
export const IMAGE_CONTENT_TYPES = { '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.png': 'image/png' };
export const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
export const MAX_IMAGE_MEGAPIXELS = 40;
export const MAX_IMAGES_PER_SESSION = 20;

function extensionOf(name) {
  const dot = name.lastIndexOf('.');
  return dot > 0 ? name.slice(dot).toLowerCase() : '';
}

/** Client-side check before analysing; returns an error message or null. */
export function validateImageFile(file) {
  if (!file) return 'Choose an image file.';
  if (!IMAGE_EXTENSIONS.includes(extensionOf(file.name))) return `Unsupported file type. Allowed: JPG, JPEG or PNG.`;
  if (file.type && !Object.values(IMAGE_CONTENT_TYPES).includes(file.type)) return `Unsupported file type (${file.type}). Allowed: JPG, JPEG or PNG.`;
  if (file.size === 0) return 'The selected file is empty.';
  if (file.size > MAX_IMAGE_BYTES) return `The file is larger than the ${MAX_IMAGE_BYTES / (1024 * 1024)} MiB limit.`;
  return null;
}

/**
 * Analyse one image with the shared PPE pipeline. With persist, incidents are saved for review
 * (unverified) and the response has a `persistence` block whose incident_ids[i] belongs to incidents[i].
 * With debug, the response also has the AI Debug View data under `debug` (recorded from the same
 * inference; detections, people and incidents are identical to a request without it).
 */
export function detectImage(file, { persist = false, cameraLabel, debug = false, signal } = {}) {
  // Some systems give no MIME type; the API checks it, so derive it from the extension.
  const typed = file.type ? file : new File([file], file.name, { type: IMAGE_CONTENT_TYPES[extensionOf(file.name)] || '' });
  const form = new FormData();
  form.append('file', typed, file.name);
  const query = toQuery({ persist: persist ? 'true' : undefined, camera_label: persist ? cameraLabel : undefined,
    debug: debug ? 'true' : undefined });
  return request(`/predict/image${query}`, { method: 'POST', body: form, signal });
}
