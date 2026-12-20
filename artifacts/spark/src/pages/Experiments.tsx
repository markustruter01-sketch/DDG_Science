import { Fold, Intro, Next } from '@/components/Journey';
import { Status } from '@/components/Status';
import program from '@/data/program.json';
import uses from '@/data/uses.json';
import { usePublished } from '@/data/published';

type Measure = { title: string; audience?: string; headline: string; caveats?: string; table?: Record<string, string | number | boolean | null>[] };
type Batch = { measurements: Record<string, Measure>; source: string };
type Use = { question: string; hope: string; best_use: string; who: string[]; value: string; measurement_keys: string[] };
type Exp = { id: string; title: string; kind: string; status: string };

const USES = uses.experiments as Record<string, Use>;
const EXPS = program.experiments as Exp[];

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

function Card({ e, results }: { e: Exp; results: Measure[] }) {
  const u = USES[e.id];
  if (!u) return null;
  const kind = e.kind.startsWith('test') ? 'Locked test' : e.kind === 'measurement' ? 'Measurement' : e.kind.charAt(0).toUpperCase() + e.kind.slice(1);
  return (
    <section className="panel">
      <div className="row top">
        <div><p className="label">{kind} · {e.id}</p><h2>{u.question}</h2></div>
        {results.length ? <Status kind="working">Results in</Status> : <Status kind="none">Not run yet</Status>}
      </div>
      {results.map((m) => <p key={m.title} className="finding">{m.headline}</p>)}
      <p className="best"><b>Best use:</b> {u.best_use}</p>
      <div className="tags">{u.who.map((w) => <span key={w} className="tag">{w}</span>)}</div>
      <Fold title="More: aim, value, the numbers">
        <dl className="uses">
          <dt>What we hope to learn</dt><dd>{u.hope}</dd>
          <dt>How it could help, or be offered</dt><dd>{u.value}</dd>
          {!results.length && <><dt>Status</dt><dd>{e.status}</dd></>}
        </dl>
        {results.map((m) => (
          <div key={m.title}>
            {m.table && <Table rows={m.table} />}
            {m.caveats && <p className="note">Read with care: {m.caveats}</p>}
          </div>
        ))}
      </Fold>
    </section>
  );
}

export default function Experiments() {
  const b1 = usePublished<Batch>('results/experiments/batch1.json');
  const b2 = usePublished<Batch>('results/experiments/batch2.json');
  const all: Record<string, Measure> = { ...(b1.data?.measurements ?? {}), ...(b2.data?.measurements ?? {}) };
  const resultsFor = (e: Exp) => (USES[e.id]?.measurement_keys ?? []).map((k) => all[k]).filter(Boolean);
  const done = EXPS.filter((e) => resultsFor(e).length);
  const todo = EXPS.filter((e) => !resultsFor(e).length && USES[e.id]);
  return (
    <main className="page dusk">
      <Intro href="/experiments" />
      <h1>What else the same data can tell us.</h1>
      <section className="panel">
        <p className="finding">These are <span className="hi">measurements</span>, not pass-or-fail tests.</p>
        <p className="note">Each method was fixed before its numbers were read. "Best use" and the tags are aims, not results. Results so far come from a small test area in California.</p>
      </section>
      {(b1.isLoading || b2.isLoading) ? <section className="panel empty"><Status kind="none">Checking</Status></section> : <>
      <p className="label">Results in · {done.length}</p>
      <div className="cards">{done.map((e) => <Card key={e.id} e={e} results={resultsFor(e)} />)}</div>
      <section className="panel">
        <Fold title="Planned and waiting" count={todo.length}>
          <div className="cards">{todo.map((e) => <Card key={e.id} e={e} results={[]} />)}</div>
        </Fold>
      </section>
      </>}
      {b1.data && <p className="note">Radar: {b1.data.source}.</p>}
      <Next href="/experiments" />
    </main>
  );
}
