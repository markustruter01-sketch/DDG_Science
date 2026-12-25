import { Fold } from '@/components/Journey';
import { Status } from '@/components/Status';
import { usePublished } from '@/data/published';

// The gate: one real collapse with a published answer (pipeline: watchtower/accuracy/gate.py). Every measured number is read from the published result.
const ID = 'gate-mud-creek-v1';
type R = { verdict: 'PASS' | 'FAIL' | 'INSUFFICIENT'; slide: { moved_mm?: number; speed_before?: number; speed_after?: number }; controls_usable: number; passes_read: number;
  reported_going_dark: { good_pixels: { change_in_ratio_to_ring: number; share_of_controls_less_dark: number } }; locked_at: string; spec_hash: string };
type Own = { verdict: R['verdict']; slide: { moved_mm?: number }; controls_usable: number; passes_read: number; reported_plain_reading: { stats: { moved_mm?: number } }; locked_at: string; spec_hash: string };
const OWN = 'gate-mud-creek-own-v1';
const mm = (x: number | undefined) => (x == null ? '—' : `${Math.abs(Math.round(x))} mm`);

export function Gate() {
  const x = usePublished<R>(`results/${ID}.json`).data;
  const o = usePublished<Own>(`results/${OWN}.json`).data;
  if (!x) return null;
  const dark = x.reported_going_dark.good_pixels;
  return (
    <section className="panel">
      <div className="row top">
        <div><p className="label">The gate · Mud Creek, California, collapsed 20 May 2017</p>
          <h2>Can this radar product see a real run-up at all?</h2></div>
        {x.verdict === 'PASS' ? <Status kind="working">Passed its locked bar</Status> : x.verdict === 'FAIL' ? <Status kind="problem">Failed its locked bar</Status> : <Status kind="late">Too little data to judge</Status>}
      </div>
      {x.verdict === 'FAIL' && <>
        <p className="finding">No. Published studies saw this slide speed up before it fell. NASA's ready-made product shows only <span className="hi">{mm(x.slide.moved_mm)}</span> of movement in the last ten months.</p>
        {o?.verdict === 'FAIL' && <p className="finding">We then processed the raw radar images ourselves and tried once more. That <span className="hi">failed too</span>: {mm(o.slide.moved_mm)}, and no speed-up.</p>}
        <p className="finding">So we have stopped warning tests on this radar. Kestrel shows which slides are moving. It does not warn.</p>
      </>}
      <Fold title="The numbers, and the rules">
        <p className="note">Published average before the collapse: about 230 mm a year along the radar's line of sight (our sum from Handwerger et al. 2019). {x.passes_read} radar passes, 29 July 2016 to 13 May 2017, compared with {x.controls_usable} copies of the same shape on ordinary ground. The bar was 50 mm and a clear speed-up.</p>
        <p className="note">The slide's share of good pixels did collapse{dark.share_of_controls_less_dark >= 0.95 ? ', more than at any comparison patch' : ''}. We do not count that as a warning: NASA estimated those months together with images taken after the fall, so the darkness may come from the future.</p>
        {o && <p className="note">Second attempt, our own processing: {o.passes_read} raw images, {o.controls_usable} still patches, the same bars plus one guard against noise. Read the plain way it shows {mm(o.reported_plain_reading.stats.moved_mm)}. We do not know why the studies saw more. One possible reason: we average the whole outline, and they may have followed its fastest part. Locked {new Date(o.locked_at).toLocaleString('en-AU')} · fingerprint {o.spec_hash.slice(0, 12)} · <a href={`https://github.com/markustruter01-sketch/DDG_Science/blob/main/experiments/registered/${OWN}.json`} target="_blank" rel="noreferrer">see the locked rules</a>.</p>}
        <p className="note">These results are about this one slide and these two ways of processing, not about radar in general. A second case, Rolling Hills Estates, was reviewed and dropped before reading: that slide is too small for 30 m pixels.</p>
        <p className="note">Reviewed independently, then locked {new Date(x.locked_at).toLocaleString('en-AU')} · fingerprint {x.spec_hash.slice(0, 12)} · <a href={`https://github.com/markustruter01-sketch/DDG_Science/blob/main/experiments/registered/${ID}.json`} target="_blank" rel="noreferrer">see the locked rules</a>.</p>
      </Fold>
    </section>
  );
}
