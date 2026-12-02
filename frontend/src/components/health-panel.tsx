'use client';
import {useState} from 'react';
import type {Api} from '../lib/api';
import {useResource} from '../lib/api';
import {dateBR, dateTimeBR, money} from '../lib/format';
import SectorComparison from './sector-comparison';
import LineChart from './line-chart';

type Detail = {criterion_code: string; metric_code: string; metric_value: string | null; weight: string; score: string | null; explanation: string};
type Alert = {code: string; message: string; severity: string; reference_date: string};
type Criterion = {code: string; metric_code: string; label: string; dimension: string; weight: string; points: [string, string][]};
type Health = {
  score: string | null;
  classification: string;
  recorded_score?: string | null;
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
  inputs?: {market_date: string | null; market_cap: string | null; metric_ids: Record<string, number>; market_observation_id: number | null; ev_definition: string; company_sector?: string | null};
  rules?: {description: string; criteria: Criterion[]};
};

const MODELS: Record<string, string> = {industrial: 'Indústria, comércio e serviços', banking: 'Bancos', utilities: 'Energia e saneamento'};
const DIMENSION_ORDER = ['Rentabilidade', 'Endividamento', 'Geração de caixa', 'Crescimento e estabilidade', 'Capital regulatório', 'Qualidade do crédito', 'Valuation'];
const PERCENT = new Set(['roe', 'roic', 'fcf_margin', 'revenue_growth', 'income_growth', 'capital_ratio', 'default_ratio']);
const TITLES: Record<string, string> = {
  roe: 'Retorno sobre patrimônio (ROE)',
  roic: 'Retorno sobre capital investido (ROIC)',
  net_debt_ebitda: 'Dívida líquida / EBITDA',
  interest_coverage: 'Cobertura de juros',
  fcf_margin: 'Margem de caixa livre',
  cash_conversion: 'Conversão de lucro em caixa',
  revenue_growth: 'Crescimento da receita (12 meses)',
  income_growth: 'Crescimento do lucro (12 meses)',
  price_earnings: 'Preço / lucro (P/L)',
  ev_ebitda: 'EV / EBITDA',
  capital_ratio: 'Índice de Basileia',
  default_ratio: 'Inadimplência da carteira',
};
const MISSING_HINT: Record<string, string> = {
  price_earnings: 'Requer valor de mercado recente (cotação brapi).',
  ev_ebitda: 'Requer valor de mercado recente (cotação brapi).',
  capital_ratio: 'Vem do Banco Central (IF.data).',
  default_ratio: 'Vem do Banco Central (IF.data).',
  interest_coverage: 'A empresa não separa os juros na DVA nem as despesas financeiras na DRE.',
  roic: 'Faltam dívida, caixa ou tributos no balanço consolidado.',
};

type Band = {key: 'strong' | 'good' | 'fair' | 'weak'; label: string; color: string};
const BANDS: Band[] = [
  {key: 'strong', label: 'Forte', color: '#2347a6'},
  {key: 'good', label: 'Bom', color: '#6d93dc'},
  {key: 'fair', label: 'Regular', color: '#de8a32'},
  {key: 'weak', label: 'Fraco', color: '#b4532f'},
];
function band(score: number): Band {
  return score >= 85 ? BANDS[0] : score >= 70 ? BANDS[1] : score >= 50 ? BANDS[2] : BANDS[3];
}

const num = (v: string | number) => Number(v);
const pt = (v: number, digits = 2) => v.toLocaleString('pt-BR', {minimumFractionDigits: digits, maximumFractionDigits: digits});
const weightText = (w: number) => (w * 100).toLocaleString('pt-BR', {maximumFractionDigits: 2}) + '%';

function formatValue(code: string, value: number, digits = 2) {
  if (PERCENT.has(code)) return pt(value * 100, digits) + '%';
  return pt(value, digits) + '×';
}
// Compact labels for the ruler ticks: 10%, 1,5×, −2×.
function tickLabel(code: string, value: number) {
  const n = PERCENT.has(code) ? value * 100 : value;
  const text = n.toLocaleString('pt-BR', {maximumFractionDigits: 1}).replace('-', '−');
  return PERCENT.has(code) ? text + '%' : text + '×';
}

/** One sentence on what the number means, in plain language. */
function meaning(code: string, v: number) {
  const p = (x: number) => pt(Math.abs(x) * 100);
  switch (code) {
    case 'roe':
      return v >= 0 ? `Lucro de R$ ${p(v)} para cada R$ 100 de patrimônio.` : `Prejuízo de R$ ${p(v)} para cada R$ 100 de patrimônio.`;
    case 'roic':
      return `Retorno de ${pt(v * 100)}% sobre todo o capital financeiro (dívida + patrimônio).`;
    case 'net_debt_ebitda':
      return v <= 0 ? 'O caixa supera a dívida: a empresa tem caixa líquido.' : `A dívida líquida equivale a ${v * 12 < 24 ? `uns ${Math.round(v * 12)} meses` : `${pt(v, 1)} anos`} de geração operacional de caixa. Quanto menor, melhor.`;
    case 'interest_coverage':
      return `O resultado operacional paga os juros ${pt(v, 1)} vezes.`;
    case 'fcf_margin':
      return v >= 0 ? `Sobram R$ ${p(v)} de caixa livre para cada R$ 100 de receita, depois de investimentos.` : `Faltaram R$ ${p(v)} de caixa para cada R$ 100 de receita depois dos investimentos.`;
    case 'cash_conversion':
      return `Gerou ${pt(v, 1)} vez${Math.abs(v) >= 2 ? 'es' : ''} o lucro em caixa operacional.`;
    case 'revenue_growth':
      return `Receita ${pt(Math.abs(v) * 100, 1)}% ${v >= 0 ? 'maior' : 'menor'} que nos 12 meses anteriores (nominal, sem descontar inflação).`;
    case 'income_growth':
      return `Lucro ${pt(Math.abs(v) * 100, 1)}% ${v >= 0 ? 'maior' : 'menor'} que nos 12 meses anteriores.`;
    case 'price_earnings':
      return `O preço equivale a ${pt(v, 1)} anos do lucro atual.`;
    case 'ev_ebitda':
      return `O valor da firma equivale a ${pt(v, 1)} anos de EBITDA.`;
    case 'capital_ratio':
      return `Capital regulatório de ${pt(v * 100, 1)}% dos ativos ponderados pelo risco.`;
    case 'default_ratio':
      return `${pt(v * 100, 1)}% da carteira de crédito está inadimplente. Quanto menor, melhor.`;
    default:
      return '';
  }
}

/** Where the value sits on the scale: between which steps, or past the ends. */
function position(code: string, v: number, points: [number, number][]) {
  const first = points[0];
  const last = points[points.length - 1];
  const best = first[1] > last[1] ? first : last;
  const worst = best === first ? last : first;
  const ascending = best === last;
  if ((ascending && v >= last[0]) || (!ascending && v <= first[0])) {
    return best[1] === 100 ? `Já está no topo da escala, que satura em ${tickLabel(code, best[0])}.` : '';
  }
  if ((ascending && v <= first[0]) || (!ascending && v >= last[0])) return `Fora da escala: nota ${pt(worst[1], 0)}.`;
  for (let i = 0; i < points.length - 1; i++) {
    const [x0, y0] = points[i];
    const [x1, y1] = points[i + 1];
    if (v >= x0 && v <= x1) {
      if (y0 === y1) return `Faixa ${tickLabel(code, x0)} a ${tickLabel(code, x1)}: nota ${pt(y0, 0)} em toda ela.`;
      const next = y1 > y0 ? [x1, y1] : [x0, y0];
      const step = PERCENT.has(code) ? 0.01 : 0.1;
      const perStep = Math.abs(((y1 - y0) / (x1 - x0)) * step);
      return `Entre os degraus de ${tickLabel(code, x0)} (nota ${pt(y0, 0)}) e ${tickLabel(code, x1)} (nota ${pt(y1, 0)}); a nota ${pt(next[1], 0)} vem com ${tickLabel(code, next[0])}. Cada ${PERCENT.has(code) ? '1 p.p.' : '0,1×'} vale cerca de ${pt(perStep, 1)} ponto${perStep >= 2 ? 's' : ''}.`;
    }
  }
  return '';
}

function Ruler({code, points, value}: {code: string; points: [number, number][]; value: number | null}) {
  const min = points[0][0];
  const max = points[points.length - 1][0];
  const at = (x: number) => ((Math.min(Math.max(x, min), max) - min) / (max - min || 1)) * 100;
  const gradient = `linear-gradient(90deg, ${points.map(([x, y]) => `${band(y).color} ${at(x).toFixed(2)}%`).join(', ')})`;
  return (
    <div className="ruler" aria-hidden="true">
      <div className="ruler-track" style={{background: gradient}}>
        {points.map(([x]) => <i key={x} style={{left: `${at(x)}%`}} />)}
        {value !== null ? <b className="ruler-marker" style={{left: `${at(value)}%`}} /> : null}
      </div>
      <div className="ruler-ticks">
        {points.map(([x, y], i) => (
          <span key={x} style={{left: `${at(x)}%`}} className={i === 0 ? 'first' : i === points.length - 1 ? 'last' : ''}>
            <b>{tickLabel(code, x)}</b>
            nota {pt(y, 0)}
          </span>
        ))}
      </div>
    </div>
  );
}

function BandBadge({score}: {score: number}) {
  const b = band(score);
  return <span className={`band-badge ${b.key}`}>{b.label}</span>;
}

function ScoreBar({score}: {score: number}) {
  return (
    <span className="band-bar">
      <span style={{width: `${Math.max(0, Math.min(100, score))}%`, background: band(score).color}} />
    </span>
  );
}

type Row = {criterion: Criterion; detail: Detail | undefined; value: number | null; score: number | null; weight: number; points: [number, number][]};

function CriterionCard({row}: {row: Row}) {
  const {criterion, value, score, weight, points} = row;
  const code = criterion.metric_code;
  return (
    <article className={`criterion-card ${score === null ? 'empty' : ''}`}>
      <div className="criterion-head">
        <div>
          <span className="eyebrow">{criterion.dimension}</span>
          <h3>{TITLES[code] ?? criterion.label}</h3>
        </div>
        <div className="criterion-value">
          <small>Valor</small>
          <strong>{value === null ? '—' : formatValue(code, value)}</strong>
        </div>
        <div className="criterion-score">
          {score === null ? (
            <span className="muted">Sem dados · fica fora da nota</span>
          ) : (
            <>
              <span><strong>{pt(score, score % 1 ? 2 : 0)}</strong> <BandBadge score={score} /></span>
              <ScoreBar score={score} />
            </>
          )}
        </div>
        <div className="criterion-weight">
          <small>Peso</small>
          <strong>{weightText(weight)}</strong>
        </div>
      </div>
      <p>
        {value === null ? MISSING_HINT[code] ?? 'Dado indisponível no último balanço consolidado.' : `${meaning(code, value)} ${position(code, value, points)}`}
      </p>
      {points.length >= 2 ? <Ruler code={code} points={points} value={value} /> : null}
    </article>
  );
}

function dimensionNote(rows: Row[], scored: Row[]) {
  if (!scored.length) return 'Nenhum critério desta dimensão tem dados.';
  if (scored.length < rows.length) return `Parcial: só ${scored.length} de ${rows.length} critérios desta dimensão têm dados.`;
  const weakest = [...scored].sort((a, b) => a.score! - b.score!)[0];
  const title = (TITLES[weakest.criterion.metric_code] ?? weakest.criterion.label).replace(/ \(.*\)$/, '');
  if (weakest.score! >= 85) return 'Todos os critérios na faixa forte.';
  if (weakest.score! >= 70) return `Critérios em faixa boa; o mais fraco é ${title.toLowerCase()}.`;
  return `${title} é o ponto de atenção (nota ${pt(weakest.score!, 0)}).`;
}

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

  const criteria = health.rules?.criteria ?? [];
  const rows: Row[] = criteria.map(criterion => {
    const detail = health.details.find(d => d.criterion_code === criterion.code);
    return {
      criterion,
      detail,
      value: detail?.metric_value == null ? null : num(detail.metric_value),
      score: detail?.score == null ? null : num(detail.score),
      weight: num(criterion.weight),
      points: criterion.points.map(([x, y]) => [num(x), num(y)] as [number, number]),
    };
  });
  const dimensions = [...new Set(rows.map(r => r.criterion.dimension))].sort((a, b) => {
    const ia = DIMENSION_ORDER.indexOf(a);
    const ib = DIMENSION_ORDER.indexOf(b);
    return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib);
  });
  const ordered = dimensions.flatMap(d => rows.filter(r => r.criterion.dimension === d).sort((a, b) => b.weight - a.weight));
  const scoredRows = rows.filter(r => r.score !== null);
  const coverage = scoredRows.reduce((sum, r) => sum + r.weight, 0);
  const score = health.score === null ? null : num(health.score);
  const sector = health.inputs?.company_sector;

  const byDay = new Map<string, number>();
  for (const row of [...health.history].reverse()) if (row.score !== null) byDay.set(row.evaluated_at.slice(0, 10), num(row.score));
  const days = [...byDay.keys()].sort();

  return (
    <>
      <div className="health-title">
        <div>
          <span className="eyebrow">Boletim por dimensões</span>
          <h2>Qualidade financeira</h2>
          <p className="muted">
            {[sector, health.sector_model ? `Modelo ${MODELS[health.sector_model] ?? health.sector_model}` : 'Setor sem modelo de avaliação', health.reference_date ? `Data-base ${dateBR(health.reference_date)}` : null, 'Dados CVM consolidados'].filter(Boolean).join(' · ')}
          </p>
        </div>
        <div className="health-actions">
          <button type="button" disabled={busy} onClick={recalculate}>{busy ? 'Recalculando…' : 'Recalcular agora'}</button>
          <small>Avaliada em {dateTimeBR(health.evaluated_at, 'pendente')}</small>
        </div>
      </div>
      {health.pending ? <p className="hint">Há dados mais novos que esta avaliação. A nota será atualizada na próxima sincronização, ou agora pelo botão “Recalcular agora”.</p> : null}
      {message ? <p role="status" className="notice">{message}</p> : null}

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

      {!rows.length ? (
        <section>
          <h2>Ainda sem avaliação</h2>
          <p className="muted">{health.missing.join(' · ') || 'A avaliação é feita após a coleta dos balanços da CVM.'}</p>
        </section>
      ) : (
        <>
          <div className="dimension-cards">
            <article className="overall-card">
              <small>{health.partial ? 'Nota nos critérios com dados' : 'Nota de saúde'}</small>
              <p>
                <strong>{score === null ? '—' : pt(score, 1)}</strong>
                <span>/100</span>
              </p>
              <b>{health.classification}</b>
              <small>
                {score === null
                  ? health.stale
                    ? 'Dados desatualizados: a nota volta com o próximo balanço ou a próxima cotação.'
                    : `Só ${weightText(coverage)} do peso tem dados; o mínimo para exibir a nota é 70%.`
                  : `${scoredRows.length} de ${rows.length} critérios, ${weightText(coverage)} do peso.${coverage < 0.999 ? ` Os ${weightText(1 - coverage)} restantes ficaram fora por falta de dados.` : ''}`}
              </small>
            </article>
            {dimensions.map(dimension => {
              const members = rows.filter(r => r.criterion.dimension === dimension);
              const scored = members.filter(r => r.score !== null);
              const weight = members.reduce((s, r) => s + r.weight, 0);
              const covered = scored.reduce((s, r) => s + r.weight, 0);
              const value = covered ? scored.reduce((s, r) => s + r.score! * r.weight, 0) / covered : null;
              return (
                <article key={dimension} className="dimension-card">
                  <div className="dimension-head">
                    <h3>{dimension}</h3>
                    {value !== null ? <BandBadge score={value} /> : null}
                  </div>
                  <p>
                    <strong>{value === null ? '—' : pt(value, 1)}</strong>
                    <small>peso {weightText(weight)}</small>
                  </p>
                  {value !== null ? <ScoreBar score={value} /> : <span className="band-bar" />}
                  <small>{dimensionNote(members, scored)}</small>
                </article>
              );
            })}
          </div>

          <div className="criteria-heading">
            <div>
              <h2>Critérios</h2>
              <p className="muted">A régua mostra os degraus de cada critério. A nota é a interpolação linear entre eles; o círculo é a empresa.</p>
            </div>
            <ul className="band-legend">
              {BANDS.map((b, i) => (
                <li key={b.key}><i style={{background: b.color}} />{b.label} <small>{['85–100', '70–85', '50–70', '0–50'][i]}</small></li>
              ))}
            </ul>
          </div>
          <div className="criteria-list">
            {ordered.map(row => <CriterionCard key={row.criterion.code} row={row} />)}
          </div>
        </>
      )}

      {days.length >= 2 ? (
        <section>
          <h2>Evolução da nota</h2>
          <LineChart label="Evolução da nota de saúde" dates={days} series={[{label: 'Nota', values: days.map(d => byDay.get(d) ?? null), color: '#2347a6', area: true}]} format={v => v.toFixed(0)} height={160} />
          <details>
            <summary>Todas as avaliações</summary>
            <div className="table">
              <table>
                <thead><tr><th>Avaliada em</th><th>Balanço</th><th className="num">Nota</th><th>Classificação</th></tr></thead>
                <tbody>
                  {health.history.slice(0, 20).map(row => (
                    <tr key={row.id}><td>{dateTimeBR(row.evaluated_at)}</td><td>{dateBR(row.reference_date)}</td><td className="num">{row.score === null ? '—' : num(row.score).toFixed(0)}</td><td>{row.classification}</td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </section>
      ) : null}

      <SectorComparison api={api} companyId={companyId} />

      {health.peers.length ? (
        <section className="table">
          <h2>Outras empresas da carteira no mesmo segmento</h2>
          <table>
            <thead><tr><th>Empresa</th><th className="num">Nota</th><th>Balanço</th></tr></thead>
            <tbody>{health.peers.map(p => <tr key={p.company_id}><td>{p.name}</td><td className="num">{num(p.score).toFixed(0)}</td><td>{dateBR(p.reference_date)}</td></tr>)}</tbody>
          </table>
        </section>
      ) : null}

      <section>
        <details>
          <summary>Detalhes técnicos e auditoria</summary>
          <p className="muted">{health.rules?.description} Versão da regra: {health.model_version ?? '—'}. A nota não é recomendação de compra ou venda.</p>
          {health.inputs ? (
            <p className="muted">
              Valor de mercado usado: {money(health.inputs.market_cap, 'não disponível')} ({dateBR(health.inputs.market_date, 'sem data')}). {health.inputs.ev_definition}. Indicadores:{' '}
              {Object.entries(health.inputs.metric_ids).map(([code, id]) => `${code} #${id}`).join(', ')}.
            </p>
          ) : null}
          {health.details.map(d => <p key={d.criterion_code} className="muted">{d.explanation}</p>)}
          {health.missing.includes('Dados atuais desatualizados') ? <p className="muted">Dados atuais desatualizados: balanço com mais de 180 dias ou valuation com cotação de mais de 7 dias.</p> : null}
        </details>
      </section>
    </>
  );
}
