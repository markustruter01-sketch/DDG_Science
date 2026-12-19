import { Status } from '@/components/Status';
import { usePublished } from '@/data/published';

type Ex = { suites: { total: number; by: { kind: string; hazard: string; split: string; series: number }[] } };
const KINDS = ['event', 'quiet', 'synthetic'];

export default function Scoreboard() {
  const ex = usePublished<Ex>('results/phase3/exploration.json');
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
      <section className="panel empty">
        <Status kind="none">No registered test has run yet</Status>
        <p className="note">The first runs once radar at the real event sites is read and the detector's threshold is locked.</p>
      </section>
    </main>
  );
}
