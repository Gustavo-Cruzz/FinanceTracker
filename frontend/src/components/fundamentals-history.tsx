'use client';
import type {Api} from '../lib/api';
import {useResource} from '../lib/api';
import {compactMoney, decimal, percent} from '../lib/format';
import LineChart from './line-chart';

type Metric = {period_end: string; metric_code: string; value: string | null};
type Metrics = {metrics: Metric[]};

export const PALETTE = ['#16877e', '#1d5f8a', '#d0813a', '#8a5cc2'];

type Panel = {title: string; help: string; codes: [string, string][]; format: (v: number) => string; scale?: number};
const PANELS: Panel[] = [
  {title: 'Receita e lucro (12 meses)', help: 'Soma dos últimos quatro trimestres em cada balanço.', codes: [['revenue_ttm', 'Receita'], ['net_income_ttm', 'Lucro líquido']], format: v => compactMoney(v)},
  {title: 'Rentabilidade', help: 'Quanto a empresa ganha sobre o capital e sobre as vendas.', codes: [['roe', 'ROE'], ['roic', 'ROIC'], ['net_margin', 'Margem líquida']], format: v => percent(v, {digits: 1}), scale: 100},
  {title: 'Geração de caixa (12 meses)', help: 'Caixa das operações e o que sobra após investimentos (caixa livre).', codes: [['operating_cashflow_ttm', 'Caixa operacional'], ['fcf_ttm', 'Caixa livre']], format: v => compactMoney(v)},
  {title: 'Endividamento', help: 'Anos de EBITDA necessários para pagar a dívida líquida. Acima de 3× merece atenção.', codes: [['net_debt_ebitda', 'Dívida líquida / EBITDA']], format: v => decimal(v, 1) + '×'},
  {title: 'Crescimento em 12 meses', help: 'Variação em relação ao mesmo período do ano anterior.', codes: [['revenue_growth', 'Receita'], ['income_growth', 'Lucro']], format: v => percent(v, {digits: 1, signed: true}), scale: 100},
];

export default function FundamentalsHistory({api, companyId}: {api: Api; companyId: number}) {
  const {data} = useResource<Metrics>(api, `companies/${companyId}/metrics`);
  if (!data) return null;
  const byKey = new Map(data.metrics.map(m => [`${m.period_end}|${m.metric_code}`, m.value]));
  const charts = PANELS.map(panel => {
    const dates = [...new Set(data.metrics.filter(m => panel.codes.some(([c]) => c === m.metric_code) && m.value !== null).map(m => m.period_end))].sort();
    const series = panel.codes
      .map(([code, label], i) => ({label, color: PALETTE[i], values: dates.map(d => {
        const v = byKey.get(`${d}|${code}`);
        return v === null || v === undefined ? null : Number(v) * (panel.scale ?? 1);
      })}))
      .filter(s => s.values.some(v => v !== null));
    return {panel, dates, series};
  }).filter(c => c.dates.length >= 2 && c.series.length);
  if (!charts.length) return null;
  return (
    <section>
      <h2>Evolução dos fundamentos</h2>
      <p className="muted">Um ponto por balanço trimestral publicado na CVM. Passe o mouse para ver os valores.</p>
      <div className="mini-charts">
        {charts.map(({panel, dates, series}) => (
          <article key={panel.title}>
            <h3>{panel.title}</h3>
            <small>{panel.help}</small>
            <LineChart label={panel.title} dates={dates} series={series} format={panel.format} height={170} />
          </article>
        ))}
      </div>
    </section>
  );
}
