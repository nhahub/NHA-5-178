import debugFixture from './debugFixture.json';
import { vi } from 'vitest';

/** Response helper for a mocked fetch. */
export function json(status, body) {
  return { ok: status >= 200 && status < 300, status, json: async () => body };
}

export const SOURCE_IMAGE = { id: 1, kind: 'image', name: 'site.jpg', uri: 'upload:site.jpg', camera_label: 'Gate 2', fingerprint: 'f'.repeat(64) };
export const SOURCE_VIDEO = { id: 2, kind: 'video', name: 'clip.mp4', uri: 'C:/clip.mp4', camera_label: null, fingerprint: 'e'.repeat(64) };

export function summary(id, overrides = {}) {
  return {
    id, incident_type: 'missing_vest', decision: 'MISSING', confidence: 0.9086, review_status: 'unverified_model_output',
    detected_at: '2026-12-02T21:36:37Z', source_id: 1, frame_index: 0, timestamp_seconds: 0, has_evidence_image: true,
    ...overrides,
  };
}

export function detail(id, overrides = {}) {
  const base = summary(id, overrides);
  return {
    ...base, person_id: 2, dedup_person_id: 2, person_box: [1, 2, 3, 4], person_confidence: 0.93,
    evidence_image_path: `source_1/${id}.jpg`,
    review: { status: base.review_status, reviewed_by: null, reviewed_at: null, note: null },
    source: base.source_id === 2 ? SOURCE_VIDEO : SOURCE_IMAGE,
    evidence: [{ id: 1, detection_id: 3, class_name: 'NoVest', confidence: 0.9086, box: [1, 2, 3, 4], region_overlap: 0.95 }],
    ...overrides,
  };
}

/** Install a fetch mock routed by `handler(url: URL, init)`; returns the vi.fn for call inspection. */
export function mockFetch(handler) {
  const fn = vi.fn(async (input, init = {}) => handler(new URL(String(input)), init));
  vi.stubGlobal('fetch', fn);
  return fn;
}

/** A controllable XMLHttpRequest for upload tests: drive progress, responses and failures by hand. */
export class FakeXHR {
  static instances = [];

  constructor() {
    this.upload = {};
    this.headers = {};
    this.status = 0;
    this.responseText = '';
    FakeXHR.instances.push(this);
  }

  open(method, url) { this.method = method; this.url = url; }

  setRequestHeader(name, value) { this.headers[name] = value; }

  send(body) { this.body = body; }

  abort() { this.aborted = true; this.onabort?.(); }

  progress(loaded, total) { this.upload.onprogress?.({ loaded, total, lengthComputable: true }); }

  respond(status, body) { this.status = status; this.responseText = JSON.stringify(body); this.onload?.(); }

  fail() { this.onerror?.(); }
}

export function installFakeXHR() {
  FakeXHR.instances = [];
  vi.stubGlobal('XMLHttpRequest', FakeXHR);
  return FakeXHR;
}

export const JOB_ID = '11111111-2222-3333-4444-555555555555';

/** A /videos job record as the backend returns it. */
export function videoJob(overrides = {}) {
  return {
    id: JOB_ID, status: 'queued', filename: 'site.mp4', size_bytes: 24134881, camera_label: 'Gate 1', fingerprint: 'a'.repeat(64),
    video: { fps: 25, width: 3840, height: 2160, reported_frames: 206, duration_seconds: 8.24 },
    sample_fps: 2, expected_frames: 17, processed_frames: 0, progress_percent: 0, decoded_frames: null, frame_errors: 0,
    rules_status: null, incidents_detected: null, incidents_created: null, incidents_already_recorded: null, source_id: null,
    error: null, attempts: 0, created_at: '2026-12-02T22:55:56Z', started_at: null, finished_at: null, updated_at: '2026-12-02T22:55:56Z',
    ...overrides,
  };
}

export function completedJob(overrides = {}) {
  return videoJob({
    status: 'completed', processed_frames: 17, progress_percent: 100, decoded_frames: 206, rules_status: 'complete',
    incidents_detected: 1, incidents_created: 1, incidents_already_recorded: 0, source_id: 4, attempts: 1,
    started_at: '2026-12-02T22:55:56Z', finished_at: '2026-12-02T22:56:02Z', ...overrides,
  });
}

/** A File of `size` bytes without allocating it (File.size is overridden). */
export function fakeFile(name, size = 3 * 1024 * 1024, type = 'video/mp4') {
  const file = new File([new Uint8Array(Math.min(size, 16))], name, { type });
  Object.defineProperty(file, 'size', { value: size });
  return file;
}

/**
 * A /predict/image response in the backend's shape: worker 1 has a vest but no helmet, worker 2 a helmet
 * but no vest, worker 3 is unknown (low-confidence NoVest). With `persisted`, incidents 41 and 42 are new.
 */
export function detectionResult({ persisted = false, filename = 'crew.jpg', ...overrides } = {}) {
  const det = (id, class_name, confidence, box) => ({ detection_id: id, class_name, confidence, box, region_overlap: 1 });
  const people = [
    { person_id: 1, person_box: [0, 0, 100, 200], person_confidence: 0.9, helmet_status: 'MISSING', vest_status: 'PRESENT',
      associated_ppe: [det(1, 'NoHelmet', 0.9, [20, 10, 60, 50]), det(2, 'Vest', 0.85, [20, 60, 80, 140])], explanations: { helmet: [], vest: [] } },
    { person_id: 2, person_box: [200, 0, 300, 200], person_confidence: 0.88, helmet_status: 'PRESENT', vest_status: 'MISSING',
      associated_ppe: [det(3, 'Helmet', 0.9, [220, 10, 260, 50]), det(4, 'NoVest', 0.8, [220, 60, 280, 140])], explanations: { helmet: [], vest: [] } },
    { person_id: 3, person_box: [400, 0, 500, 200], person_confidence: 0.8, helmet_status: 'UNKNOWN', vest_status: 'UNKNOWN',
      associated_ppe: [det(5, 'NoVest', 0.4, [420, 60, 480, 140])],
      explanations: { helmet: ['No sufficiently confident associated evidence'], vest: ['Detection 5 is below the confidence threshold'] } },
  ];
  const ppe = people.flatMap((p) => p.associated_ppe).map(({ class_name, confidence, box }) => ({ class_name, confidence, box }));
  const incident = (person, ppe_type, evidence) => ({
    frame_index: 0, timestamp_seconds: 0, person_id: person.person_id, dedup_person_id: person.person_id, person_box: person.person_box,
    person_confidence: person.person_confidence, ppe_type, decision: 'MISSING', confidence: evidence.confidence, evidence: [evidence],
    review_status: 'unverified_model_output',
  });
  const body = {
    status: 'success', filename, person_count: 3, ppe_detection_count: 5, people, ppe_detections: ppe,
    incidents: [incident(people[0], 'helmet', people[0].associated_ppe[0]), incident(people[1], 'vest', people[1].associated_ppe[1])],
    note: 'Single-image analysis; no persistent person tracking.',
    image: { width: 640, height: 240, size_bytes: 52000, content_type: 'image/jpeg' }, processing_ms: 412.3,
    ...overrides,
  };
  if (persisted) {
    body.persistence = { source_id: 7, created_incident_ids: [41, 42], duplicate_incident_ids: [], incident_ids: [41, 42],
      review_status: 'unverified_model_output' };
  }
  return body;
}

/**
 * A /predict/image?debug=true response. The analysis and the `debug` object come from debugFixture.json,
 * which was generated by the backend's own associate_ppe, PPERules and build_debug: worker 1 has no helmet,
 * worker 2 no vest, worker 3 is uncertain (a 0.40 NoVest and a rejected 0.18 NoHelmet candidate), D6 is an
 * unmatched helmet, R1 a rejected PPE candidate and WR1 a rejected person candidate.
 */
export function debugResult(overrides = {}) {
  const { _comment, ...analysis } = structuredClone(debugFixture);
  return detectionResult({ ...analysis, ...overrides });
}
