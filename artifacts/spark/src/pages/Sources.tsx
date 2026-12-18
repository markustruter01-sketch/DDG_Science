import { ArrowUpRight, CircleDashed, Layers3 } from 'lucide-react';
import { demoSources } from '../data/demo-data';

export default function Sources() {
  const categories = new Set(demoSources.map((source) => source.category)).size;
  return (
    <>
      <header className="page-title-row">
        <div>
          <div className="page-kicker">Source framework</div>
          <h1 className="page-title">Every feed, in<br className="mobile-break" /> its place.</h1>
          <p className="page-description">A registry for the systems Spark can learn from. The entries below are illustrative examples, not connected integrations.</p>
        </div>
        <div className="source-summary" data-testid="status-source-registry"><span className="summary-dot" /> {demoSources.length} sample entries · 0 connected</div>
      </header>

      <section className="metric-grid" aria-label="Sample source registry totals">
        <div className="metric"><div className="metric-label">Source examples</div><div className="metric-value" data-testid="value-registry-count">{demoSources.length.toString().padStart(2, '0')}</div><div className="metric-note">Modular sample definitions</div></div>
        <div className="metric"><div className="metric-label">Categories</div><div className="metric-value" data-testid="value-category-count">{categories.toString().padStart(2, '0')}</div><div className="metric-note">Illustrative source types</div></div>
        <div className="metric"><div className="metric-label">Connected</div><div className="metric-value" data-testid="value-connected-count">00</div><div className="metric-note">No live connectors configured</div></div>
        <div className="metric"><div className="metric-label">Framework state</div><div className="metric-value" data-testid="value-framework-state" style={{ fontSize: 18 }}>Ready to extend</div><div className="metric-note">Adapters can be added later</div></div>
      </section>

      <section className="table-wrap" aria-label="Sample source registry">
        <table className="source-table">
          <thead><tr><th scope="col">Source</th><th scope="col">Category</th><th scope="col">Sample volume</th><th scope="col">Status</th><th scope="col">Last seen</th></tr></thead>
          <tbody>
            {demoSources.map((source) => (
              <tr key={source.id} data-testid={`row-source-${source.id}`}>
                <td><div className="source-name"><span className="source-icon" style={{ color: source.color, background: `${source.color}20` }}>{source.name.split(' ').map((word) => word[0]).slice(0, 2).join('')}</span>{source.name}</div></td>
                <td className="source-category">{source.category}</td>
                <td><span className="records" data-testid={`value-volume-${source.id}`}>{source.recordsPerDay.toLocaleString()}</span><span className="volume-suffix"> / day</span></td>
                <td><span className="status-chip" data-testid={`status-source-${source.id}`}><i />{source.status}</span></td>
                <td className="sample-last-seen">{source.lastSeen}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="table-foot" data-testid="text-table-demo-note">All names, volumes, statuses, and timestamps are sample data · nothing here is connected</div>
      </section>

      <aside className="registry-callout">
        <div className="callout-left">
          <div className="callout-icon"><Layers3 /></div>
          <div><div className="callout-title">The connector layer is intentionally open</div><div className="callout-copy">Each entry follows the same source shape — identity, category, status, and activity metadata. Real adapters can replace these examples without changing the way the workspace presents the network.</div></div>
        </div>
        <div className="registry-label"><CircleDashed size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} /> Framework preview <ArrowUpRight size={12} style={{ verticalAlign: 'middle', marginLeft: 3 }} /></div>
      </aside>
    </>
  );
}
