import { useGetStatus } from '@workspace/api-client-react';
import { Status } from '@/components/Status';

export default function Ledger() {
  const { data } = useGetStatus();
  const c = data?.counters;
  return (
    <main className="page dusk">
      <p className="label">Forward ledger</p>
      <h1>Decisions written down before the outcome is known.</h1>
      <p className="note">
        Each entry is chained to the one before it, and a daily fingerprint of the chain is saved in the code
        repository. Changing or removing a past entry breaks the chain, so the record cannot be rewritten later.
      </p>
      <section className="panel empty">
        {c ? <Status kind="working">{c.ledgerEntries.toLocaleString('en-AU')} entries</Status> : <Status kind="none">The ledger has not started</Status>}
        <p className="note">It starts in Phase 3, as soon as a first detector exists.</p>
      </section>
    </main>
  );
}
