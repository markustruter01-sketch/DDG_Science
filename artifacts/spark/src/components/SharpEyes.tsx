import { Fold } from '@/components/Journey';
import { usePublished } from '@/data/published';

// 30 m pixels inside each slide outline against one 480 m square (pipeline: watchtower/lab/fine_sight.py). Numbers come from the published file.
type Share = { slides: number; usable: number; seen: number; seen_share: number; ordinary_ground_share: number };
type F = { same_slides_at_480_m: { usable: number; seen: number; seen_share: number }; same_slides_at_30_m: Record<string, Share>;
  too_small_for_480_m: Record<string, Share>; both_usable: { slides: number; seen_only_at_30: number; seen_only_at_480: number };
  noise_mm_on_ordinary_ground: Record<string, number>; recipes_tried: number; slides_measured: number };
const pct = (x: number) => (x < 0.1 ? `${(100 * x).toFixed(1)}%` : `${Math.round(100 * x)}%`);

export function SharpEyes() {
  const d = usePublished<F>('results/experiments/fine_sight_v1.json').data;
  if (!d?.same_slides_at_30_m) return null;
  const fine = d.same_slides_at_30_m.headline, small = d.too_small_for_480_m.headline, old = d.same_slides_at_480_m;
  return (
    <section className="panel">
      <p className="label">Sharp eyes · 30 m squares inside the mapped outline</p>
      <h2>Does looking closer show more slides moving?</h2>
      <p className="finding">Yes. We now see <span className="hi">{pct(fine.seen_share)}</span> of known slow slides moving, up from {pct(old.seen_share)} with one 480 m square.</p>
      <p className="finding">Ordinary ground of the same shape looks like it moves {pct(fine.ordinary_ground_share)} of the time.</p>
      <p className="finding">Slides too small for the old method: {pct(small.seen_share)} seen moving ({small.seen} of {small.usable}).</p>
      <Fold title="How it was done">
        <p className="note">Each radar pass, the middle value of the good 30 m pixels inside the outline is compared with ordinary ground 60 to 500 m around it. "Seen moving" uses the same rule as the locked test before it. Counts: {fine.seen} of {fine.usable} at 30 m, {old.seen} of {old.usable} at 480 m. Of {d.both_usable.slides} slides usable both ways, {d.both_usable.seen_only_at_30} were seen only at 30 m and {d.both_usable.seen_only_at_480} only at 480 m.</p>
        <p className="note">Noise on ordinary ground: {d.noise_mm_on_ordinary_ground.headline.toFixed(1)} mm from one pass to the next. This is a measurement on the open half of the slides, with rules fixed before reading. It is not a registered test, and seeing a slide move is not a warning. {d.recipes_tried} recipes were tried; the headline was named first. One recipe (the fastest tenth of pixels) flags most ordinary ground too, so it is not used.</p>
      </Fold>
    </section>
  );
}
