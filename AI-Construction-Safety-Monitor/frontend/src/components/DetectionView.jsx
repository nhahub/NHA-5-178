import { useState } from 'react';
import { PPE_CLASS_LABELS } from '../format.js';

/** One colour per class; negative classes are also dashed, so colour is never the only cue. */
export const CLASS_COLORS = {
  Person: '#2563eb',
  Helmet: '#15803d',
  Vest: '#0f766e',
  NoHelmet: '#dc2626',
  NoVest: '#c2410c',
};
const NEGATIVE = new Set(['NoHelmet', 'NoVest']);
const CLASS_ORDER = ['Person', 'Helmet', 'Vest', 'NoHelmet', 'NoVest'];

const pct = (v) => `${Math.round(v * 100)}%`;

/** Person boxes (from the association records) and PPE detections, in image pixel coordinates. */
export function detectionBoxes(result) {
  const people = (result.people || []).map((p) => ({
    key: `person-${p.person_id}`, kind: 'Person', box: p.person_box, confidence: p.person_confidence,
    label: `Worker ${p.person_id} ${pct(p.person_confidence)}`,
  }));
  const ppe = (result.ppe_detections || []).map((d, i) => ({
    key: `ppe-${i + 1}`, kind: d.class_name, box: d.box, confidence: d.confidence,
    label: `${PPE_CLASS_LABELS[d.class_name] || d.class_name} ${pct(d.confidence)}`,
  }));
  return [...people, ...ppe];
}

function Overlay({ width, height, boxes }) {
  const font = Math.max(11, Math.round(Math.max(width, height) * 0.022));
  const pad = Math.round(font * 0.3);
  return (
    <svg className="det-overlay" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none"
      role="img" aria-label={`${boxes.length} detection boxes`}>
      {boxes.map((b) => {
        const [x1, y1, x2, y2] = b.box;
        const color = CLASS_COLORS[b.kind] || '#111827';
        const labelW = Math.round(b.label.length * font * 0.64) + pad * 2;
        const labelH = font + pad * 2;
        const above = y1 - labelH >= 0;
        const ly = above ? y1 - labelH : y1;
        const lx = Math.min(Math.max(0, x1), Math.max(0, width - labelW));
        return (
          <g key={b.key} data-kind={b.kind} className="det-box">
            <rect x={x1} y={y1} width={x2 - x1} height={y2 - y1} fill="none" stroke={color}
              strokeWidth={2.5} vectorEffect="non-scaling-stroke" strokeDasharray={NEGATIVE.has(b.kind) ? '7 4' : undefined} />
            <rect x={lx} y={ly} width={labelW} height={labelH} fill={color} opacity={0.92} />
            <text x={lx + pad} y={ly + pad + font * 0.85} fontSize={font} fill="#fff" fontWeight="600">{b.label}</text>
          </g>
        );
      })}
    </svg>
  );
}

export function DetectionLegend({ boxes }) {
  const counts = Object.fromEntries(CLASS_ORDER.map((k) => [k, 0]));
  for (const b of boxes) counts[b.kind] = (counts[b.kind] || 0) + 1;
  return (
    <ul className="det-legend" aria-label="Detections by class">
      {CLASS_ORDER.map((kind) => (
        <li key={kind} className={counts[kind] ? '' : 'det-legend__none'}>
          <span className={`det-swatch ${NEGATIVE.has(kind) ? 'det-swatch--dashed' : ''}`} style={{ borderColor: CLASS_COLORS[kind] }} />
          {PPE_CLASS_LABELS[kind]} <b>{counts[kind]}</b>
        </li>
      ))}
    </ul>
  );
}

/**
 * The uploaded image with an Original / Detection result switch. Boxes are drawn in the API's
 * decoded-image coordinates; a size mismatch with the displayed image (e.g. EXIF rotation) is reported.
 */
export default function DetectionView({ src, name, result }) {
  const [view, setView] = useState('result');
  const [natural, setNatural] = useState(null);
  const boxes = detectionBoxes(result);
  const { width, height } = result.image || {};
  const mismatch = natural && width && (natural.w !== width || natural.h !== height);
  return (
    <div className="det-view">
      <div className="det-view__bar">
        <div className="segmented" role="group" aria-label={`View of ${name}`}>
          <button type="button" aria-pressed={view === 'original'} onClick={() => setView('original')}>Original image</button>
          <button type="button" aria-pressed={view === 'result'} onClick={() => setView('result')}>Detection result</button>
        </div>
        {view === 'result' && <DetectionLegend boxes={boxes} />}
      </div>
      <figure className="det-figure">
        {src ? (
          <img src={src} alt={view === 'result' ? `${name} with detection boxes` : name}
            onLoad={(e) => setNatural({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })} />
        ) : <div className="det-figure__missing">Preview unavailable</div>}
        {view === 'result' && width > 0 && height > 0 && <Overlay width={width} height={height} boxes={boxes} />}
      </figure>
      {mismatch && view === 'result' && (
        <p className="warn-text det-view__warn" role="status">
          The browser shows this image at {natural.w}×{natural.h} but the model analysed {width}×{height}; boxes may be misplaced.
        </p>
      )}
    </div>
  );
}
