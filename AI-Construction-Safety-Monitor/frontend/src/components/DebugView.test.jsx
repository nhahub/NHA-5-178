import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { debugResult } from '../test/fakeApi.js';
import DebugView, { associationLinks, debugItems } from './DebugView.jsx';

afterEach(cleanup);

const fixture = () => debugResult().debug;
const renderView = (debug = fixture(), props = {}) => render(
  <DebugView src="blob:img" name="crew.jpg" width={640} height={240} debug={debug} {...props} />);
const overlay = () => screen.getByRole('img', { name: /debug boxes,/ });
const boxIds = () => [...overlay().querySelectorAll('.dbg-box')].map((g) => g.dataset.id);
const check = (name) => screen.getByRole('checkbox', { name: new RegExp(`^${name}`) });
const workers = () => within(screen.getByRole('list', { name: 'Workers' }));

describe('AI debug view: boxes', () => {
  it('draws every accepted and rejected detection from the backend, in image coordinates', () => {
    renderView();
    expect(overlay().getAttribute('viewBox')).toBe('0 0 640 240');
    expect(boxIds()).toEqual(['W1', 'W2', 'W3', 'WR1', 'D1', 'D2', 'D3', 'D4', 'D5', 'D6', 'R1']);
    const d1 = overlay().querySelector('[data-id="D1"] rect');
    expect([d1.getAttribute('x'), d1.getAttribute('y'), d1.getAttribute('width'), d1.getAttribute('height')]).toEqual(['20', '10', '40', '40']);
    const labels = [...overlay().querySelectorAll('.dbg-box text')].map((t) => t.textContent);
    expect(labels).toContain('D1 No helmet 90%');
    expect(labels).toContain('R1 No helmet 18%');
    expect(labels).toContain('WR1 Worker 12%');
    // rejected boxes are dotted, accepted negative classes dashed
    expect(overlay().querySelector('[data-id="R1"] rect').getAttribute('stroke-dasharray')).toBe('2 3');
    expect(overlay().querySelector('[data-id="D1"] rect').getAttribute('stroke-dasharray')).toBe('7 4');
    expect(overlay().querySelector('[data-id="D2"] rect').getAttribute('stroke-dasharray')).toBeNull();
  });

  it('filters by class, accepted/rejected and detector, and the table follows the filters', () => {
    renderView();
    fireEvent.click(check('Rejected'));
    expect(boxIds()).not.toContain('R1');
    expect(boxIds()).not.toContain('WR1');
    fireEvent.click(check('Rejected'));
    fireEvent.click(check('Accepted'));
    expect(boxIds()).toEqual(['WR1', 'R1']);
    fireEvent.click(check('Accepted'));
    fireEvent.click(check('Person detector'));
    expect(boxIds().some((id) => id.startsWith('W'))).toBe(false);
    fireEvent.click(check('Person detector'));
    fireEvent.click(check('No helmet'));
    expect(boxIds()).not.toContain('D1');
    expect(boxIds()).not.toContain('R1');
    const table = within(screen.getByRole('table', { name: 'Raw detections' }));
    expect(table.queryByText('D1')).toBeNull();
    expect(table.getByText('D2')).toBeTruthy();
    fireEvent.click(check('PPE detector'));
    expect(boxIds()).toEqual(['W1', 'W2', 'W3', 'WR1']);
    expect(overlay().querySelectorAll('.dbg-link')).toHaveLength(0);
  });

  it('joins workers to their associated PPE with lines and hides them on request', () => {
    renderView();
    const links = [...overlay().querySelectorAll('.dbg-link')].map((g) => `${g.dataset.person}-${g.dataset.id}-${g.dataset.type}`);
    expect(links).toEqual(['1-D1-associated', '1-D2-associated', '2-D3-associated', '2-D4-associated', '3-D5-associated']);
    const line = overlay().querySelector('[data-id="D1"].dbg-link line');
    // from the centre of worker 1 (50, 100) to the centre of D1 (40, 30)
    expect(['x1', 'y1', 'x2', 'y2'].map((a) => line.getAttribute(a))).toEqual(['50', '100', '40', '30']);
    fireEvent.click(check('Association lines'));
    expect(overlay().querySelectorAll('.dbg-link')).toHaveLength(0);
  });

  it('draws ambiguous associations to every competing worker', () => {
    const debug = fixture();
    const d6 = debug.detections.find((d) => d.id === 'D6');
    d6.association = { outcome: 'ambiguous', competitors: [1, 2], region_overlaps: [] };
    const links = associationLinks(debug).filter((l) => l.id === 'D6');
    expect(links.map((l) => [l.person_id, l.type])).toEqual([[1, 'ambiguous'], [2, 'ambiguous']]);
  });
});

describe('AI debug view: workers, rules and explanations', () => {
  it('lists workers with binary PRESENT / MISSING labels, estimates marked, and never a derived "compliant" label', () => {
    renderView();
    const items = workers().getAllByRole('button');
    expect(items.map((b) => b.textContent)).toEqual([
      'All workers',
      'W1 · Worker 1person 90.0%Helmet: MISSINGVest: PRESENTViolation reported',
      'W2 · Worker 2person 88.0%Helmet: PRESENTVest: MISSINGViolation reported',
      'W3 · Worker 3person 80.0%Helmet: INCONCLUSIVEVest: MISSINGEST.',
    ]);
    const badge = (worker, kind) => items[worker].querySelector(`[data-kind="${kind}"] .dbg-bin`);
    expect(badge(1, 'helmet').className).toContain('dbg-bin--missing');
    expect(badge(1, 'vest').className).toContain('dbg-bin--present');
    expect(badge(1, 'helmet').dataset.basis).toBe('pipeline');
    expect(badge(3, 'vest').dataset.basis).toBe('estimated');
    expect(badge(3, 'vest').className).toContain('dbg-bin--estimated');
    expect(badge(3, 'helmet').dataset.basis).toBe('inconclusive');
    expect(screen.queryByText(/^Compliant/)).toBeNull();
  });

  it('explains a violation: evidence, rule checks and the decision trace', () => {
    renderView();
    fireEvent.click(workers().getByRole('button', { name: /Worker 1/ }));
    const detail = within(screen.getByRole('region', { name: 'Worker 1 details' }));
    const helmet = within(detail.getByRole('region', { name: 'Helmet assessment' }));
    expect(helmet.getByRole('heading').textContent).toBe('Helmet: MISSING');
    expect(helmet.getByText(/Confirmed by the pipeline/)).toBeTruthy();
    expect(helmet.getByText('Backend status:', { exact: false }).textContent).toBe('Backend status: MISSING (Missing)');
    expect(within(detail.getByRole('region', { name: 'Vest assessment' })).getByRole('heading').textContent).toBe('Vest: PRESENT');
    expect(within(helmet.getByRole('table')).getByText('D1')).toBeTruthy();
    expect(helmet.getByRole('list', { name: 'Display evidence' }).textContent).toContain('Used: D1 No helmet 90.0%');
    expect(helmet.getByText('Missing-helmet rule: Incident reported.')).toBeTruthy();
    const vest = within(detail.getByRole('region', { name: 'Vest assessment' }));
    expect(vest.getByText('Missing-vest rule: Rule not applied.')).toBeTruthy();
    expect(vest.getByText(/status is not Missing/)).toBeTruthy();
    const trace = within(detail.getByRole('list', { name: 'Decision trace for worker 1' }));
    expect(trace.getAllByRole('listitem').map((li) => li.querySelector('b').textContent))
      .toEqual(['Raw detection', 'Threshold', 'Association', 'Rules', 'Final']);
    expect(trace.getByText(/7 PPE candidates from best.pt/)).toBeTruthy();
    expect(trace.getByText(/6 accepted .*1 rejected/)).toBeTruthy();
    expect(trace.getByText(/Associated: D1 No helmet 90%, D2 Vest 85%/)).toBeTruthy();
    expect(detail.getByLabelText('Final result').textContent).toContain('Violation reported');
    expect(detail.getByLabelText('Final result').textContent).toContain('missing helmet 90.0% from D1');
    // other workers' boxes are dimmed, worker 1's are not; only worker 1's lines remain
    expect(overlay().querySelector('[data-id="D3"]').getAttribute('opacity')).toBe('0.25');
    expect(overlay().querySelector('[data-id="D1"]').getAttribute('opacity')).toBe('1');
    expect([...overlay().querySelectorAll('.dbg-link')].map((g) => g.dataset.id)).toEqual(['D1', 'D2']);
    expect([...overlay().querySelectorAll('.dbg-region')].map((g) => g.dataset.kind)).toEqual(['helmet', 'vest']);
  });

  it('explains an Uncertain result only with the backend findings', () => {
    renderView();
    fireEvent.click(workers().getByRole('button', { name: /Worker 3/ }));
    const detail = within(screen.getByRole('region', { name: 'Worker 3 details' }));
    const helmet = within(detail.getByRole('region', { name: 'Helmet assessment' }));
    expect(helmet.getByRole('heading').textContent).toBe('Helmet: INCONCLUSIVE · no estimate');
    expect(helmet.getByText('Backend status:', { exact: false }).textContent).toBe('Backend status: UNKNOWN (Uncertain)');
    expect(helmet.getByText(/absence of a detection is not evidence/)).toBeTruthy();
    expect(helmet.getByText('Why it is uncertain')).toBeTruthy();
    const findings = helmet.getByRole('list', { name: 'Helmet findings' });
    expect(findings.querySelector('li').dataset.code).toBe('candidates_below_detector_threshold');
    expect(findings.textContent).toContain('(R1)');
    const vest = within(detail.getByRole('region', { name: 'Vest assessment' }));
    expect(vest.getByRole('cell', { name: 'No' })).toBeTruthy();
    expect(vest.getByRole('columnheader', { name: 'Counts (≥ 0.50)' })).toBeTruthy();
    expect(vest.getByRole('list', { name: 'Vest findings' }).querySelector('li').dataset.code).toBe('associated_below_min_confidence');
    expect(detail.getByLabelText('Final result').textContent).toContain('No violation reported');
    // the rejected candidate in worker 3's helmet region stays visible when worker 3 is selected
    expect(overlay().querySelector('[data-id="R1"]').getAttribute('opacity')).toBe('0.8');
  });

  it('lists unassociated PPE and the rejection reason in the table', () => {
    renderView();
    const unmatched = within(screen.getByRole('list', { name: 'Unassociated PPE' }));
    expect(unmatched.getByText('D6')).toBeTruthy();
    expect(unmatched.getByText(/Unmatched \(no worker region\)/)).toBeTruthy();
    const row = [...screen.getByRole('table', { name: 'Raw detections' }).querySelectorAll('tr[data-stage="rejected"]')]
      .find((r) => r.querySelector('code')?.textContent === 'R1');
    expect(row.textContent).toContain('R1');
    expect(row.textContent).toContain('18.0%');
    expect(row.textContent).toContain('not above the PPE detector threshold 0.25');
    expect(row.textContent).toContain('Not considered');
  });
});

describe('AI debug view: robustness', () => {
  it('reports unavailable raw capture and tolerates missing optional fields', () => {
    const debug = fixture();
    debug.raw_capture.ppe = { available: false, model: 'best.pt', reason: 'No raw prediction was captured for this call.' };
    debug.detections = debug.detections.filter((d) => d.stage === 'accepted');
    delete debug.limitations;
    delete debug.thresholds;
    debug.detections[1].box = null; // malformed box is skipped, not drawn
    debug.people[2].ppe.vest = undefined;
    renderView(debug);
    expect(screen.getByRole('status').textContent).toContain('rejected detections are not available');
    expect(boxIds()).not.toContain('D2');
    fireEvent.click(workers().getByRole('button', { name: /Worker 3/ }));
    expect(screen.getByRole('region', { name: 'Worker 3 details' })).toBeTruthy();
    expect(screen.queryByRole('region', { name: 'Vest assessment' })).toBeNull();
  });

  it('renders an image without workers or detections', () => {
    renderView({ detections: [], person_detections: [], people: [], unmatched_detection_ids: [] });
    expect(screen.getByText(/found no workers/)).toBeTruthy();
    expect(screen.getByText('No detection matches the current filters.')).toBeTruthy();
    expect(debugItems({})).toEqual([]);
  });
});

describe('AI debug view: binary PRESENT / MISSING display', () => {
  it('shows an estimated MISSING with its marker, evidence and the unchanged backend status, and never a violation', () => {
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);
    const debug = fixture();
    const before = JSON.stringify(debug);
    renderView(debug);
    fireEvent.click(workers().getByRole('button', { name: /Worker 3/ }));
    const detail = within(screen.getByRole('region', { name: 'Worker 3 details' }));
    const vest = within(detail.getByRole('region', { name: 'Vest assessment' }));
    expect(vest.getByRole('heading').textContent).toBe('Vest: MISSINGESTIMATED · LOW CONFIDENCE');
    expect(vest.getByRole('heading').querySelector('.dbg-bin').className).toContain('dbg-bin--missing');
    expect(vest.getByText('Backend status:', { exact: false }).textContent).toBe('Backend status: UNKNOWN (Uncertain)');
    expect(vest.getByText(/Estimated by the debug view — not a pipeline decision/)).toBeTruthy();
    expect(vest.getByRole('list', { name: 'Display evidence' }).textContent)
      .toBe('Used: D5 No vest 40.0% · associated (overlap 100%, below association confidence)');
    expect(vest.getByText(/never creates an incident/)).toBeTruthy();
    const final = detail.getByLabelText('Final result').textContent;
    expect(final).toContain('No violation reported');
    expect(final).toContain('Backend statuses — Helmet: Unknown · Vest: Unknown');
    expect(final).toContain('Vest MISSING is an estimate shown for review only');
    expect(detail.getByRole('list', { name: 'Decision trace for worker 3' }).textContent)
      .toContain('Display: Helmet INCONCLUSIVE, Vest MISSING (estimated).');
    expect(fetch).not.toHaveBeenCalled(); // the display layer sends nothing anywhere
    expect(JSON.stringify(debug)).toBe(before);
    vi.unstubAllGlobals();
  });

  it('shows pipeline decisions without an estimate marker', () => {
    renderView();
    fireEvent.click(workers().getByRole('button', { name: /Worker 2/ }));
    const detail = within(screen.getByRole('region', { name: 'Worker 2 details' }));
    expect(detail.queryByText(/ESTIMATED/)).toBeNull();
    expect(within(detail.getByRole('region', { name: 'Helmet assessment' })).getByRole('heading').textContent).toBe('Helmet: PRESENT');
    expect(within(detail.getByRole('region', { name: 'Vest assessment' })).getByRole('heading').textContent).toBe('Vest: MISSING');
  });
});
