import { Fold, Intro, Next } from '@/components/Journey';
import { TestVisibility } from '@/components/Observability';
import { Gate } from '@/components/Gate';
import { SlowSpeedup } from '@/components/SlowSpeedup';
import { Status } from '@/components/Status';
import { usePublished } from '@/data/published';

type Side = { event: { suites: number; hits: number; median_lead_days: number | null; hit_rate_95?: [number, number] | null };
  quiet: { alarms: number; site_years: number; alarms_per_site_year: number | null };
  synthetic: Record<string, { suites: number; hits: number }> };
type Test = { verdict: 'PASS' | 'FAIL' | 'INSUFFICIENT'; locked_at: string; spec_hash: string; variants_registered_for_idea: number;
  detectors: Record<string, { threshold_from_training: number | null; held_out: Side }> };
const NAMES: Record<string, string> = { 'speed_change/v0': 'Speed change (detector v0)', 'recent_speed/baseline': 'Baseline: recent speed only', 'always_quiet/baseline': 'Baseline: always quiet' };

const TITLES: Record<string, string> = {
  'p3-speed-change-v0-heldout-v1': 'Day zero: detector v0 against its baselines',
  'p3-block-background-v1-heldout-v1': 'Test 2: same rule, site against its whole 7.7 km block',
};

function OneTest({ id, recipe }: { id: string; recipe?: string }) {
  const r = usePublished<Test>(`results/${id}.json`);
  return r.data ? <section className="panel"><TestResult t={r.data} id={id} /><TestVisibility id={id} sameProduct={recipe === 'tiles'} /></section> : null;
}

function TestResult({ t, id }: { t: Test; id: string }) {
  return (
    <>
      <div className="row top">
        <div><p className="label">Registered test · held-out data · run once</p><h2>{TITLES[id] ?? id}</h2></div>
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
      <p className="note mono">Locked {new Date(t.locked_at).toLocaleString('en-AU')} · fingerprint {t.spec_hash.slice(0, 12)} · <a href={`https://github.com/markustruter01-sketch/DDG_Science/blob/main/experiments/registered/${id}.json`} target="_blank" rel="noreferrer">see the locked rules</a> · variants tried: {t.variants_registered_for_idea}</p>
    </>
  );
}

type Track = { tests: { id: string; detector: string; recipe?: string; locked_at: string; verdict: string; real_events_caught: number; real_events: number;
  baseline_caught: number; false_alarms_per_site_year: number | null; day_zero: boolean; registration_url: string }[] };

function TrackRecord({ t }: { t: Track }) {
  const z = t.tests.find((x) => x.day_zero);
  return (
    <section className="panel">
      <p className="label">Track record · every registered test, in order</p>
      <h2>Where we started, and every step since</h2>
      {z && (
        <p className="finding">
          Day zero, {new Date(z.locked_at).toLocaleDateString('en-AU', { day: 'numeric', month: 'long', year: 'numeric' })}:
          the first detector caught {z.real_events_caught} of {z.real_events} real events it had never seen.
        </p>
      )}
      <div className="scroll-x">
        <table className="table">
          <thead><tr><th>Test</th><th>Detector</th><th>Real events caught</th><th>Baseline</th><th>False alarms / site-year</th><th>Result</th></tr></thead>
          <tbody>{t.tests.map((x) => (
            <tr key={x.id}>
              <td>{x.day_zero ? 'Day zero' : `Test ${t.tests.indexOf(x) + 1}`}</td>
              <td className="mono"><a href={x.registration_url} target="_blank" rel="noreferrer">{x.detector}{x.recipe === 'tiles' ? ' + block background' : ''}</a></td>
              <td>{x.real_events_caught} of {x.real_events}</td>
              <td>{x.baseline_caught} of {x.real_events}</td>
              <td>{x.false_alarms_per_site_year == null ? '—' : x.false_alarms_per_site_year.toFixed(3)}</td>
              <td><Status kind={x.verdict === 'PASS' ? 'working' : x.verdict === 'FAIL' ? 'problem' : 'late'}>{x.verdict === 'PASS' ? 'Passed' : x.verdict === 'FAIL' ? 'Failed' : 'Too few events'}</Status></td>
            </tr>))}
          </tbody>
        </table>
      </div>
      <p className="note">Each detector is tested once on events it has never seen. Fails stay on the record. Nothing is tuned until it passes.</p>
    </section>
  );
}

type Ex = { suites: { total: number; by: { kind: string; hazard: string; split: string; series: number }[] } };
const KINDS = ['event', 'quiet', 'synthetic'];

export default function Scoreboard() {
  const ex = usePublished<Ex>('results/phase3/exploration.json');
  const track = usePublished<Track>('results/track.json');
  const by = ex.data?.suites.by ?? [];
  const n = (k: string, sp: string) => by.filter((r) => r.kind === k && r.split === sp).reduce((a, r) => a + r.series, 0);
  return (
    <main className="page dusk">
      <Intro href="/scoreboard" />
      <h1>How often the warning signs came before a real event.</h1>
      <p className="note">
        Every registered test will be listed here, pass or fail, with its misses and false alarms.
        Real-event, quiet and synthetic tests are always counted separately.
      </p>
      <Gate />
      <SlowSpeedup />
      {track.data && track.data.tests.length > 0 && <TrackRecord t={track.data} />}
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
      {[...(track.data?.tests ?? [])].reverse().map((x, i) => i === 0
        ? <OneTest key={x.id} id={x.id} recipe={x.recipe} />
        : <Fold key={x.id} title={`Earlier test: ${TITLES[x.id] ?? x.id}`}><OneTest id={x.id} recipe={x.recipe} /></Fold>)}
      {(!track.data || track.data.tests.length === 0) && (
        <section className="panel empty">
          <Status kind="none">No registered test has run yet</Status>
        </section>
      )}
      <p className="note">The next registered test runs by itself as soon as its data is complete, and joins the record above.</p>
      <Next href="/scoreboard" />
    </main>
  );
}
