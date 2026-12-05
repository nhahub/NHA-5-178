import { useState } from 'react';
import { PPE_CLASS_LABELS, PPE_STATUS_LABELS, formatConfidence } from '../format.js';
import { binaryStatus } from './binaryStatus.js';
import { CLASS_COLORS } from './DetectionView.jsx';

/*
 * AI Debug View: everything the pipeline saw and decided for one analysed image (or, later, one video
 * frame). It only displays the backend's `debug` object (see src/pipeline/debug_trace.py): detections,
 * association outcomes, rule checks and statuses come from the backend; nothing is decided here.
 * Props: src, name, width and height (the analysed image size; boxes are in these pixels), debug.
 */

const CLASSES = ['Person', 'Helmet', 'Vest', 'NoHelmet', 'NoVest'];
const NEGATIVE = new Set(['NoHelmet', 'NoVest']);
const KINDS = [['helmet', 'Helmet'], ['vest', 'Vest']];
const LINK_COLOR = { associated: '#facc15', ambiguous: '#a855f7' };

export const RULE_RESULTS = { incident: 'Incident reported', no_incident: 'No incident', not_evaluated: 'Rule not applied' };
export const RULE_REASONS = {
  status_not_missing: 'The status is not Missing, so the missing-PPE rule is not applied.',
  association_explanations_present: 'Association reported a problem for this PPE type (see the explanations), so the rule is not applied.',
  no_confident_negative_evidence: 'No associated negative detection reaches the rule confidence.',
  conflicting_positive_evidence: 'A positive detection at or above the rule confidence is also associated, so no incident.',
  missing_ppe_rule_met: 'Negative evidence at or above the rule confidence and no confident positive evidence: an incident is reported.',
  episode_already_reported: 'The rule is met, but this worker’s episode was already reported.',
};
const OUTCOMES = { associated: 'Associated', ambiguous: 'Ambiguous', unmatched: 'Unmatched', not_considered: 'Not considered' };

const isNum = (v) => typeof v === 'number' && Number.isFinite(v);
const validBox = (b) => Array.isArray(b) && b.length === 4 && b.every(isNum);
const pct = (v) => (isNum(v) ? `${Math.round(v * 100)}%` : '—');
const px = (v) => (isNum(v) ? v.toFixed(1) : '—');
const center = (b) => [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2];
const classLabel = (name) => PPE_CLASS_LABELS[name] || name || '—';
const assessmentClass = (status) => `dbg-ppe--${String(status || 'unknown').toLowerCase()}`;

/** Every box of the debug data (workers first), with its class as `kind`; malformed boxes are skipped. */
export function debugItems(debug) {
  const persons = (debug?.person_detections || []).filter((d) => validBox(d.box)).map((d) => ({ ...d, kind: 'Person', source: 'person' }));
  const ppe = (debug?.detections || []).filter((d) => validBox(d.box)).map((d) => ({ ...d, kind: d.class_name, source: 'ppe' }));
  return [...persons, ...ppe];
}

/** Worker–PPE lines: one per associated detection, and one per competing worker of an ambiguous detection. */
export function associationLinks(debug) {
  const boxes = new Map((debug?.people || []).filter((p) => validBox(p.box)).map((p) => [p.person_id, p.box]));
  const links = [];
  for (const d of debug?.detections || []) {
    if (d.stage !== 'accepted' || !validBox(d.box)) continue;
    const a = d.association || {};
    const targets = a.outcome === 'associated' ? [a.person_id] : a.outcome === 'ambiguous' ? (a.competitors || []) : [];
    for (const pid of targets) {
      if (boxes.has(pid)) links.push({ key: `${d.id}-W${pid}`, id: d.id, person_id: pid, type: a.outcome, box: d.box, personBox: boxes.get(pid) });
    }
  }
  return links;
}

export function isShown(item, filters) {
  return filters.classes[item.kind] !== false
    && (item.stage === 'rejected' ? filters.rejected : filters.accepted)
    && (item.source === 'person' ? filters.person : filters.ppe);
}

/** Detection ids (D…, R…, W…) that belong to one worker's analysis, for highlighting. */
function relatedIds(debug, pid) {
  const ids = new Set([`W${pid}`]);
  for (const d of debug?.detections || []) {
    const a = d.association || {};
    if (a.person_id === pid || (a.competitors || []).includes(pid)) ids.add(d.id);
  }
  const person = (debug?.people || []).find((p) => p.person_id === pid);
  for (const [kind] of KINDS) {
    const ppe = person?.ppe?.[kind];
    for (const e of ppe?.evidence || []) ids.add(`D${e.detection_id}`);
    for (const f of ppe?.findings || []) for (const id of f.detection_ids || []) ids.add(typeof id === 'number' ? `D${id}` : id);
  }
  return ids;
}

function boxLabel(item) {
  const name = item.kind === 'Person' ? 'Worker' : classLabel(item.class_name);
  return `${item.id} ${name} ${pct(item.confidence)}`;
}

function DebugOverlay({ width, height, items, links, regions, related, showLinks, showLabels }) {
  const font = Math.max(10, Math.round(Math.max(width, height) * 0.018));
  const pad = Math.round(font * 0.3);
  const dim = (id) => (related && !related.has(id) ? 0.25 : 1);
  return (
    <svg className="det-overlay" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none"
      role="img" aria-label={`${items.length} debug boxes, ${showLinks ? links.length : 0} association lines`}>
      {regions.map((r) => (
        <g key={r.key} className="dbg-region" data-kind={r.kind}>
          <rect x={r.box[0]} y={r.box[1]} width={r.box[2] - r.box[0]} height={r.box[3] - r.box[1]} fill="rgba(255,255,255,0.08)"
            stroke="#ffffff" strokeWidth={1.5} vectorEffect="non-scaling-stroke" strokeDasharray="3 3" />
          {showLabels && <text x={r.box[0] + pad} y={r.box[3] - pad} fontSize={font * 0.85} fill="#ffffff">{r.kind} region</text>}
        </g>
      ))}
      {items.map((b) => {
        const [x1, y1, x2, y2] = b.box;
        const color = CLASS_COLORS[b.kind] || '#111827';
        const rejected = b.stage === 'rejected';
        const label = boxLabel(b);
        const labelW = Math.round(label.length * font * 0.62) + pad * 2;
        const labelH = font + pad * 2;
        const ly = y1 - labelH >= 0 ? y1 - labelH : y1;
        const lx = Math.min(Math.max(0, x1), Math.max(0, width - labelW));
        return (
          <g key={b.id} className="det-box dbg-box" data-id={b.id} data-kind={b.kind} data-stage={b.stage} opacity={dim(b.id) * (rejected ? 0.8 : 1)}>
            <rect x={x1} y={y1} width={x2 - x1} height={y2 - y1} fill="none" stroke={color} strokeWidth={rejected ? 1.5 : 2.5}
              vectorEffect="non-scaling-stroke" strokeDasharray={rejected ? '2 3' : NEGATIVE.has(b.kind) ? '7 4' : undefined} />
            {showLabels && (
              <>
                <rect x={lx} y={ly} width={labelW} height={labelH} fill={rejected ? '#374151' : color} opacity={0.9} />
                <text x={lx + pad} y={ly + pad + font * 0.85} fontSize={font} fill="#fff" fontWeight="600">{label}</text>
              </>
            )}
          </g>
        );
      })}
      {showLinks && links.map((l) => {
        const [px1, py1] = center(l.personBox);
        const [dx, dy] = center(l.box);
        return (
          <g key={l.key} className="dbg-link" data-type={l.type} data-id={l.id} data-person={l.person_id} opacity={dim(l.id)}>
            <line x1={px1} y1={py1} x2={dx} y2={dy} stroke={LINK_COLOR[l.type]} strokeWidth={2} vectorEffect="non-scaling-stroke"
              strokeDasharray={l.type === 'ambiguous' ? '5 4' : undefined} />
            <circle cx={dx} cy={dy} r={Math.max(3, font * 0.3)} fill={LINK_COLOR[l.type]} />
          </g>
        );
      })}
    </svg>
  );
}

function Check({ label, checked, onChange, swatch, count }) {
  return (
    <label className="dbg-check">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {swatch}
      <span>{label}</span>
      {count !== undefined && <b>{count}</b>}
    </label>
  );
}

function Controls({ items, filters, setFilters }) {
  const count = (pred) => items.filter(pred).length;
  const set = (patch) => setFilters((f) => ({ ...f, ...patch }));
  return (
    <div className="dbg-controls">
      <fieldset aria-label="Classes">
        <legend>Classes</legend>
        {CLASSES.map((kind) => (
          <Check key={kind} label={classLabel(kind)} checked={filters.classes[kind] !== false} count={count((i) => i.kind === kind)}
            onChange={(v) => setFilters((f) => ({ ...f, classes: { ...f.classes, [kind]: v } }))}
            swatch={<span className={`det-swatch ${NEGATIVE.has(kind) ? 'det-swatch--dashed' : ''}`} style={{ borderColor: CLASS_COLORS[kind] }} />} />
        ))}
      </fieldset>
      <fieldset aria-label="Detection filters">
        <legend>Show</legend>
        <Check label="Accepted" checked={filters.accepted} count={count((i) => i.stage !== 'rejected')} onChange={(v) => set({ accepted: v })}
          swatch={<span className="det-swatch" style={{ borderColor: 'var(--ink-2)' }} />} />
        <Check label="Rejected (below threshold)" checked={filters.rejected} count={count((i) => i.stage === 'rejected')}
          onChange={(v) => set({ rejected: v })} swatch={<span className="det-swatch dbg-swatch--dotted" style={{ borderColor: 'var(--ink-2)' }} />} />
        <Check label="Person detector" checked={filters.person} count={count((i) => i.source === 'person')} onChange={(v) => set({ person: v })} />
        <Check label="PPE detector" checked={filters.ppe} count={count((i) => i.source === 'ppe')} onChange={(v) => set({ ppe: v })} />
        <Check label="Association lines" checked={filters.links} onChange={(v) => set({ links: v })}
          swatch={<span className="dbg-line" style={{ background: LINK_COLOR.associated }} />} />
        <Check label="Labels" checked={filters.labels} onChange={(v) => set({ labels: v })} />
      </fieldset>
    </div>
  );
}

function CaptureNotice({ debug }) {
  const notes = [];
  for (const [key, label] of [['ppe', 'PPE detector'], ['person', 'Person detector']]) {
    const info = debug?.raw_capture?.[key];
    if (!info) continue;
    if (info.available === false) notes.push(`${label}: rejected detections are not available. ${info.reason || ''}`);
    else if (info.accepted_match_production === false) {
      notes.push(`${label}: the raw candidates above the threshold do not match the production detections exactly, so the rejected list may be incomplete.`);
    }
  }
  if (!notes.length) return null;
  return <div className="dbg-notice" role="status">{notes.map((n) => <p key={n}>{n}</p>)}</div>;
}

/** PRESENT (green) / MISSING (red); estimates carry an ESTIMATED / LOW CONFIDENCE marker; no label when inconclusive. */
export function BinaryBadge({ result, compact = false }) {
  const estimated = result.basis === 'estimated';
  if (!result.label) {
    return <span className="dbg-bin dbg-bin--inconclusive" data-basis="inconclusive">{compact ? 'INCONCLUSIVE' : 'INCONCLUSIVE · no estimate'}</span>;
  }
  return (
    <span className={`dbg-bin dbg-bin--${result.label.toLowerCase()} ${estimated ? 'dbg-bin--estimated' : ''}`} data-basis={result.basis}>
      {result.label}
      {estimated && <span className="dbg-bin__est">{compact ? 'EST.' : 'ESTIMATED · LOW CONFIDENCE'}</span>}
    </span>
  );
}

function PersonList({ debug, people, selected, onSelect }) {
  if (!people.length) return <p className="muted">The person detector found no workers, so no association or rule was applied.</p>;
  return (
    <ul className="dbg-people" aria-label="Workers">
      <li>
        <button type="button" className="dbg-person" aria-pressed={selected === null} onClick={() => onSelect(null)}>
          <b>All workers</b>
        </button>
      </li>
      {people.map((p) => (
        <li key={p.person_id}>
          <button type="button" className="dbg-person" aria-pressed={selected === p.person_id} onClick={() => onSelect(p.person_id)}>
            <b>W{p.person_id} · Worker {p.person_id}</b>
            <span className="muted">person {formatConfidence(p.confidence)}</span>
            <span className="dbg-person__status">
              {KINDS.map(([kind, label]) => (
                <span key={kind} className="dbg-person__ppe" data-kind={kind}>{label}: <BinaryBadge result={binaryStatus(debug, p, kind)} compact /></span>
              ))}
              {p.outcome?.violation_reported && <span className="dbg-tag dbg-tag--violation">Violation reported</span>}
            </span>
          </button>
        </li>
      ))}
    </ul>
  );
}

function Evidence({ evidence, minConfidence }) {
  if (!evidence?.length) return <p className="muted dbg-small">No PPE detection of this type was associated with this worker.</p>;
  return (
    <div className="table-wrap">
      <table className="table table--compact dbg-table">
        <thead><tr><th>Detection</th><th>Class</th><th>Confidence</th><th>Overlap</th><th>Counts (≥ {isNum(minConfidence) ? minConfidence.toFixed(2) : '—'})</th></tr></thead>
        <tbody>
          {evidence.map((e) => (
            <tr key={e.detection_id}>
              <td data-label="Detection"><code>D{e.detection_id}</code></td><td data-label="Class">{classLabel(e.class_name)}</td>
              <td data-label="Confidence">{formatConfidence(e.confidence)}</td><td data-label="Region overlap">{pct(e.region_overlap)}</td>
              <td data-label="Counts as evidence">{e.passes_min_confidence ? 'Yes' : 'No'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function RuleCheck({ rule }) {
  if (!rule) return <p className="muted dbg-small">No rule record for this PPE type.</p>;
  return (
    <p className="dbg-small dbg-rule" data-result={rule.result}>
      <b>Missing-{rule.ppe_type} rule: {RULE_RESULTS[rule.result] || rule.result || '—'}.</b>{' '}
      {RULE_REASONS[rule.reason] || rule.reason || ''}
      {isNum(rule.min_confidence) && <span className="muted"> (rule confidence {rule.min_confidence.toFixed(2)})</span>}
    </p>
  );
}

function DisplayStatus({ result }) {
  const kindText = { pipeline: 'Confirmed by the pipeline (backend decision)', estimated: 'Estimated by the debug view — not a pipeline decision',
    inconclusive: 'Inconclusive — no defensible estimate' }[result.basis];
  const rows = [...result.used.map((e) => ['Used', e]), ...result.contradicting.map((e) => ['Contradicting', e]),
    ...result.shared.filter((e) => !result.contradicting.includes(e)).map((e) => ['Shared, not used', e])];
  return (
    <div className="dbg-display" aria-label="Display status">
      <p className="dbg-small"><b>{kindText}.</b> {result.explanation}</p>
      {rows.length > 0 && (
        <ul className="dbg-list dbg-small" aria-label="Display evidence">
          {rows.map(([role, e]) => (
            <li key={`${role}-${e.id}`} data-role={role}>
              {role}: <code>{e.id}</code> {classLabel(e.class_name)} {formatConfidence(e.confidence)}
              {e.association === 'associated' ? ` · associated (overlap ${pct(e.overlap)}${e.confident ? '' : ', below association confidence'})`
                : ` · ambiguous between workers ${(e.competitors || []).join(', ')}`}
            </li>
          ))}
        </ul>
      )}
      {result.basis === 'estimated' && (
        <p className="dbg-small dbg-display__note">Display only: the backend status stays <b>{result.backendStatus}</b>, the rules do not use
          this estimate and it never creates an incident.</p>
      )}
    </div>
  );
}

function PpeAssessment({ debug, person, kind, label, ppe, thresholds }) {
  if (!ppe) return null;
  const uncertain = ppe.status === 'UNKNOWN';
  const binary = binaryStatus(debug, person, kind);
  return (
    <section className={`dbg-ppe ${assessmentClass(ppe.status)}`} aria-label={`${label} assessment`}>
      <h4>{label}: <BinaryBadge result={binary} /></h4>
      <p className="dbg-small dbg-backend-status">Backend status: <b>{ppe.status || '—'}</b>
        {ppe.assessment && <span className="muted"> ({ppe.assessment})</span>}</p>
      <DisplayStatus result={binary} />
      <Evidence evidence={ppe.evidence} minConfidence={thresholds?.association_min_confidence} />
      {ppe.backend_explanations?.length > 0 && (
        <ul className="dbg-list dbg-small" aria-label={`${label} backend explanations`}>
          {ppe.backend_explanations.map((t) => <li key={t}>{t}</li>)}
        </ul>
      )}
      <RuleCheck rule={ppe.rule} />
      {ppe.findings?.length > 0 && (
        <div className="dbg-findings">
          <b className="dbg-small">{uncertain ? 'Why it is uncertain' : 'Observations'}</b>
          <ul className="dbg-list dbg-small" aria-label={`${label} findings`}>
            {ppe.findings.map((f) => (
              <li key={f.code} data-code={f.code}>{f.text}
                {f.detection_ids?.length > 0 && <span className="muted"> ({f.detection_ids.map((id) => (typeof id === 'number' ? `D${id}` : id)).join(', ')})</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
      {uncertain && !ppe.findings?.length && !ppe.backend_explanations?.length && (
        <p className="muted dbg-small">The pipeline gives no further reason for this result.</p>
      )}
    </section>
  );
}

function Outcome({ debug, person }) {
  const o = person.outcome || {};
  const estimates = KINDS.map(([kind, label]) => [label, binaryStatus(debug, person, kind)]).filter(([, r]) => r.basis === 'estimated');
  return (
    <div className={`dbg-outcome ${o.violation_reported ? 'dbg-outcome--violation' : ''}`} aria-label="Final result">
      {o.violation_reported ? (
        <p><b>Violation reported</b> (unverified, needs review):{' '}
          {(o.incidents || []).map((i) => `missing ${i.ppe_type} ${formatConfidence(i.confidence)} from ${(i.evidence_detection_ids || []).map((id) => `D${id}`).join(', ') || '—'}`).join('; ')}
        </p>
      ) : <p><b>No violation reported</b> for this worker.</p>}
      <p className="dbg-small">Backend statuses — Helmet: {PPE_STATUS_LABELS[o.helmet_status] || o.helmet_status || '—'} · Vest: {PPE_STATUS_LABELS[o.vest_status] || o.vest_status || '—'}.
        <span className="muted"> The pipeline has no overall “compliant” status; see the limitations.</span></p>
      {estimates.length > 0 && (
        <p className="dbg-small">{estimates.map(([label, r]) => `${label} ${r.label}`).join(' and ')} {estimates.length > 1 ? 'are estimates' : 'is an estimate'} shown
          for review only; incidents come only from the backend decision above.</p>
      )}
    </div>
  );
}

/** Raw → Threshold → Association → Rules → Final, for one worker, from the backend's records. */
function DecisionTrace({ debug, person }) {
  const pid = person.person_id;
  const ppe = debug.detections || [];
  const accepted = ppe.filter((d) => d.stage === 'accepted');
  const rejected = ppe.filter((d) => d.stage === 'rejected');
  const capture = debug.raw_capture?.ppe;
  const th = debug.thresholds || {};
  const near = rejected.filter((d) => (d.association?.region_overlaps || []).some((o) => o.person_id === pid));
  const mine = accepted.filter((d) => d.association?.person_id === pid && d.association?.outcome === 'associated');
  const contested = accepted.filter((d) => d.association?.outcome === 'ambiguous' && (d.association.competitors || []).includes(pid));
  const touching = accepted.filter((d) => d.association?.outcome === 'unmatched'
    && (d.association.region_overlaps || []).some((o) => o.person_id === pid));
  const ids = (list) => list.map((d) => d.id).join(', ');
  return (
    <ol className="dbg-trace" aria-label={`Decision trace for worker ${pid}`}>
      <li><b>Raw detection</b>
        <span>{capture?.available === false
          ? `${accepted.length} PPE detections; rejected candidates unavailable (${capture.reason || 'not captured'}).`
          : `${accepted.length + rejected.length} PPE candidates from ${debug.models?.ppe?.weights || 'the PPE detector'} at confidence ≥ ${capture?.candidate_floor ?? '—'}.`}
          {' '}Worker W{pid} from {debug.models?.person?.weights || 'the person detector'} at {formatConfidence(person.confidence)}.</span></li>
      <li><b>Threshold</b>
        <span>{accepted.length} accepted (confidence &gt; {th.ppe_detector_confidence ?? '—'}), {rejected.length} rejected.
          {near.length > 0 && ` Rejected candidates in this worker's regions: ${ids(near)}.`}</span></li>
      <li><b>Association</b>
        <span>{mine.length ? `Associated: ${mine.map((d) => `${d.id} ${classLabel(d.class_name)} ${pct(d.confidence)}`).join(', ')}.` : 'Nothing associated.'}
          {contested.length > 0 && ` Ambiguous (assigned to nobody): ${ids(contested)}.`}
          {touching.length > 0 && ` Overlapping but below the minimum overlap ${th.association_min_overlap ?? ''}: ${ids(touching)}.`}</span></li>
      <li><b>Rules</b>
        <span>{KINDS.map(([kind, label]) => {
          const r = person.ppe?.[kind]?.rule;
          return `${label}: ${r ? RULE_RESULTS[r.result] || r.result : 'no record'}`;
        }).join(' · ')}</span></li>
      <li><b>Final</b>
        <span>Helmet {PPE_STATUS_LABELS[person.outcome?.helmet_status] || '—'}, vest {PPE_STATUS_LABELS[person.outcome?.vest_status] || '—'};
          {person.outcome?.violation_reported ? ' violation reported.' : ' no violation reported.'}
          {' '}Display: {KINDS.map(([kind, label]) => {
            const r = binaryStatus(debug, person, kind);
            return `${label} ${r.label || 'INCONCLUSIVE'}${r.basis === 'estimated' ? ' (estimated)' : ''}`;
          }).join(', ')}.</span></li>
    </ol>
  );
}

function PersonDetail({ debug, person }) {
  return (
    <section className="dbg-detail" aria-label={`Worker ${person.person_id} details`}>
      <h3>Worker {person.person_id} <span className="muted">· W{person.person_id} · box {(person.box || []).map((v) => Math.round(v)).join(', ')}</span></h3>
      <DecisionTrace debug={debug} person={person} />
      {KINDS.map(([kind, label]) => (
        <PpeAssessment key={kind} debug={debug} person={person} kind={kind} label={label} ppe={person.ppe?.[kind]} thresholds={debug.thresholds} />
      ))}
      <Outcome debug={debug} person={person} />
    </section>
  );
}

function associationText(d) {
  const a = d.association || {};
  if (d.source === 'person') return d.stage === 'accepted' ? `Worker ${d.person_id}` : '—';
  const best = (a.region_overlaps || []).reduce((m, o) => (o.overlap > (m?.overlap ?? -1) ? o : m), null);
  if (a.outcome === 'associated') {
    const o = (a.region_overlaps || []).find((r) => r.person_id === a.person_id);
    return `Worker ${a.person_id}${o ? ` (overlap ${pct(o.overlap)})` : ''}${a.below_min_confidence ? ', below association confidence' : ''}`;
  }
  if (a.outcome === 'ambiguous') return `Ambiguous between workers ${(a.competitors || []).join(', ')}`;
  if (a.outcome === 'unmatched') return best ? `Unmatched (best overlap ${pct(best.overlap)} with worker ${best.person_id})` : 'Unmatched (no worker region)';
  if (a.outcome === 'not_considered') return best ? `Not considered (overlap ${pct(best.overlap)} with worker ${best.person_id})` : 'Not considered';
  return OUTCOMES[a.outcome] || '—';
}

export function DetectionTable({ items }) {
  if (!items.length) return <p className="muted">No detection matches the current filters.</p>;
  return (
    <div className="table-wrap">
      <table className="table table--compact dbg-table" aria-label="Raw detections">
        <thead>
          <tr><th>ID</th><th>Model</th><th>Class</th><th>Class ID</th><th>Confidence</th><th>x1</th><th>y1</th><th>x2</th><th>y2</th>
            <th>W×H</th><th>Stage</th><th>Reason / association</th></tr>
        </thead>
        <tbody>
          {items.map((d) => (
            <tr key={d.id} data-stage={d.stage} className={d.stage === 'rejected' ? 'dbg-row--rejected' : ''}>
              <td data-label="ID"><code>{d.id}</code></td>
              <td data-label="Model">{d.model || '—'}</td>
              <td data-label="Class"><span className="det-swatch dbg-inline-swatch" style={{ borderColor: CLASS_COLORS[d.kind] }} /> {classLabel(d.class_name)}</td>
              <td data-label="Class ID">{d.class_id ?? '—'}</td>
              <td data-label="Confidence">{isNum(d.confidence) ? `${(d.confidence * 100).toFixed(1)}%` : '—'}</td>
              {d.box.map((v, i) => <td key={i} data-label={['x1', 'y1', 'x2', 'y2'][i]}>{px(v)}</td>)}
              <td data-label="W×H">{px(d.width)}×{px(d.height)}</td>
              <td data-label="Stage">{d.stage === 'rejected' ? 'Rejected' : 'Accepted'}</td>
              <td data-label="Reason / association" className="dbg-reason">{d.stage === 'rejected' ? d.rejection_reason : associationText(d)}
                {d.stage === 'rejected' && d.source === 'ppe' && <span className="muted block">{associationText(d)}</span>}
                {d.used_as_rule_evidence && <span className="muted block">Used as rule evidence</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Unmatched({ debug }) {
  const ids = new Set(debug.unmatched_detection_ids || []);
  const list = (debug.detections || []).filter((d) => d.stage === 'accepted'
    && (ids.has(d.detection_id) || d.association?.outcome === 'ambiguous'));
  if (!list.length) return <p className="muted">Every accepted PPE detection was associated with a worker.</p>;
  return (
    <ul className="dbg-list" aria-label="Unassociated PPE">
      {list.map((d) => (
        <li key={d.id}><code>{d.id}</code> {classLabel(d.class_name)} {pct(d.confidence)} — {associationText(d)}</li>
      ))}
    </ul>
  );
}

function Settings({ debug }) {
  const th = debug.thresholds || {};
  const m = debug.models || {};
  const rows = [
    ['PPE detector', `${m.ppe?.weights || '—'} · image size ${m.ppe?.image_size ?? '—'} · confidence > ${th.ppe_detector_confidence ?? '—'}`],
    ['PPE classes', Object.entries(m.ppe?.classes || {}).map(([id, name]) => `${id} ${name}`).join(', ') || '—'],
    ['Person detector', `${m.person?.weights || '—'} · image size ${m.person?.image_size ?? '—'} · confidence > ${th.person_detector_confidence ?? '—'}`],
    ['Association', `confidence ≥ ${th.association_min_confidence ?? '—'} · region overlap ≥ ${th.association_min_overlap ?? '—'} · ambiguity margin ${th.association_ambiguity_margin ?? '—'}`],
    ['Regions', `helmet: ${th.regions?.helmet || '—'}; vest: ${th.regions?.vest || '—'}`],
    ['Incident rule', `negative evidence ≥ ${th.rules_min_confidence ?? '—'} and no positive evidence ≥ ${th.rules_min_confidence ?? '—'}`],
  ];
  return (
    <dl className="dbg-settings">
      {rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
    </dl>
  );
}

export const DEFAULT_FILTERS = {
  classes: Object.fromEntries(CLASSES.map((k) => [k, true])), accepted: true, rejected: true, person: true, ppe: true, links: true, labels: true,
};

export default function DebugView({ src, name, width, height, debug }) {
  const [filters, setFilters] = useState(DEFAULT_FILTERS);
  const [selected, setSelected] = useState(null);
  const [natural, setNatural] = useState(null);
  const people = debug?.people || [];
  const person = people.find((p) => p.person_id === selected) || null;
  const items = debugItems(debug);
  const shown = items.filter((i) => isShown(i, filters));
  const links = associationLinks(debug).filter((l) => filters.ppe && filters.accepted && filters.classes[
    (debug.detections || []).find((d) => d.id === l.id)?.class_name] !== false && (!person || l.person_id === person.person_id));
  const regions = person ? KINDS.map(([kind]) => ({ key: kind, kind, box: person.ppe?.[kind]?.region })).filter((r) => validBox(r.box)) : [];
  const related = person ? relatedIds(debug, person.person_id) : null;
  const mismatch = natural && width && (natural.w !== width || natural.h !== height);

  return (
    <div className="dbg" aria-label={`AI debug view of ${name}`}>
      <CaptureNotice debug={debug} />
      <div className="image-result__grid">
        <div className="det-view">
          <Controls items={items} filters={filters} setFilters={setFilters} />
          <figure className="det-figure">
            {src ? (
              <img src={src} alt={`${name} with debug boxes`}
                onLoad={(e) => setNatural({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })} />
            ) : <div className="det-figure__missing">Preview unavailable</div>}
            {width > 0 && height > 0 && (
              <DebugOverlay width={width} height={height} items={shown} links={filters.links ? links : []} regions={regions}
                related={related} showLinks={filters.links} showLabels={filters.labels} />
            )}
          </figure>
          {mismatch && (
            <p className="warn-text det-view__warn" role="status">
              The browser shows this image at {natural.w}×{natural.h} but the model analysed {width}×{height}; boxes may be misplaced.
            </p>
          )}
          <p className="field__hint">
            Solid boxes passed the detector threshold, dotted boxes were rejected. Labels: ID, class, confidence (D = accepted PPE,
            R = rejected PPE, W = worker, WR = rejected person). Yellow lines join a worker to its associated PPE; purple dashed lines
            mark ambiguous PPE that was assigned to nobody.
          </p>
        </div>
        <div className="image-result__side">
          <section aria-label="Workers">
            <h3>Workers <span className="muted">({people.length})</span></h3>
            <PersonList debug={debug} people={people} selected={person ? person.person_id : null} onSelect={setSelected} />
          </section>
          {person ? <PersonDetail debug={debug} person={person} /> : people.length > 0 && (
            <p className="muted">Select a worker to see its association, rule checks and the explanation of its result.</p>
          )}
          <section aria-label="Unassociated PPE">
            <h3>Unassociated PPE</h3>
            <Unmatched debug={debug} />
          </section>
        </div>
      </div>
      <section aria-label="Detection table">
        <h3>All detections <span className="muted">({shown.length} of {items.length} shown; filters apply)</span></h3>
        <DetectionTable items={shown} />
      </section>
      <details className="dbg-more">
        <summary>Models, thresholds and limitations</summary>
        <Settings debug={debug} />
        <ul className="dbg-list dbg-small" aria-label="Limitations">
          {(debug?.limitations || []).map((t) => <li key={t}>{t}</li>)}
        </ul>
      </details>
    </div>
  );
}
