'use client';
import {useEffect, useRef, useState} from 'react';
import type {Api} from '../lib/api';
import {useResource} from '../lib/api';
import type {ImportPreview, Ledger, LedgerTicker, Trade} from '../lib/types';
import {compactMoney, dateBR, dateTimeBR, decimal, money, quantity, signedMoney, tone} from '../lib/format';
import BarChart from './bar-chart';

const STATUS: Record<LedgerTicker['status'], string> = {
  ok: 'Calculada',
  closed: 'Encerrada',
  registering: 'Verificando na B3',
  unregistered: 'Código não encontrado',
  divergent: 'Quantidade diferente',
  error: 'Histórico incompleto',
};
const KINDS = {opening: 'Saldo inicial', split: 'Desdobramento ou grupamento', bonus: 'Bonificação', rename: 'Troca de código'};
type Kind = keyof typeof KINDS;
type Draft = {kind: Kind | 'buy' | 'sell'; ticker: string; date: string; quantity: string; price: string; fees: string; factor: string; target: string};
const EMPTY: Draft = {kind: 'buy', ticker: '', date: '', quantity: '', price: '', fees: '', factor: '', target: ''};
const isPending = (t: Pick<LedgerTicker, 'status'>) => t.status === 'unregistered' || t.status === 'divergent' || t.status === 'error';
const count = (n: number) => `${n} ${n === 1 ? 'operação' : 'operações'}`;
const dot = (value: string) => value.trim().replace(',', '.');

function toBase64(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',')[1] ?? '');
    reader.onerror = () => reject(new Error('Não foi possível ler o arquivo.'));
    reader.readAsDataURL(file);
  });
}

function monthLabel(key: string) {
  return new Date(`${key}-15T12:00:00`).toLocaleDateString('pt-BR', {month: 'short', year: '2-digit'}).replace('. de ', '/').replace(' de ', '/');
}

/** Last 12 calendar months (empty ones included) or one bar per year. */
function bars(months: Ledger['months'], mode: 'month' | 'year') {
  if (mode === 'year') {
    const years = new Map<string, number>();
    for (const m of months) years.set(m.month.slice(0, 4), (years.get(m.month.slice(0, 4)) ?? 0) + Number(m.net));
    return [...years].map(([label, value]) => ({label, value, color: '#299f94'}));
  }
  const known = new Map(months.map(m => [m.month, Number(m.net)]));
  const today = new Date();
  return Array.from({length: 12}, (_, i) => {
    const d = new Date(today.getFullYear(), today.getMonth() - 11 + i, 1);
    const key = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
    return {label: monthLabel(key), value: known.get(key) ?? 0, color: '#299f94'};
  });
}

function Ignored({items}: {items: ImportPreview['ignored']}) {
  if (!items.length) return null;
  return (
    <details>
      <summary>{items.length} {items.length === 1 ? 'linha ignorada' : 'linhas ignoradas'}</summary>
      <ul className="muted">{items.map(i => <li key={i.line}>Linha {i.line} · {dateBR(i.date)} · {i.ticker}: {i.reason}</li>)}</ul>
    </details>
  );
}

function ImportPanel({api, onChanged}: {api: Api; onChanged: () => Promise<void>}) {
  const input = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<{filename: string; content_base64: string} | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  function clear() {
    setFile(null);
    setPreview(null);
    if (input.current) input.current.value = '';
  }
  async function choose(selected: File | undefined) {
    setPreview(null);
    setError('');
    setMessage('');
    if (!selected) return;
    if (selected.size > 2 * 1024 * 1024) {
      setError('Arquivo maior que 2 MB. Exporte um período menor.');
      return;
    }
    setBusy(true);
    try {
      const body = {filename: selected.name, content_base64: await toBase64(selected)};
      setPreview(await api<ImportPreview>('ledger/import', {method: 'POST', body}));
      setFile(body);
    } catch (e) {
      clear();
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function confirmImport() {
    if (!file) return;
    setBusy(true);
    setError('');
    try {
      const result = await api<ImportPreview>('ledger/import', {method: 'POST', body: {...file, confirm: true}});
      clear();
      setMessage(result.added === 1 ? '1 operação importada.' : `${result.added} operações importadas.`);
      await onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section>
      <h2>Importar extrato da B3</h2>
      <p className="muted">
        Na <a href="https://www.investidor.b3.com.br" target="_blank" rel="noreferrer">Área do Investidor da B3</a>, abra Extratos, escolha Negociação e exporte em Excel. Você pode importar vários períodos: operações repetidas são reconhecidas. O arquivo fica só nesta instalação.
      </p>
      <label>
        Extrato de Negociação (.xlsx)
        <input ref={input} type="file" accept=".xlsx" disabled={busy} onChange={e => choose(e.target.files?.[0])} />
      </label>
      {busy ? <p className="muted" role="status">Lendo o extrato…</p> : null}
      {error ? <p className="error" role="alert">{error}</p> : null}
      {message ? <p className="success" role="status">{message}</p> : null}
      {preview ? (
        <div className="import-preview">
          <h3>Confira antes de importar</h3>
          <div className="stat-row">
            <div><span>Operações novas</span><strong>{preview.added}</strong></div>
            <div><span>Já importadas</span><strong>{preview.duplicates}</strong></div>
            <div><span>Período</span><strong>{preview.first_date ? `${dateBR(preview.first_date)} a ${dateBR(preview.last_date)}` : '—'}</strong></div>
          </div>
          {preview.tickers.length ? (
            <div className="table">
              <table>
                <thead><tr><th>Ação</th><th className="num">Na carteira hoje</th><th className="num">Pelas operações</th><th>Depois de importar</th></tr></thead>
                <tbody>
                  {preview.tickers.map(t => (
                    <tr key={t.ticker}>
                      <td><b>{t.ticker}</b></td>
                      <td className="num">{t.registered_quantity === null ? '—' : <>{quantity(t.registered_quantity)}<small>{money(t.registered_average_price)}</small></>}</td>
                      <td className="num">{quantity(t.quantity)}<small>{money(t.average_price)}</small></td>
                      <td>{isPending(t) ? <span className="warn-text">Fica pendente; a carteira não muda</span> : t.status === 'registering' ? 'Entra na carteira após verificação' : t.status === 'closed' ? 'Posição encerrada' : 'Passa a ser calculada'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          <Ignored items={preview.ignored} />
          <div className="toolbar-line">
            <button type="button" onClick={clear} disabled={busy}>Cancelar</button>
            <button type="button" className="primary" onClick={confirmImport} disabled={busy || !preview.added}>{preview.added ? `Importar ${count(preview.added)}` : 'Nada novo para importar'}</button>
          </div>
        </div>
      ) : null}
    </section>
  );
}

function EntryForm({api, draft, setDraft, onChanged}: {api: Api; draft: Draft; setDraft: (d: Draft) => void; onChanged: () => Promise<void>}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const trade = draft.kind === 'buy' || draft.kind === 'sell';
  const needsQuantity = trade || draft.kind === 'opening' || draft.kind === 'bonus';
  const set = (change: Partial<Draft>) => setDraft({...draft, ...change});
  async function save(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    setMessage('');
    const ticker = draft.ticker.trim().toUpperCase();
    try {
      if (trade) {
        await api('ledger/trades', {method: 'POST', body: {ticker, trade_date: draft.date, side: draft.kind, quantity: dot(draft.quantity), price: dot(draft.price), fees: dot(draft.fees) || '0'}});
      } else {
        await api('ledger/events', {
          method: 'POST',
          body: {
            ticker,
            kind: draft.kind,
            event_date: draft.date,
            ...(needsQuantity ? {quantity: dot(draft.quantity), unit_cost: dot(draft.price)} : {}),
            ...(draft.kind === 'split' ? {factor: dot(draft.factor)} : {}),
            ...(draft.kind === 'rename' ? {target_ticker: draft.target.trim().toUpperCase(), factor: dot(draft.factor) || '1'} : {}),
          },
        });
      }
      setDraft(EMPTY);
      setMessage('Lançamento registrado.');
      await onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  const numeric = {inputMode: 'decimal' as const, pattern: '[0-9]+([.,][0-9]{1,8})?'};
  return (
    <section id="lancamento">
      <h2>Lançamento manual</h2>
      <p className="muted">Para o que não está no extrato: compras antigas, taxas, desdobramentos, bonificações e trocas de código.</p>
      <form className="position-form" onSubmit={save}>
        <label>
          Tipo
          <select value={draft.kind} onChange={e => set({kind: e.target.value as Draft['kind']})}>
            <option value="buy">Compra</option>
            <option value="sell">Venda</option>
            {Object.entries(KINDS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
        </label>
        <label>{draft.kind === 'rename' ? 'Código antigo' : 'Ação'}<input value={draft.ticker} onChange={e => set({ticker: e.target.value})} placeholder="PETR4" required maxLength={6} /></label>
        {draft.kind === 'rename' ? <label>Código novo<input value={draft.target} onChange={e => set({target: e.target.value})} placeholder="AXIA3" required maxLength={6} /></label> : null}
        <label>Data<input type="date" value={draft.date} onChange={e => set({date: e.target.value})} required max={new Date().toLocaleDateString('sv-SE')} /></label>
        {needsQuantity ? <label>Quantidade<input {...numeric} value={draft.quantity} onChange={e => set({quantity: e.target.value})} placeholder="100" required /></label> : null}
        {needsQuantity ? <label>{trade ? 'Preço por ação (R$)' : 'Custo por ação (R$)'}<input {...numeric} value={draft.price} onChange={e => set({price: e.target.value})} placeholder="32,50" required /></label> : null}
        {trade ? <label>Taxas (R$)<input {...numeric} value={draft.fees} onChange={e => set({fees: e.target.value})} placeholder="0" /></label> : null}
        {draft.kind === 'split' || draft.kind === 'rename' ? <label>Novas ações por antiga<input {...numeric} value={draft.factor} onChange={e => set({factor: e.target.value})} placeholder={draft.kind === 'split' ? '2' : '1'} required={draft.kind === 'split'} /></label> : null}
        <button type="submit" className="primary" disabled={busy}>{busy ? 'Salvando…' : 'Registrar'}</button>
      </form>
      {draft.kind === 'split' ? <p className="hint">Desdobramento de 1 para 2: informe 2. Grupamento de 10 para 1: informe 0,1.</p> : null}
      {error ? <p className="error" role="alert">{error}</p> : null}
      {message ? <p className="success" role="status">{message}</p> : null}
    </section>
  );
}

function Trades({api, version, onDelete}: {api: Api; version: number; onDelete: (path: string, question: string) => void}) {
  const [ticker, setTicker] = useState('');
  const [limit, setLimit] = useState(50);
  const valid = /^[A-Za-z][A-Za-z0-9]{3}\d{1,2}$/.test(ticker);
  const {data, error, reload} = useResource<{items: Trade[]; more: boolean}>(api, `ledger/trades?limit=${limit}${valid ? `&ticker=${ticker}` : ''}`);
  useEffect(() => {
    if (version) reload();
  }, [version, reload]);
  return (
    <section>
      <div className="section-heading">
        <h2>Operações</h2>
        <label>Filtrar por ação<input value={ticker} onChange={e => setTicker(e.target.value)} placeholder="Todas" maxLength={6} /></label>
      </div>
      {error ? <p className="error" role="alert">{error}</p> : null}
      <div className="table">
        <table>
          <thead><tr><th>Data</th><th>Ação</th><th>Tipo</th><th className="num">Quantidade</th><th className="num">Preço</th><th className="num">Taxas</th><th className="num">Total</th><th>Origem</th><th><span className="sr-only">Ações</span></th></tr></thead>
          <tbody>
            {data?.items.map(t => (
              <tr key={t.id}>
                <td>{dateBR(t.trade_date)}</td>
                <td><b>{t.ticker}</b></td>
                <td>{t.side === 'buy' ? 'Compra' : 'Venda'}</td>
                <td className="num">{quantity(t.quantity)}</td>
                <td className="num">{money(t.price)}</td>
                <td className="num">{money(t.fees)}</td>
                <td className="num">{money(Number(t.quantity) * Number(t.price) + (t.side === 'buy' ? 1 : -1) * Number(t.fees))}</td>
                <td>{t.source === 'manual' ? 'Manual' : 'Extrato B3'}<small>{t.institution}</small></td>
                <td>{t.source === 'manual' ? <button type="button" className="delete" onClick={() => onDelete(`ledger/trades/${t.id}`, 'Excluir esta operação?')}>Excluir</button> : null}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data?.more && limit < 500 ? <button type="button" onClick={() => setLimit(500)}>Mostrar mais</button> : null}
    </section>
  );
}

export default function Contributions({api, onChanged}: {api: Api; onChanged: () => Promise<void>}) {
  const {data, error, reload} = useResource<Ledger>(api, 'ledger');
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [mode, setMode] = useState<'month' | 'year'>('month');
  const [version, setVersion] = useState(0);
  const [actionError, setActionError] = useState('');
  const registering = Boolean(data?.registering);

  async function refresh() {
    reload();
    setVersion(v => v + 1);
    await onChanged();
  }
  // The worker verifies new tickers in the background; follow it until it is done.
  useEffect(() => {
    if (!registering) return;
    const timer = setInterval(() => {
      reload();
      onChanged().catch(() => undefined);
    }, 10000);
    return () => clearInterval(timer);
  }, [registering, reload, onChanged]);

  async function act(path: string, method: 'POST' | 'DELETE', question?: string) {
    if (question && !confirm(question)) return;
    setActionError('');
    try {
      await api(path, {method, ...(method === 'POST' ? {body: {}} : {})});
      await refresh();
    } catch (e) {
      setActionError((e as Error).message);
    }
  }
  function fill(change: Partial<Draft>) {
    setDraft({...EMPTY, ...change});
    document.getElementById('lancamento')?.scrollIntoView({behavior: 'smooth'});
  }
  if (error && !data) return <p className="error" role="alert">{error}</p>;
  if (!data) return <p role="status">Carregando aportes…</p>;

  const pending = data.tickers.filter(isPending);
  const comma = (value: string) => String(Number(value)).replace('.', ',');
  return (
    <>
      {registering ? <p className="sync-banner" role="status"><span className="spinner" aria-hidden="true" /> Verificando as ações importadas na B3 e na CVM. A página se atualiza sozinha.</p> : null}
      {actionError ? <p className="error" role="alert">{actionError}</p> : null}
      {data.trade_count ? (
        <>
          <section className="totals">
            <article><h2>Aporte líquido</h2><strong>{money(data.net)}</strong><small>Compras menos vendas desde {dateBR(data.first_date)}</small></article>
            <article><h2>Compras</h2><strong>{money(data.bought)}</strong><small>Vendas: {money(data.sold)}</small></article>
            <article><h2>Resultado das vendas</h2><strong>{data.complete ? signedMoney(data.realized) : 'Incompleto'}</strong><small>{data.complete ? 'Antes de impostos' : 'Resolva as pendências abaixo'}</small></article>
          </section>
          {data.without_fees ? <p className="hint">O extrato da B3 não informa corretagem nem taxas, então {data.without_fees === data.trade_count ? 'os custos não as incluem' : `${data.without_fees} operações estão sem elas`}. Não use estes valores diretamente na declaração de imposto.</p> : null}
        </>
      ) : null}
      {pending.length ? (
        <section className="health-notices">
          <h2>Pendências ({pending.length})</h2>
          <p className="muted">Enquanto houver pendência, a posição cadastrada dessas ações não é alterada.</p>
          {pending.map(t => (
            <div className="company-health-row" key={t.ticker}>
              <b>{t.ticker}</b> <span className="status-pill partial">{STATUS[t.status]}</span>
              <p>{t.message}</p>
              {t.suggestion ? <p className="muted">Se a diferença vier de compras anteriores ao extrato, um saldo inicial de {quantity(t.suggestion.quantity)} ações{t.suggestion.unit_cost ? ` a ${money(t.suggestion.unit_cost)}` : ''} faz a conta fechar. Se houve desdobramento ou bonificação, registre o evento.</p> : null}
              <div className="pending-actions">
                {t.status === 'unregistered' ? (
                  <>
                    <button type="button" onClick={() => fill({kind: 'rename', ticker: t.ticker})}>Registrar troca de código</button>
                    <button type="button" onClick={() => act('ledger/retry', 'POST')}>Verificar de novo</button>
                  </>
                ) : (
                  <>
                    <button type="button" onClick={() => fill({kind: 'opening', ticker: t.ticker, ...(t.suggestion ? {date: t.suggestion.event_date, quantity: comma(t.suggestion.quantity), price: t.suggestion.unit_cost ? comma(t.suggestion.unit_cost) : ''} : {})})}>Informar saldo inicial</button>
                    <button type="button" onClick={() => fill({kind: 'split', ticker: t.ticker})}>Registrar desdobramento</button>
                  </>
                )}
                {t.status === 'divergent' ? <button type="button" onClick={() => act(`ledger/adopt/${t.ticker}`, 'POST', `Trocar a posição de ${t.ticker} para ${quantity(t.quantity)} ações a ${money(t.average_price)}?`)}>Usar o valor calculado</button> : null}
              </div>
            </div>
          ))}
        </section>
      ) : null}
      {data.trade_count ? (
        <section>
          <div className="section-heading">
            <div><h2>Aportes por {mode === 'month' ? 'mês' : 'ano'}</h2><p className="muted">Compras menos vendas; valores negativos são retiradas.</p></div>
            <div className="segmented" role="group" aria-label="Agrupar aportes">
              <button type="button" className={mode === 'month' ? 'selected' : ''} aria-pressed={mode === 'month'} onClick={() => setMode('month')}>12 meses</button>
              <button type="button" className={mode === 'year' ? 'selected' : ''} aria-pressed={mode === 'year'} onClick={() => setMode('year')}>Por ano</button>
            </div>
          </div>
          <div className="table contributions-chart"><BarChart bars={bars(data.months, mode)} format={v => (v === 0 ? '' : compactMoney(v))} label="Aporte líquido por período" /></div>
        </section>
      ) : null}
      <ImportPanel api={api} onChanged={refresh} />
      {data.tickers.length ? (
        <section>
          <h2>Por ação</h2>
          <div className="table">
            <table>
              <thead><tr><th>Ação</th><th className="num">Quantidade</th><th className="num">Preço médio</th><th className="num">Compras</th><th className="num">Vendas</th><th className="num">Resultado das vendas</th><th>Situação</th></tr></thead>
              <tbody>
                {data.tickers.map(t => (
                  <tr key={t.ticker}>
                    <td><b>{t.ticker}</b><small>{count(t.trades)}</small></td>
                    <td className="num">{quantity(t.quantity)}</td>
                    <td className="num">{Number(t.quantity) ? money(t.average_price) : '—'}</td>
                    <td className="num">{money(t.bought)}</td>
                    <td className="num">{money(t.sold)}</td>
                    <td className={`num ${tone(t.realized)}`}>{isPending(t) ? '—' : signedMoney(t.realized)}</td>
                    <td title={t.message ?? undefined}><span className={`status-pill ${t.status === 'ok' ? 'success' : isPending(t) ? 'partial' : ''}`}>{STATUS[t.status]}</span>{t.status === 'registering' && t.message ? <small>B3 indisponível; nova tentativa automática</small> : null}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}
      <EntryForm api={api} draft={draft} setDraft={setDraft} onChanged={refresh} />
      {data.trade_count ? <Trades api={api} version={version} onDelete={(path, question) => act(path, 'DELETE', question)} /> : null}
      {data.events.length || data.imports.length ? (
        <section>
          <h2>Eventos e importações</h2>
          {data.events.length ? (
            <div className="table">
              <table>
                <thead><tr><th>Data</th><th>Ação</th><th>Evento</th><th>Detalhe</th><th><span className="sr-only">Ações</span></th></tr></thead>
                <tbody>
                  {data.events.map(e => (
                    <tr key={e.id}>
                      <td>{dateBR(e.event_date)}</td>
                      <td><b>{e.ticker}</b></td>
                      <td>{KINDS[e.kind]}</td>
                      <td>{e.quantity ? `${quantity(e.quantity)} ações a ${money(e.unit_cost)}` : `${e.target_ticker ? `Para ${e.target_ticker} · ` : ''}fator ${decimal(e.factor, 4)}`}</td>
                      <td><button type="button" className="delete" onClick={() => act(`ledger/events/${e.id}`, 'DELETE', 'Excluir este evento?')}>Excluir</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : null}
          {data.imports.map(i => (
            <div className="company-health-row" key={i.id}>
              <b>{i.filename}</b>
              <small>{dateTimeBR(i.imported_at)} · {count(i.added)} · {i.duplicates} repetidas</small>
              <Ignored items={i.ignored} />
              <div className="pending-actions"><button type="button" className="delete" onClick={() => act(`ledger/imports/${i.id}`, 'DELETE', `Desfazer a importação de ${i.filename}? Serão removidas: ${count(i.added)}.`)}>Desfazer importação</button></div>
            </div>
          ))}
        </section>
      ) : null}
    </>
  );
}
