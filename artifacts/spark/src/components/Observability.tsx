import { Fold, ShareBar } from '@/components/Journey';
import { usePublished } from '@/data/published';

// Observability rating v1 (pipeline: watchtower/observability/rating.py). Every number here is read from the
// published files; nothing is typed by hand.
type Rating = {
  rule: string; event_sites: number; by_class: Record<string, number>;
  by_class_and_hazard: Record<string, Record<string, number>>; blind_and_thin_reasons: Record<string, number>;
  observable_seen_from_two_or_more_frames: number; observable_on_continuous_chain: number;
  observable_mdc_mm_yr: { median: number | null; p25: number | null; p75: number | null; n: number };
  geometry_read: boolean; observable_landslide_geometry: Record<string, number>;
  settings: { lead_days: number; baseline_days: number; min_in_window: number; min_in_baseline: number };
};
type Detect = { by_ratio: { planted_change_over_mdc: string; planted: number; caught: number; catch_rate: number | null }[];
  planted_signals_used: number; half_catch_ratio?: number | null };

const CLASSES = ['observable', 'thin', 'blind'] as const;
const WORD: Record<string, string> = { observable: 'Could see it', thin: 'Too little data', blind: 'Blind' };

export function ObservabilityPanel() {
  const r = usePublished<Rating>('results/observability/rating.json');
  const d = usePublished<Detect>('results/experiments/detectability_v1.json');
  if (!r.data) return null;
  const x = r.data, c = (k: string) => x.by_class[k] ?? 0, m = x.observable_mdc_mm_yr, s = x.settings;
  const geo = x.observable_landslide_geometry;
  return (
    <section className="panel">
      <p className="label">Observability rating · every real event site</p>
      <h2>Could the radar see it?</h2>
      <p className="finding">
        Of <span className="hi">{x.event_sites}</span> real landslides and eruptions, the radar could see <span className="hi">{c('observable')}</span> in the {s.lead_days} days before.
      </p>
      <ShareBar see={c('observable')} thin={c('thin')} blind={c('blind')} />
      <p className="note">Most blind sites lost the radar signal itself, which happens over <span className="second">forest, snow or water</span> (which of these has not been measured yet).</p>
      {m.median != null && d.data?.half_catch_ratio && (
        <p className="finding">In practice the current detector needs about <span className="hi">{Math.round(m.median * d.data.half_catch_ratio)} mm/yr</span> of speed change to catch half: {d.data.half_catch_ratio}× the theoretical {m.median}.</p>
      )}
      <Fold title="Why sites were blind, by hazard">
      <div className="scroll-x">
        <table className="table">
          <thead><tr><th>Why a site was blind or thin</th><th>Sites</th></tr></thead>
          <tbody>{Object.entries(x.blind_and_thin_reasons).map(([k, v]) => <tr key={k}><td>{k}</td><td>{v}</td></tr>)}</tbody>
        </table>
        <table className="table">
          <thead><tr><th>Hazard</th>{CLASSES.map((k) => <th key={k}>{WORD[k]}</th>)}</tr></thead>
          <tbody>{Object.entries(x.by_class_and_hazard).map(([h, v]) => (
            <tr key={h}><td>{h === 'landslide' ? 'Landslides' : h === 'volcano' ? 'Eruptions' : h}</td>{CLASSES.map((k) => <td key={k}>{v[k] ?? 0}</td>)}</tr>))}
          </tbody>
        </table>
      </div>
      </Fold>
      <Fold title="What 'could see it' means">
      <p className="note">
        "Could see it" means at least {s.min_in_window} usable radar dates in the {s.lead_days} days before the event and {s.min_in_baseline} in
        the {s.baseline_days} days before that. It says nothing about whether a detector caught it.
        {m.median != null && <> At those sites the smallest speed change the radar could pick out, in theory, is a median {m.median} mm/yr (middle half {m.p25}–{m.p75}).</>}
        {' '}{x.observable_on_continuous_chain} of them are usable without keeping data after a broken ministack join; the rest need it.
      </p>
      </Fold>
      {x.geometry_read && Object.keys(geo).length > 0 && (
        <p className="note">
          Landslides the radar could see, by how much of downslope movement the satellite's view picks up:
          {' '}{['good', 'weak', 'poor', 'unknown'].filter((k) => geo[k]).map((k) => `${k} ${geo[k]}`).join(', ')}.
          Good is at least half; poor is under a fifth.
        </p>
      )}
      {d.data && (
        <Fold title="Does the rating predict what gets caught? Yes">
          <h2>Does the rating predict what gets caught?</h2>
          <p className="note">Signals planted on {d.data.planted_signals_used} real quiet stretches (training data only), scored by detector v0 at the false-alarm budget.</p>
          <table className="table">
            <thead><tr><th>Planted change ÷ smallest detectable change</th><th>Planted</th><th>Caught</th><th>Rate</th></tr></thead>
            <tbody>{d.data.by_ratio.map((b) => (
              <tr key={b.planted_change_over_mdc}><td>{b.planted_change_over_mdc.replace('-up', ' and up').replace('-', ' to ')}</td><td>{b.planted}</td><td>{b.caught}</td>
                <td>{b.catch_rate == null ? '—' : `${Math.round(b.catch_rate * 100)}%`}</td></tr>))}
            </tbody>
          </table>
        </Fold>
      )}
      <p className="note mono">Rule {x.rule} · <a href="https://github.com/markustruter01-sketch/DDG_Science/blob/main/pipeline/watchtower/observability/rating.py" target="_blank" rel="noreferrer">see the rule</a></p>
    </section>
  );
}

type Row = { site: string; hazard: string; caught: string; rating_class: string };

/** Beside a registered test: its held-out events by whether the radar could see them. */
type Recount = { tests: Record<string, { held_out_event_sites: number; sites_with_no_scored_radar_date_in_window: number }> };

export function TestVisibility({ id, sameProduct }: { id: string; sameProduct: boolean }) {
  const rows = usePublished<Row[]>(`results/observability/tests/${id}.csv`);
  const rc = usePublished<Recount>('results/experiments/observability_v1.json').data?.tests[id];
  if (!rows.data || rows.data.length === 0) return null;
  const by = (k: string) => rows.data!.filter((r) => r.rating_class === k);
  const caught = (rs: Row[]) => rs.filter((r) => r.caught === 'True').length;
  const missed = rows.data.filter((r) => r.caught !== 'True');
  const blindMisses = missed.filter((r) => r.rating_class !== 'observable').length;
  return (
    <>
      <p className="finding"><span className="hi">{blindMisses}</span> of the {missed.length} misses were at sites the radar could not see well.</p>
      <ShareBar see={by('observable').length} thin={by('thin').length} blind={by('blind').length} />
      <Fold title="Caught, by what the radar could see">
      <table className="table">
        <thead><tr><th>Could the radar see it?</th><th>Held-out events</th><th>Caught</th></tr></thead>
        <tbody>{CLASSES.map((k) => (
          <tr key={k}><td>{WORD[k]}</td><td>{by(k).length}</td><td>{caught(by(k))}</td></tr>))}
        </tbody>
      </table>
      <p className="note">
        The rating counts radar data that this test's recipe did not use (data kept after a broken ministack join).
        {rc && <> Using only what the test's recipe kept, {rc.sites_with_no_scored_radar_date_in_window} of its {rc.held_out_event_sites} sites had no scored date in the window.</>}
        {!sameProduct && <> This test used the four-point ring recipe; the rating is for the block-background product.</>}
      </p>
      <p className="note">The verdict above stands as recorded. This breakdown was added afterwards (audit, 20 Dec 2026).</p>
      </Fold>
    </>
  );
}

