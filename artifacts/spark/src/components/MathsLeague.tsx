import { Fold } from '@/components/Journey';
import { usePublished } from '@/data/published';

// Nine ways to spot a run-up, side by side (pipeline: watchtower/lab/detector_league.py). Every number is read from the published file.
type Row = { method: string; caught: Record<string, number>; caught_other_shapes: Record<string, number>; tried: number; false_alarms_per_site_year: number };
type L = { table: Row[]; cells: number; blocks: number; site_years: number; budget: number; caveat: string; };
type Real = { observable_places: number; table: { method: string; caught: number; expected_by_chance: number; p_after_counting_all_methods: number }[] };
const pct = (x: number | undefined) => (x == null ? '—' : `${Math.round(100 * x)}%`);

export function MathsLeague() {
  const l = usePublished<L>('results/experiments/detector_league_v1.json');
  const real = usePublished<Real>('results/experiments/real_failures_v2.json').data;
  if (!l.data?.table.length) return null;
  const d = l.data, [first] = d.table, ours = d.table.find((r) => r.method.includes('v0'));
  const most = Math.max(0, ...(real?.table.map((r) => r.caught) ?? []));
  const luck = real?.table.some((r) => r.p_after_counting_all_methods < 0.05);
  return (
    <section className="panel">
      <p className="label">Maths league · nine ideas, same ground, same false-alarm limit</p>
      <h2>Which maths is best at spotting the ground speeding up?</h2>
      <p className="finding"><span className="hi">{first.method}</span> caught {pct(first.caught['20'])} of 20 mm run-ups we planted{ours && <>. Our current detector caught {pct(ours.caught['20'])}</>}.</p>
      {real && <p className="finding">On <span className="hi">{real.observable_places}</span> real failures the radar could see, no method caught more than {most}.{!luck && ' None clearly beats luck.'} Better maths alone is not enough.</p>}
      <div className="scroll-x">
        <table className="table">
          <thead><tr><th>Method</th><th>10 mm</th><th>20 mm</th><th>40 mm</th><th>80 mm</th><th>Real failures caught</th></tr></thead>
          <tbody>{d.table.map((r) => {
            const x = real?.table.find((q) => q.method === r.method);
            return <tr key={r.method}><td>{r.method}</td><td>{pct(r.caught['10'])}</td><td className={r === first ? 'hi' : ''}>{pct(r.caught['20'])}</td>
              <td>{pct(r.caught['40'])}</td><td>{pct(r.caught['80'])}</td><td>{x ? `${x.caught} of ${real!.observable_places}` : 'needs neighbours'}</td></tr>;
          })}</tbody>
        </table>
      </div>
      <Fold title="How it was done, and two other shapes">
        <p className="note">A run-up is planted on {d.cells.toLocaleString('en-AU')} patches of ordinary ground, growing over 90 days. Each method's alarm level is set on half the ground and tried on the other half, at no more than one false alarm per 100 years per site ({Math.round(d.site_years).toLocaleString('en-AU')} site-years in all). {d.caveat}</p>
        <p className="note">The winner is built for the main shape, so it was also tried on two shapes it was not built for:</p>
        <div className="scroll-x"><table className="table">
          <thead><tr><th>Method</th>{Object.keys(first.caught_other_shapes).map((k) => <th key={k}>{k}</th>)}</tr></thead>
          <tbody>{d.table.map((r) => <tr key={r.method}><td>{r.method}</td>{Object.values(r.caught_other_shapes).map((v, i) => <td key={i}>{pct(v)}</td>)}</tr>)}</tbody>
        </table></div>
      </Fold>
    </section>
  );
}
