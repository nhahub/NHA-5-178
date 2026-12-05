/*
 * Binary PRESENT / MISSING display layer of the AI Debug View. DISPLAY ONLY.
 *
 * The backend decides PRESENT / MISSING / UNKNOWN per worker and PPE type, and only its decisions feed the
 * incident rules. This module never changes those statuses, is never sent to the backend and cannot create
 * an incident. For an UNKNOWN status it derives an ESTIMATE from evidence already in the debug response:
 *
 *   Evidence used: detections the backend uniquely ASSOCIATED with this worker for this PPE type (they passed
 *   the detector threshold and the region-overlap check). Not used: rejected candidates, unmatched detections,
 *   and the absence of a detection (the model has explicit NoHelmet / NoVest classes, so "nothing seen" is
 *   not evidence of MISSING).
 *
 *   1. Confident evidence (>= association confidence) exists and all of it points one way -> that way.
 *      (UNKNOWN here comes from a blocker such as an ambiguous or extra low-confidence detection.)
 *   2. Otherwise, only weak evidence (below the association confidence) exists and all of it points one
 *      way -> that way.
 *   3. Evidence pointing both ways at the deciding level, a detection shared with another worker (ambiguous)
 *      pointing the other way, or no associated evidence -> INCONCLUSIVE (no label).
 *
 * Every estimate is labelled ESTIMATED / LOW CONFIDENCE.
 */

export const POLARITY = { Helmet: 'PRESENT', Vest: 'PRESENT', NoHelmet: 'MISSING', NoVest: 'MISSING' };
const KIND_OF = { Helmet: 'helmet', NoHelmet: 'helmet', Vest: 'vest', NoVest: 'vest' };
const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
const pct = (v) => `${(v * 100).toFixed(1)}%`;
const describe = (list) => list.map((e) => `${e.id} ${e.class_name} ${pct(e.confidence)}`).join(', ');

function ownEvidence(ppe) {
  return (ppe?.evidence || []).filter((e) => POLARITY[e.class_name] && isNum(e.confidence)).map((e) => ({
    id: `D${e.detection_id}`, class_name: e.class_name, confidence: e.confidence, overlap: e.region_overlap,
    polarity: POLARITY[e.class_name], confident: e.passes_min_confidence === true, association: 'associated',
  }));
}

/** Accepted detections of this PPE type that were ambiguous between this worker and another one. */
function sharedEvidence(debug, pid, kind) {
  return (debug?.detections || []).filter((d) => d.stage === 'accepted' && KIND_OF[d.class_name] === kind
    && d.association?.outcome === 'ambiguous' && (d.association.competitors || []).includes(pid) && isNum(d.confidence))
    .map((d) => ({ id: d.id, class_name: d.class_name, confidence: d.confidence, polarity: POLARITY[d.class_name],
      association: 'ambiguous', competitors: d.association.competitors }));
}

/**
 * { label: 'PRESENT' | 'MISSING' | null, basis: 'pipeline' | 'estimated' | 'inconclusive', tier, backendStatus,
 *   used: [evidence], contradicting: [evidence], shared: [evidence], explanation }
 */
export function binaryStatus(debug, person, kind) {
  const ppe = person?.ppe?.[kind];
  const backendStatus = ppe?.status ?? null;
  const minConf = debug?.thresholds?.association_min_confidence;
  const minText = isNum(minConf) ? minConf.toFixed(2) : 'the association confidence';
  const evidence = ownEvidence(ppe);
  const shared = sharedEvidence(debug, person?.person_id, kind);
  const result = (fields) => ({ label: null, tier: null, backendStatus, used: [], contradicting: [], shared, ...fields });
  const inconclusive = (explanation, contradicting = []) => result({ basis: 'inconclusive', contradicting, explanation });

  if (backendStatus === 'PRESENT' || backendStatus === 'MISSING') {
    const used = evidence.filter((e) => e.confident && e.polarity === backendStatus);
    return result({ label: backendStatus, basis: 'pipeline', used,
      explanation: `The pipeline decided ${backendStatus}${used.length ? ` from ${describe(used)}` : ''}.` });
  }
  if (backendStatus !== 'UNKNOWN') return inconclusive('The backend reported no status for this PPE type.');

  const confident = evidence.filter((e) => e.confident);
  const weak = evidence.filter((e) => !e.confident);
  const ways = (list) => new Set(list.map((e) => e.polarity)).size;
  let used;
  let tier;
  if (confident.length) {
    if (ways(confident) > 1) {
      return inconclusive(`Confident evidence points both ways (${describe(confident)}), so neither status can be estimated.`, confident);
    }
    used = confident;
    tier = 'confident';
  } else if (weak.length) {
    if (ways(weak) > 1) {
      return inconclusive(`The only evidence is below ${minText} and points both ways (${describe(weak)}).`, weak);
    }
    used = weak;
    tier = 'weak';
  } else {
    return inconclusive(`No ${kind} detection was associated with this worker. The absence of a detection is not evidence `
      + 'of a missing item (it may be hidden, too small or outside the region), so no estimate is made.'
      + (shared.length ? ` Shared detections (${describe(shared)}) cannot be attributed to this worker.` : ''));
  }
  const label = used[0].polarity;
  const opposingShared = shared.filter((e) => e.polarity !== label);
  if (opposingShared.length) {
    return inconclusive(`The associated evidence (${describe(used)}) points to ${label}, but ${describe(opposingShared)} `
      + 'is shared with another worker and points the other way.', opposingShared);
  }
  const contradicting = evidence.filter((e) => e.polarity !== label);
  const why = (ppe?.backend_explanations || []).join('; ');
  const explanation = tier === 'confident'
    ? `Associated evidence at or above ${minText} points to ${label} (${describe(used)}), but the backend withheld a decision`
      + `${why ? `: ${why}` : ''}.`
    : `Only detections below ${minText} support ${label} (${describe(used)}). The backend does not count them as evidence.`;
  return result({ label, basis: 'estimated', tier, used, contradicting,
    explanation: explanation + (contradicting.length ? ` Weaker contradicting detection(s): ${describe(contradicting)}.` : '') });
}
