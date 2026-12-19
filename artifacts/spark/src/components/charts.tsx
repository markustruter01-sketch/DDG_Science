// Small SVG charts in Night Glass colours. Drawn by hand to keep dependencies at zero.
import { useId } from 'react';

const W = 720;

function niceTicks(lo: number, hi: number, n = 5): number[] {
  const span = hi - lo || 1;
  const step0 = span / n;
  const mag = 10 ** Math.floor(Math.log10(step0));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= step0) ?? step0;
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(Math.round(v / step) * step);
  return out;
}

const t = (d: string) => Date.parse(`${d.slice(0, 10)}T00:00:00Z`);

export type Line = { label: string; values: (number | null)[]; color: string; faint?: boolean };

/** Time series: dots on a thin line that breaks at gaps. cursor = index into dates. */
export function TimeChart({ dates, lines, cursor, unit, height = 260 }:
  { dates: string[]; lines: Line[]; cursor?: number; unit: string; height?: number }) {
  const H = height, L = 52, R = 14, T = 14, B = 28;
  const vals = lines.flatMap((l) => l.values).filter((v): v is number => v != null);
  if (!dates.length || !vals.length) return <p className="note">No values to draw yet.</p>;
  const x0 = t(dates[0]), x1 = t(dates[dates.length - 1]) || x0 + 1;
  let lo = Math.min(...vals, 0), hi = Math.max(...vals, 0);
  const pad = (hi - lo || 1) * 0.08; lo -= pad; hi += pad;
  const X = (d: string) => L + ((t(d) - x0) / (x1 - x0 || 1)) * (W - L - R);
  const Y = (v: number) => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  const years: string[] = [];
  for (let y = new Date(x0).getUTCFullYear() + 1; y <= new Date(x1).getUTCFullYear(); y++) years.push(`${y}-01-01`);
  const yticks = niceTicks(lo, hi);
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${lines.map((l) => l.label).join(', ')} over time, ${unit}`}>
      {yticks.map((v) => (
        <g key={v}>
          <line x1={L} x2={W - R} y1={Y(v)} y2={Y(v)} className={v === 0 ? 'axis-zero' : 'grid'} />
          <text x={L - 8} y={Y(v) + 4} textAnchor="end" className="tick">{v}</text>
        </g>
      ))}
      {years.map((d) => (
        <g key={d}>
          <line x1={X(d)} x2={X(d)} y1={T} y2={H - B} className="grid" />
          <text x={X(d)} y={H - 8} textAnchor="middle" className="tick">{d.slice(0, 4)}</text>
        </g>
      ))}
      <text x={12} y={T + 4} className="tick">{unit}</text>
      {lines.map((l) => {
        let path = '', pen = false;
        l.values.forEach((v, i) => {
          if (v == null) { pen = false; return; }
          path += `${pen ? 'L' : 'M'}${X(dates[i]).toFixed(1)},${Y(v).toFixed(1)}`;
          pen = true;
        });
        return (
          <g key={l.label} opacity={l.faint ? 0.35 : 1}>
            <path d={path} fill="none" stroke={l.color} strokeWidth={1.25} strokeOpacity={0.55} />
            {l.values.map((v, i) => v == null ? null : <circle key={i} cx={X(dates[i])} cy={Y(v)} r={2.1} fill={l.color} />)}
          </g>
        );
      })}
      {cursor != null && dates[cursor] && <line x1={X(dates[cursor])} x2={X(dates[cursor])} y1={T} y2={H - B} className="cursor" />}
    </svg>
  );
}

export type Pt = { x: number; y: number; ok: boolean; title: string };

/** Radar vs GPS: 1:1 line and the +-bar band. Points outside the band are amber. */
export function AgreementScatter({ points, bar, unit = 'mm/yr' }: { points: Pt[]; bar: number; unit?: string }) {
  const S = 420, P = 44;
  const m = Math.max(10, ...points.flatMap((p) => [Math.abs(p.x), Math.abs(p.y)])) * 1.1;
  const X = (v: number) => P + ((v + m) / (2 * m)) * (S - 2 * P);
  const Y = (v: number) => S - P - ((v + m) / (2 * m)) * (S - 2 * P);
  const ticks = niceTicks(-m, m, 4);
  return (
    <svg className="chart square" viewBox={`0 0 ${S} ${S}`} role="img" aria-label="Radar against GPS relative velocity for each station pair">
      {ticks.map((v) => (
        <g key={v}>
          <line x1={X(v)} x2={X(v)} y1={P} y2={S - P} className={v === 0 ? 'axis-zero' : 'grid'} />
          <line x1={P} x2={S - P} y1={Y(v)} y2={Y(v)} className={v === 0 ? 'axis-zero' : 'grid'} />
          <text x={X(v)} y={S - P + 16} textAnchor="middle" className="tick">{v}</text>
          <text x={P - 6} y={Y(v) + 4} textAnchor="end" className="tick">{v}</text>
        </g>
      ))}
      <polygon className="band" points={`${X(-m)},${Y(-m + bar)} ${X(m - bar)},${Y(m)} ${X(m)},${Y(m)} ${X(m)},${Y(m - bar)} ${X(-m + bar)},${Y(-m)} ${X(-m)},${Y(-m)}`} />
      <line x1={X(-m)} y1={Y(-m)} x2={X(m)} y2={Y(m)} className="one-to-one" />
      {points.map((p, i) => (
        <circle key={i} cx={X(p.x)} cy={Y(p.y)} r={3.6} className={p.ok ? 'pt' : 'pt pt-out'}><title>{p.title}</title></circle>
      ))}
      <text x={S / 2} y={S - 6} textAnchor="middle" className="tick">GPS, {unit}</text>
      <text x={12} y={S / 2} textAnchor="middle" className="tick" transform={`rotate(-90 12 ${S / 2})`}>Radar, {unit}</text>
    </svg>
  );
}

/** Residual histogram, 1 mm/yr bins, ends collect everything beyond +-15. */
export function ResidualHistogram({ residuals, bar }: { residuals: number[]; bar: number }) {
  const H = 180, L = 30, R = 10, T = 10, B = 26, lim = 15;
  const bins = Array.from({ length: 2 * lim + 2 }, () => 0);
  residuals.forEach((r) => { bins[Math.max(0, Math.min(bins.length - 1, Math.floor(r) + lim + 1))]++; });
  const top = Math.max(1, ...bins);
  const bw = (W - L - R) / bins.length;
  const X = (v: number) => L + (v + lim + 1) * bw;
  const id = useId();
  return (
    <svg className="chart" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="How far each pair's radar velocity was from GPS" id={id}>
      {bins.map((n, i) => {
        const lo = i - lim - 1;
        const out = lo < -bar || lo >= bar;
        const h = (n / top) * (H - T - B);
        return n ? <rect key={i} x={L + i * bw + 1} y={H - B - h} width={bw - 2} height={h} rx={2} className={out ? 'bar bar-out' : 'bar'} /> : null;
      })}
      {[-bar, bar].map((v) => <line key={v} x1={X(v)} x2={X(v)} y1={T} y2={H - B} className="cursor" />)}
      {[-15, -10, -5, 0, 5, 10, 15].map((v) => <text key={v} x={X(v)} y={H - 8} textAnchor="middle" className="tick">{v}</text>)}
      <text x={W - R} y={T + 8} textAnchor="end" className="tick">radar minus GPS, mm/yr</text>
    </svg>
  );
}
