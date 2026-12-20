import { useState } from 'react';
import { Fold, Intro, Next } from '@/components/Journey';
import { Status } from '@/components/Status';
import { registryVersion, sources, type Source } from '@/data/registry';

const TIERS = [
  { id: 'T1', title: 'Tier 1 · build first', note: 'Ready-made, high volume, core licence.' },
  { id: 'T2', title: 'Tier 2 · breadth', note: 'More work, or narrower coverage.' },
  { id: 'T3', title: 'Tier 3 · our own radar processing', note: 'Last, and only inside free limits.' },
];

function Row({ s }: { s: Source }) {
  const blocked = s.loader_blockers.length;
  return (
    <details className="source">
      <summary>
        <span className="source-name">{s.name}<span className="note">{s.provider}</span></span>
        <span className="note source-gives">{s.gives}</span>
        <span className="mono">{s.licence_class}</span>
        {blocked ? <Status kind="none">{blocked} {blocked === 1 ? 'check' : 'checks'} to do</Status> : <Status kind="working">Cleared to load</Status>}
      </summary>
      <dl>
        <dt>Coverage</dt><dd>{s.coverage}</dd>
        <dt>Time span</dt><dd>{s.span}</dd>
        <dt>Access</dt><dd>{s.access}</dd>
        <dt>Licence</dt><dd>{s.licence_note}</dd>
        <dt>Used for</dt><dd>{s.uses.join(', ')}</dd>
        <dt>How well checked</dt><dd>{s.label}</dd>
        {blocked > 0 && (<><dt>Before a loader is allowed</dt><dd><ul>{s.loader_blockers.map((b) => <li key={b}>{b}</li>)}</ul></dd></>)}
        {s.urls.length > 0 && (<><dt>Read at</dt><dd><ul>{s.urls.map((u) => <li key={u}><a href={u} target="_blank" rel="noreferrer">{u}</a></li>)}</ul></dd></>)}
      </dl>
    </details>
  );
}

export default function Sources() {
  const [q, setQ] = useState('');
  const match = (s: Source) => !q || `${s.name} ${s.provider} ${s.gives}`.toLowerCase().includes(q.toLowerCase());
  return (
    <main className="page dusk">
      <Intro href="/sources" />
      <h1>Every data source, and whether we may use it yet.</h1>
      <p className="note">
        {sources.length} sources catalogued. Facts were read on {registryVersion}. No data is loaded from a source
        until its licence and details have been read at the source itself. Open a row to see what is left to check.
      </p>
      <input className="search" type="search" placeholder="Search sources, e.g. NASA, landslide, GPS" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search sources" />
      {TIERS.map((t, i) => {
        const rows = sources.filter((s) => s.tier === t.id && match(s));
        return (
          <section key={t.id} className="panel">
            <Fold title={`${t.title}. ${t.note}`} count={rows.length} open={i === 0 || !!q}>
              {rows.map((s) => <Row key={s.id} s={s} />)}
            </Fold>
          </section>
        );
      })}
      <Next href="/sources" />
    </main>
  );
}
