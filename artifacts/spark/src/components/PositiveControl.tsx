import { TimeChart } from '@/components/charts';
import { Fold } from '@/components/Journey';
import { Status } from '@/components/Status';
import { num, usePublished } from '@/data/published';

// Positive control (pipeline: watchtower/accuracy/positive_control.py). Every number is read from the published result.
const ID = 'pc-palos-verdes-v1';
type Speed = { v: number; se: number; n: number };
type Pt = { point: string; read: boolean; change?: { before: Speed; after: Speed; delta: number } | null; passes?: boolean;
  usable_share_after_blindness_date?: number | null; total_los_mm_2016_to_mid_2023?: number | null };
type PC = { verdict: 'PASS' | 'FAIL' | 'INSUFFICIENT'; points_passing: number; control_cells: number; control_abs_delta_p95_mm_yr: number | null;
  locked_at: string; spec_hash: string; points: Pt[] };
const COLORS = ['var(--ng-ice)', 'var(--ng-violet)', 'var(--ng-mint)', 'var(--ng-text)'];

export function PositiveControl() {
  const r = usePublished<PC>(`results/${ID}.json`);
  const s = usePublished<Record<string, string>[]>(`results/${ID}.points.csv`);
  if (!r.data) return null;
  const x = r.data;
  const dates = [...new Set((s.data ?? []).map((row) => row.date))].sort();
  const lines = x.points.filter((p) => p.read).map((p, i) => {
    // Only the first unbroken piece: a piece after a gap has an unknown offset, and offsets are never guessed.
    const by = new Map((s.data ?? []).filter((row) => row.point === p.point && row.segment === '0').map((row) => [row.date, num(row.mm)]));
    return { label: p.point, values: dates.map((d) => by.get(d) ?? null), color: COLORS[i % COLORS.length] };
  });
  const best = x.points.filter((p) => p.passes && p.change).sort((a, b) => a.change!.delta - b.change!.delta)[0];
  return (
    <section className="panel">
      <div className="row top">
        <div><p className="label">Positive control · a published real landslide · Palos Verdes, Los Angeles</p>
          <h2>Can the system see a real landslide speed up?</h2></div>
        {x.verdict === 'PASS' ? <Status kind="working">Passed its locked bar</Status>
          : x.verdict === 'FAIL' ? <Status kind="problem">Failed its locked bar</Status> : <Status kind="late">Too little data to judge</Status>}
      </div>
      <p className="finding">
        Yes. <span className="good">{x.points_passing} of {x.points.length}</span> published points sped up in 2023, more than the stable ground around them and more than in any wet season from 2018 to 2022.
      </p>
      {best && (
        <p className="note">
          Example: one point slid <span className="hi">{Math.abs(best.change!.before.v).toFixed(0)} mm/yr</span> before 2023
          and <span className="hi">{Math.abs(best.change!.after.v).toFixed(0)} mm/yr</span> in 2023. The fastest point was lost to the radar after mid-2023,
          when the ground moved too fast to track, as NASA's own team reported.
        </p>
      )}
      {lines.length > 0 && <TimeChart dates={dates} lines={lines} unit="mm, towards the satellite" />}
      {lines.length > 0 && <p className="note">Each line stops at its first gap in the radar record. Later pieces are left off the chart: how they line up with the earlier piece is unknown, and we never guess it.</p>}
      <Fold title="Each point, and the rules">
        <table className="table">
          <thead><tr><th>Point</th><th>Speed before 2023</th><th>Speed in 2023</th><th>Change</th><th>Moved by mid-2023</th><th>Passed</th></tr></thead>
          <tbody>{x.points.map((p, i) => (
            <tr key={p.point}><td style={{ color: COLORS[i % COLORS.length] }}>{p.point}</td>
              <td>{p.change ? `${p.change.before.v.toFixed(1)} mm/yr` : '—'}</td>
              <td>{p.change ? `${p.change.after.v.toFixed(1)} mm/yr` : 'lost to the radar'}</td>
              <td>{p.change ? `${p.change.delta.toFixed(1)} mm/yr` : '—'}</td>
              <td>{p.total_los_mm_2016_to_mid_2023 == null ? '—' : `${p.total_los_mm_2016_to_mid_2023} mm`}</td>
              <td>{p.passes ? <span className="good">yes</span> : 'no'}</td></tr>))}
          </tbody>
        </table>
        <p className="note">
          Negative means moving away from the satellite (down and west here). Stable-ground comparison: {x.control_cells} cells at least 3 km away;
          their 95th-percentile change was {x.control_abs_delta_p95_mm_yr} mm/yr. Locked {new Date(x.locked_at).toLocaleString('en-AU')} before any radar here was read,
          after review · fingerprint {x.spec_hash.slice(0, 12)} · <a href={`https://github.com/markustruter01-sketch/DDG_Science/blob/main/experiments/registered/${ID}.json`} target="_blank" rel="noreferrer">see the locked rules</a>.
          Published case: Handwerger and Fielding, OPERA blog, 2 Nov 2025.
        </p>
      </Fold>
    </section>
  );
}
