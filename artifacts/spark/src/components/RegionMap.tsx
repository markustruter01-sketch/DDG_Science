// Regional map of radar frames and GPS stations. Plain SVG, equal-area-ish (longitude scaled by cos latitude).
// Colour: towards the satellite = Ice, away = Violet. Hollow ring = no value on this date.

export type MapStation = { sta: string; lon: number; lat: number; mm: number | null };
export type MapFrame = { id: string; outline: [number, number][]; ascending: boolean; active: boolean };

export function RegionMap({ frames, stations, scale, selected, compare, onSelect }: {
  frames: MapFrame[];
  stations: MapStation[];
  scale: number; // |mm| that gets full colour
  selected?: string;
  compare?: string;
  onSelect: (sta: string) => void;
}) {
  const pts = frames.flatMap((f) => f.outline).concat(stations.map((s) => [s.lon, s.lat] as [number, number]));
  if (!pts.length) return null;
  const lons = pts.map((p) => p[0]), lats = pts.map((p) => p[1]);
  const lat0 = (Math.min(...lats) + Math.max(...lats)) / 2;
  const k = Math.cos((lat0 * Math.PI) / 180);
  const minX = Math.min(...lons) * k, maxX = Math.max(...lons) * k, minY = -Math.max(...lats), maxY = -Math.min(...lats);
  const pad = 0.15;
  const W = 640, H = Math.round((W * (maxY - minY + 2 * pad)) / (maxX - minX + 2 * pad));
  const X = (lon: number) => ((lon * k - minX + pad) / (maxX - minX + 2 * pad)) * W;
  const Y = (lat: number) => ((-lat - minY + pad) / (maxY - minY + 2 * pad)) * H;
  const grid: number[] = [];
  for (let v = Math.ceil(Math.min(...lons) * 2) / 2; v <= Math.max(...lons); v += 0.5) grid.push(v);
  const gridLat: number[] = [];
  for (let v = Math.ceil(Math.min(...lats) * 2) / 2; v <= Math.max(...lats); v += 0.5) gridLat.push(v);

  return (
    <svg className="region-map" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Radar frames and GPS stations">
      {grid.map((v) => <line key={`x${v}`} x1={X(v)} x2={X(v)} y1={0} y2={H} className="grid" />)}
      {gridLat.map((v) => <line key={`y${v}`} y1={Y(v)} y2={Y(v)} x1={0} x2={W} className="grid" />)}
      {gridLat.filter((v) => Number.isInteger(v)).map((v) => <text key={`t${v}`} x={6} y={Y(v) - 4} className="tick">{v}°N</text>)}
      {grid.filter((v) => Number.isInteger(v)).map((v) => <text key={`u${v}`} x={X(v) + 4} y={H - 6} className="tick">{-v}°W</text>)}
      {frames.map((f) => (
        <polygon key={f.id} points={f.outline.map(([lo, la]) => `${X(lo)},${Y(la)}`).join(' ')}
          className={`footprint ${f.ascending ? 'asc' : 'desc'} ${f.active ? 'active' : ''}`} />
      ))}
      {stations.map((s) => {
        const a = s.mm == null ? 0 : Math.min(1, Math.abs(s.mm) / (scale || 1));
        const fill = s.mm == null ? 'none' : s.mm >= 0 ? 'var(--ng-ice)' : 'var(--ng-violet)';
        const mark = s.sta === selected || s.sta === compare;
        return (
          <g key={s.sta} className="station" onClick={() => onSelect(s.sta)} role="button" tabIndex={0}
            aria-label={`${s.sta}${s.mm == null ? ', no value' : `, ${s.mm.toFixed(1)} mm`}`}
            onKeyDown={(e) => (e.key === 'Enter' || e.key === ' ') && onSelect(s.sta)}>
            <circle cx={X(s.lon)} cy={Y(s.lat)} r={16} fill="transparent" />
            <circle cx={X(s.lon)} cy={Y(s.lat)} r={4 + 6 * a} style={{ fill, fillOpacity: 0.3 + 0.7 * a }}
              stroke={s.mm == null ? 'var(--ng-text-3)' : 'none'} strokeWidth={1.5} />
            {mark && <circle cx={X(s.lon)} cy={Y(s.lat)} r={13} fill="none" stroke="var(--ng-text)" strokeWidth={1.5} />}
            {mark && <text x={X(s.lon) + 16} y={Y(s.lat) + 4} className="map-label">{s.sta}</text>}
          </g>
        );
      })}
    </svg>
  );
}
