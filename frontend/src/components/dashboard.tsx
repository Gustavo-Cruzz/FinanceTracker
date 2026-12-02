'use client';
import {useState} from 'react';
import type {Api} from '../lib/api';
import {useResource} from '../lib/api';
import type {HealthSummary, Portfolio, PortfolioHistory, Status} from '../lib/types';
import {compactMoney, money, percent, relativeTime, signedMoney, timeBR, tone} from '../lib/format';
import LineChart from './line-chart';
import PositionsTable from './positions-table';

const RANGES = [
  {label: '1M', days: 31},
  {label: '3M', days: 92},
  {label: '6M', days: 183},
  {label: '1A', days: 366},
];

export function ScoreBadge({score, classification, partial}: {score: string | null; classification: string; partial?: boolean}) {
  const n = score === null ? null : Number(score);
  const level = n === null ? 'none' : n >= 80 ? 'good' : n >= 65 ? 'ok' : n >= 45 ? 'attention' : 'risk';
  return (
    <span className={`score-badge ${level}`} title={partial ? 'Nota calculada com parte dos critérios' : undefined}>
      {n === null ? classification : `${n.toFixed(0)} · ${classification}${partial ? '*' : ''}`}
    </span>
  );
}

function PortfolioEvolution({api, portfolio}: {api: Api; portfolio: Portfolio}) {
  const [range, setRange] = useState(92);
  const {data, loading} = useResource<PortfolioHistory>(api, portfolio.positions.length ? `portfolio/history?days=${range}` : null);
  const points = data?.points ?? [];
  const dates = points.map(p => p.date);
  const values = points.map(p => Number(p.market_value));
  if (portfolio.market_value !== null && points.length) {
    // Close the line with today's live value.
    const today = new Date().toLocaleDateString('sv-SE'); // local YYYY-MM-DD
    if (dates.at(-1) !== today) {
      dates.push(today);
      values.push(Number(portfolio.market_value));
    }
  }
  const first = values[0];
  const last = values.at(-1);
  const change = first && last ? (last / first - 1) * 100 : null;
  return (
    <section className="chart-panel">
      <div className="section-heading">
        <div>
          <h2>Evolução do patrimônio</h2>
          <p className="muted">Suas quantidades atuais aplicadas aos preços de cada dia.</p>
        </div>
        <div className="segmented" role="group" aria-label="Período">
          {RANGES.map(r => (
            <button type="button" key={r.label} className={range === r.days ? 'selected' : ''} onClick={() => setRange(r.days)}>
              {r.label}
            </button>
          ))}
        </div>
      </div>
      {dates.length >= 2 ? (
        <>
          {change !== null ? <p className={`period-change ${tone(change)}`}>{percent(change, {signed: true})} no período</p> : null}
          <LineChart
            label="Evolução do patrimônio no período"
            dates={dates}
            format={v => money(v)}
            series={[
              {label: 'Patrimônio', values, color: '#16877e', area: true},
              {label: 'Capital investido', values: dates.map(() => Number(portfolio.invested)), color: '#8aa3ab', dashed: true},
            ]}
          />
          <small className="muted">Simulação: não considera compras, vendas nem proventos ao longo do período.</small>
        </>
      ) : (
        <div className="chart-empty">
          <div className="chart-empty-icon" aria-hidden="true">⌁</div>
          <strong>{loading ? 'Carregando histórico…' : 'O gráfico aparece com dois dias de cotação'}</strong>
          <p>Com o token gratuito da brapi, o histórico dos últimos meses é carregado assim que você cadastra uma ação.</p>
        </div>
      )}
    </section>
  );
}

function Allocation({portfolio}: {portfolio: Portfolio}) {
  const [mode, setMode] = useState<'asset' | 'sector'>('asset');
  const rows =
    mode === 'asset'
      ? portfolio.positions.filter(p => p.allocation_percent !== null).map(p => ({label: p.ticker, value: Number(p.allocation_percent), amount: p.market_value}))
      : portfolio.by_sector.map(s => ({label: s.sector, value: Number(s.allocation_percent), amount: s.market_value}));
  rows.sort((a, b) => b.value - a.value);
  const top = rows[0];
  return (
    <section className="allocation-panel">
      <div className="section-heading">
        <div>
          <h2>Composição</h2>
          <p className="muted">{mode === 'asset' ? 'Peso de cada ativo' : 'Peso de cada setor'}</p>
        </div>
        <div className="segmented" role="group" aria-label="Agrupar por">
          <button type="button" className={mode === 'asset' ? 'selected' : ''} onClick={() => setMode('asset')}>Ativos</button>
          <button type="button" className={mode === 'sector' ? 'selected' : ''} onClick={() => setMode('sector')}>Setores</button>
        </div>
      </div>
      {rows.length ? (
        <ul className="allocation-list">
          {rows.map(row => (
            <li key={row.label}>
              <span title={row.label}>{row.label}</span>
              <span className="bar"><span style={{width: `${row.value}%`}} /></span>
              <span>{percent(row.value, {digits: 1})}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="muted">A composição aparece quando as posições tiverem cotação.</p>
      )}
      {portfolio.allocation_partial ? <small className="warn-text">Calculada apenas com os ativos que já têm cotação.</small> : null}
      {top && top.value > 25 && mode === 'asset' ? <p className="hint">{top.label} representa {percent(top.value, {digits: 0})} da carteira. Concentração acima de 25% aumenta o risco de um único ativo.</p> : null}
    </section>
  );
}

export default function Dashboard({api, portfolio, health, status, onOpen, onNavigate, refreshing, onRefreshQuotes}: {api: Api; portfolio: Portfolio; health: HealthSummary[]; status: Status | null; onOpen: (ticker: string) => void; onNavigate: (view: string) => void; refreshing: boolean; onRefreshQuotes: () => void}) {
  if (!portfolio.positions.length) {
    return (
      <section className="welcome">
        <h2>Comece cadastrando suas ações</h2>
        <p>Informe o código, a quantidade e o preço médio de cada ação. A Carteira BR busca cotações, balanços da CVM e calcula a saúde financeira de cada empresa automaticamente.</p>
        <button type="button" className="primary" onClick={() => onNavigate('carteira')}>Adicionar primeira ação</button>
        {status && !status.brapi.token_configured ? <p className="muted">Dica: crie um token gratuito em brapi.dev e coloque em BRAPI_TOKEN no arquivo .env para ter cotação durante o pregão e histórico de preços.</p> : null}
      </section>
    );
  }
  const live = portfolio.positions.find(p => p.source === 'brapi' && p.price_time);
  const alerts = health.flatMap(h => h.alerts.map(a => ({...a, tickers: h.tickers})));
  const attention = portfolio.positions.filter(p => p.stale);
  return (
    <>
      <section className="totals">
        <article>
          <h2>Patrimônio</h2>
          <strong>{money(portfolio.market_value, 'Incompleto')}</strong>
          <small>
            {portfolio.complete ? (live ? `Cotação das ${timeBR(live.price_time)} (atraso do provedor)` : 'Pelo último fechamento da B3') : `Com cotação: ${money(portfolio.known_market_value)}`}
          </small>
        </article>
        <article>
          <h2>Resultado</h2>
          <strong className={tone(portfolio.unrealized_gain)}>{signedMoney(portfolio.unrealized_gain)}</strong>
          <small>{percent(portfolio.gain_percent, {signed: true})} sobre {compactMoney(portfolio.invested)} investidos</small>
        </article>
        <article>
          <h2>Hoje</h2>
          <strong className={tone(portfolio.day_change)}>{signedMoney(portfolio.day_change, '—')}</strong>
          <small>{portfolio.day_change_percent !== null ? percent(portfolio.day_change_percent, {signed: true}) : status?.brapi.token_configured ? 'Aguardando cotação do pregão' : 'Requer token brapi'}</small>
        </article>
        <article>
          <h2>Proventos (12 meses)</h2>
          <strong>{portfolio.income_12m !== null ? money(portfolio.income_12m) : '—'}</strong>
          <small>{portfolio.income_12m !== null ? 'Estimativa com as quantidades atuais' : 'Disponível a partir do plano Startup da brapi'}</small>
        </article>
      </section>
      <div className="toolbar-line">
        <span className="muted">
          {status?.brapi.last_quote_at ? `Cotações atualizadas ${relativeTime(status.brapi.last_quote_at)}` : 'Valores pelo fechamento oficial da B3'}
          {status?.market_open ? ' · pregão aberto' : ''}
        </span>
        {status?.brapi.token_configured ? (
          <button type="button" onClick={onRefreshQuotes} disabled={refreshing}>{refreshing ? 'Atualizando…' : 'Atualizar cotações'}</button>
        ) : null}
      </div>
      <div className="dashboard-grid">
        <PortfolioEvolution api={api} portfolio={portfolio} />
        <Allocation portfolio={portfolio} />
      </div>
      <section>
        <div className="section-heading">
          <div>
            <h2>Suas posições</h2>
            <p className="muted">Clique em um ativo para ver a análise completa da empresa.</p>
          </div>
          <button type="button" onClick={() => onNavigate('carteira')}>Gerenciar carteira</button>
        </div>
        <PositionsTable positions={portfolio.positions} onOpen={onOpen} />
      </section>
      <div className="dashboard-grid even">
        <section>
          <h2>Saúde das empresas</h2>
          {health.length ? (
            <ul className="health-list">
              {health.map(h => (
                <li key={h.company_id}>
                  <button type="button" className="link" onClick={() => onOpen(h.tickers[0])}>{h.tickers.join(', ')}</button>
                  <span className="muted">{h.name}</span>
                  <ScoreBadge score={h.score} classification={h.classification} partial={h.partial} />
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">As notas aparecem depois da primeira coleta de balanços da CVM.</p>
          )}
          {health.some(h => h.partial) ? <small className="muted">* Nota parcial: alguns critérios (geralmente valuation) ainda não têm dados.</small> : null}
        </section>
        <section className={alerts.length ? 'health-alerts' : ''}>
          <h2>Alertas</h2>
          {alerts.length ? (
            <ul className="alert-list">
              {alerts.map((a, i) => (
                <li key={i} className={a.severity === 'critical' ? 'critical-text' : ''}>
                  <b>{a.tickers.join(', ')}</b> {a.message}
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">Nenhum alerta nas empresas da carteira.</p>
          )}
          {attention.length ? (
            <p className="warn-text">
              {attention.map(p => p.ticker).join(', ')}: {attention.some(p => !p.price_date) ? 'aguardando primeira cotação' : 'cotação possivelmente atrasada'}.
            </p>
          ) : null}
        </section>
      </div>
    </>
  );
}
