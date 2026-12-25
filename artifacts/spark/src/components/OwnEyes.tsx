import { Fold } from '@/components/Journey';
import { usePublished } from '@/data/published';

// Our own processing of NASA's raw radar images against NASA's finished product (pipeline: watchtower/lab/own_sight.py).
type R = { usable: number; seen: number; seen_share: number; ordinary_ground_share: number; middle_spread_of_ordinary_ground_mm_yr: number;
  where_nasa_is_blind: { usable: number; seen: number }; against_nasa: { slides: number; rank_correlation: number; fast_slides: number; fast_middle_ratio_ours_over_nasa: number } };
type W = { short: R; long: R; downhill: R; slides: number; skipped: number; recipes_tried: number };
const pct = (x: number) => (x < 0.1 ? `${(100 * x).toFixed(1)}%` : `${Math.round(100 * x)}%`);

export function OwnEyes() {
  const d = usePublished<W>('results/experiments/own_sight_v3.json').data;
  if (!d?.short) return null;
  const s = d.short, b = s.where_nasa_is_blind;
  return (
    <section className="panel">
      <p className="label">Our own eyes · raw radar, our processing</p>
      <h2>Can we see more than NASA's finished product?</h2>
      <p className="finding">With two years of images we see <span className="hi">{pct(s.seen_share)}</span> of known slow slides moving. Still ground of the same shape: {pct(s.ordinary_ground_share)}.</p>
      <p className="finding">Where NASA's finished product is blind, we see <span className="hi">{b.seen} of {b.usable}</span>.</p>
      <Fold title="How it was done">
        <p className="note">We compare pairs of NASA's raw radar images ourselves, inside each mapped outline, against ground 60 to 500 m around it. "Seen" means moving downhill in both years, at least 10 mm a year and well clear of same-shape patches of still ground. {s.seen} of {s.usable} usable slides, October 2016 to September 2018. The other {d.slides - s.usable} of {d.slides} measured slides had too little clean signal or too few still patches to judge.</p>
        <p className="note">Slides both methods see: same order most of the time (rank match {s.against_nasa.rank_correlation.toFixed(2)}, 1 is perfect). On {s.against_nasa.fast_slides} fast ones ours reads {s.against_nasa.fast_middle_ratio_ours_over_nasa.toFixed(1)} times NASA's speed. We do not yet know which is right.</p>
        <p className="note">A measurement on the open half of the slides, not a registered test, and not a warning. {d.recipes_tried} recipes were tried and this is the third version: the first kept image pairs that were pure static and is withdrawn. Images: NASA JPL OPERA CSLC-S1, contains modified Copernicus Sentinel data.</p>
      </Fold>
    </section>
  );
}
