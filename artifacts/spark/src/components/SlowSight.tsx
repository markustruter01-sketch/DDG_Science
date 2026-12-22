import { Fold } from '@/components/Journey';
import { Status } from '@/components/Status';
import { usePublished } from '@/data/published';

// Registered check slow-sight-v1 (pipeline: watchtower/accuracy/slow_sight.py). Every number is read from the published result.
const ID = 'slow-sight-v1';
type R = { verdict: 'PASS' | 'FAIL' | 'INSUFFICIENT'; S_seen_share: number; C_control_share: number; judged_sites_total: number;
  judged_usable_sites: number; sites_total: number; one_site_per_block: { sites: number; seen: number }; locked_at: string; spec_hash: string;
  reported: { S_by_area_third: Record<string, number>; S_by_geometry_band: Record<string, number>; speed_at_seen_sites_mm_yr: number[] | null } };
const pct = (x: number, d = 0) => `${(100 * x).toFixed(d)}%`;

function Bar({ label, value, color }: { label: string; value: number; color: string }) {
  return (
    <div style={{ display: 'grid', gridTemplateColumns: 'minmax(130px, 220px) 1fr 56px', gap: 12, alignItems: 'center', margin: '10px 0' }}>
      <span className="note" style={{ margin: 0 }}>{label}</span>
      <svg width="100%" height="14" role="img" aria-label={`${label}: ${pct(value, 1)}`}>
        <line x1="0" x2="100%" y1="7" y2="7" stroke="var(--ng-edge)" />
        <rect x="0" y="1" width={pct(value, 1)} height="12" rx="3" fill={color} />
        <line x1="50%" x2="50%" y1="0" y2="14" stroke="var(--ng-text)" strokeDasharray="2 2" />
      </svg>
      <span>{pct(value, value < 0.1 ? 1 : 0)}</span>
    </div>
  );
}

export function SlowSight() {
  const r = usePublished<R>(`results/${ID}.json`);
  if (!r.data) return null;
  const x = r.data;
  const seen = Math.round(x.S_seen_share * x.judged_usable_sites);
  return (
    <section className="panel">
      <div className="row top">
        <div><p className="label">Known slow landslides · US West Coast</p>
          <h2>How many slow landslides can the system see moving?</h2></div>
        {x.verdict === 'PASS' ? <Status kind="working">Passed its locked bar</Status>
          : x.verdict === 'FAIL' ? <Status kind="problem">Failed its locked bar</Status> : <Status kind="late">Too little data to judge</Status>}
      </div>
      <p className="finding"><span className="hi">{seen} of {x.judged_usable_sites}</span> with enough radar data. The bar was half.</p>
      <Bar label="Known slow landslides" value={x.S_seen_share} color="var(--ng-ice)" />
      <Bar label="Ordinary ground nearby" value={x.C_control_share} color="var(--ng-violet)" />
      <p className="note">Dashed line = the 50% bar. Another {x.judged_sites_total - x.judged_usable_sites} of {x.judged_sites_total} judged slides had too little radar data to tell.</p>
      <Fold title="What made a difference, and the rules">
        <table className="table">
          <thead><tr><th>Group</th><th>Seen moving</th></tr></thead>
          <tbody>
            {['large third', 'middle third', 'small third'].filter((k) => k in x.reported.S_by_area_third).map((k) => (
              <tr key={k}><td>Size: {k}</td><td>{pct(x.reported.S_by_area_third[k])}</td></tr>))}
            {['good', 'weak'].filter((k) => k in x.reported.S_by_geometry_band).map((k) => (
              <tr key={k}><td>Satellite's viewing angle: {k}</td><td>{pct(x.reported.S_by_geometry_band[k])}</td></tr>))}
          </tbody>
        </table>
        <p className="note">
          {x.reported.speed_at_seen_sites_mm_yr && <>Typical speed at the slides seen: {x.reported.speed_at_seen_sites_mm_yr[0].toFixed(0)} mm/yr along the satellite's line of sight. </>}
          Seen moving = the right direction, at least 5 mm/yr, and the right direction in at least 80% of years. Locked {new Date(x.locked_at).toLocaleString('en-AU')} before
          any movement at these slides was read, after review · fingerprint {x.spec_hash.slice(0, 12)} · <a href={`https://github.com/markustruter01-sketch/DDG_Science/blob/main/experiments/registered/${ID}.json`} target="_blank" rel="noreferrer">see the locked rules</a>.
          Landslide map: USGS, doi:10.5066/P9OY7FZK.
        </p>
      </Fold>
    </section>
  );
}
