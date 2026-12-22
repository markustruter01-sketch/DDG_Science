import { Fold } from '@/components/Journey';
import { Status } from '@/components/Status';
import { usePublished } from '@/data/published';

// Detector 3, registered test slow-speedup-v1 (pipeline: watchtower/accuracy/slow_speedup.py). Every number is read from the published result.
const ID = 'slow-speedup-v1';
type R = { verdict: 'PASS' | 'FAIL' | 'INSUFFICIENT'; flags_at_slides: number; slow_downs_at_slides: number; slide_years: number; slides_scored: number;
  judged_sites_total: number; flag_rate_per_slide_year: number; false_alarms_per_site_year: number; blocks_more_speed_ups: number;
  blocks_more_slow_downs: number; sign_test_p: number; locked_at: string; spec_hash: string };

export function SlowSpeedup() {
  const r = usePublished<R>(`results/${ID}.json`);
  if (!r.data) return null;
  const x = r.data;
  return (
    <section className="panel">
      <div className="row top">
        <div><p className="label">Detector 3 · known slow landslides, never seen before the test</p>
          <h2>Can it spot a slow landslide speeding up?</h2></div>
        {x.verdict === 'PASS' ? <Status kind="working">Passed its locked bar</Status>
          : x.verdict === 'FAIL' ? <Status kind="problem">Failed its locked bar</Status> : <Status kind="late">Too little data to judge</Status>}
      </div>
      <p className="finding">
        {x.verdict === 'PASS' ? 'Yes. ' : 'Not shown. '}It flagged <span className="hi">{x.flags_at_slides}</span> speed-ups and found <span className="hi">{x.slow_downs_at_slides}</span> slow-downs of the same size.
        {x.verdict === 'FAIL' && ' That is too close to call it more than noise.'}
      </p>
      <p className="note">Noise makes as many slow-downs as speed-ups, so a real signal needs clearly more speed-ups. {x.slides_scored} of {x.judged_sites_total} judged slides had enough radar data, {x.slide_years} yearly readings in all.</p>
      <Fold title="The numbers, and the rules">
        <table className="table"><tbody>
          <tr><td>Flags per year at slow landslides</td><td>{(100 * x.flag_rate_per_slide_year).toFixed(1)}%</td></tr>
          <tr><td>False flags per year on ordinary ground nearby</td><td>{(100 * x.false_alarms_per_site_year).toFixed(1)}%</td></tr>
          <tr><td>Areas with more speed-ups than slow-downs</td><td>{x.blocks_more_speed_ups}</td></tr>
          <tr><td>Areas with more slow-downs than speed-ups</td><td>{x.blocks_more_slow_downs}</td></tr>
          <tr><td>Chance of a split like this from noise alone</td><td>{(100 * x.sign_test_p).toFixed(0)}% (needed under 5%)</td></tr>
        </tbody></table>
        <p className="note">Locked {new Date(x.locked_at).toLocaleString('en-AU')} before any movement at these slides was read · fingerprint {x.spec_hash.slice(0, 12)} · <a href={`https://github.com/markustruter01-sketch/DDG_Science/blob/main/experiments/registered/${ID}.json`} target="_blank" rel="noreferrer">see the locked rules</a>. A pass would not have meant it warns before a collapse: no collapse dates are known for these slides.</p>
      </Fold>
    </section>
  );
}
