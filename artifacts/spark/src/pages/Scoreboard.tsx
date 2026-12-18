import { Status } from '@/components/Status';

export default function Scoreboard() {
  return (
    <main className="page dusk">
      <p className="label">Scoreboard</p>
      <h1>How often the warning signs came before a real event.</h1>
      <p className="note">
        Every registered test will be listed here, pass or fail, with its misses and false alarms.
        Real-event, quiet and synthetic tests are always counted separately.
      </p>
      <section className="panel empty">
        <Status kind="none">No registered test has run yet</Status>
        <p className="note">The first tests run in Phase 3, after the data sources and their accuracy checks are in place.</p>
      </section>
    </main>
  );
}
