import { Fold } from '@/components/Journey';
import { usePublished } from '@/data/published';
import { day } from '@/data/radar';

// The live forecast league, registered as forecast-league-v2 (pipeline: watchtower/forecast/live_league.py).
type Live = { lines_on_the_chain: number; forecasts_issued: number; forecasts_scored: number; blocks_watched: number; newest_radar_date: string | null;
  next_target_to_score: string | null; failure_shape: { checks: number; over_the_level: number };
  table: { days_ahead: number; model: string; scored: number; typical_miss_mm: number | null; frames: number; frames_won: number | null }[] };
type Practice = { starts: number; table: { days_ahead: number; model: string; frames: number; frames_won: number; typical_miss_mm_slide?: number; typical_miss_mm_ordinary?: number }[] };
const NAME: Record<string, string> = { nothing_changes: 'Nothing changes', same_speed: 'Same speed as last year', robust_speed: 'Steady median speed', fading_speed: 'Speed that fades',
  seasons: 'Trend plus seasons', look_alike: 'Look-alike past moments', reservoir: 'Reservoir network', crowd: 'The crowd (middle of all seven)' };
const mm = (x?: number | null) => (x == null ? '—' : `${x.toFixed(1)} mm`);

export function LiveLeague() {
  const l = usePublished<Live>('results/forecast-league-live.json');
  const p = usePublished<Practice>('results/experiments/forecast_practice_v1.json');
  if (!l.data && !p.data) return null;
  const d = l.data;
  const at = (h: number) => p.data?.table.filter((r) => r.days_ahead === h) ?? [];
  const crowd = at(90).find((r) => r.model === 'crowd');
  return (
    <section className="panel">
      <p className="label">Live forecast league · eight forecasters</p>
      <h2>Which idea predicts the ground best?</h2>
      {d && d.lines_on_the_chain > 0 && (
        <div className="figures four">
          <div className="figure"><span className="label">Forecasts locked in</span><span className="number">{d.forecasts_issued.toLocaleString('en-AU')}</span><span className="note">before we read the radar that marks them</span></div>
          <div className="figure"><span className="label">Areas watched</span><span className="number">{d.blocks_watched}</span><span className="note">around known slow landslides</span></div>
          <div className="figure"><span className="label">Newest radar</span><span className="number">{day(d.newest_radar_date)}</span><span className="note">checked every 3 hours</span></div>
          <div className="figure"><span className="label">Marked so far</span><span className="number">{d.forecasts_scored.toLocaleString('en-AU')}</span><span className="note">first due {day(d.next_target_to_score)}, plus NASA's delay</span></div>
        </div>
      )}
      {d && d.forecasts_scored > 0 && (
        <Fold title="Standings so far (not a claim yet)" open>
          <div className="scroll-x"><table className="table">
            <thead><tr><th>Days ahead</th><th>Forecaster</th><th>Marked</th><th>Typical miss</th><th>Radar frames won</th></tr></thead>
            <tbody>{d.table.filter((r) => r.scored).map((r) => <tr key={`${r.days_ahead}${r.model}`}><td>{r.days_ahead}</td><td>{NAME[r.model] ?? r.model}</td><td>{r.scored}</td>
              <td>{mm(r.typical_miss_mm)}</td><td>{r.frames_won == null ? '—' : `${r.frames_won} of ${r.frames}`}</td></tr>)}</tbody>
          </table></div>
        </Fold>
      )}
      {crowd && <p className="finding">In practice on known history, <span className="hi">the crowd</span> beat "nothing changes" in {crowd.frames_won} of {crowd.frames} radar frames, 90 days ahead.</p>}
      {p.data && (
        <Fold title="Practice results, 90 days ahead">
          <div className="scroll-x"><table className="table">
            <thead><tr><th>Forecaster</th><th>Typical miss, slow slides</th><th>Typical miss, ordinary ground</th><th>Frames won</th></tr></thead>
            <tbody>{at(90).map((r) => <tr key={r.model}><td>{NAME[r.model] ?? r.model}</td><td>{mm(r.typical_miss_mm_slide)}</td><td>{mm(r.typical_miss_mm_ordinary)}</td>
              <td>{r.model === 'nothing_changes' ? '—' : `${r.frames_won} of ${r.frames}`}</td></tr>)}</tbody>
          </table></div>
          <p className="note">Practice is a rehearsal, not proof. {p.data.starts} hidden starts on history already opened.</p>
        </Fold>
      )}
      <p className="note">Nobody is called the winner before 1 April 2027 at the earliest. The bar is strict: with 30 radar frames, a forecaster must win 25. A winner on that first date is unlikely. <a href="https://github.com/markustruter01-sketch/DDG_Science/blob/main/experiments/registered/forecast-league-v2.json" target="_blank" rel="noreferrer">See the locked rules</a>.</p>
    </section>
  );
}
