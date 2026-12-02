'use client';
import {useState} from 'react';
import type {Api} from '../lib/api';
import {useResource} from '../lib/api';
import type {Position} from '../lib/types';
import {compactMoney, dateBR, decimal, money, percent, ratioPercent, tone} from '../lib/format';
import LineChart from './line-chart';
import {AssetLogo} from './positions-table';
import {ScoreBadge} from './dashboard';
import {PALETTE} from './fundamentals-history';

type Indicator = {group: string; label: string; value: string; formula: string; unit: string};
type Item = {
  ticker: string;
  company: string;
  sector: string | null;
  logo_url: string | null;
  position: Position;
  indicators: Indicator[];
  reference_date: string | null;
  fair_price: {graham: string | null; bazin: string | null};
  health: {score: string | null; classification: string; partial: boolean};
  prices: {date: string; close: string}[];
  history: Record<string, {date: string; value: string}[]>;
};

// 'high': higher is better; 'low': lower is better; undefined: no ranking.
const DIRECTION: Record<string, 'high' | 'low'> = {
  'P/L': 'low', 'P/VP': 'low', 'P/Receita': 'low', 'P/Ativo': 'low', 'EV/EBITDA': 'low', 'EV/EBIT': 'low', 'P/EBITDA': 'low', 'P/EBIT': 'low',
  'Dívida líquida / EBITDA': 'low', 'Dívida líquida / EBIT': 'low', 'Dívida líquida / patrimônio': 'low', 'Dívida bruta / patrimônio': 'low', 'Passivos / ativos': 'low',
  'Dividend yield 12m': 'high', ROE: 'high', ROA: 'high', ROIC: 'high', 'Margem bruta': 'high', 'Margem EBITDA': 'high', 'Margem EBIT': 'high', 'Margem líquida': 'high',
  'Giro dos ativos': 'high', 'Liquidez corrente': 'high', 'Patrimônio / ativos': 'high', 'CAGR receita 5 anos': 'high', 'CAGR lucro 5 anos': 'high',
};
const GROUPS = ['Valuation', 'Rentabilidade', 'Eficiência', 'Endividamento', 'Crescimento'];
const HISTORY: {code: string; label: string; format: (v: number) => string; scale?: number}[] = [
  {code: 'roe', label: 'ROE', format: v => percent(v, {digits: 1}), scale: 100},
  {code: 'roic', label: 'ROIC', format: v => percent(v, {digits: 1}), scale: 100},
  {code: 'net_margin', label: 'Margem líquida', format: v => percent(v, {digits: 1}), scale: 100},
  {code: 'fcf_margin', label: 'Margem de caixa livre', format: v => percent(v, {digits: 1}), scale: 100},
  {code: 'net_debt_ebitda', label: 'Dívida líquida / EBITDA', format: v => decimal(v, 1) + '×'},
  {code: 'revenue_growth', label: 'Crescimento da receita', format: v => percent(v, {digits: 1, signed: true}), scale: 100},
  {code: 'income_growth', label: 'Crescimento do lucro', format: v => percent(v, {digits: 1, signed: true}), scale: 100},
  {code: 'revenue_ttm', label: 'Receita (12 meses)', format: v => compactMoney(v)},
  {code: 'net_income_ttm', label: 'Lucro (12 meses)', format: v => compactMoney(v)},
];
const RANGES = [
  {label: '1M', days: 31},
  {label: '3M', days: 92},
  {label: '6M', days: 183},
  {label: '1A', days: 366},
];

type Row = {label: string; help?: string; values: (number | null)[]; render: (v: number | null, i: number) => React.ReactNode; direction?: 'high' | 'low'};

function bestIndex(row: Row) {
  if (!row.direction) return -1;
  const present = row.values.map((v, i) => [v, i] as const).filter(([v]) => v !== null) as [number, number][];
  if (present.length < 2) return -1;
  const sorted = [...present].sort((a, b) => (row.direction === 'high' ? b[0] - a[0] : a[0] - b[0]));
  return sorted[0][0] === sorted[1][0] ? -1 : sorted[0][1];
}

function marginTo(fair: string | null, price: string | null) {
  return fair && price ? (Number(fair) / Number(price) - 1) * 100 : null;
}

function Performance({items}: {items: Item[]}) {
  const [range, setRange] = useState(92);
  const cutoff = new Date(Date.now() - range * 86400000).toLocaleDateString('sv-SE');
  const dates = [...new Set(items.flatMap(i => i.prices.filter(p => p.date >= cutoff).map(p => p.date)))].sort();
  const series = items.map((item, index) => {
    const closes = new Map(item.prices.map(p => [p.date, Number(p.close)]));
    const base = dates.map(d => closes.get(d)).find(v => v !== undefined);
    return {label: item.ticker, color: PALETTE[index], values: dates.map(d => (closes.has(d) && base ? (closes.get(d)! / base) * 100 : null))};
  });
  const finals = series.map(s => [...s.values].reverse().find(v => v !== null) ?? null);
  return (
    <section>
      <div className="section-heading">
        <div>
          <h2>Desempenho no período</h2>
          <p className="muted">Cotações normalizadas: todas começam em 100 no primeiro dia do período.</p>
        </div>
        <div className="segmented" role="group" aria-label="Período">
          {RANGES.map(r => <button type="button" key={r.label} className={range === r.days ? 'selected' : ''} onClick={() => setRange(r.days)}>{r.label}</button>)}
        </div>
      </div>
      {dates.length >= 2 ? (
        <>
          <div className="compare-legend">
            {items.map((item, i) => (
              <span key={item.ticker}>
                <i style={{background: PALETTE[i]}} />
                <b>{item.ticker}</b> <span className={tone(finals[i] === null ? null : finals[i]! - 100)}>{finals[i] === null ? '—' : percent(finals[i]! - 100, {signed: true, digits: 1})}</span>
              </span>
            ))}
          </div>
          <LineChart label="Desempenho relativo das ações selecionadas" dates={dates} series={series} format={v => decimal(v, 1)} height={240} />
        </>
      ) : (
        <p className="muted">Sem cotações suficientes no período.</p>
      )}
    </section>
  );
}

function HistoryChart({items}: {items: Item[]}) {
  const [code, setCode] = useState('roe');
  const option = HISTORY.find(h => h.code === code)!;
  const dates = [...new Set(items.flatMap(i => (i.history[code] ?? []).map(p => p.date)))].sort();
  const series = items.map((item, index) => {
    const values = new Map((item.history[code] ?? []).map(p => [p.date, Number(p.value) * (option.scale ?? 1)]));
    return {label: item.ticker, color: PALETTE[index], values: dates.map(d => values.get(d) ?? null)};
  });
  return (
    <section>
      <div className="section-heading">
        <div>
          <h2>Indicador ao longo do tempo</h2>
          <p className="muted">Um ponto por balanço trimestral. Bancos não têm ROIC nem dívida/EBITDA.</p>
        </div>
        <label className="inline-select">
          Indicador
          <select value={code} onChange={e => setCode(e.target.value)}>
            {HISTORY.map(h => <option key={h.code} value={h.code}>{h.label}</option>)}
          </select>
        </label>
      </div>
      {dates.length >= 2 && series.some(s => s.values.some(v => v !== null)) ? (
        <LineChart label={`${option.label} ao longo do tempo`} dates={dates} series={series} format={option.format} height={220} />
      ) : (
        <p className="muted">Sem histórico suficiente desse indicador para as ações escolhidas.</p>
      )}
    </section>
  );
}

export default function Compare({api, positions, onOpen}: {api: Api; positions: Position[]; onOpen: (ticker: string) => void}) {
  const initial = [...positions].sort((a, b) => Number(b.market_value ?? 0) - Number(a.market_value ?? 0)).slice(0, 3).map(p => p.ticker);
  const [selected, setSelected] = useState<string[]>(initial);
  const valid = selected.length >= 2;
  const {data, error, loading} = useResource<{items: Item[]}>(api, valid ? `compare?tickers=${selected.map(encodeURIComponent).join(',')}` : null);

  if (positions.length < 2) {
    return (
      <section>
        <h2>Compare ações lado a lado</h2>
        <p>Cadastre pelo menos duas ações na carteira para compará-las.</p>
      </section>
    );
  }
  function toggle(ticker: string) {
    setSelected(current => (current.includes(ticker) ? current.filter(t => t !== ticker) : current.length >= 4 ? current : [...current, ticker]));
  }
  // Keep the column order stable: the order in which tickers were chosen.
  const items = data ? selected.map(t => data.items.find(i => i.ticker === t)).filter((i): i is Item => Boolean(i)) : [];

  const rows: {section: string; rows: Row[]}[] = [];
  if (items.length) {
    const num = (v: string | null | undefined) => (v === null || v === undefined ? null : Number(v));
    rows.push({
      section: 'Sua posição',
      rows: [
        {label: 'Valor atual', values: items.map(i => num(i.position.market_value)), render: v => money(v)},
        {label: 'Peso na carteira', values: items.map(i => num(i.position.allocation_percent)), render: v => percent(v, {digits: 1})},
        {label: 'Resultado', values: items.map(i => num(i.position.gain_percent)), render: (v, i) => <span className={tone(v)}>{percent(v, {signed: true})}<small>{money(items[i].position.unrealized_gain)}</small></span>, direction: 'high'},
        {label: 'Hoje', values: items.map(i => num(i.position.day_change_percent)), render: v => <span className={tone(v)}>{percent(v, {signed: true})}</span>, direction: 'high'},
        {label: 'Renda de proventos (12 meses)', values: items.map(i => num(i.position.income_12m)), render: v => money(v), direction: 'high'},
      ],
    });
    rows.push({
      section: 'Preço',
      rows: [
        {label: 'Cotação', values: items.map(i => num(i.position.price)), render: v => money(v)},
        {label: 'Margem até o preço justo de Graham', help: 'Positivo: cotação abaixo do preço justo.', values: items.map(i => marginTo(i.fair_price.graham, i.position.price)), render: (v, i) => <span className={tone(v)}>{percent(v, {signed: true, digits: 1})}<small>{money(items[i].fair_price.graham)}</small></span>, direction: 'high'},
        {label: 'Margem até o preço teto de Bazin', help: 'Positivo: cotação abaixo do preço teto.', values: items.map(i => marginTo(i.fair_price.bazin, i.position.price)), render: (v, i) => <span className={tone(v)}>{percent(v, {signed: true, digits: 1})}<small>{money(items[i].fair_price.bazin)}</small></span>, direction: 'high'},
      ],
    });
    rows.push({
      section: 'Saúde financeira',
      rows: [{label: 'Nota de saúde', values: items.map(i => num(i.health.score)), render: (_v, i) => <ScoreBadge score={items[i].health.score} classification={items[i].health.classification} partial={items[i].health.partial} />, direction: 'high'}],
    });
    for (const group of GROUPS) {
      const labels = [...new Set(items.flatMap(i => i.indicators.filter(ind => ind.group === group).map(ind => ind.label)))];
      if (!labels.length) continue;
      rows.push({
        section: group,
        rows: labels.map(label => {
          const found = items.map(i => i.indicators.find(ind => ind.label === label));
          const unit = found.find(Boolean)?.unit ?? 'ratio';
          return {
            label,
            help: found.find(Boolean)?.formula,
            values: found.map(f => (f ? Number(f.value) : null)),
            render: v => (v === null ? '—' : unit === 'percent' ? ratioPercent(v) : unit === 'money' ? money(v) : decimal(v) + '×'),
            direction: DIRECTION[label],
          };
        }),
      });
    }
  }

  return (
    <>
      <section>
        <h2>Escolha de 2 a 4 ações</h2>
        <div className="chips" role="group" aria-label="Ações para comparar">
          {positions.map(p => {
            const on = selected.includes(p.ticker);
            const index = selected.indexOf(p.ticker);
            return (
              <button type="button" key={p.ticker} aria-pressed={on} className={on ? 'chip on' : 'chip'} disabled={!on && selected.length >= 4} onClick={() => toggle(p.ticker)} style={on ? {borderColor: PALETTE[index], boxShadow: `inset 0 0 0 1px ${PALETTE[index]}`} : undefined}>
                {on ? <i style={{background: PALETTE[index]}} /> : null}
                {p.ticker}
              </button>
            );
          })}
        </div>
        {!valid ? <p className="warn-text">Selecione pelo menos duas ações.</p> : null}
        {loading ? <p role="status" className="muted">Carregando comparação…</p> : null}
        {error ? <p className="error">{error}</p> : null}
      </section>
      {items.length >= 2 ? (
        <>
          <Performance items={items} />
          <section className="table compare-table">
            <h2>Lado a lado</h2>
            <p className="muted">O melhor valor de cada linha fica destacado. Indicadores calculados com o último balanço de cada empresa; passe o mouse sobre o nome para ver a fórmula.</p>
            {new Set(items.map(i => i.sector)).size > 1 ? <p className="hint">As ações são de setores diferentes. Múltiplos e margens variam muito entre setores (bancos, por exemplo, têm P/Ativo e margens naturalmente distintos); use o destaque como referência, não como veredito.</p> : null}
            <table>
              <thead>
                <tr>
                  <th />
                  {items.map((item, i) => (
                    <th key={item.ticker} className="num">
                      <button type="button" className="asset-cell compare-head" onClick={() => onOpen(item.ticker)} style={{borderColor: PALETTE[i]}}>
                        <AssetLogo ticker={item.ticker} url={item.logo_url} />
                        <span>
                          <b>{item.ticker}</b>
                          <small>{item.sector}</small>
                        </span>
                      </button>
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map(group => (
                  <Group key={group.section} section={group.section} rows={group.rows} columns={items.length} />
                ))}
                <tr className="compare-section"><td colSpan={items.length + 1}>Dados</td></tr>
                <tr>
                  <td>Balanço de referência</td>
                  {items.map(i => <td key={i.ticker} className="num">{dateBR(i.reference_date)}</td>)}
                </tr>
              </tbody>
            </table>
          </section>
          <HistoryChart items={items} />
        </>
      ) : null}
    </>
  );
}

function Group({section, rows, columns}: {section: string; rows: Row[]; columns: number}) {
  return (
    <>
      <tr className="compare-section"><td colSpan={columns + 1}>{section}</td></tr>
      {rows.map(row => {
        const best = bestIndex(row);
        return (
          <tr key={row.label}>
            <td title={row.help}>{row.label}</td>
            {row.values.map((v, i) => (
              <td key={i} className={`num ${best === i ? 'best' : ''}`}>
                {v === null && !row.label.startsWith('Nota') ? '—' : row.render(v, i)}
              </td>
            ))}
          </tr>
        );
      })}
    </>
  );
}
