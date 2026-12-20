import { Link } from 'wouter';

// The tour a first-time visitor takes, in order. The nav uses the same list, so they cannot drift apart.
export const TOUR = [
  { href: '/', label: 'Overview', step: 'What this is', line: 'A free system that watches slow ground hazards from space and keeps score of itself in public.' },
  { href: '/sources', label: 'Sources', step: 'What it takes in', line: 'Every public data source it reads, from NASA radar to landslide catalogues, and the licence for each.' },
  { href: '/movement', label: 'Movement', step: 'What the data looks like', line: 'The ground moving, millimetre by millimetre, as satellite radar sees it.' },
  { href: '/accuracy', label: 'Accuracy', step: 'Can we trust it?', line: 'The radar checked against GPS on the ground, and where it is blind.' },
  { href: '/scoreboard', label: 'Scoreboard', step: 'Does it warn in time?', line: 'Every locked test of the warning engine on real events it never saw, pass or fail.' },
  { href: '/experiments', label: 'Experiments', step: 'What else the data can tell us', line: 'Measurements other industries can use, and what each one is for.' },
  { href: '/ledger', label: 'Ledger', step: 'The record that cannot be rewritten', line: 'Decisions and forecasts written down before the outcome is known.' },
] as const;

export function Intro({ href }: { href: string }) {
  const i = TOUR.findIndex((t) => t.href === href);
  const t = TOUR[i];
  return (
    <div className="tour">
      <p className="label">Step {i + 1} of {TOUR.length} · {t.step}</p>
      <p className="tour-line">{t.line}</p>
    </div>
  );
}

export function Next({ href }: { href: string }) {
  const i = TOUR.findIndex((t) => t.href === href);
  const n = TOUR[i + 1];
  if (!n) return <p className="note tour-next"><Link href="/">Back to the start</Link></p>;
  return (
    <p className="tour-next">
      <span className="label">Next · step {i + 2}</span>
      <Link href={n.href} className="btn">{n.step} →</Link>
    </p>
  );
}

/** A long list that stays folded until asked for, with an optional search box. */
export function Fold({ title, count, children, open = false }: { title: string; count?: number; children: React.ReactNode; open?: boolean }) {
  return (
    <details className="fold" open={open}>
      <summary><span>{title}</span>{count != null && <span className="note">{count.toLocaleString('en-AU')}</span>}</summary>
      <div className="fold-body">{children}</div>
    </details>
  );
}

/** A share bar for the three observability classes. */
export function ShareBar({ see, thin, blind }: { see: number; thin: number; blind: number }) {
  const t = see + thin + blind || 1;
  const pct = (n: number) => `${(100 * n) / t}%`;
  return (
    <>
      <div className="stack" role="img" aria-label={`Could see it ${see}, too little data ${thin}, blind ${blind}`}>
        <span className="s-see" style={{ width: pct(see) }} /><span className="s-thin" style={{ width: pct(thin) }} /><span className="s-blind" style={{ width: pct(blind) }} />
      </div>
      <div className="stack-key">
        <span><i className="s-see" style={{ background: 'var(--ng-ice)' }} />Could see it <b className="hi">{see}</b></span>
        <span><i style={{ background: 'var(--ng-violet)' }} />Too little data <b className="second">{thin}</b></span>
        <span><i style={{ background: 'var(--ng-edge)' }} />Blind <b>{blind}</b></span>
      </div>
    </>
  );
}
