'use client';
import {useRef, useState} from 'react';
import type {Api} from '../lib/api';
import {useResource} from '../lib/api';
import {compactMoney, dateBR, decimal, money, ratioPercent} from '../lib/format';

type Metric = {id: number; period_end: string; metric_code: string; value: string | null; quality: string; explanation: string; calculation_version: string; inputs: {fact_ids?: number[]; reference_report_id?: number; scope?: string; prudential_observation_id?: number}};
type Metrics = {reference_date: string | null; stale: boolean; metrics: Metric[]};
type Report = {id: number; period_end: string; type: string; version: number; scope: string; source_url: string; disclosed_at: string | null; content_hash: string};
type Fact = {id: number; statement: string; account_code: string; description: string; amount: string; period_start: string; period_end: string; fiscal_order: string};

export const METRIC_NAMES: Record<string, string> = {
  revenue_ttm: 'Receita (12 meses)', net_income_ttm: 'Lucro líquido (12 meses)', operating_profit_ttm: 'Resultado operacional (12 meses)', operating_cashflow_ttm: 'Caixa operacional (12 meses)',
  revenue_quarter: 'Receita do trimestre', net_income_quarter: 'Lucro do trimestre', assets: 'Ativo total', equity: 'Patrimônio líquido', cash: 'Caixa e equivalentes',
  current_assets: 'Ativo circulante', current_liabilities: 'Passivo circulante', net_debt: 'Dívida líquida', roe: 'ROE', net_margin: 'Margem líquida', current_ratio: 'Liquidez corrente',
  cash_conversion: 'Conversão de lucro em caixa', equity_ratio: 'Patrimônio / ativo', net_debt_operating_profit: 'Dívida líquida / resultado operacional', revenue_growth: 'Crescimento da receita',
  income_growth: 'Crescimento do lucro', parent_income_ttm: 'Lucro da controladora (12 meses)', ebitda_ttm: 'EBITDA (12 meses)', fcf_ttm: 'Fluxo de caixa livre (12 meses)', fcf_margin: 'Margem de caixa livre',
  roic: 'ROIC', net_debt_ebitda: 'Dívida líquida / EBITDA', interest_coverage: 'Cobertura de juros', capex_ttm: 'Investimentos (capex, 12 meses)', depreciation_ttm: 'Depreciação (12 meses)',
  interest_ttm: 'Juros (12 meses)', capital_ratio: 'Índice de Basileia', default_ratio: 'Inadimplência',
};
const PERCENT = new Set(['roe', 'net_margin', 'equity_ratio', 'revenue_growth', 'income_growth', 'roic', 'fcf_margin', 'capital_ratio', 'default_ratio']);
const RATIOS = new Set(['current_ratio', 'cash_conversion', 'net_debt_operating_profit', 'net_debt_ebitda', 'interest_coverage']);
const ORDER = ['revenue_ttm', 'net_income_ttm', 'ebitda_ttm', 'fcf_ttm', 'roe', 'roic', 'net_margin', 'fcf_margin', 'net_debt', 'net_debt_ebitda', 'current_ratio', 'interest_coverage', 'revenue_growth', 'income_growth'];

function display(metric: Metric) {
  if (metric.value === null) return '—';
  if (PERCENT.has(metric.metric_code)) return ratioPercent(metric.value);
  if (RATIOS.has(metric.metric_code)) return decimal(metric.value) + '×';
  return compactMoney(metric.value);
}

function Quarterly({metrics}: {metrics: Metric[]}) {
  const quarters = metrics.filter(m => m.metric_code === 'revenue_quarter').slice(0, 12).reverse();
  const income = (end: string) => metrics.find(v => v.metric_code === 'net_income_quarter' && v.period_end === end)?.value ?? null;
  if (!quarters.length) return <p className="muted">Sem trimestres disponíveis.</p>;
  const max = Math.max(...quarters.flatMap(m => [Math.abs(Number(m.value ?? 0)), Math.abs(Number(income(m.period_end) ?? 0))]), 1);
  return (
    <>
      <div className="quarter-chart" role="img" aria-label="Receita e lucro por trimestre; valores na tabela abaixo">
        {quarters.map(m => {
          const profit = income(m.period_end);
          return (
            <div className="quarter-column" key={m.id}>
              <span className="quarter-value">{m.value === null ? '—' : compactMoney(m.value)}</span>
              <div className="quarter-track">
                <div className="quarter-bar" style={{height: `${m.value === null ? 0 : Math.max(2, (Math.abs(Number(m.value)) / max) * 100)}%`}} title="Receita" />
                <div className={`quarter-bar profit ${Number(profit) < 0 ? 'negative' : ''}`} style={{height: `${profit === null ? 0 : Math.max(2, (Math.abs(Number(profit)) / max) * 100)}%`}} title="Lucro" />
              </div>
              <small>{m.period_end.slice(5, 7)}/{m.period_end.slice(2, 4)}</small>
            </div>
          );
        })}
      </div>
      <div className="chart-legend"><span><i style={{background: '#3ca99e'}} />Receita</span><span><i style={{background: '#1d5f8a'}} />Lucro líquido</span></div>
      <table>
        <thead><tr><th>Trimestre</th><th className="num">Receita</th><th className="num">Lucro líquido</th><th className="num">Margem</th></tr></thead>
        <tbody>
          {[...quarters].reverse().map(m => {
            const profit = income(m.period_end);
            return (
              <tr key={m.id}>
                <td>{dateBR(m.period_end)}</td>
                <td className="num">{money(m.value)}</td>
                <td className={`num ${Number(profit) < 0 ? 'down' : ''}`}>{money(profit)}</td>
                <td className="num">{m.value && profit && Number(m.value) > 0 ? ratioPercent(Number(profit) / Number(m.value)) : '—'}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </>
  );
}

export default function CompanyAccounting({api, companyId}: {api: Api; ticker: string; companyId: number; company: unknown}) {
  const metrics = useResource<Metrics>(api, `companies/${companyId}/metrics`);
  const reports = useResource<Report[]>(api, `companies/${companyId}/reports`);
  const [facts, setFacts] = useState<{report: Report; rows: Fact[]} | null>(null);
  const [filter, setFilter] = useState('');
  const controller = useRef<AbortController | null>(null);
  async function inspect(report: Report) {
    controller.current?.abort();
    controller.current = new AbortController();
    try {
      const rows = await api<Fact[]>(`reports/${report.id}/facts?limit=500`, {signal: controller.current.signal});
      setFacts({report, rows});
      setFilter('');
    } catch {
      /* aborted */
    }
  }
  const data = metrics.data;
  const latest = (data?.metrics ?? []).filter(m => m.period_end === data?.reference_date);
  latest.sort((a, b) => (ORDER.indexOf(a.metric_code) + 1 || 99) - (ORDER.indexOf(b.metric_code) + 1 || 99));
  const shownFacts = facts?.rows.filter(f => !filter || (f.description + f.account_code).toLowerCase().includes(filter.toLowerCase())) ?? [];
  return (
    <>
      {metrics.error ? <p className="error">{metrics.error}</p> : null}
      <section className="table">
        <h2>Resultados trimestrais</h2>
        {data ? <Quarterly metrics={data.metrics} /> : <p role="status">Carregando…</p>}
      </section>
      <section>
        <h2>Todos os indicadores · balanço de {dateBR(data?.reference_date, 'indisponível')}</h2>
        {data?.stale ? <p className="data-warning">Balanço ausente ou com mais de 180 dias.</p> : null}
        {latest.length ? (
          <div className="metric-grid">
            {latest.map(metric => (
              <article key={metric.id}>
                <h3>{METRIC_NAMES[metric.metric_code] ?? metric.metric_code}</h3>
                <strong>{display(metric)}</strong>
                <details>
                  <summary>Como foi calculado</summary>
                  <p>{metric.explanation}</p>
                  <small>Fórmula {metric.calculation_version}. Contas usadas: {metric.inputs.fact_ids?.join(', ') || '—'}.</small>
                </details>
              </article>
            ))}
          </div>
        ) : (
          <p className="muted">Os indicadores aparecem após a primeira coleta de balanços da CVM, feita na sincronização diária.</p>
        )}
      </section>
      <section className="table">
        <h2>Balanços publicados</h2>
        <p className="muted">Demonstrações entregues à CVM (ITR trimestral e DFP anual). Retificações aparecem como novas versões.</p>
        <table>
          <thead><tr><th>Balanço</th><th>Documento</th><th>Versão</th><th>Escopo</th><th>Entregue em</th><th /></tr></thead>
          <tbody>
            {(reports.data ?? []).map(r => (
              <tr key={r.id}>
                <td>{dateBR(r.period_end)}</td>
                <td>{r.type === 'DFP' ? 'Anual (DFP)' : 'Trimestral (ITR)'}</td>
                <td>{r.version}</td>
                <td>{r.scope === 'con' ? 'Consolidado' : 'Individual'}</td>
                <td>{dateBR(r.disclosed_at, 'Não informado')}</td>
                <td>
                  <button type="button" onClick={() => inspect(r)}>Ver contas</button>{' '}
                  <a href={r.source_url} target="_blank" rel="noreferrer" title={`SHA-256 ${r.content_hash}`}>Arquivo CVM</a>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {reports.data && !reports.data.length ? <p className="muted">Nenhum balanço coletado ainda.</p> : null}
      </section>
      {facts ? (
        <section className="table">
          <div className="section-heading">
            <h2>Contas do balanço de {dateBR(facts.report.period_end)} ({facts.report.type} v{facts.report.version})</h2>
            <button type="button" onClick={() => setFacts(null)}>Fechar</button>
          </div>
          <label className="filter">
            Filtrar contas
            <input value={filter} onChange={e => setFilter(e.target.value)} placeholder="Ex.: receita, caixa, 3.01" />
          </label>
          <table>
            <thead><tr><th>Demonstração</th><th>Conta</th><th>Descrição</th><th>Período</th><th className="num">Valor</th></tr></thead>
            <tbody>
              {shownFacts.map(f => (
                <tr key={f.id}><td>{f.statement}</td><td>{f.account_code}</td><td>{f.description}</td><td>{dateBR(f.period_start)} a {dateBR(f.period_end)}</td><td className="num">{money(f.amount)}</td></tr>
              ))}
            </tbody>
          </table>
        </section>
      ) : null}
    </>
  );
}
