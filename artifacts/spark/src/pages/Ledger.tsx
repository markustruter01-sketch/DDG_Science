import { useState } from 'react';
import { Fold, Intro, Next } from '@/components/Journey';
import { LiveLeague } from '@/components/LiveLeague';
import { Status } from '@/components/Status';
import { usePublished } from '@/data/published';
import { day } from '@/data/radar';

type Row = { site: string; decision: 'quiet' | 'watch' | 'alert' | 'blind'; score: number | null; threshold: number | null;
  data_through: string; written_at: string; seq: number; detector: string; status?: string };
type Summary = { entries: number; started_at: string | null; head: string | null; latest: Row[] };

const KIND = { quiet: 'working', watch: 'late', alert: 'problem', blind: 'none' } as const;
const WORD = { quiet: 'Quiet', watch: 'Watch', alert: 'Alert', blind: 'Blind' };

type League = { forecasts_issued: number; forecasts_scored: number; first_issued_at: string | null; next_target_to_score: string | null;
  table: { days_ahead: number; model: string; scored: number; typical_miss_mm: number | null; beats_nothing_changes_share: number | null }[] };
const MODEL: Record<string, string> = { nothing_changes: 'Nothing changes', same_speed_continues: 'Same speed continues' };

function ForecastLeague() {
  const l = usePublished<League>('results/forecast-league.json');
  if (!l.data) return null;
  return (
    <section className="panel">
      <p className="label">Forward forecast league</p>
      <h2>How predictable is the ground? Forecasts written down before the radar exists.</h2>
      <div className="figures three">
        <div className="figure"><span className="label">Forecasts on the record</span><span className="number">{l.data.forecasts_issued.toLocaleString('en-AU')}</span><span className="note">chained, like the decisions above</span></div>
        <div className="figure"><span className="label">Scored so far</span><span className="number">{l.data.forecasts_scored.toLocaleString('en-AU')}</span><span className="note">a forecast is scored once its target date's radar arrives</span></div>
        <div className="figure"><span className="label">Next to score</span><span className="number">{day(l.data.next_target_to_score)}</span><span className="note">plus 9 days and the radar's delay</span></div>
      </div>
      {l.data.forecasts_scored > 0 && (
        <table className="table">
          <thead><tr><th>Days ahead</th><th>Model</th><th>Scored</th><th>Typical miss</th><th>Beats "nothing changes"</th></tr></thead>
          <tbody>{l.data.table.filter((r) => r.scored).map((r) => (
            <tr key={`${r.days_ahead}-${r.model}`}><td>{r.days_ahead}</td><td>{MODEL[r.model] ?? r.model}</td><td>{r.scored}</td>
              <td>{r.typical_miss_mm == null ? '—' : `${r.typical_miss_mm} mm`}</td>
              <td>{r.beats_nothing_changes_share == null ? '—' : `${Math.round(r.beats_nothing_changes_share * 100)}% of the time`}</td></tr>))}
          </tbody>
        </table>
      )}
      <p className="note">Season 1 entrants are two simple baselines. Better models join only by registering first. No claim is made before 100 scored forecasts at a horizon.</p>
    </section>
  );
}

export default function Ledger() {
  const s = usePublished<Summary>('ledger/summary.json');
  const rows = s.data?.latest ?? [];
  const alerts = rows.filter((r) => r.decision === 'alert').length;
  const [q, setQ] = useState('');
  const shown = rows.filter((r) => !q || `${r.site} ${r.decision} ${r.data_through}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <main className="page dusk">
      <Intro href="/ledger" />
      <h1>Decisions written down before the outcome is known.</h1>
      <p className="note">
        Every time new radar arrives, the detector's decision for each watched site is added here. Each entry is chained
        to the one before it, and a daily fingerprint of the chain is saved, so the record cannot be rewritten later.
        Decisions stay private in spirit: no alert here is a public warning.
      </p>
      <LiveLeague />
      <Fold title="Season 1: the first forecast league, two simple forecasters"><ForecastLeague /></Fold>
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
            <Fold title="Newest decision per site" count={rows.length}>
            <input className="search" type="search" placeholder="Search by site, decision or date (YYYY-MM-DD)" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search decisions" />
            <div className="scroll-y">
            <table className="table">
              <thead><tr><th>Site</th><th>Decision</th><th>Score</th><th>Radar to</th><th>Written</th></tr></thead>
              <tbody>
                {shown.map((r) => (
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
            </div>
            <p className="note">Score / threshold. The threshold is set on training data to meet the false-alarm budget; v0 is unvalidated until its held-out test.</p>
            </Fold>
          </section>
        </>
      )}
      <Next href="/ledger" />
    </main>
  );
}
