import { useGetStatus } from '@workspace/api-client-react';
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
  const fromPipeline = c ? `Sent by the pipeline, ${new Date(c.receivedAt).toLocaleString('en-AU')}` : 'Sent by the pipeline once it runs';
  const ledgerDays = c?.ledgerStartedAt ? Math.floor((Date.now() - Date.parse(c.ledgerStartedAt)) / 86_400_000) : null;

  return (
    <main className="home">
      <Globe />
      <section className="home-panel glass-photo" aria-label="Headline figures">
        <p className="label">Phase 0 · Foundations</p>
        <h1>Watching slow ground hazards from space, and keeping score in the open.</h1>
        <p className="note">Nothing has been tested yet. These figures fill in as the pipeline runs.</p>
        <div className="figures">
          <Figure label="Sources catalogued" value={sources.length} note={`Source registry, read ${registryVersion}`} />
          <Figure label="Sources cleared to load" value={cleared.length} note="Licence and details read at the source" />
          <Figure label="Signal series" value={c?.series} note={fromPipeline} />
          <Figure label="Event labels" value={c?.labels} note={fromPipeline} />
          <Figure label="Real-event suites" value={c?.suitesEvent} note={fromPipeline} />
          <Figure label="Quiet suites" value={c?.suitesQuiet} note={fromPipeline} />
          <Figure label="Synthetic suites" value={c?.suitesSynthetic} note={fromPipeline} />
          <Figure label="Days on the forward ledger" value={ledgerDays} note={fromPipeline} />
        </div>
        <div className="row">
          <span className="label">Pipeline link</span>
          {isError ? <Status kind="problem">Dashboard server not answering</Status>
            : !data ? <Status kind="none">Checking</Status>
            : data.ingest.lastReceivedAt ? <Status kind="working">Last result received {new Date(data.ingest.lastReceivedAt).toLocaleString('en-AU')}</Status>
            : <Status kind="none">Nothing received yet</Status>}
        </div>
      </section>
      <p className="globe-note note">Land outline: Natural Earth. Orbits are illustrative: not live positions, not to scale.</p>
    </main>
  );
}
