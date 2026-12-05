import { useCallback, useState } from 'react';
import { API_BASE_URL, getHealth, getStats } from './api.js';
import { GaugeIcon, HardHatIcon, ImageIcon, ListIcon, RefreshIcon, UploadIcon } from './components/icons.jsx';
import { EmptyState } from './components/ui.jsx';
import { buildHash, useAsync, useHashRoute } from './hooks.js';
import ImageDetection, { EMPTY_IMAGE_SESSION } from './pages/ImageDetection.jsx';
import IncidentDetail from './pages/IncidentDetail.jsx';
import Incidents from './pages/Incidents.jsx';
import Overview from './pages/Overview.jsx';
import VideoJob from './pages/VideoJob.jsx';
import VideoUpload from './pages/VideoUpload.jsx';

function HealthIndicator({ health }) {
  let tone = 'pending';
  let text = 'Checking API…';
  let title = API_BASE_URL;
  if (health.status === 'error') {
    tone = 'down';
    text = 'API unreachable';
    title = health.error?.message;
  } else if (health.data) {
    const { status, database, models_loaded: models } = health.data;
    tone = status === 'healthy' ? 'up' : 'down';
    text = status === 'healthy' ? 'System online' : 'Degraded';
    title = `Models loaded: ${models ? 'yes' : 'no'} · Database: ${database ?? 'unknown'}${health.data.detail ? ` · ${health.data.detail}` : ''}`;
  }
  return (
    <span className={`health health--${tone}`} title={title} role="status">
      <span className="health__dot" />{text}
      {health.data?.database && <span className="health__db">DB {health.data.database}</span>}
    </span>
  );
}

function NavLink({ href, active, icon: Icon, children, count }) {
  return (
    <a href={href} className={`nav__link ${active ? 'nav__link--active' : ''}`} aria-current={active ? 'page' : undefined}>
      <Icon size={18} /> <span>{children}</span>
      {count > 0 && <span className="nav__count" title="Awaiting review">{count}</span>}
    </a>
  );
}

export default function App() {
  const route = useHashRoute();
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion((v) => v + 1), []);
  const stats = useAsync((signal) => getStats(signal), [version]);
  const health = useAsync((signal) => getHealth(signal), [version]);
  // Image detection results are kept here for the browser session, so leaving the page keeps them.
  const [imageSession, setImageSession] = useState(EMPTY_IMAGE_SESSION);

  const detailMatch = route.path.match(/^\/incidents\/(\d+)$/);
  const jobMatch = route.path.match(/^\/videos\/([0-9a-fA-F-]{36})$/);
  let page;
  if (route.path === '/') page = <Overview stats={stats} version={version} />;
  else if (route.path === '/incidents') page = <Incidents params={route.params} version={version} />;
  else if (detailMatch) page = <IncidentDetail key={detailMatch[1]} id={Number(detailMatch[1])} version={version} onReviewed={refresh} />;
  else if (route.path === '/images') page = <ImageDetection session={imageSession} setSession={setImageSession} version={version} onSaved={refresh} />;
  else if (route.path === '/videos') page = <VideoUpload version={version} />;
  else if (jobMatch) page = <VideoJob key={jobMatch[1]} id={jobMatch[1]} version={version} onChanged={refresh} />;
  else page = <div className="page"><EmptyState title="Page not found" action={<a className="btn btn--secondary" href="#/">Go to overview</a>} /></div>;

  const pending = stats.data?.byStatus.unverified_model_output ?? 0;
  return (
    <div className="app">
      <aside className="sidebar">
        <a className="brand" href="#/">
          <span className="brand__mark"><HardHatIcon size={22} /></span>
          <span className="brand__text"><b>Safety Monitor</b><small>PPE incident review</small></span>
        </a>
        <nav className="nav" aria-label="Main">
          <NavLink href="#/" active={route.path === '/'} icon={GaugeIcon}>Overview</NavLink>
          <NavLink href={buildHash('/incidents')} active={route.path.startsWith('/incidents')} icon={ListIcon} count={pending}>Incidents</NavLink>
          <NavLink href="#/images" active={route.path === '/images'} icon={ImageIcon}>Image detection</NavLink>
          <NavLink href="#/videos" active={route.path.startsWith('/videos')} icon={UploadIcon}>Upload video</NavLink>
        </nav>
        <div className="sidebar__foot">
          <p>Decision-support prototype. Model outputs are unverified until reviewed by a person.</p>
          <code title="VITE_API_BASE_URL">{API_BASE_URL}</code>
        </div>
      </aside>
      <div className="main">
        <header className="topbar">
          <HealthIndicator health={health} />
          <button type="button" className="btn btn--ghost btn--sm" onClick={refresh}
            disabled={stats.status === 'loading'} aria-label="Refresh data">
            <RefreshIcon size={16} className={stats.status === 'loading' ? 'spin' : ''} /> Refresh
          </button>
        </header>
        <main id="content">{page}</main>
      </div>
    </div>
  );
}
