import { Status } from '@/components/Status';
import { usePublished } from '@/data/published';
import { day } from '@/data/radar';

type Row = { site: string; decision: 'quiet' | 'watch' | 'alert' | 'blind'; score: number | null; threshold: number | null;
  data_through: string; written_at: string; seq: number; detector: string; status?: string };
type Summary = { entries: number; started_at: string | null; head: string | null; latest: Row[] };

const KIND = { quiet: 'working', watch: 'late', alert: 'problem', blind: 'none' } as const;
const WORD = { quiet: 'Quiet', watch: 'Watch', alert: 'Alert', blind: 'Blind' };

export default function Ledger() {
  const s = usePublished<Summary>('ledger/summary.json');
  const rows = s.data?.latest ?? [];
  const alerts = rows.filter((r) => r.decision === 'alert').length;
  return (
    <main className="page dusk">
      <p className="label">Forward ledger</p>
      <h1>Decisions written down before the outcome is known.</h1>
      <p className="note">
        Every time new radar arrives, the detector's decision for each watched site is added here. Each entry is chained
        to the one before it, and a daily fingerprint of the chain is saved, so the record cannot be rewritten later.
        Decisions stay private in spirit: no alert here is a public warning.
      </p>
      {!s.data ? (
        <section className="panel empty">
          <Status kind="none">{s.isLoading ? 'Checking' : 'The ledger has not started'}</Status>
        </section>
      ) : (
        <>
          <section className="panel">
            <div className="figures four">
              <div className="figure"><span className="label">Entries</span><span className="number">{s.data.entries.toLocaleString('en-AU')}</span><span className="note">append-only, hash-chained</span></div>
              <div className="figure"><span className="label">Started</span><span className="number">{day(s.data.started_at)}</span><span className="note">the clock that cannot be sped up</span></div>
              <div className="figure"><span className="label">Sites watched</span><span className="number">{rows.length}</span><span className="note">pilot area, California</span></div>
              <div className="figure"><span className="label">Alerts now</span><span className="number">{alerts}</span><span className="note">detector v0, not yet validated</span></div>
            </div>
            <p className="note mono">Chain head {s.data.head?.slice(0, 16)}</p>
          </section>
          <section className="panel">
            <h2>Newest decision per site</h2>
            <table className="table">
              <thead><tr><th>Site</th><th>Decision</th><th>Score</th><th>Radar to</th><th>Written</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.site}>
                    <td className="mono">{r.site}</td>
                    <td><Status kind={KIND[r.decision]}>{WORD[r.decision]}</Status></td>
                    <td>{r.score == null ? '—' : `${r.score.toFixed(1)} / ${r.threshold?.toFixed(1)}`}</td>
                    <td>{day(r.data_through)}</td>
                    <td>{new Date(r.written_at).toLocaleString('en-AU')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="note">Score / threshold. The threshold is set on training data to meet the false-alarm budget; v0 is unvalidated until its held-out test.</p>
          </section>
        </>
      )}
    </main>
  );
}
