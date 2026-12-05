import { REVIEW_STATUSES, listIncidents } from '../api.js';
import { AlertIcon, ClockIcon, ListIcon, ShieldIcon, XIcon } from '../components/icons.jsx';
import { Confidence, EmptyState, ErrorState, SourceLabel, StatusBadge, TypeLabel } from '../components/ui.jsx';
import { formatDateTime, statusLabel, typeLabel } from '../format.js';
import { buildHash, useAsync, useSources } from '../hooks.js';

const CARDS = [
  { key: 'total', label: 'Total incidents', icon: ListIcon, tone: 'neutral', hint: 'All stored incident candidates' },
  { key: 'unverified_model_output', label: 'Awaiting review', icon: ClockIcon, tone: 'warn', hint: 'Unverified model output' },
  { key: 'confirmed', label: 'Confirmed violations', icon: AlertIcon, tone: 'danger', hint: 'Confirmed by a reviewer' },
  { key: 'dismissed', label: 'Dismissed', icon: XIcon, tone: 'muted', hint: 'Rejected by a reviewer' },
];

function StatCard({ card, value, loading }) {
  const Icon = card.icon;
  const href = card.key === 'total' ? buildHash('/incidents') : buildHash('/incidents', { status: card.key });
  return (
    <a className={`stat-card stat-card--${card.tone}`} href={href}>
      <span className="stat-card__icon"><Icon size={20} /></span>
      <span className="stat-card__label">{card.label}</span>
      <span className="stat-card__value">{loading ? <span className="skeleton skeleton--number" /> : value}</span>
      <span className="stat-card__hint">{card.hint}</span>
    </a>
  );
}

function TypeBreakdown({ stats }) {
  const types = Object.entries(stats.byType);
  const max = Math.max(1, ...types.map(([, t]) => t.total));
  return (
    <div className="breakdown">
      {types.map(([type, counts]) => (
        <div className="breakdown__row" key={type}>
          <div className="breakdown__head">
            <TypeLabel type={type} />
            <a className="breakdown__total" href={buildHash('/incidents', { type })}>{counts.total}</a>
          </div>
          <div className="breakdown__bar" style={{ width: `${(counts.total / max) * 100}%` }}
            aria-label={`${typeLabel(type)}: ${counts.total} incidents`}>
            {REVIEW_STATUSES.map((status) => counts[status] > 0 && (
              <span key={status} className={`seg seg--${status}`} style={{ flexGrow: counts[status] }}
                title={`${statusLabel(status)}: ${counts[status]}`} />
            ))}
            {counts.total === 0 && <span className="seg seg--empty" />}
          </div>
          <div className="breakdown__legend">
            {REVIEW_STATUSES.map((status) => (
              <a key={status} href={buildHash('/incidents', { type, status })} className="legend-item">
                <span className={`dot dot--${status}`} />{statusLabel(status)} <b>{counts[status]}</b>
              </a>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}

function RecentIncidents({ version }) {
  const recent = useAsync((signal) => listIncidents({ page: 1, page_size: 5 }, signal), [version]);
  const sources = useSources(recent.data?.items);
  if (recent.status === 'error' && !recent.data) return <ErrorState error={recent.error} onRetry={recent.reload} />;
  if (!recent.data) return <div className="list-skeleton">{[0, 1, 2].map((i) => <span key={i} className="skeleton skeleton--row" />)}</div>;
  if (recent.data.items.length === 0) {
    return <EmptyState icon={ShieldIcon} title="No incidents recorded yet">Incidents appear here after images or videos are analysed with persistence enabled.</EmptyState>;
  }
  return (
    <ul className="recent">
      {recent.data.items.map((item) => (
        <li key={item.id}>
          <a href={buildHash(`/incidents/${item.id}`)} className="recent__item">
            <span className="recent__id">#{item.id}</span>
            <span className="recent__main">
              <TypeLabel type={item.incident_type} />
              <span className="recent__meta">{formatDateTime(item.detected_at)} · <SourceLabel source={sources[item.source_id]} /></span>
            </span>
            <Confidence value={item.confidence} />
            <StatusBadge status={item.review_status} />
          </a>
        </li>
      ))}
    </ul>
  );
}

export default function Overview({ stats, version }) {
  const loading = !stats.data;
  const open = stats.data?.byStatus.unverified_model_output ?? 0;
  return (
    <div className="page">
      <header className="page__header">
        <div>
          <h1>Overview</h1>
          <p className="page__subtitle">PPE incident candidates from the detection pipeline and their human review status.</p>
        </div>
        {stats.data && open > 0 && (
          <a className="btn btn--primary" href={buildHash('/incidents', { status: 'unverified_model_output' })}>
            <ClockIcon size={16} /> Review {open} pending
          </a>
        )}
      </header>

      {stats.status === 'error' && !stats.data ? (
        <ErrorState error={stats.error} onRetry={stats.reload} title="Could not load incident statistics" />
      ) : (
        <>
          {stats.status === 'error' && (
            <div className="inline-error" role="alert">Showing last loaded figures — refresh failed: {stats.error.message}</div>
          )}
          <section className="stat-grid" aria-label="Incident counts">
            {CARDS.map((card) => (
              <StatCard key={card.key} card={card} loading={loading}
                value={card.key === 'total' ? stats.data?.total : stats.data?.byStatus[card.key]} />
            ))}
          </section>

          <div className="overview-grid">
            <section className="panel">
              <header className="panel__header">
                <h2>Violations by type</h2>
                <span className="panel__meta">Split by review status</span>
              </header>
              {loading ? <div className="list-skeleton"><span className="skeleton skeleton--row" /><span className="skeleton skeleton--row" /></div>
                : stats.data.total === 0 ? <EmptyState icon={ShieldIcon} title="No incidents yet" />
                  : <TypeBreakdown stats={stats.data} />}
            </section>
            <section className="panel">
              <header className="panel__header">
                <h2>Latest incidents</h2>
                <a className="panel__link" href={buildHash('/incidents')}>View all</a>
              </header>
              <RecentIncidents version={version} />
            </section>
          </div>
          <p className="footnote">
            <ShieldIcon size={14} /> Incidents are produced by an experimental model and stay <b>unverified</b> until a person
            confirms or dismisses them.
          </p>
        </>
      )}
    </div>
  );
}
