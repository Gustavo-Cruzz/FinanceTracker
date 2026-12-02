'use client';
import {useState} from 'react';
import type {Api} from '../lib/api';
import {useResource} from '../lib/api';
import {dateBR, dateTimeBR, decimal, money, ratioPercent} from '../lib/format';
import {ScoreBadge} from './dashboard';
import SectorComparison from './sector-comparison';

type Detail = {criterion_code: string; metric_code: string; metric_value: string | null; weight: string; score: string | null; explanation: string};
type Alert = {code: string; message: string; severity: string; reference_date: string};
type Health = {
  score: string | null;
  classification: string;
  sector_model: string | null;
  model_version?: string;
  reference_date: string | null;
  evaluated_at?: string;
  stale: boolean;
  pending?: boolean;
  partial?: boolean;
  coverage?: string | null;
  missing: string[];
  details: Detail[];
  alerts: Alert[];
  history: {id: number; reference_date: string; evaluated_at: string; score: string | null; classification: string; model_version: string}[];
  peers: {company_id: number; name: string; score: string; reference_date: string}[];
  inputs?: {market_date: string | null; market_cap: string | null; metric_ids: Record<string, number>; market_observation_id: number | null; ev_definition: string};
  rules?: {description: string; criteria: {code: string; label: string; dimension: string}[]};
};

const MODELS: Record<string, string> = {industrial: 'Indústria, comércio e serviços', banking: 'Bancos', utilities: 'Energia e saneamento'};
const PERCENT = new Set(['roe', 'roic', 'fcf_margin', 'revenue_growth', 'income_growth', 'capital_ratio', 'default_ratio']);
const MISSING_HINT: Record<string, string> = {
  price_earnings: 'P/L requer valor de mercado (token brapi).',
  ev_ebitda: 'EV/EBITDA requer valor de mercado (token brapi).',
  capital_ratio: 'Índice de Basileia vem do Banco Central (IF.data).',
  default_ratio: 'Inadimplência vem do Banco Central (IF.data).',
};

const metricValue = (value: string | null, code: string) => (value === null ? '—' : PERCENT.has(code) ? ratioPercent(value) : decimal(value) + '×');

export default function HealthPanel({api, companyId}: {api: Api; companyId: number}) {
  const {data: health, error, reload} = useResource<Health>(api, `companies/${companyId}/health`);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  async function recalculate() {
    setBusy(true);
    setMessage('');
    try {
      const result = await api<{errors: string[]}>('analysis/recalculate', {method: 'POST', body: {}});
      setMessage(result.errors.length ? 'Recalculado com avisos: ' + result.errors.join('; ') : 'Avaliação recalculada com os dados mais recentes.');
      reload();
    } catch (e) {
      setMessage((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  if (error) return <p className="error" role="alert">{error}</p>;
  if (!health) return <p role="status">Consultando avaliação…</p>;
  const label = (code: string) => health.rules?.criteria.find(c => c.code === code)?.label ?? code;
  const coverage = health.coverage ? Number(health.coverage) * 100 : null;
  return (
    <>
      <section className="health-overview">
        <div>
          <span className="muted">{health.sector_model ? `Modelo: ${MODELS[health.sector_model]}` : 'Setor sem modelo de avaliação'}</span>
          <p className="score-number">
            {health.score !== null ? <>{Number(health.score).toFixed(0)}<small>/ 100</small></> : '—'}
          </p>
          <ScoreBadge score={health.score} classification={health.classification} partial={health.partial} />
          {health.partial && coverage !== null ? <p className="muted">Nota parcial: {coverage.toFixed(0)}% dos critérios têm dados.</p> : null}
        </div>
        <div>
          <p>Balanço de referência: <b>{dateBR(health.reference_date, 'não disponível')}</b></p>
          <p>Avaliada em: {dateTimeBR(health.evaluated_at, 'pendente')}</p>
          {health.pending ? <p className="hint">Há dados mais novos. A nota será atualizada na próxima sincronização, ou agora:</p> : null}
          <button type="button" disabled={busy} onClick={recalculate}>{busy ? 'Recalculando…' : 'Recalcular agora'}</button>
          {message ? <p role="status" className="muted">{message}</p> : null}
          <p className="muted">A nota resume rentabilidade, endividamento, geração de caixa e crescimento. Não é recomendação de compra ou venda.</p>
        </div>
      </section>
      {health.alerts.length ? (
        <section className={health.alerts.some(a => a.severity === 'critical') ? 'health-alerts' : 'health-notices'}>
          <h2>Alertas</h2>
          {health.alerts.map(alert => (
            <p key={alert.code} className={alert.severity === 'critical' ? 'critical-text' : ''}>
              <strong>{alert.severity === 'critical' ? 'Crítico: ' : alert.severity === 'warning' ? 'Atenção: ' : 'Informação: '}</strong>
              {alert.message} <small>Balanço de {dateBR(alert.reference_date)}</small>
            </p>
          ))}
        </section>
      ) : null}
      {health.missing.length ? (
        <section className="data-warning">
          <h2>Dados que faltam</h2>
          <ul>
            {health.missing.map(item => (
              <li key={item}>{label(item)}{MISSING_HINT[item] ? ` · ${MISSING_HINT[item]}` : ''}</li>
            ))}
          </ul>
          <p>Critérios sem dados ficam fora da nota e nunca valem zero. A nota só é exibida com pelo menos 70% dos pesos cobertos.</p>
        </section>
      ) : null}
      <section className="table">
        <h2>Como a nota foi formada</h2>
        <table>
          <thead>
            <tr><th>Critério</th><th className="num">Valor</th><th className="num">Peso</th><th className="num">Nota</th><th>Leitura</th></tr>
          </thead>
          <tbody>
            {health.details.map(detail => {
              const rule = health.rules?.criteria.find(c => c.code === detail.criterion_code);
              const score = detail.score === null ? null : Number(detail.score);
              return (
                <tr key={detail.criterion_code}>
                  <td>{rule?.label ?? detail.criterion_code}<small>{rule?.dimension}</small></td>
                  <td className="num">{metricValue(detail.metric_value, detail.metric_code)}</td>
                  <td className="num">{(Number(detail.weight) * 100).toLocaleString('pt-BR')}%</td>
                  <td className="num">{score === null ? '—' : score.toFixed(0)}</td>
                  <td>{score === null ? <span className="muted">Sem dados</span> : <span className="score-bar"><span style={{width: `${score}%`}} className={score >= 65 ? 'good' : score >= 45 ? 'attention' : 'risk'} /></span>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {!health.details.length ? <p className="muted">Nenhuma avaliação ainda. Ela é feita após a coleta dos balanços.</p> : null}
        <details>
          <summary>Detalhes técnicos e auditoria</summary>
          <p className="muted">{health.rules?.description} Versão da regra: {health.model_version ?? '—'}.</p>
          {health.inputs ? (
            <p className="muted">
              Valor de mercado usado: {money(health.inputs.market_cap, 'não disponível')} ({dateBR(health.inputs.market_date, 'sem data')}). {health.inputs.ev_definition}. Indicadores:{' '}
              {Object.entries(health.inputs.metric_ids).map(([code, id]) => `${code} #${id}`).join(', ')}.
            </p>
          ) : null}
          {health.details.map(d => <p key={d.criterion_code} className="muted">{d.explanation}</p>)}
        </details>
      </section>
      {health.history.length > 1 ? (
        <section className="table">
          <h2>Histórico da nota</h2>
          <table>
            <thead><tr><th>Avaliada em</th><th>Balanço</th><th className="num">Nota</th><th>Classificação</th></tr></thead>
            <tbody>
              {health.history.slice(0, 20).map(row => (
                <tr key={row.id}><td>{dateTimeBR(row.evaluated_at)}</td><td>{dateBR(row.reference_date)}</td><td className="num">{row.score === null ? '—' : Number(row.score).toFixed(0)}</td><td>{row.classification}</td></tr>
              ))}
            </tbody>
          </table>
        </section>
      ) : null}
      {health.peers.length ? (
        <section className="table">
          <h2>Outras empresas da carteira no mesmo segmento</h2>
          <table>
            <thead><tr><th>Empresa</th><th className="num">Nota</th><th>Balanço</th></tr></thead>
            <tbody>{health.peers.map(p => <tr key={p.company_id}><td>{p.name}</td><td className="num">{Number(p.score).toFixed(0)}</td><td>{dateBR(p.reference_date)}</td></tr>)}</tbody>
          </table>
        </section>
      ) : null}
      <SectorComparison api={api} companyId={companyId} />
    </>
  );
}
