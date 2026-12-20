import { useGetStatus } from '@workspace/api-client-react';
import { Link } from 'wouter';
import { Globe } from '@/components/Globe';
import { Status } from '@/components/Status';
import { cleared, registryVersion, sources } from '@/data/registry';

function Figure({ label, value, note }: { label: string; value: number | null | undefined; note: string }) {
  return (
    <div className="figure">
      <span className="label">{label}</span>
      {value == null ? <Status kind="none">No data yet</Status> : <span className="number">{value.toLocaleString('en-AU')}</span>}
      <span className="note">{note}</span>
    </div>
  );
}

export default function Overview() {
  const { data, isError } = useGetStatus();
  const c = data?.counters;
  const run = data?.pipeline;
  const fromPipeline = c && run ? `Published by the pipeline, ${new Date(run.lastRunAt).toLocaleString('en-AU')}` : 'Filled in once a loader has run';
  const ledgerDays = c?.ledgerStartedAt ? Math.floor((Date.now() - Date.parse(c.ledgerStartedAt)) / 86_400_000) : null;

  return (
    <main className="home">
      <Globe />
      <section className="home-panel glass-photo" aria-label="Headline figures">
        <p className="label">DDG Kestrel · by Digital Dynamics Group</p>
        <h1>Watching slow ground hazards from space, and keeping score in the open.</h1>
        <p className="note">
          Satellites now measure how the ground moves, to the millimetre, across whole continents, and NASA gives the data away free.
          Kestrel reads it alongside GPS stations and catalogues of real landslides and eruptions, and asks one question:
          can the ground's movement warn us before it fails? Every test is locked before it runs, and every miss is shown.
        </p>
        <p className="note">
          Where it stands: the data is loaded and checked, and NASA's radar passed its check against GPS.
          The first simple detectors were tested on real events and failed. Better ones are being built.
        </p>
        <p><Link href="/sources" className="btn">Take the tour: what it takes in →</Link></p>
        <div className="figures">
          <Figure label="Sources catalogued" value={sources.length} note={`Source registry, read ${registryVersion}`} />
          <Figure label="Sources cleared to load" value={cleared.length} note="Licence and details read at the source" />
          <Figure label="Signal series" value={c?.series}
            note={c?.seriesGps != null ? `${(c.seriesGps ?? 0).toLocaleString('en-AU')} GPS (east, north, up), ${(c.seriesRadar ?? 0).toLocaleString('en-AU')} radar line-of-sight` : fromPipeline} />
          <Figure label="Event labels" value={c?.labels} note={c ? 'All grades. Every label keeps its source and date precision.' : fromPipeline} />
          <Figure label="Grade A labels" value={c?.labelsGradeA} note={c ? 'Confirmed, dated to the day. Only these count in headline results.' : fromPipeline} />
          <Figure label="Real-event suites" value={c?.suitesEvent} note={fromPipeline} />
          <Figure label="Quiet suites" value={c?.suitesQuiet} note={fromPipeline} />
          <Figure label="Synthetic suites" value={c?.suitesSynthetic} note={fromPipeline} />
          <Figure label="Days on the forward ledger" value={ledgerDays} note={fromPipeline} />
        </div>
        <div className="row">
          <span className="label">Last pipeline run</span>
          {isError ? <Status kind="problem">Could not read the pipeline's published status</Status>
            : !data ? <Status kind="none">Checking</Status>
            : run ? (
              <Status kind="working">
                {run.runUrl ? <a href={run.runUrl} target="_blank" rel="noreferrer">{new Date(run.lastRunAt).toLocaleString('en-AU')}</a> : new Date(run.lastRunAt).toLocaleString('en-AU')}
              </Status>
            ) : <Status kind="none">The pipeline has not published yet</Status>}
        </div>
      </section>
      <p className="globe-note note">Land outline: Natural Earth. Orbits are illustrative: not live positions, not to scale.</p>
    </main>
  );
}
