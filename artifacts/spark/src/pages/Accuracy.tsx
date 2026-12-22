import { ObservabilityPanel } from '@/components/Observability';
import { PositiveControl } from '@/components/PositiveControl';
import { SlowSight } from '@/components/SlowSight';
import { Intro, Next } from '@/components/Journey';
import { Status } from '@/components/Status';
import { AgreementScatter, ResidualHistogram } from '@/components/charts';
import { num, usePublished } from '@/data/published';
import { day, FRAMES_PATH, type ProgressFile } from '@/data/radar';
import { RadarProgress } from '@/pages/Movement';

type Pooled = { pairs: number; within_bar: number; fraction_within_bar: number | null;
  median_abs_residual_mm_yr: number | null; rms_residual_mm_yr: number | null };
type Check = { id: string; window: [string, string]; frames: number[]; primary_measure: string; pass_bar: string;
  locked_at: string; spec_hash: string; registration_url: string; status: string; waiting_for?: string | null;
  verdict: 'PASS' | 'FAIL' | 'INSUFFICIENT' | null; pooled: Pooled | null };
type Index = { idea: string; variants_registered: number; checks: Check[] };
type Result = { verdict: string; pooled: Pooled; by_frame: Record<string, Pooled>; stations_used: number; stations_excluded: number };

const BAR = 5; // mm/yr. The locked value is in each registration; this only draws the band.

function Verdict({ c }: { c: Check }) {
  if (c.status !== 'done') return <Status kind="none">Waiting for data{c.waiting_for ? `: ${c.waiting_for}` : ''}</Status>;
  if (c.verdict === 'PASS') return <Status kind="working">Met NASA's bar</Status>;
  if (c.verdict === 'FAIL') return <Status kind="problem">Did not meet NASA's bar</Status>;
  return <Status kind="late">Too few station pairs to judge</Status>;
}

function Figures({ p }: { p: Pooled }) {
  const f = (v: number | null, d = 1) => (v == null ? '—' : v.toFixed(d));
  return (
    <div className="figures four">
      <div className="figure"><span className="label">Station pairs</span><span className="number">{p.pairs}</span><span className="note">0.1–50 km apart, same frame</span></div>
      <div className="figure"><span className="label">Within 5 mm/yr</span><span className="number">{p.fraction_within_bar == null ? '—' : `${Math.round(p.fraction_within_bar * 100)}%`}</span><span className="note">{p.within_bar} of {p.pairs}; the bar is 80%</span></div>
      <div className="figure"><span className="label">Typical miss</span><span className="number">{f(p.median_abs_residual_mm_yr)}</span><span className="note">mm/yr, median</span></div>
      <div className="figure"><span className="label">RMS miss</span><span className="number">{f(p.rms_residual_mm_yr)}</span><span className="note">mm/yr</span></div>
    </div>
  );
}

function Done({ id }: { id: string }) {
  const res = usePublished<Result>(`results/${id}.json`);
  const pairs = usePublished<Record<string, string>[]>(`results/${id}.pairs.csv`);
  const sts = usePublished<Record<string, string>[]>(`results/${id}.stations.csv`);
  if (!res.data) return null;
  const pts = (pairs.data ?? []).map((r) => {
    const x = num(r.gps_mm_yr)!, y = num(r.radar_mm_yr)!, e = num(r.residual_mm_yr)!;
    return { x, y, ok: Math.abs(e) <= BAR, title: `${r.sta_a} minus ${r.sta_b} · ${r.km} km · radar ${y} vs GPS ${x} mm/yr` };
  });
  const excluded = (sts.data ?? []).filter((s) => s.excluded);
  return (
    <>
      <Figures p={res.data.pooled} />
      <div className="two-up">
        <div><h2>Each station pair</h2><AgreementScatter points={pts} bar={BAR} />
          <p className="note">On the diagonal = radar and GPS agree. Inside the band = within 5 mm/yr. Amber = outside it.</p></div>
        <div><h2>How far off</h2><ResidualHistogram residuals={pts.map((p) => p.y - p.x)} bar={BAR} />
          <h2>By frame</h2>
          <table className="table"><thead><tr><th>Frame</th><th>Pairs</th><th>Within bar</th><th>Median miss</th></tr></thead>
            <tbody>{Object.entries(res.data.by_frame).map(([f, p]) => (
              <tr key={f}><td className="mono">F{f}</td><td>{p.pairs}</td>
                <td>{p.fraction_within_bar == null ? '—' : `${Math.round(p.fraction_within_bar * 100)}%`}</td>
                <td>{p.median_abs_residual_mm_yr == null ? '—' : `${p.median_abs_residual_mm_yr.toFixed(1)} mm/yr`}</td></tr>))}
            </tbody></table>
        </div>
      </div>
      <details className="source"><summary><span>Stations left out: {excluded.length} of {(sts.data ?? []).length}</span></summary>
        <table className="table"><tbody>{excluded.map((s) => (
          <tr key={`${s.frame}-${s.sta}`}><td className="mono">F{s.frame}</td><td>{s.sta}</td><td>{s.excluded}</td></tr>))}</tbody></table>
      </details>
    </>
  );
}

type Quake = { verdict: 'PASS' | 'FAIL' | 'INSUFFICIENT'; pass_bar: string; locked_at: string; spec_hash: string; qualifying_pairs: number;
  all_pairs: number; median_abs_residual_mm: number | null; slope_radar_vs_gps: number | null; stations_used: number; stations_excluded: number };
const QUAKE = 'sc-ridgecrest-2019-v1';

function QuakeCheck() {
  const q = usePublished<Quake>(`results/${QUAKE}.json`);
  const pairs = usePublished<Record<string, string>[]>(`results/${QUAKE}.pairs.csv`);
  const pts = (pairs.data ?? []).filter((r) => r.qualifies === 'True').map((r) => {
    const x = num(r.gps_mm)!, y = num(r.radar_mm)!;
    return { x, y, ok: Math.abs(y - x) <= 10, title: `${r.sta_a} minus ${r.sta_b} · radar ${y} vs GPS ${x} mm` };
  });
  if (q.isLoading) return null;   // never show "waiting" for a check whose result is still loading
  return (
    <section className="panel">
      <div className="row top">
        <div><p className="label">Known-earthquake check · July 2019 Ridgecrest, M6.4 and M7.1</p><h2>Does the radar see a sudden ground shift at the size GPS recorded?</h2></div>
        {!q.data ? <Status kind="none">Waiting for its radar to be read</Status>
          : q.data.verdict === 'PASS' ? <Status kind="working">Passed its locked bar</Status>
          : q.data.verdict === 'FAIL' ? <Status kind="problem">Failed its locked bar</Status>
          : <Status kind="late">Too few station pairs to judge</Status>}
      </div>
      {q.data ? (
        <>
          <div className="figures four">
            <div className="figure"><span className="label">Station pairs</span><span className="number">{q.data.qualifying_pairs}</span><span className="note">with a GPS shift difference of 10 mm or more</span></div>
            <div className="figure"><span className="label">Typical miss</span><span className="number">{q.data.median_abs_residual_mm ?? '—'}</span><span className="note">mm; the bar is 10</span></div>
            <div className="figure"><span className="label">Radar vs GPS slope</span><span className="number">{q.data.slope_radar_vs_gps ?? '—'}</span><span className="note">1.0 = same size; bar 0.8–1.2</span></div>
            <div className="figure"><span className="label">Stations used</span><span className="number">{q.data.stations_used}</span><span className="note">{q.data.stations_excluded} left out, with reasons</span></div>
          </div>
          {pts.length > 0 && <AgreementScatter points={pts} bar={10} unit="mm" />}
          <p className="note">{q.data.pass_bar}</p>
        </>
      ) : <p className="note">The rules were locked before any radar for this check was read. It runs once, by itself, when the reading is done.</p>}
    </section>
  );
}

export default function Accuracy() {
  const idx = usePublished<Index>('results/index.json');
  const progress = usePublished<ProgressFile>(FRAMES_PATH);
  return (
    <main className="page dusk">
      <Intro href="/accuracy" />
      <h1>Does the radar agree with GPS on the ground?</h1>
      <p className="note">
        Before any detector is trusted, its input is checked. We compare NASA's radar against GPS stations, pair by pair,
        using NASA's own bar: radar velocities within 5 mm/yr of GPS for at least 80% of station pairs 0.1–50 km apart.
        The method and the bar were locked before any result existed, and every check is shown, pass or fail.
      </p>
      {idx.isError && <section className="panel"><Status kind="problem">Could not read the published checks</Status></section>}
      {!idx.data && !idx.isError && (
        <section className="panel empty"><Status kind="none">{idx.isLoading ? 'Checking' : 'The checks have not been published yet'}</Status></section>
      )}
      {idx.data?.checks.map((c) => (
        <section key={c.id} className="panel">
          <div className="row top">
            <div><p className="label">{day(c.window[0])} to {day(c.window[1])}</p><h2>Radar against GPS, {c.window[0].slice(0, 4)}–{c.window[1].slice(0, 4)}</h2></div>
            <Verdict c={c} />
          </div>
          <p className="note">{c.pass_bar}</p>
          <p className="note mono">Locked {new Date(c.locked_at).toLocaleString('en-AU')} · fingerprint {c.spec_hash.slice(0, 12)} · <a href={c.registration_url} target="_blank" rel="noreferrer">see the locked rules</a></p>
          {c.status === 'done' && <Done id={c.id} />}
        </section>
      ))}
      <PositiveControl />
      <SlowSight />
      <QuakeCheck />
      <ObservabilityPanel />
      {idx.data && <p className="note">Checks registered for this question: {idx.data.variants_registered}. All are shown.</p>}
      {progress.data && <section className="panel"><h2>Radar reading progress</h2><RadarProgress progress={progress.data} /></section>}
      <Next href="/accuracy" />
    </main>
  );
}
