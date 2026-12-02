'use client';
import {useRef, useState} from 'react';
import type {Api} from '../lib/api';
import {useResource} from '../lib/api';
import {dateBR, decimal, ratioPercent} from '../lib/format';

type Peer = {cvm_code: string; name: string; value: string};
type Metric = {metric_code: string; company_value: string | null; median: string | null; minimum: string | null; maximum: string | null; sample_count: number; eligible_peers: number; excluded_count: number; excluded_cvm_codes: string[]; peers: Peer[]; note: string};
type Benchmark = {available: boolean; id?: number; sector?: string; reference_date?: string; stale?: boolean; scope: string; metrics: Metric[]; note?: string};
type AuditFact = {source_url: string; version: number; fact: {statement: string; account_code: string; description: string; amount: string; period_start: string; period_end: string}};

const LABELS: Record<string, string> = {roe: 'ROE', roic: 'ROIC', net_margin: 'Margem líquida', net_debt_ebitda: 'Dívida líquida / EBITDA', fcf_margin: 'Margem de caixa livre', revenue_growth: 'Crescimento da receita', income_growth: 'Crescimento do lucro', equity_ratio: 'Patrimônio / ativo'};
// For debt, lower is better; for everything else, higher is better.
const LOWER_IS_BETTER = new Set(['net_debt_ebitda']);
const format = (value: string | null, code: string) => (value === null ? '—' : code === 'net_debt_ebitda' ? decimal(value) + '×' : ratioPercent(value));

function verdict(row: Metric) {
  if (row.company_value === null || row.median === null || row.sample_count < 3) return null;
  const better = LOWER_IS_BETTER.has(row.metric_code) ? Number(row.company_value) < Number(row.median) : Number(row.company_value) > Number(row.median);
  return better ? <span className="up">Melhor que a mediana</span> : <span className="down">Pior que a mediana</span>;
}

export default function SectorComparison({api, companyId}: {api: Api; companyId: number}) {
  const {data, error} = useResource<Benchmark>(api, `companies/${companyId}/benchmark`);
  const [selected, setSelected] = useState<string | null>(null);
  const [audit, setAudit] = useState<{name: string; facts: AuditFact[]} | null>(null);
  const controller = useRef<AbortController | null>(null);
  async function inspect(peer: Peer) {
    if (!data?.id) return;
    controller.current?.abort();
    controller.current = new AbortController();
    try {
      const payload = await api<{member: {facts: Record<string, AuditFact>}}>(`benchmarks/${data.id}/provenance?cvm_code=${encodeURIComponent(peer.cvm_code)}`, {signal: controller.current.signal});
      setAudit({name: peer.name, facts: Object.values(payload.member.facts)});
    } catch {
      /* aborted or unavailable */
    }
  }
  if (error) return <section><h2>Comparação com o setor</h2><p className="error">{error}</p></section>;
  if (!data) return null;
  const metric = data.metrics.find(m => m.metric_code === selected);
  return (
    <section className="table">
      <h2>Comparação com o setor</h2>
      {!data.available ? (
        <p className="muted">{data.note}</p>
      ) : (
        <>
          <p className="muted">
            Comparação com as demais companhias abertas do setor <b>{data.sector}</b> na CVM, no balanço de {dateBR(data.reference_date)}. A mediana exige pelo menos três empresas com dados.
          </p>
          {data.stale ? <p className="data-warning">Comparação com dados antigos.</p> : null}
          <table>
            <thead>
              <tr><th>Indicador</th><th className="num">Empresa</th><th className="num">Mediana do setor</th><th>Posição</th><th className="num">Empresas</th><th /></tr>
            </thead>
            <tbody>
              {data.metrics.map(row => (
                <tr key={row.metric_code}>
                  <td>{LABELS[row.metric_code] ?? row.metric_code}</td>
                  <td className="num">{format(row.company_value, row.metric_code)}</td>
                  <td className="num">{row.sample_count < 3 ? 'Amostra pequena' : format(row.median, row.metric_code)}</td>
                  <td>{verdict(row)}</td>
                  <td className="num">{row.sample_count}</td>
                  <td><button type="button" onClick={() => { setSelected(row.metric_code); setAudit(null); }}>Ver empresas</button></td>
                </tr>
              ))}
            </tbody>
          </table>
          {metric ? (
            <>
              <h3>{LABELS[metric.metric_code]}: empresas comparadas</h3>
              <p className="muted">Faixa: {format(metric.minimum, metric.metric_code)} a {format(metric.maximum, metric.metric_code)}. {metric.excluded_count ? `${metric.excluded_count} empresas sem dado comparável ficaram de fora.` : ''}</p>
              <table>
                <thead><tr><th>Companhia</th><th className="num">Valor</th><th /></tr></thead>
                <tbody>
                  {[...metric.peers].sort((a, b) => Number(b.value) - Number(a.value)).map(peer => (
                    <tr key={peer.cvm_code}><td>{peer.name}</td><td className="num">{format(peer.value, metric.metric_code)}</td><td><button type="button" onClick={() => inspect(peer)}>Ver contas</button></td></tr>
                  ))}
                </tbody>
              </table>
            </>
          ) : null}
          {audit ? (
            <>
              <h3>Memória de cálculo: {audit.name}</h3>
              <table>
                <thead><tr><th>Conta</th><th>Descrição</th><th>Período</th><th className="num">Valor (R$)</th><th>Fonte</th></tr></thead>
                <tbody>
                  {audit.facts.map((row, index) => (
                    <tr key={index}>
                      <td>{row.fact.statement} {row.fact.account_code}</td>
                      <td>{row.fact.description}</td>
                      <td>{dateBR(row.fact.period_start)} a {dateBR(row.fact.period_end)}</td>
                      <td className="num">{decimal(row.fact.amount, 0)}</td>
                      <td><a href={row.source_url} target="_blank" rel="noreferrer">CVM v{row.version}</a></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          ) : null}
          <details>
            <summary>Metodologia</summary>
            <p className="muted">{data.scope}</p>
          </details>
        </>
      )}
    </section>
  );
}
