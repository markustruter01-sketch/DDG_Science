import { Route, Switch, Router as WouterRouter, Link } from 'wouter';
import { AppShell } from './components/AppShell';
import Overview from './pages/Overview';
import Sources from './pages/Sources';

function NotFound() {
  return <div className="not-found"><div><div className="page-kicker">Nothing on this feed</div><h1>404</h1><p className="page-description">That page is outside this workspace.</p><Link className="framework-link" href="/" data-testid="link-not-found-home">Back to overview</Link></div></div>;
}

function RoutedView() {
  return (
    <AppShell>
      <Switch>
        <Route path="/" component={Overview} />
        <Route path="/sources" component={Sources} />
        <Route component={NotFound} />
      </Switch>
    </AppShell>
  );
}

function App() {
  return <WouterRouter base={import.meta.env.BASE_URL.replace(/\/$/, '')}><RoutedView /></WouterRouter>;
}

export default App;
