import { Link, Route, Switch, Router as WouterRouter, useLocation } from 'wouter';
import Overview from './pages/Overview';
import Sources from './pages/Sources';
import Scoreboard from './pages/Scoreboard';
import Ledger from './pages/Ledger';
import Movement from './pages/Movement';
import Accuracy from './pages/Accuracy';
import Experiments from './pages/Experiments';

const PAGES = [
  { href: '/', label: 'Overview' },
  { href: '/movement', label: 'Movement' },
  { href: '/accuracy', label: 'Accuracy' },
  { href: '/experiments', label: 'Experiments' },
  { href: '/sources', label: 'Sources' },
  { href: '/scoreboard', label: 'Scoreboard' },
  { href: '/ledger', label: 'Ledger' },
];

function Nav() {
  const [location] = useLocation();
  return (
    <header className="topbar">
      <Link href="/" className="lockup" aria-label="DDG Kestrel home">
        <img src={`${import.meta.env.BASE_URL}kestrel-mark.png`} alt="" width={34} height={34} />
        <strong>DDG</strong>
        <span className="lockup-rule" aria-hidden="true" />
        <span className="lockup-product">Kestrel</span>
      </Link>
      <nav className="nav" aria-label="Pages">
        {PAGES.map((p) => (
          <Link key={p.href} href={p.href} aria-current={location === p.href ? 'page' : undefined}>
            {p.label}
          </Link>
        ))}
      </nav>
    </header>
  );
}

function NotFound() {
  return (
    <main className="page dusk">
      <p className="label">Not found</p>
      <h1>That page does not exist.</h1>
      <Link className="btn" href="/">Back to overview</Link>
    </main>
  );
}

export default function App() {
  return (
    <WouterRouter base={import.meta.env.BASE_URL.replace(/\/$/, '')}>
      <Nav />
      <Switch>
        <Route path="/" component={Overview} />
        <Route path="/movement" component={Movement} />
        <Route path="/accuracy" component={Accuracy} />
        <Route path="/experiments" component={Experiments} />
        <Route path="/sources" component={Sources} />
        <Route path="/scoreboard" component={Scoreboard} />
        <Route path="/ledger" component={Ledger} />
        <Route component={NotFound} />
      </Switch>
    </WouterRouter>
  );
}
