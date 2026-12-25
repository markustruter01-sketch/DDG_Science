import { useMemo, useState } from 'react';
import { useGetStatus } from '@workspace/api-client-react';
import { Link, useLocation } from 'wouter';
import { Globe, type GlobePoint } from '@/components/Globe';
import { Status } from '@/components/Status';
import { PLACES_PATH, pick, type Place } from '@/data/places';
import { usePublished } from '@/data/published';
import { cleared, registryVersion, sources } from '@/data/registry';

function Figure({ label, value }: { label: string; value: number | null | undefined }) {
  return (
    <div className="stat">
      <span className="number">{value == null ? '—' : value.toLocaleString('en-AU')}</span>
      <span className="label">{label}</span>
    </div>
  );
}

export default function Overview() {
  const { data, isError } = useGetStatus();
  const [, go] = useLocation();
  const [miss, setMiss] = useState(false);
  const places = usePublished<Place[]>(PLACES_PATH).data;
  const points = useMemo(() => places?.map((p): GlobePoint => [p.lat, p.lon, p.class]), [places]);
  const count = (c: Place['class']) => places?.filter((p) => p.class === c).length;
  const onPick = (lat: number, lon: number) => {
    const p = places && pick(places, lat, lon);
    setMiss(!p);
    return p ? { lat: p.lat, lon: p.lon, go: () => go(`/place/${p.id}`) } : null;
  };
  const c = data?.counters;
  const run = data?.pipeline;
  const ledgerDays = c?.ledgerStartedAt ? Math.floor((Date.now() - Date.parse(c.ledgerStartedAt)) / 86_400_000) : null;

  return (
    <main className="home">
      <Globe points={points} onPick={onPick} />
      <section className="home-stats" aria-label="Headline figures">
        <Figure label="Data sources" value={sources.length} />
        <Figure label="Cleared to use" value={cleared.length} />
        <Figure label="Ground movement records" value={c?.series} />
        <Figure label="Real events catalogued" value={c?.labels} />
        <Figure label="Confirmed to the day" value={c?.labelsGradeA} />
        <Figure label="Real-event test cases" value={c?.suitesEvent} />
        <Figure label="Synthetic test cases" value={c?.suitesSynthetic} />
        <Figure label="Days on the record" value={ledgerDays} />
      </section>
      <section className="home-hero">
        <p className="label">DDG Kestrel · Digital Dynamics Group</p>
        <h1>Watching the ground move, from space.</h1>
        <p className="tour-line">NASA radar, GPS stations and records of real disasters. We show which known slides are moving, and test in public what satellites can and cannot see coming.</p>
        <Link href="/sources" className="btn">Take the tour →</Link>
        <p className="note home-run">
          {isError ? <Status kind="problem">Could not read the pipeline's status</Status>
            : !data ? <Status kind="none">Checking</Status>
            : run ? <>Last updated {run.runUrl ? <a href={run.runUrl} target="_blank" rel="noreferrer">{new Date(run.lastRunAt).toLocaleString('en-AU')}</a> : new Date(run.lastRunAt).toLocaleString('en-AU')} · registry {registryVersion}</>
            : 'Not published yet'}
        </p>
      </section>
      {places && (
        <p className="globe-key" aria-label="Site colours">
          <span><i style={{ background: 'var(--ng-ice)' }} />Radar can see it <b>{count('see')}</b></span>
          <span><i style={{ background: 'var(--ng-violet)' }} />Too little data <b>{count('thin')}</b></span>
          <span><i style={{ background: 'var(--ng-amber)' }} />Blind <b>{count('blind')}</b></span>
        </p>
      )}
      <p className="globe-hint">{miss ? 'Nothing watched near there. Try a coloured dot.' : 'Click a coloured area to fly in'}</p>
      <p className="globe-note note">Land outline: Natural Earth. Orbits are illustrative.</p>
    </main>
  );
}
