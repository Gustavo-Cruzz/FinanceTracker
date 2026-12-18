'use client';
import {useCallback, useEffect, useMemo, useState} from 'react';
import {createApi, type Api} from '../lib/api';
import type {HealthSummary, Portfolio, Status} from '../lib/types';
import Dashboard from '../components/dashboard';
import PositionsManager from '../components/positions-manager';
import CompanyView from '../components/company-view';
import Admin from '../components/admin';
import Compare from '../components/compare';
import Contributions from '../components/contributions';

const SESSION_KEY = 'carteira-br-session';

// "Manter conectado" keeps the credential in localStorage (survives closing the browser);
// otherwise it lives in sessionStorage (survives reloads of the same tab only).
function savedSession() {
  try {
    return localStorage.getItem(SESSION_KEY) ?? sessionStorage.getItem(SESSION_KEY);
  } catch {
    return null;
  }
}
function saveSession(credential: string, remember: boolean) {
  try {
    (remember ? localStorage : sessionStorage).setItem(SESSION_KEY, credential);
    (remember ? sessionStorage : localStorage).removeItem(SESSION_KEY);
  } catch {
    /* storage blocked: the session lasts until the page is reloaded */
  }
}
function clearSession() {
  try {
    localStorage.removeItem(SESSION_KEY);
    sessionStorage.removeItem(SESSION_KEY);
  } catch {
    /* nothing stored */
  }
}
const VIEWS = [
  {key: 'visao-geral', label: 'Visão geral'},
  {key: 'carteira', label: 'Carteira'},
  {key: 'aportes', label: 'Aportes'},
  {key: 'empresa', label: 'Empresas'},
  {key: 'comparar', label: 'Comparar'},
  {key: 'admin', label: 'Administração'},
];

function readRoute(): {view: string; ticker: string | null} {
  const [view, ticker] = window.location.hash.replace(/^#\/?/, '').split('/');
  return {view: VIEWS.some(v => v.key === view) ? view : 'visao-geral', ticker: ticker ? decodeURIComponent(ticker).toUpperCase() : null};
}

function Login({onLogin, error, busy}: {onLogin: (user: string, password: string, remember: boolean) => void; error: string; busy: boolean}) {
  return (
    <main className="login">
      <div className="brand">
        <span className="brand-mark" aria-hidden="true">◫</span>
        <span>Carteira <b>BR</b></span>
      </div>
      <h1>Um olhar atento<br />ao seu patrimônio.</h1>
      <p>Acompanhe suas ações, os resultados e a saúde das empresas.</p>
      <form
        onSubmit={e => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          onLogin(String(form.get('user')), String(form.get('password')), form.get('remember') === 'on');
        }}
      >
        <label>Usuário<input name="user" autoComplete="username" required defaultValue="admin" /></label>
        <label>Senha<input name="password" type="password" autoComplete="current-password" required /></label>
        <label className="remember"><input name="remember" type="checkbox" defaultChecked /> Manter conectado neste navegador</label>
        <button className="primary" disabled={busy}>{busy ? 'Entrando…' : 'Entrar na carteira'}</button>
      </form>
      {error ? <p className="error" role="alert">{error}</p> : null}
    </main>
  );
}

export default function Home() {
  const [credential, setCredential] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [route, setRoute] = useState<{view: string; ticker: string | null}>({view: 'visao-geral', ticker: null});
  const [portfolio, setPortfolio] = useState<Portfolio | null>(null);
  const [health, setHealth] = useState<HealthSummary[]>([]);
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const logout = useCallback(() => {
    clearSession();
    setCredential(null);
    setPortfolio(null);
    setStatus(null);
  }, []);
  const api: Api | null = useMemo(() => (credential ? createApi(credential, logout) : null), [credential, logout]);

  const load = useCallback(async (client: Api) => {
    const [portfolioData, healthData, statusData] = await Promise.all([
      client<Portfolio>('portfolio'),
      client<HealthSummary[]>('portfolio/health').catch(() => null),
      client<Status>('status').catch(() => null),
    ]);
    setPortfolio(portfolioData);
    setHealth(healthData ?? []);
    if (statusData) setStatus(statusData);
  }, []);

  const reloadPortfolio = useCallback(async () => {
    if (api) await load(api);
  }, [api, load]);

  // Restore the session (per tab) and the route from the URL.
  useEffect(() => {
    setRoute(readRoute());
    const onHash = () => setRoute(readRoute());
    window.addEventListener('hashchange', onHash);
    const saved = savedSession();
    if (saved) setCredential(saved);
    else setReady(true);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  useEffect(() => {
    if (!api) return;
    load(api)
      .catch(e => setError((e as Error).message))
      .finally(() => setReady(true));
  }, [api, load]);

  // Keep values fresh while the tab is visible: local reads only, no provider quota is spent.
  useEffect(() => {
    if (!api) return;
    const timer = setInterval(() => {
      if (document.visibilityState === 'visible') load(api).catch(() => undefined);
    }, status?.initial_sync_pending ? 20000 : 120000);
    return () => clearInterval(timer);
  }, [api, load, status?.initial_sync_pending]);

  async function login(user: string, password: string, remember: boolean) {
    setBusy(true);
    setError('');
    const encoded = btoa(unescape(encodeURIComponent(`${user}:${password}`)));
    try {
      await load(createApi(encoded, () => undefined));
      saveSession(encoded, remember);
      setCredential(encoded);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function navigate(view: string, ticker?: string) {
    window.location.hash = `/${view}${ticker ? '/' + encodeURIComponent(ticker) : ''}`;
    setError('');
    setNotice('');
    window.scrollTo({top: 0});
  }

  async function refreshQuotes() {
    if (!api) return;
    setRefreshing(true);
    setNotice('');
    try {
      const result = await api<{updated: string[]; errors: string[]}>('quotes/refresh', {method: 'POST', body: {}});
      setNotice(result.updated.length ? `Cotações atualizadas: ${result.updated.join(', ')}.` : 'Nenhuma cotação nova.');
      await load(api);
    } catch (e) {
      setNotice((e as Error).message);
    } finally {
      setRefreshing(false);
    }
  }

  if (!ready) return <main className="login"><p role="status">Carregando…</p></main>;
  if (api && !portfolio && error) {
    // Saved session, but the API failed for a reason other than the credential (401 logs out).
    return (
      <main className="login">
        <p className="error" role="alert">{error}</p>
        <button
          className="primary"
          onClick={() => {
            setError('');
            load(api).catch(e => setError((e as Error).message));
          }}
        >
          Tentar novamente
        </button>
        <button onClick={logout}>Sair</button>
      </main>
    );
  }
  if (!api || !portfolio) return <Login onLogin={login} error={error} busy={busy} />;

  const selected = route.ticker ?? portfolio.positions[0]?.ticker ?? '';
  const title = route.view === 'empresa' ? 'Empresas' : VIEWS.find(v => v.key === route.view)?.label;
  return (
    <div className="shell">
      <aside>
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">◫</span>
          <span>Carteira <b>BR</b></span>
        </div>
        <nav>
          {VIEWS.map(v => (
            <button key={v.key} aria-current={route.view === v.key ? 'page' : undefined} className={route.view === v.key ? 'selected' : ''} onClick={() => navigate(v.key, v.key === 'empresa' ? selected : undefined)}>
              {v.label}
              {v.key === 'admin' && status?.problems ? <span className="nav-badge" title="Etapas com avisos">{status.problems}</span> : null}
            </button>
          ))}
        </nav>
        <button className="logout" onClick={logout}>Sair</button>
        <small>Carteira privada<br />Ações brasileiras</small>
      </aside>
      <main>
        <header>
          <h1>{title}</h1>
          <span className="header-status">
            <i className={status?.market_open ? 'open' : ''} />
            {status?.market_open ? 'Pregão aberto' : 'Pregão fechado'}
            {status?.brapi.token_configured ? ` · cotações brapi (${status.brapi.plan_label})` : ' · fechamento B3'}
          </span>
        </header>
        {status?.initial_sync_pending ? (
          <p className="sync-banner" role="status">
            <span className="spinner" aria-hidden="true" /> Coletando dados dos ativos recém-cadastrados (cotações, balanços CVM e notas). A página se atualiza sozinha.
          </p>
        ) : null}
        {error ? <p className="error" role="alert">{error}</p> : null}
        {notice ? <p className="notice" role="status">{notice}</p> : null}
        {route.view === 'visao-geral' ? <Dashboard api={api} portfolio={portfolio} health={health} status={status} onOpen={t => navigate('empresa', t)} onNavigate={v => navigate(v)} refreshing={refreshing} onRefreshQuotes={refreshQuotes} /> : null}
        {route.view === 'carteira' ? <PositionsManager api={api} portfolio={portfolio} onChanged={() => load(api)} onOpen={t => navigate('empresa', t)} /> : null}
        {route.view === 'aportes' ? <Contributions api={api} onChanged={reloadPortfolio} /> : null}
        {route.view === 'empresa' ? <CompanyView key={selected} api={api} positions={portfolio.positions} ticker={selected} onSelect={t => navigate('empresa', t)} /> : null}
        {route.view === 'comparar' ? <Compare api={api} positions={portfolio.positions} onOpen={t => navigate('empresa', t)} /> : null}
        {route.view === 'admin' ? <Admin api={api} status={status} onReloadStatus={() => load(api).catch(e => setError((e as Error).message))} /> : null}
      </main>
    </div>
  );
}
