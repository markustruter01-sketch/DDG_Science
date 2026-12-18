import { type ReactNode } from 'react';
import { Activity, Boxes, Flame, Network } from 'lucide-react';
import { Link, useLocation } from 'wouter';

export function AppShell({ children }: { children: ReactNode }) {
  const [location] = useLocation();
  const activePage = location === '/sources' ? 'sources' : 'overview';
  return (
    <div className="app-shell">
      <aside className="sidebar" aria-label="Main navigation">
        <Link href="/" className="brand" data-testid="link-brand">
          <span className="brand-mark"><Flame size={19} strokeWidth={2.4} /></span>
          <span><span className="brand-name">spark</span><span className="brand-sub">DATA WORKSPACE</span></span>
        </Link>
        <div className="workspace-tag">Workspace</div>
        <nav>
          <Link href="/" className={`nav-link ${activePage === 'overview' ? 'active' : ''}`} data-testid="link-overview" aria-current={activePage === 'overview' ? 'page' : undefined}>
            <Activity /><span>Overview</span>
          </Link>
          <Link href="/sources" className={`nav-link ${activePage === 'sources' ? 'active' : ''}`} data-testid="link-sources" aria-current={activePage === 'sources' ? 'page' : undefined}>
            <Boxes /><span>Sources</span>
          </Link>
        </nav>
        <div className="sidebar-foot">
          <div className="demo-card">
            <div className="demo-eyebrow"><span className="demo-dot" /> Sample workspace</div>
            <p>Everything here is illustrative. No live data feeds are connected.</p>
          </div>
        </div>
      </aside>
      <div className="mobile-nav">
        <Link href="/" className="mobile-brand" data-testid="link-brand-mobile"><span className="brand-mark"><Flame size={17} /></span>spark</Link>
        <Link href="/" className={`nav-link ${activePage === 'overview' ? 'active' : ''}`} aria-label="Overview" data-testid="link-overview-mobile"><Activity /></Link>
        <Link href="/sources" className={`nav-link ${activePage === 'sources' ? 'active' : ''}`} aria-label="Sources" data-testid="link-sources-mobile"><Network /></Link>
      </div>
      <main className="main">
        <div className="topline">
          <div className="crumb">Workspace <span aria-hidden="true">/</span> <strong>{activePage === 'sources' ? 'Sources' : 'Overview'}</strong></div>
          <div className="sample-pill" data-testid="status-demo-mode"><i /> DEMO DATA · NOT LIVE</div>
        </div>
        {children}
      </main>
    </div>
  );
}
