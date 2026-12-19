import { Status } from '@/components/Status';
import { usePublished } from '@/data/published';

type Measure = { title: string; audience?: string; headline: string; caveats?: string; table?: Record<string, string | number | boolean | null>[] };
type Batch = { batch: number; kind: string; area?: string; source: string; measurements: Record<string, Measure> };

function Table({ rows }: { rows: Record<string, string | number | boolean | null>[] }) {
  if (!rows.length) return null;
  const cols = Object.keys(rows[0]);
  return (
    <div className="scroll-x">
      <table className="table">
        <thead><tr>{cols.map((c) => <th key={c}>{c.replace(/_/g, ' ')}</th>)}</tr></thead>
        <tbody>{rows.slice(0, 12).map((r, i) => (
          <tr key={i}>{cols.map((c) => <td key={c}>{r[c] == null ? '—' : typeof r[c] === 'boolean' ? (r[c] ? 'yes' : 'no') : String(r[c])}</td>)}</tr>))}
        </tbody>
      </table>
    </div>
  );
}

function BatchPanel({ b }: { b: Batch }) {
  return (
    <>
      {Object.entries(b.measurements).map(([id, m]) => (
        <section key={id} className="panel">
          <p className="label">Measurement{m.audience ? ` · for ${m.audience}` : ''}</p>
          <h2>{m.title}</h2>
          <p className="finding">{m.headline}</p>
          {m.table && (
            <details className="source"><summary><span>See the numbers</span></summary><Table rows={m.table} /></details>
          )}
          {m.caveats && <p className="note">Read with care: {m.caveats}</p>}
        </section>
      ))}
    </>
  );
}

export default function Experiments() {
  const b1 = usePublished<Batch>('results/experiments/batch1.json');
  const b2 = usePublished<Batch>('results/experiments/batch2.json');
  const any = b1.data || b2.data;
  return (
    <main className="page dusk">
      <p className="label">Experiments</p>
      <h1>What else the same data can tell us.</h1>
      <p className="note">
        These are measurements, not pass-or-fail tests. Each method was fixed in code before its numbers were read.
        They cover a small test area so far. Anything surprising here is a lead to confirm with a locked test, not a finding.
      </p>
      {!any && <section className="panel empty"><Status kind="none">{b1.isLoading ? 'Checking' : 'No measurements published yet'}</Status></section>}
      {b1.data && <BatchPanel b={b1.data} />}
      {b2.data && <BatchPanel b={b2.data} />}
      {any && <p className="note">Radar: {(b1.data ?? b2.data)!.source}.</p>}
    </main>
  );
}
