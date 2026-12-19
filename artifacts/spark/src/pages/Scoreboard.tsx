import { Status } from '@/components/Status';
import { usePublished } from '@/data/published';

type Side = { event: { suites: number; hits: number; median_lead_days: number | null; hit_rate_95?: [number, number] | null };
  quiet: { alarms: number; site_years: number; alarms_per_site_year: number | null };
  synthetic: Record<string, { suites: number; hits: number }> };
type Test = { verdict: 'PASS' | 'FAIL' | 'INSUFFICIENT'; locked_at: string; spec_hash: string; variants_registered_for_idea: number;
  detectors: Record<string, { threshold_from_training: number | null; held_out: Side }> };
const TEST_ID = 'p3-speed-change-v0-heldout-v1';
const NAMES: Record<string, string> = { 'speed_change/v0': 'Speed change (detector v0)', 'recent_speed/baseline': 'Baseline: recent speed only', 'always_quiet/baseline': 'Baseline: always quiet' };

function TestResult({ t }: { t: Test }) {
  return (
    <>
      <div className="row top">
        <div><p className="label">Registered test · held-out data · run once</p><h2>Detector v0 against its baselines</h2></div>
        {t.verdict === 'PASS' ? <Status kind="working">Passed its locked bar</Status>
          : t.verdict === 'FAIL' ? <Status kind="problem">Failed its locked bar</Status>
          : <Status kind="late">Too few real events to judge</Status>}
      </div>
      <table className="table">
        <thead><tr><th>Method</th><th>Real events caught</th><th>95% range</th><th>Median warning</th><th>False alarms / site-year</th><th>Synthetic 20 mm</th><th>Synthetic 40 mm</th></tr></thead>
        <tbody>{Object.entries(t.detectors).map(([k, d]) => {
          const h = d.held_out, syn = (mm: string) => (h.synthetic[mm] ? `${h.synthetic[mm].hits} of ${h.synthetic[mm].suites}` : '—');
          return (
            <tr key={k}><td>{NAMES[k] ?? k}</td><td>{h.event.hits} of {h.event.suites}</td>
              <td>{h.event.hit_rate_95 ? `${Math.round(h.event.hit_rate_95[0] * 100)}–${Math.round(h.event.hit_rate_95[1] * 100)}%` : '—'}</td>
              <td>{h.event.median_lead_days == null ? '—' : `${Math.round(h.event.median_lead_days)} days`}</td>
              <td>{h.quiet.alarms_per_site_year == null ? '—' : h.quiet.alarms_per_site_year.toFixed(3)} <span className="note">({h.quiet.alarms} in {h.quiet.site_years})</span></td>
              <td>{syn('20')}</td><td>{syn('40')}</td></tr>);
        })}</tbody>
      </table>
      <p className="note mono">Locked {new Date(t.locked_at).toLocaleString('en-AU')} · fingerprint {t.spec_hash.slice(0, 12)} · <a href={`https://github.com/markustruter01-sketch/DDG_Science/blob/main/experiments/registered/${TEST_ID}.json`} target="_blank" rel="noreferrer">see the locked rules</a> · variants tried: {t.variants_registered_for_idea}</p>
    </>
  );
}

type Ex = { suites: { total: number; by: { kind: string; hazard: string; split: string; series: number }[] } };
const KINDS = ['event', 'quiet', 'synthetic'];

export default function Scoreboard() {
  const ex = usePublished<Ex>('results/phase3/exploration.json');
  const test = usePublished<Test>(`results/${TEST_ID}.json`);
  const by = ex.data?.suites.by ?? [];
  const n = (k: string, sp: string) => by.filter((r) => r.kind === k && r.split === sp).reduce((a, r) => a + r.series, 0);
  return (
    <main className="page dusk">
      <p className="label">Scoreboard</p>
      <h1>How often the warning signs came before a real event.</h1>
      <p className="note">
        Every registered test will be listed here, pass or fail, with its misses and false alarms.
        Real-event, quiet and synthetic tests are always counted separately.
      </p>
      <section className="panel">
        <h2>Test suites built so far</h2>
        <table className="table">
          <thead><tr><th>Kind</th><th>Training</th><th>Held out (never used for tuning)</th></tr></thead>
          <tbody>{KINDS.map((k) => (
            <tr key={k}><td>{k === 'event' ? 'Real events' : k === 'quiet' ? 'Quiet stretches' : 'Synthetic'}</td>
              <td>{n(k, 'training').toLocaleString('en-AU')}</td><td>{n(k, 'held_out').toLocaleString('en-AU')}</td></tr>))}
          </tbody>
        </table>
        <p className="note">The held-out split (by time and by one-degree cell) was locked before any detector existed.</p>
      </section>
      {test.data ? <section className="panel"><TestResult t={test.data} /></section> : (
        <section className="panel empty">
          <Status kind="none">The first registered test is locked and waiting for data</Status>
          <p className="note">It runs once, by itself, when radar at every real event site has been read. Budget: 1 false alarm per 100 site-years.</p>
        </section>
      )}
    </main>
  );
}
