import { useMemo, useState } from 'react';
import { ArrowRight, Maximize2, Pause, Play, RotateCcw } from 'lucide-react';
import { Link } from 'wouter';
import { demoActivity, demoPoints, demoSources, type DemoPoint } from '../data/demo-data';
import { NetworkScene } from '../components/NetworkScene';

export default function Overview() {
  const [paused, setPaused] = useState(false);
  const [selectedPoint, setSelectedPoint] = useState<DemoPoint | null>(null);
  const selectedSource = useMemo(() => selectedPoint ? demoSources.find((source) => source.id === selectedPoint.sourceId) : undefined, [selectedPoint]);
  const dailyRecords = demoSources.reduce((total, source) => total + source.recordsPerDay, 0);
  const eventCount = demoPoints.filter((point) => point.kind === 'event').length;

  return (
    <>
      <header className="page-title-row">
        <div>
          <div className="page-kicker">Signal, in context</div>
          <h1 className="page-title">A wider view<br className="mobile-break" /> of your data.</h1>
          <p className="page-description">See how a growing ecosystem of feeds relates. This is a sample map — no sources are connected yet.</p>
        </div>
      </header>
      <section className="metric-grid" aria-label="Sample overview metrics">
        <div className="metric"><div className="metric-label">Sample sources</div><div className="metric-value" data-testid="value-source-count">{demoSources.length.toString().padStart(2, '0')}</div><div className="metric-note">Framework examples · not connected</div></div>
        <div className="metric"><div className="metric-label">Illustrative events</div><div className="metric-value" data-testid="value-event-count">{eventCount.toString().padStart(2, '0')}</div><div className="metric-note">Stable IDs in the sample map</div></div>
        <div className="metric"><div className="metric-label">Records / day</div><div className="metric-value" data-testid="value-records">{dailyRecords.toLocaleString()}</div><div className="metric-note">Demo estimate · across all examples</div></div>
        <div className="metric"><div className="metric-label">Live connections</div><div className="metric-value" data-testid="value-live-count">00</div><div className="metric-note">No live data is being received</div></div>
      </section>

      <section className="visual-shell" aria-label="Interactive sample network visualization">
        <div className="visual-head">
          <div><div className="visual-title">The feed constellation</div><div className="visual-caption">Illustrative relationships · all points are sample data</div></div>
          <div className="visual-tools">
            <button className={`tool-button ${paused ? 'selected' : ''}`} type="button" onClick={() => setPaused((value) => !value)} aria-label={paused ? 'Resume scene motion' : 'Pause scene motion'} data-testid="button-toggle-motion">
              {paused ? <Play /> : <Pause />}{paused ? 'Resume' : 'Pause'}
            </button>
            <button className="tool-button" type="button" onClick={() => setSelectedPoint(null)} aria-label="Clear selected point" data-testid="button-clear-selection"><RotateCcw /> Clear</button>
          </div>
        </div>
        <NetworkScene paused={paused} selectedPoint={selectedPoint?.id ?? null} onSelect={setSelectedPoint} />
        <div className="scene-legend" aria-label="Sample source legend">
          {demoSources.map((source) => <div key={source.id} className="legend-item" data-testid={`legend-source-${source.id}`}><span className="legend-mark" style={{ background: source.color }} />{source.name}</div>)}
          <div className="legend-item"><span className="legend-mark" style={{ background: '#aabeb4', width: 5, height: 5 }} />Sample event</div>
        </div>
        <div className="visual-footer"><span>{selectedPoint ? `SELECTED · ${selectedPoint.label}` : '4 SOURCE NODES · 6 SAMPLE EVENTS'}</span><span>DEMO GRAPH · DRAG TO EXPLORE</span></div>
      </section>

      {selectedPoint && (
        <div className="selection-panel" role="status" data-testid="panel-selected-point">
          <div><span className="selection-label">Selected sample point</span><strong>{selectedPoint.label}</strong><span>{selectedPoint.id} · {selectedSource?.name}</span></div>
          <button type="button" className="selection-clear" onClick={() => setSelectedPoint(null)} data-testid="button-deselect-point">Clear selection</button>
        </div>
      )}

      <div className="below-grid">
        <section className="panel" aria-labelledby="activity-heading">
          <div className="panel-head"><div className="panel-heading" id="activity-heading">Recent sample activity</div><div className="panel-meta">NOT LIVE</div></div>
          {demoActivity.map((item) => {
            const source = demoSources.find((entry) => entry.id === item.sourceId);
            return <div className="feed-row" key={item.id} data-testid={`row-activity-${item.id}`}><span className="feed-dot" style={{ background: source?.color }} /><div><div className="feed-main">{item.label}</div><div className="feed-sub">{item.detail}</div></div><span className="feed-time">{item.time}</span></div>;
          })}
        </section>
        <section className="panel framework-note">
          <div className="panel-head"><div className="panel-heading">Built for more signals</div><Maximize2 size={14} color="#819184" /></div>
          <p>Spark’s source model is modular by design. These examples show the shape of the workspace — they are not connected adapters.</p>
          <Link href="/sources" className="framework-link" data-testid="link-source-registry">Explore the source registry <ArrowRight /></Link>
        </section>
      </div>
    </>
  );
}
