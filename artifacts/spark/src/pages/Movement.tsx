import { useEffect, useMemo, useState } from 'react';
import { RegionMap } from '@/components/RegionMap';
import { Intro, Next } from '@/components/Journey';
import { Status } from '@/components/Status';
import { TimeChart } from '@/components/charts';
import { usePublished } from '@/data/published';
import { ascending, day, frameName, FRAMES_PATH, SERIES_PATH, type ProgressFile, type SeriesFile } from '@/data/radar';

export function RadarProgress({ progress }: { progress: ProgressFile | null | undefined }) {
  if (!progress) return null;
  return (
    <div className="progress-list">
      {Object.entries(progress.frames).map(([id, f]) => {
        const read = f.products_read ?? 0, listed = f.products_listed ?? 0;
        const done = listed > 0 && read >= listed;
        return (
          <div key={id} className="progress-row">
            <span className="label">{frameName(id, f.geometry)} <span className="mono">F{id}</span></span>
            <span className="meter" aria-hidden="true"><span style={{ width: `${listed ? (100 * read) / listed : 0}%` }} /></span>
            <Status kind={f.holes ? 'late' : done ? 'working' : 'none'}>
              {read.toLocaleString('en-AU')} of {listed.toLocaleString('en-AU')} radar files read, to {day(f.last_secondary)}
              {f.holes ? ` · ${f.holes} to retry` : ''}
            </Status>
          </div>
        );
      })}
    </div>
  );
}

export default function Movement() {
  const series = usePublished<SeriesFile>(SERIES_PATH);
  const progress = usePublished<ProgressFile>(FRAMES_PATH);
  const frames = series.data?.frames ?? {};
  const ids = Object.keys(frames).sort((a, b) => Object.keys(frames[b].stations).length - Object.keys(frames[a].stations).length);
  const [frameId, setFrameId] = useState<string>();
  const fid = frameId && frames[frameId] ? frameId : ids[0];
  const fr = fid ? frames[fid] : undefined;
  const dates = fr?.dates ?? [];
  const [idx, setIdx] = useState<number | null>(null);
  const at = idx == null ? dates.length - 1 : Math.min(idx, dates.length - 1);
  const [playing, setPlaying] = useState(false);
  const names = fr ? Object.keys(fr.stations).sort() : [];
  const [sel, setSel] = useState<string>();
  const [cmpChoice, setCmp] = useState<string | null>(null); // null = default: the nearest other station
  const a = sel && fr?.stations[sel] ? sel : names[0];
  const nearest = useMemo(() => {
    if (!fr || !a) return '';
    const p = fr.stations[a];
    const k = Math.cos((p.lat * Math.PI) / 180);
    let best = '', d0 = Infinity;
    for (const n of names) {
      if (n === a) continue;
      const q = fr.stations[n], d = ((q.lon - p.lon) * k) ** 2 + (q.lat - p.lat) ** 2;
      if (d < d0) { d0 = d; best = n; }
    }
    return best;
  }, [fr, a, names.join()]);
  const cmp = cmpChoice ?? nearest;

  useEffect(() => {
    if (!playing) return;
    const id = window.setInterval(() => {
      setIdx((i) => {
        const next = (i ?? 0) + 1;
        if (next >= dates.length) { setPlaying(false); return dates.length - 1; }
        return next;
      });
    }, 90);
    return () => window.clearInterval(id);
  }, [playing, dates.length]);

  const scale = useMemo(() => {
    const v = fr ? Object.values(fr.stations).flatMap((s) => s.mm).filter((x): x is number => x != null).map(Math.abs) : [];
    v.sort((x, y) => x - y);
    return v.length ? v[Math.floor(v.length * 0.95)] : 1; // 95th percentile, so one outlier does not wash out the rest
  }, [fr]);

  const pf = progress.data?.frames ?? {};
  const mapFrames = Object.entries(pf).filter(([, f]) => f.footprint?.length)
    .map(([id, f]) => ({ id, outline: f.footprint!, ascending: ascending(f.geometry ?? frames[id]?.geometry), active: id === fid }));
  const mapStations = names.map((s) => ({ sta: s, lon: fr!.stations[s].lon, lat: fr!.stations[s].lat, mm: fr!.stations[s].mm[at] ?? null }));

  const A = a ? fr!.stations[a].mm : [];
  const B = cmp && fr?.stations[cmp] ? fr.stations[cmp].mm : null;
  const shown = B ? A.map((v, i) => (v == null || B[i] == null ? null : Math.round((v - B[i]!) * 10) / 10)) : A;
  const first = shown.findIndex((v) => v != null);
  let last = -1;
  shown.forEach((v, i) => { if (v != null) last = i; });
  const change = first >= 0 && last > first ? shown[last]! - shown[first]! : null;

  return (
    <main className="page dusk wide">
      <Intro href="/movement" />
      <h1>How the ground moved, seen from orbit.</h1>
      <p className="note">
        Each dot is a GPS station. Its colour is how far the ground there moved along the radar's line of sight since the
        first radar date: <b className="ice">towards the satellite</b> or <b className="violet">away from it</b>.
        Press play to watch it change. Radar: NASA JPL OPERA DISP-S1 (CC BY 4.0, contains modified Copernicus Sentinel data).
      </p>

      {series.isError ? (
        <section className="panel"><Status kind="problem">Could not read the published radar values</Status></section>
      ) : !series.data ? (
        <section className="panel empty">
          <Status kind="none">{series.isLoading ? 'Checking' : 'Radar values are being read'}</Status>
          <p className="note">The radar run reads NASA's files a few hundred at a time. Values appear here after its first publish.</p>
          <RadarProgress progress={progress.data} />
        </section>
      ) : (
        <>
          <div className="chips" role="tablist" aria-label="Radar frame">
            {ids.map((id) => (
              <button key={id} role="tab" aria-selected={id === fid} className="chip"
                onClick={() => { setFrameId(id); setIdx(null); setCmp(null); setPlaying(false); }}>
                {frameName(id, frames[id].geometry)} <span className="mono">F{id}</span>
              </button>
            ))}
          </div>
          <div className="movement">
            <section className="panel map-panel">
              <RegionMap frames={mapFrames} stations={mapStations} scale={scale} selected={a} compare={cmp || undefined}
                onSelect={(s) => { setSel(s); setCmp(null); }} />
              <div className="scrubber">
                <button className="btn small" onClick={() => { if (at >= dates.length - 1) setIdx(0); setPlaying((p) => !p); }}
                  aria-label={playing ? 'Pause' : 'Play through time'}>{playing ? 'Pause' : 'Play'}</button>
                <input type="range" min={0} max={Math.max(0, dates.length - 1)} value={at} aria-label="Date"
                  onChange={(e) => { setPlaying(false); setIdx(Number(e.target.value)); }} />
                <span className="mono">{day(dates[at])}</span>
              </div>
              <p className="note">Full colour = {scale.toFixed(0)} mm or more. Hollow ring = no good radar value on that date.</p>
            </section>
            <section className="panel chart-panel">
              <div className="row tight">
                <label className="field">
                  <span className="label">Station</span>
                  <select value={a} onChange={(e) => { setSel(e.target.value); setCmp(null); }}>{names.map((n) => <option key={n}>{n}</option>)}</select>
                </label>
                <label className="field">
                  <span className="label">Minus station (nearest by default)</span>
                  <select value={cmp} onChange={(e) => setCmp(e.target.value)}>
                    <option value="">None</option>
                    {names.filter((n) => n !== a).map((n) => <option key={n}>{n}</option>)}
                  </select>
                </label>
              </div>
              <TimeChart dates={dates} cursor={at} unit="mm"
                lines={[{ label: B ? `${a} minus ${cmp}` : a ?? '', values: shown, color: B ? 'var(--ng-text)' : 'var(--ng-ice)' }]} />
              <div className="figures three">
                <div className="figure"><span className="label">Change over the record</span>
                  <span className="number">{change == null ? '—' : `${change > 0 ? '+' : ''}${change.toFixed(1)}`}</span>
                  <span className="note">mm, {day(dates[first])} to {day(dates[last])}</span></div>
                <div className="figure"><span className="label">Radar dates</span>
                  <span className="number">{shown.filter((v) => v != null).length.toLocaleString('en-AU')}</span>
                  <span className="note">with a good value, of {dates.length.toLocaleString('en-AU')}</span></div>
                <div className="figure"><span className="label">At the cursor</span>
                  <span className="number">{shown[at] == null ? '—' : shown[at]!.toFixed(1)}</span>
                  <span className="note">mm on {day(dates[at])}</span></div>
              </div>
              <p className="note">
                {B ? 'A difference between two stations in one frame is exact: it does not depend on where NASA put its reference point.'
                  : 'A single station is relative to a reference point NASA chooses, which moves between batches. Pick a second station to see an exact difference.'}
              </p>
            </section>
          </div>
          {progress.data && (
            <section className="panel">
              <h2>Reading progress</h2>
              <RadarProgress progress={progress.data} />
            </section>
          )}
        </>
      )}
      <Next href="/movement" />
    </main>
  );
}
