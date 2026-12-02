'use client';
import {useState} from 'react';
import type {Api} from '../lib/api';
import {useResource} from '../lib/api';
import type {Position} from '../lib/types';
import {compactMoney, dateBR, money, percent, quantity, relativeTime, signedMoney, tone} from '../lib/format';
import LineChart from './line-chart';
import {AssetLogo} from './positions-table';
import FundamentalView from './fundamental-view';
import HealthPanel from './health-panel';
import CompanyAccounting from './company-panel';
import FundamentalsHistory from './fundamentals-history';
import BarChart from './bar-chart';

type Quote = {
  quote: {price: string; change: string | null; change_percent: string | null; previous_close: string | null; day_high: string | null; day_low: string | null; week52_high: string | null; week52_low: string | null; volume: string | null; market_cap: string | null; quote_time: string; short_name: string | null; logo_url: string | null} | null;
  close: {date: string; close: string; source: string} | null;
};
type Company = {name: string; sector: string; cnpj: string | null; cvm_code: string | null; isin: string | null; verified_at: string | null};
type PriceRow = {date: string; close: string; source: string};
type Dividends = {available: boolean; per_share_12m: string | null; note: string | null; items: {label: string; rate: string; ex_date: string | null; payment_date: string | null}[]};

const RANGES = [
  {label: '1M', days: 31},
  {label: '3M', days: 92},
  {label: '6M', days: 183},
  {label: '1A', days: 366},
  {label: 'Máx', days: 100000},
];

function PriceHistory({api, ticker, averagePrice}: {api: Api; ticker: string; averagePrice?: string}) {
  const [range, setRange] = useState(92);
  const {data} = useResource<PriceRow[]>(api, `assets/${ticker}/prices`);
  const byDate = new Map<string, PriceRow>();
  // Prefer the official B3 close when two sources share a day.
  for (const row of data ?? []) if (!byDate.has(row.date) || row.source === 'b3-cotahist') byDate.set(row.date, row);
  const cutoff = new Date(Date.now() - range * 86400000).toLocaleDateString('sv-SE');
  const rows = [...byDate.values()].filter(r => r.date >= cutoff).sort((a, b) => a.date.localeCompare(b.date));
  const values = rows.map(r => Number(r.close));
  const change = values.length >= 2 ? (values.at(-1)! / values[0] - 1) * 100 : null;
  return (
    <section>
      <div className="section-heading">
        <div>
          <h2>Cotação</h2>
          <p className="muted">Fechamentos diários, sem ajuste por proventos.</p>
        </div>
        <div className="segmented" role="group" aria-label="Período">
          {RANGES.map(r => (
            <button type="button" key={r.label} className={range === r.days ? 'selected' : ''} onClick={() => setRange(r.days)}>
              {r.label}
            </button>
          ))}
        </div>
      </div>
      {rows.length >= 2 ? (
        <>
          <p className={`period-change ${tone(change)}`}>{percent(change, {signed: true})} no período</p>
          <LineChart
            label={`Cotação de ${ticker}`}
            dates={rows.map(r => r.date)}
            series={[
              {label: ticker, values, color: '#16877e', area: true},
              ...(averagePrice ? [{label: 'Seu preço médio', values: rows.map(() => Number(averagePrice)), color: '#d0813a', dashed: true}] : []),
            ]}
            format={v => money(v)}
            height={220}
          />
          {averagePrice && values.length ? (
            <p className="muted">
              Cotação {Number(values.at(-1)) >= Number(averagePrice) ? 'acima' : 'abaixo'} do seu preço médio de {money(averagePrice)}.
            </p>
          ) : null}
        </>
      ) : (
        <p className="muted">O gráfico aparece com pelo menos dois fechamentos. {data?.length ? `Última cotação: ${money(data[0].close)} em ${dateBR(data[0].date)}.` : ''}</p>
      )}
    </section>
  );
}

function DividendsPanel({api, ticker, position}: {api: Api; ticker: string; position?: Position}) {
  const {data} = useResource<Dividends>(api, `assets/${ticker}/dividends`);
  if (!data) return null;
  if (!data.items.length) {
    return (
      <section>
        <h2>Proventos</h2>
        <p className="muted">{data.note ?? 'Nenhum provento encontrado nos últimos cinco anos.'}</p>
      </section>
    );
  }
  const years = new Map<string, number>();
  for (const d of data.items) {
    const year = (d.ex_date ?? d.payment_date ?? '').slice(0, 4);
    if (year) years.set(year, (years.get(year) ?? 0) + Number(d.rate));
  }
  const thisYear = String(new Date().getFullYear());
  const bars = [...years.entries()].sort(([a], [b]) => a.localeCompare(b)).slice(-6).map(([year, total]) => ({label: year, value: total, color: year === thisYear ? '#7cc4bb' : '#16877e', note: year === thisYear ? 'ano em andamento' : undefined}));
  return (
    <section className="table">
      <h2>Proventos</h2>
      <div className="stat-row">
        <div><span>Por ação em 12 meses</span><strong>{money(data.per_share_12m)}</strong></div>
        {position?.income_12m ? <div><span>Sua renda estimada (12 meses)</span><strong>{money(position.income_12m)}</strong></div> : null}
        {position?.dividend_yield ? <div><span>Dividend yield</span><strong>{percent(position.dividend_yield)}</strong></div> : null}
      </div>
      {bars.length >= 2 ? (
        <>
          <h3>Proventos por ação, por ano (data-com)</h3>
          <BarChart bars={bars} format={v => money(v)} label="Proventos por ação por ano" />
        </>
      ) : null}
      <table>
        <thead>
          <tr><th>Tipo</th><th className="num">Valor por ação</th><th>Data-com</th><th>Pagamento</th></tr>
        </thead>
        <tbody>
          {data.items.slice(0, 12).map((d, i) => (
            <tr key={i}><td>{d.label}</td><td className="num">{money(d.rate)}</td><td>{dateBR(d.ex_date)}</td><td>{dateBR(d.payment_date, 'A definir')}</td></tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Range52({low, high, price}: {low: string | null; high: string | null; price: string}) {
  if (!low || !high || Number(high) <= Number(low)) return null;
  const position = ((Number(price) - Number(low)) / (Number(high) - Number(low))) * 100;
  return (
    <div className="range52" title="Faixa de preço das últimas 52 semanas">
      <span>{money(low)}</span>
      <span className="track"><i style={{left: `${Math.max(0, Math.min(100, position))}%`}} /></span>
      <span>{money(high)}</span>
    </div>
  );
}

export default function CompanyView({api, positions, ticker, onSelect}: {api: Api; positions: Position[]; ticker: string; onSelect: (ticker: string) => void}) {
  const [tab, setTab] = useState<'overview' | 'health' | 'accounting'>('overview');
  const position = positions.find(p => p.ticker === ticker);
  const company = useResource<Company>(api, position ? `assets/${ticker}` : null);
  const quote = useResource<Quote>(api, position ? `assets/${ticker}/quote` : null);
  if (!positions.length) {
    return (
      <section>
        <h2>Nenhuma empresa ainda</h2>
        <p>Adicione uma ação em Carteira para ver cotação, indicadores, saúde financeira e balanços.</p>
      </section>
    );
  }
  if (!position) {
    return <p className="error">{ticker} não está na carteira.</p>;
  }
  const q = quote.data?.quote;
  const price = q?.price ?? position.price;
  return (
    <>
      <div className="company-switch">
        <label>
          Empresa
          <select value={ticker} onChange={e => onSelect(e.target.value)}>
            {positions.map(p => <option key={p.ticker} value={p.ticker}>{p.ticker} · {p.company}</option>)}
          </select>
        </label>
      </div>
      <section className="company-header">
        <div className="company-title">
          <AssetLogo ticker={ticker} url={q?.logo_url ?? position.logo_url} />
          <div>
            <h2>{ticker} <span className="muted">{company.data?.name ?? position.company}</span></h2>
            <p className="muted">{company.data?.sector ?? position.sector}</p>
          </div>
        </div>
        <div className="company-quote">
          <strong>{money(price, 'Sem cotação')}</strong>
          {q?.change_percent ? <span className={tone(q.change_percent)}>{signedMoney(q.change)} ({percent(q.change_percent, {signed: true})})</span> : null}
          <small>{q ? `Atualizada ${relativeTime(q.quote_time)} · atraso do provedor` : position.price_date ? `Fechamento de ${dateBR(position.price_date)}` : 'Aguardando cotação'}</small>
        </div>
        <div className="stat-row">
          <div><span>Sua posição</span><strong>{quantity(position.quantity)} × {money(position.average_price)}</strong></div>
          <div><span>Valor atual</span><strong>{money(position.market_value)}</strong></div>
          <div><span>Resultado</span><strong className={tone(position.unrealized_gain)}>{signedMoney(position.unrealized_gain)} <small>{percent(position.gain_percent, {signed: true})}</small></strong></div>
          {q?.market_cap ? <div><span>Valor de mercado</span><strong>{compactMoney(q.market_cap)}</strong></div> : null}
          {q ? <div><span>Mín. e máx. em 52 semanas</span><Range52 low={q.week52_low} high={q.week52_high} price={q.price} /></div> : null}
        </div>
      </section>
      <div className="subtabs" role="tablist">
        {([['overview', 'Visão geral'], ['health', 'Saúde financeira'], ['accounting', 'Balanços e dados']] as const).map(([key, label]) => (
          <button type="button" role="tab" aria-selected={tab === key} key={key} className={tab === key ? 'selected' : ''} onClick={() => setTab(key)}>
            {label}
          </button>
        ))}
      </div>
      {tab === 'overview' ? (
        <>
          <PriceHistory api={api} ticker={ticker} averagePrice={position.average_price} />
          <FundamentalView api={api} ticker={ticker} />
          <FundamentalsHistory api={api} companyId={position.company_id} />
          <DividendsPanel api={api} ticker={ticker} position={position} />
        </>
      ) : null}
      {tab === 'health' ? <HealthPanel api={api} companyId={position.company_id} /> : null}
      {tab === 'accounting' ? <CompanyAccounting api={api} ticker={ticker} companyId={position.company_id} company={company.data} /> : null}
      {company.data ? (
        <details className="identity">
          <summary>Identificação oficial</summary>
          <p className="muted">
            CNPJ {company.data.cnpj ?? '—'} · Código CVM {company.data.cvm_code ?? '—'} · ISIN {company.data.isin ?? '—'} · Conferido na B3/CVM em {dateBR(company.data.verified_at)}
          </p>
        </details>
      ) : null}
    </>
  );
}

