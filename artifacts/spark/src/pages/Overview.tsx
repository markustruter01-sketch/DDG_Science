import { useMemo } from 'react';
import { useGetStatus } from '@workspace/api-client-react';
import { Link } from 'wouter';
import { Globe, type GlobePoint } from '@/components/Globe';
import { Status } from '@/components/Status';
import { usePublished } from '@/data/published';
import { cleared, registryVersion, sources } from '@/data/registry';

type WatchMap = { events: GlobePoint[]; slides: GlobePoint[]; counts: Record<'see' | 'thin' | 'blind', number> };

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
  const map = usePublished<WatchMap>('results/watch-map.json').data;
  const points = useMemo(() => map ? [...map.events, ...map.slides] : undefined, [map]);
  const c = data?.counters;
  const run = data?.pipeline;
  const ledgerDays = c?.ledgerStartedAt ? Math.floor((Date.now() - Date.parse(c.ledgerStartedAt)) / 86_400_000) : null;

  return (
    <main className="home">
      <Globe points={points} />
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
        <p className="tour-line">NASA radar, GPS stations and records of real disasters. We test, in public, whether moving ground warns us before it fails.</p>
        <Link href="/sources" className="btn">Take the tour →</Link>
        <p className="note home-run">
          {isError ? <Status kind="problem">Could not read the pipeline's status</Status>
            : !data ? <Status kind="none">Checking</Status>
            : run ? <>Last updated {run.runUrl ? <a href={run.runUrl} target="_blank" rel="noreferrer">{new Date(run.lastRunAt).toLocaleString('en-AU')}</a> : new Date(run.lastRunAt).toLocaleString('en-AU')} · registry {registryVersion}</>
            : 'Not published yet'}
        </p>
      </section>
      {map && (
        <p className="globe-key" aria-label="Site colours">
          <span><i style={{ background: 'var(--ng-ice)' }} />Radar can see it <b>{map.counts.see}</b></span>
          <span><i style={{ background: 'var(--ng-violet)' }} />Too little data <b>{map.counts.thin}</b></span>
          <span><i style={{ background: 'var(--ng-amber)' }} />Blind <b>{map.counts.blind}</b></span>
        </p>
      )}
      <p className="globe-note note">Land outline: Natural Earth. Orbits are illustrative.</p>
    </main>
  );
}
