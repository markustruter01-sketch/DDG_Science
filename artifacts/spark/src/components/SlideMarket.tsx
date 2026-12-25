import { Fold } from '@/components/Journey';
import { usePublished } from '@/data/published';

// Slides scored like stocks (pipeline: watchtower/lab/alpha.py) and crash maths at satellite speed (lab/crash_maths.py). Numbers come from the published files.
type Range = { value: number; range95: [number, number] };
type Beta = { slides: number; slide_years: number; extra_speed_per_100pct_extra_rain: number; range95: [number, number] };
type A = { beta: Beta; beta_on_ordinary_ground: Beta; surges: number; slide_years: number; slides: number; auc: Record<string, Range>; better_baseline: string;
  beats_better_baseline: Record<string, { by: number; range95: [number, number]; signal: boolean }>; top_tenth: Record<string, { surged: number; of: number }> };
type View = { records: number; with_6_countable_passes: number; with_14_for_log_periodic: number; with_50_for_b_value: number; alarm_expected: number; failure_time_right_expected: number; median_blind_days_before_peak: number };
type C = { records: number; run_up_days: { median: number; share_at_least_36_days: number; share_under_6_days: number }; satellite: { every_12_days: View; every_6_days: View } };
const pct = (x: number) => `${Math.round(100 * x)}%`;
const NAME: Record<string, string> = { alpha: 'Movement rain cannot explain ("alpha")', dark: 'Radar signal going dark', alpha_and_dark: 'Both together', rain: 'Rain only', last_speed: 'It was fast last year' };

export function SlideMarket() {
  const a = usePublished<A>('results/experiments/alpha_v1.json').data;
  const c = usePublished<C>('results/experiments/crash_maths_v1.json').data;
  const won = a?.auc && Object.values(a.beats_better_baseline).some((x) => x.signal);
  const rain = a && a.beta.range95[0] > 0;
  return (
    <>
      {a?.auc && (
        <section className="panel">
          <p className="label">Slides as stocks · rain is the market</p>
          <h2>Can we tell which slide will surge next year?</h2>
          <p className="finding">{won ? 'Yes, better than guessing from last year.' : <>Not yet. No score beat the simple guess: <span className="hi">it was fast last year</span>.</>}</p>
          {rain && <p className="finding">Rain does matter. Twice the usual rain goes with slides moving about <span className="hi">{pct(a.beta.extra_speed_per_100pct_extra_rain)}</span> faster.</p>}
          <div className="scroll-x"><table className="table">
            <thead><tr><th>Score</th><th>Ranking skill (50% = coin toss)</th><th>Surged, of the top tenth</th></tr></thead>
            <tbody>{Object.entries(a.auc).sort((x, y) => y[1].value - x[1].value).map(([k, v]) => (
              <tr key={k}><td>{NAME[k] ?? k}</td><td>{pct(v.value)} ({pct(v.range95[0])} to {pct(v.range95[1])})</td><td>{a.top_tenth[k].surged} of {a.top_tenth[k].of}</td></tr>))}</tbody>
          </table></div>
          <Fold title="How it was done">
            <p className="note">A surge is a year at least twice a slide's usual speed and 10 mm a year above it. There were {a.surges} in {a.slide_years} slide-years at {a.slides} slides. Every score uses only years already past. Rules were written before any number was computed.</p>
            <p className="note">Rain link: 95% range {pct(a.beta.range95[0])} to {pct(a.beta.range95[1])}. Ordinary ground, same sums: {pct(a.beta_on_ordinary_ground.extra_speed_per_100pct_extra_rain)} ({pct(a.beta_on_ordinary_ground.range95[0])} to {pct(a.beta_on_ordinary_ground.range95[1])}), no clear link. This is a measurement on the open half of the slides, not a registered test. Rain: gridMET, Climatology Lab (public domain).</p>
          </Fold>
        </section>
      )}
      {c?.satellite && (
        <section className="panel">
          <p className="label">Crash maths · at satellite speed</p>
          <h2>Would the maths of market crashes work from space?</h2>
          <p className="finding">Of {c.satellite.every_12_days.records} ground records of slopes heading for a crisis, a radar passing every 12 days gets enough readings on <span className="hi">{c.satellite.every_12_days.with_14_for_log_periodic}</span>.</p>
          <p className="finding">Simple alarms would catch about {Math.round(c.satellite.every_12_days.alarm_expected)} of the {c.satellite.every_12_days.records}. The failure date would be right for about {Math.round(c.satellite.every_12_days.failure_time_right_expected)}.</p>
          <Fold title="How it was done">
            <p className="note">Ground records were thinned to one reading every 12 days, with our own measured noise. A step over 28 mm cannot be counted by this radar, so each record stops there. With passes every 6 days: {c.satellite.every_6_days.with_14_for_log_periodic} have enough readings, about {Math.round(c.satellite.every_6_days.alarm_expected)} alarms. Another method (the "b-value") needs 50 readings: {c.satellite.every_12_days.with_50_for_b_value} have them at 12 days.</p>
            <p className="note">Across all {c.records} records, the middle run-up lasted {Math.round(c.run_up_days.median)} days; {pct(c.run_up_days.share_under_6_days)} lasted under 6 days. No false-alarm rate is claimed: every slope here did reach a crisis. Four of the records are one cliff (Puigcercós), so the count flatters us. Data: Lei and Sornette 2025, Zenodo 16400500 (CC BY 4.0).</p>
          </Fold>
        </section>
      )}
    </>
  );
}
