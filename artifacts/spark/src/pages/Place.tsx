import { useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'wouter';
import { Fold } from '@/components/Journey';
import { Status } from '@/components/Status';
import { BULGE_M, LIFT, Terrain, type TerrainState } from '@/components/Terrain';
import { TimeChart } from '@/components/charts';
import { N, PLACES_PATH, km, quarter, type Fine, type Place as P, type PlaceDetail } from '@/data/places';
import { usePublished } from '@/data/published';
import { day } from '@/data/radar';

const SIGHT = { see: ['working', 'Radar can see it'], thin: ['late', 'Too little radar data'], blind: ['none', 'Radar is blind here'] } as const;

function View({ p }: { p: PlaceDetail }) {
  const last = p.quarters.length - 1;
  const fine = usePublished<Fine>(p.outline ? `results/places-fine/${p.id}.json` : null).data ?? null;
  const [playing, setPlaying] = useState(false);
  const [clear, setClear] = useState(false);
  const home = p.site_cell[0] * N + p.site_cell[1];
  const [cell, setCell] = useState(home);
  const [at, setAt] = useState(() => { // open at the watched square's last real reading, not on a blank
    for (let i = last; i >= 0; i--) if (p.mm[i][home] != null) return i;
    return last;
  });
  const [state, setState] = useState<TerrainState>('loading');
  useEffect(() => {
    if (!playing) return;
    const id = window.setInterval(() => setAt((i) => { if (i >= last) { setPlaying(false); return i; } return i + 1; }), 260);
    return () => window.clearInterval(id);
  }, [playing, last]);
  const scale = useMemo(() => {
    const v = p.mm.flat().filter((x): x is number => x != null).map(Math.abs).sort((a, b) => a - b);
    return Math.max(20, v[Math.floor(v.length * 0.98)] ?? 20);
  }, [p]);
  const line = p.mm.map((q) => q[cell]);
  const known = line.filter((x): x is number => x != null);
  const end = known[known.length - 1];
  return (
    <>
      <section className="panel terrain-panel">
        {state === 'no-webgl' ? <p className="note">The 3D view needs WebGL, which this browser has switched off. The chart below still works.</p> : (
          <Terrain place={p} fine={fine} at={at} scale={scale} cell={cell} onCell={setCell} onState={setState} clear={clear} />
        )}
        {state === 'flat' && <Status kind="late">The shape of the land did not load, so this is drawn flat. Reload to try again.</Status>}
        <div className="scrubber">
          <button className="btn small" onClick={() => { if (at >= last) setAt(0); setPlaying((x) => !x); }}>{playing ? 'Pause' : 'Play'}</button>
          <input type="range" min={0} max={last} value={at} aria-label="Time" onChange={(e) => { setPlaying(false); setAt(Number(e.target.value)); }} />
          <span className="mono">{quarter(p.quarters[at])}</span>
        </div>
        <div className="stack-key">
          <span><i style={{ background: 'var(--ng-violet)' }} />Moved away from the satellite: drawn sinking</span>
          <span><i style={{ background: 'var(--ng-ice)' }} />Moved towards it: drawn rising</span>
          <button className="linkish" onClick={() => setClear((x) => !x)}>{clear ? 'Show movement' : 'Hide movement'}</button>
        </div>
        <p className="note">Drag to turn, scroll to zoom, tap a square to see its history. Full colour = {scale} mm or more. {p.outline && 'White line: the mapped landslide. '}{fine && `Inside it, readings are ${fine.size_m} m apart, compared with the ground within 500 m. `}The rise and sink is drawn about {(Math.round((BULGE_M * 1000) / scale / 100) * 100).toLocaleString()} times bigger than life, so {scale} mm looks like {BULGE_M} m, and it is blended between squares. Hills are drawn {LIFT} times taller.{state === 'relief' && ' No aerial photo here, so the land is tinted by height.'}</p>
      </section>
      <section className="panel">
        <p className="label">{cell === home ? 'The watched square' : 'The square you picked'} · 480 m wide</p>
        <h2>{end == null ? 'No radar reading held here' : `${Math.abs(end)} mm ${end < 0 ? 'away from' : 'towards'} the satellite${known.length > 1 ? `, ${quarter(p.quarters[line.findIndex((x) => x != null)])} to ${quarter(p.quarters[line.lastIndexOf(end)])}` : ''}`}</h2>
        {cell !== home && <button className="linkish" onClick={() => setCell(home)}>Back to the watched square</button>}
        {end != null && <TimeChart dates={p.quarters.map((q) => `${q}-01`)} cursor={at} unit="mm" lines={[{ label: 'Movement', values: line, color: end < 0 ? 'var(--ng-violet)' : 'var(--ng-ice)' }]} />}
        <Fold title="How to read this">
          <p className="note">Each value is the middle radar reading of three months, compared with the ground around it, so movement shared by the whole 7.7 km area is taken out. {p.kind === 'volcano' && 'A volcano that swells as a whole will look quieter here than it was. '}Radar measures along its own slanted line of sight, not straight up and down, so the rising and sinking in the 3D view is a way of showing it, not a measured height change. Empty squares have no unbroken record. This is history, not a warning.</p>
          <p className="note">Radar: NASA JPL OPERA DISP-S1 (CC BY 4.0), contains modified Copernicus Sentinel data, frame {p.frame}, to {day(p.radar_to)}. Photo: USDA, USGS The National Map: Orthoimagery (United States only). Heights: Terrain Tiles on AWS, including 3DEP, GMTED2010 and SRTM data courtesy of the U.S. Geological Survey. {p.outline && 'Landslide outline: USGS, doi:10.5066/P9OY7FZK.'}</p>
        </Fold>
      </section>
    </>
  );
}

export default function Place() {
  const { id = '' } = useParams<{ id: string }>();
  const all = usePublished<P[]>(PLACES_PATH);
  const p = all.data?.find((x) => x.id === id);
  const d = usePublished<PlaceDetail>(p?.movement ? `results/places/${id}.json` : null);
  const near = useMemo(() => (p ? all.data!.filter((x) => x.id !== p.id).map((x) => ({ x, d: km(p.lat, p.lon, x.lat, x.lon) }))
    .filter((q) => q.d < 200).sort((a, b) => a.d - b.d).slice(0, 40) : []), [all.data, p]);
  if (!p) return <main className="page dusk"><section className="panel empty"><Status kind="none">{all.isLoading ? 'Checking' : 'That place is not on the list'}</Status><Link className="btn" href="/">Back to the globe</Link></section></main>;
  const [kind, word] = SIGHT[p.class];
  return (
    <main className="page dusk wide">
      <p><Link href="/">← Back to the globe</Link></p>
      <div className="row top">
        <div><p className="label">{p.kind} · {Math.abs(p.lat).toFixed(2)}° {p.lat < 0 ? 'S' : 'N'}, {Math.abs(p.lon).toFixed(2)}° {p.lon < 0 ? 'W' : 'E'}</p><h1>{p.title}</h1></div>
        <Status kind={kind}>{word}</Status>
      </div>
      {p.date && <p className="tour-line">{p.kind === 'volcano' ? 'Eruption began' : 'Failed'} {day(p.date)}.</p>}
      {p.area_m2 && <p className="tour-line">A known slow landslide, {(p.area_m2 / 1e6).toFixed(2)} square km, mapped by the USGS.</p>}
      {d.data ? <View key={d.data.id} p={d.data} /> : (
        <section className="panel empty">
          {p.locked ? <><Status kind="none">Locked away for testing</Status><p className="note">We keep this place's movement hidden, so a future detector can be tested on it fairly.</p></>
            : d.isLoading ? <Status kind="none">Checking</Status>
            : d.isError ? <Status kind="problem">Could not read this place's movement</Status>
            : <><Status kind="none">No usable movement record</Status><p className="note">The radar did not hold a steady reading here. That is what blind means: not the same as quiet.</p></>}
        </section>
      )}
      {near.length > 0 && (
        <section className="panel">
          <Fold title="Other places within 200 km" count={near.length} open={!d.data && !d.isLoading}>
            <div className="scroll-y"><table className="table">
              <thead><tr><th>Place</th><th>Distance</th><th>Moved</th></tr></thead>
              <tbody>{near.map(({ x, d: far }) => <tr key={x.id}><td><Link href={`/place/${x.id}`}>{x.title}{x.date ? `, ${day(x.date)}` : ''}</Link></td><td>{Math.round(far)} km</td>
                <td>{x.locked ? 'locked for testing' : x.moved_mm == null ? 'no record' : `${x.moved_mm} mm`}</td></tr>)}</tbody>
            </table></div>
          </Fold>
        </section>
      )}
    </main>
  );
}
