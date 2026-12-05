import { describe, expect, it } from 'vitest';
import { debugResult } from '../test/fakeApi.js';
import { binaryStatus } from './binaryStatus.js';

/** A debug object with one worker whose `kind` record has the given backend status, evidence and explanations. */
function scenario({ status = 'UNKNOWN', evidence = [], explanations = [], shared = [], kind = 'helmet' } = {}) {
  const ev = evidence.map(([id, class_name, confidence]) => ({ detection_id: id, class_name, confidence, region_overlap: 0.9,
    passes_min_confidence: confidence >= 0.5 }));
  const detections = [
    ...ev.map((e) => ({ id: `D${e.detection_id}`, detection_id: e.detection_id, stage: 'accepted', class_name: e.class_name,
      confidence: e.confidence, association: { outcome: 'associated', person_id: 1 } })),
    ...shared.map(([id, class_name, confidence]) => ({ id: `D${id}`, detection_id: id, stage: 'accepted', class_name, confidence,
      association: { outcome: 'ambiguous', competitors: [1, 2] } })),
  ];
  const person = { person_id: 1, ppe: { [kind]: { status, evidence: ev, backend_explanations: explanations } } };
  return { debug: { thresholds: { association_min_confidence: 0.5 }, detections, people: [person] }, person };
}
const estimate = (opts) => { const { debug, person } = scenario(opts); return binaryStatus(debug, person, opts?.kind || 'helmet'); };

describe('binary display: backend decisions are shown as they are', () => {
  it('backend PRESENT is displayed PRESENT, confirmed by the pipeline', () => {
    const r = estimate({ status: 'PRESENT', evidence: [[1, 'Helmet', 0.9]] });
    expect([r.label, r.basis, r.backendStatus]).toEqual(['PRESENT', 'pipeline', 'PRESENT']);
    expect(r.used.map((e) => e.id)).toEqual(['D1']);
  });

  it('backend MISSING is displayed MISSING, confirmed by the pipeline', () => {
    const r = estimate({ status: 'MISSING', kind: 'vest', evidence: [[4, 'NoVest', 0.8]] });
    expect([r.label, r.basis, r.backendStatus]).toEqual(['MISSING', 'pipeline', 'MISSING']);
    expect(r.explanation).toBe('The pipeline decided MISSING from D4 NoVest 80.0%.');
  });
});

describe('binary display: estimates for UNKNOWN with defensible evidence', () => {
  it('confident one-way evidence blocked by an extra weak detection -> ESTIMATED', () => {
    const r = estimate({ evidence: [[1, 'Helmet', 0.9], [2, 'NoHelmet', 0.3]],
      explanations: ['Detection 2 is below the confidence threshold'] });
    expect([r.label, r.basis, r.tier, r.backendStatus]).toEqual(['PRESENT', 'estimated', 'confident', 'UNKNOWN']);
    expect(r.used.map((e) => e.id)).toEqual(['D1']);
    expect(r.contradicting.map((e) => e.id)).toEqual(['D2']);
    expect(r.explanation).toContain('the backend withheld a decision: Detection 2 is below the confidence threshold');
    expect(r.explanation).toContain('Weaker contradicting detection(s): D2 NoHelmet 30.0%');
  });

  it('only weak one-way evidence -> ESTIMATED from weak evidence', () => {
    const r = estimate({ kind: 'vest', evidence: [[5, 'NoVest', 0.4]], explanations: ['Detection 5 is below the confidence threshold'] });
    expect([r.label, r.basis, r.tier]).toEqual(['MISSING', 'estimated', 'weak']);
    expect(r.explanation).toBe('Only detections below 0.50 support MISSING (D5 NoVest 40.0%). The backend does not count them as evidence.');
  });

  it('a shared (ambiguous) detection pointing the same way does not block the estimate', () => {
    const r = estimate({ evidence: [[1, 'Helmet', 0.4]], shared: [[3, 'Helmet', 0.7]] });
    expect([r.label, r.basis]).toEqual(['PRESENT', 'estimated']);
    expect(r.shared.map((e) => e.id)).toEqual(['D3']);
  });
});

describe('binary display: no fabricated certainty', () => {
  it('no associated evidence -> INCONCLUSIVE (absence of a detection is not evidence)', () => {
    const r = estimate({ explanations: ['No sufficiently confident associated evidence'] });
    expect([r.label, r.basis, r.backendStatus]).toEqual([null, 'inconclusive', 'UNKNOWN']);
    expect(r.explanation).toContain('absence of a detection is not evidence');
  });

  it('confident evidence pointing both ways -> INCONCLUSIVE', () => {
    const r = estimate({ evidence: [[1, 'Helmet', 0.8], [2, 'NoHelmet', 0.7]], explanations: ['Conflicting positive and negative PPE evidence'] });
    expect([r.label, r.basis]).toEqual([null, 'inconclusive']);
    expect(r.contradicting.map((e) => e.id)).toEqual(['D1', 'D2']);
  });

  it('weak evidence pointing both ways -> INCONCLUSIVE', () => {
    const r = estimate({ evidence: [[1, 'Helmet', 0.3], [2, 'NoHelmet', 0.4]] });
    expect([r.label, r.basis]).toEqual([null, 'inconclusive']);
  });

  it('a shared detection pointing the other way -> INCONCLUSIVE', () => {
    const r = estimate({ evidence: [[1, 'Helmet', 0.9]], shared: [[3, 'NoHelmet', 0.8]], explanations: ['Detection 3 has ambiguous person association'] });
    expect([r.label, r.basis]).toEqual([null, 'inconclusive']);
    expect(r.contradicting.map((e) => e.id)).toEqual(['D3']);
  });

  it('only rejected or unmatched detections nearby -> INCONCLUSIVE (they are never used)', () => {
    const { debug, person } = scenario();
    debug.detections.push({ id: 'R1', stage: 'rejected', class_name: 'NoHelmet', confidence: 0.2, association: { outcome: 'not_considered' } },
      { id: 'D9', stage: 'accepted', class_name: 'NoHelmet', confidence: 0.9, association: { outcome: 'unmatched' } });
    expect(binaryStatus(debug, person, 'helmet').basis).toBe('inconclusive');
  });

  it('a missing record or an unexpected status is never turned into PRESENT or MISSING', () => {
    expect(binaryStatus({}, { person_id: 1, ppe: {} }, 'helmet').label).toBeNull();
    expect(estimate({ status: 'SOMETHING' }).label).toBeNull();
  });
});

describe('binary display: side effects', () => {
  it('never changes the backend data it reads (statuses, evidence, incidents)', () => {
    const result = debugResult();
    const before = JSON.stringify(result);
    for (const p of result.debug.people) for (const kind of ['helmet', 'vest']) binaryStatus(result.debug, p, kind);
    expect(JSON.stringify(result)).toBe(before);
  });

  it('the fixture worker estimated MISSING has no incident: estimates never create one', () => {
    const result = debugResult();
    const w3 = result.debug.people.find((p) => p.person_id === 3);
    const vest = binaryStatus(result.debug, w3, 'vest');
    expect([vest.label, vest.basis, vest.backendStatus]).toEqual(['MISSING', 'estimated', 'UNKNOWN']);
    expect(w3.outcome.violation_reported).toBe(false);
    expect(result.incidents.filter((i) => i.person_id === 3)).toEqual([]);
    expect(result.people.find((p) => p.person_id === 3).vest_status).toBe('UNKNOWN');
  });
});
