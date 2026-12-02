'use client';
import {useState} from 'react';
import type {Api} from '../lib/api';
import {useResource} from '../lib/api';
import {dateBR, dateTimeBR, decimal, money, percent, ratioPercent, tone} from '../lib/format';

type Item = {group: string; label: string; value: string; formula: string; unit: string};
type View = {
  dividends: {per_share_12m: string; yield: string | null; bazin: string | null; formula: string} | null;
  current_price: string | null;
  manual_bazin: {value: string; updated_at: string} | null;
  external: {source_url: string; observed_at: string; values: {graham: string | null; bazin: string | null; fundamental_date: string | null}} | null;
  reference_date: string | null;
  stale: boolean;
  market_date: string | null;
  market_stale: boolean;
  items: Item[];
  checklist: {label: string; passed: boolean; detail: string}[];
  graham: {graham: string; upside: string; formula: string; shares_note: string} | null;
  note: string;
};

const GROUPS = ['Valuation', 'Rentabilidade', 'Eficiência', 'Endividamento', 'Crescimento'];
const HELP: Record<string, string> = {
  'P/L': 'Quantos anos de lucro atual pagariam o valor da empresa. Menor tende a ser mais barato.',
  'P/VP': 'Preço em relação ao patrimônio contábil. Abaixo de 1 = negociada abaixo do valor contábil.',
  'EV/EBITDA': 'Valor da firma (com dívida) sobre a geração operacional de caixa.',
  ROE: 'Lucro sobre o patrimônio dos sócios. Acima de 15% costuma ser bom.',
  ROIC: 'Retorno sobre todo o capital investido (próprio e de terceiros).',
  'Margem líquida': 'Quanto sobra de lucro para cada R$ 1 de receita.',
  'Dívida líquida / EBITDA': 'Anos de geração de caixa para quitar a dívida. Acima de 3× merece atenção.',
  'Liquidez corrente': 'Ativos de curto prazo sobre dívidas de curto prazo. Abaixo de 1 indica aperto.',
  'Dividend yield 12m': 'Proventos pagos em 12 meses sobre a cotação atual.',
};

const format = (value: string, unit: string) => (unit === 'money' ? money(value) : unit === 'percent' ? ratioPercent(value) : decimal(value) + '×');

function FairPrice({label, value, price, detail}: {label: string; value: string | null; price: string | null; detail: React.ReactNode}) {
  if (!value) return null;
  const margin = price ? (Number(value) / Number(price) - 1) * 100 : null;
  return (
    <div className="fair-price">
      <span>{label}</span>
      <strong>{money(value)}</strong>
      {margin !== null ? <em className={tone(margin)}>{margin >= 0 ? `${percent(margin, {digits: 1})} acima da cotação` : `${percent(-margin, {digits: 1})} abaixo da cotação`}</em> : null}
      <small>{detail}</small>
    </div>
  );
}

export default function FundamentalView({api, ticker}: {api: Api; ticker: string}) {
  const {data: view, error, setData} = useResource<View>(api, `assets/${ticker}/fundamental-view`);
  const [editing, setEditing] = useState(false);
  const [manualValue, setManualValue] = useState('');
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState('');

  async function saveManual(event: React.FormEvent) {
    event.preventDefault();
    setSaving(true);
    setMessage('');
    try {
      const record = await api<{value: string; updated_at: string}>(`assets/${ticker}/manual-bazin`, {method: 'POST', body: {value: manualValue.replace(',', '.')}});
      setData(current => (current ? {...current, manual_bazin: record} : current));
      setEditing(false);
      setMessage('Preço teto salvo.');
    } catch (e) {
      setMessage((e as Error).message);
    } finally {
      setSaving(false);
    }
  }
  async function clearManual() {
    setSaving(true);
    try {
      await api(`assets/${ticker}/manual-bazin`, {method: 'DELETE'});
      setData(current => (current ? {...current, manual_bazin: null} : current));
      setMessage('Preço teto manual removido.');
    } catch (e) {
      setMessage((e as Error).message);
    } finally {
      setSaving(false);
    }
  }

  if (error) return <section><p className="error" role="alert">{error}</p></section>;
  if (!view) return <section><p role="status">Carregando indicadores…</p></section>;
  const bazin = view.manual_bazin?.value ?? view.dividends?.bazin ?? view.external?.values.bazin ?? null;
  const bazinDetail = view.manual_bazin
    ? `Informado por você em ${dateTimeBR(view.manual_bazin.updated_at)}`
    : view.dividends?.bazin
      ? `Proventos de 12 meses (${money(view.dividends.per_share_12m)}/ação) ÷ 6%`
      : view.external?.values.bazin
        ? <>Publicado pelo <a href={view.external.source_url} target="_blank" rel="noreferrer">VerificaAções</a> em {dateTimeBR(view.external.observed_at)}</>
        : null;
  return (
    <>
      <section className="fundamentals">
        <div className="fundamental-head">
          <div>
            <h2>Indicadores fundamentalistas</h2>
            <p>Calculados a partir dos balanços oficiais da CVM. Passe o mouse sobre um indicador para entender o que ele mede.</p>
          </div>
          <span className="fundamental-date">Balanço de {dateBR(view.reference_date, 'indisponível')}</span>
        </div>
        {view.stale ? <p className="data-warning">O último balanço disponível tem mais de 180 dias ou ainda não foi coletado.</p> : null}
        {view.market_stale ? <p className="data-warning">Valor de mercado indisponível, por isso P/L, P/VP e outros múltiplos não aparecem. Com o token gratuito da brapi eles passam a ser calculados.</p> : null}
        <div className="fair-prices">
          <FairPrice label="Preço justo de Graham" value={view.graham?.graham ?? view.external?.values.graham ?? null} price={view.current_price} detail={view.graham ? '√(22,5 × LPA × VPA)' : view.external?.values.graham ? 'Publicado pelo VerificaAções' : ''} />
          <FairPrice label="Preço teto de Bazin" value={bazin} price={view.current_price} detail={bazinDetail} />
          <div className="fair-actions">
            {!bazin ? <p className="muted">Sem preço teto de Bazin. Você pode informar o seu.</p> : null}
            <button type="button" onClick={() => { setManualValue(view.manual_bazin?.value ?? ''); setEditing(!editing); }}>{view.manual_bazin ? 'Editar preço teto' : 'Informar preço teto'}</button>
            {view.manual_bazin ? <button type="button" disabled={saving} onClick={clearManual}>Usar valor automático</button> : null}
          </div>
          {editing ? (
            <form className="bazin-form" onSubmit={saveManual}>
              <label>
                Preço teto (R$)
                <input inputMode="decimal" required value={manualValue} onChange={e => setManualValue(e.target.value)} pattern="[0-9]+([.,][0-9]{1,8})?" />
              </label>
              <button type="submit" className="primary" disabled={saving}>{saving ? 'Salvando…' : 'Salvar'}</button>
              <button type="button" onClick={() => setEditing(false)}>Cancelar</button>
            </form>
          ) : null}
          {message ? <p role="status" className="muted">{message}</p> : null}
        </div>
        <div className="fundamental-groups">
          {GROUPS.map(group => {
            const items = view.items.filter(i => i.group === group);
            return items.length ? (
              <div className="fundamental-group" key={group}>
                <h3>{group}</h3>
                <div className="fundamental-tiles">
                  {items.map(item => (
                    <div className="fundamental-tile" key={item.label} title={(HELP[item.label] ? HELP[item.label] + '\n\n' : '') + 'Fórmula: ' + item.formula}>
                      <span>{item.label}</span>
                      <strong>{format(item.value, item.unit)}</strong>
                      {HELP[item.label] ? <small>{HELP[item.label]}</small> : null}
                    </div>
                  ))}
                </div>
              </div>
            ) : null;
          })}
        </div>
        {!view.items.length ? <p className="fundamental-footnote">Aguardando balanços da CVM para calcular os indicadores.</p> : null}
        <p className="fundamental-footnote">{view.note}</p>
      </section>
      {view.checklist.length ? (
        <section className="checklist-panel">
          <h2>Checklist do investidor</h2>
          {view.checklist.map(item => (
            <div className="checklist-row" key={item.label}>
              <span className={item.passed ? 'check-icon pass' : 'check-icon fail'} aria-hidden="true">{item.passed ? '✓' : '×'}</span>
              <div>
                <strong>{item.label}</strong>
                <small>{item.detail}</small>
              </div>
              <b className={item.passed ? 'check-pass' : 'check-fail'}>{item.passed ? 'Atende' : 'Não atende'}</b>
            </div>
          ))}
        </section>
      ) : null}
    </>
  );
}
