'use client';
import {useState} from 'react';
import type {Api} from '../lib/api';
import type {Portfolio, Position} from '../lib/types';
import {investedPreview} from '../lib/decimal-preview';
import TickerSearch from './ticker-search';
import PositionsTable from './positions-table';

export default function PositionsManager({api, portfolio, onChanged, onOpen}: {api: Api; portfolio: Portfolio; onChanged: () => Promise<void>; onOpen: (ticker: string) => void}) {
  const [editing, setEditing] = useState<Position | null>(null);
  const [ticker, setTicker] = useState('');
  const [quantity, setQuantity] = useState('');
  const [average, setAverage] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');

  function reset() {
    setEditing(null);
    setTicker('');
    setQuantity('');
    setAverage('');
  }
  function edit(p: Position) {
    setEditing(p);
    setTicker(p.ticker);
    setQuantity(String(Number(p.quantity)));
    setAverage(String(Number(p.average_price)));
    setMessage('');
    setError('');
    window.scrollTo({top: 0, behavior: 'smooth'});
  }
  async function save(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const normalized = {quantity: quantity.replace(',', '.'), average_price: average.replace(',', '.')};
      if (editing) {
        await api(`positions/${editing.id}`, {method: 'PATCH', body: normalized});
        setMessage(`${editing.ticker} atualizado.`);
      } else {
        const result = await api<{warnings?: string[]}>('positions', {method: 'POST', body: {ticker: ticker.trim().toUpperCase(), ...normalized}});
        setMessage(`${ticker.toUpperCase()} adicionado. Balanços e nota de saúde chegam em alguns minutos, após a coleta da CVM.${result.warnings?.length ? ' Observação: ' + result.warnings.join('; ') : ''}`);
      }
      reset();
      await onChanged();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function remove(p: Position) {
    if (!confirm(`Remover ${p.ticker} da carteira? O histórico de preços e balanços é preservado.`)) return;
    setError('');
    try {
      await api(`positions/${p.id}`, {method: 'DELETE'});
      setMessage(`${p.ticker} removido.`);
      if (editing?.id === p.id) reset();
      await onChanged();
    } catch (e) {
      setError((e as Error).message);
    }
  }
  const preview = investedPreview(quantity.replace(',', '.'), average.replace(',', '.'));
  return (
    <>
      <section>
        <h2>{editing ? `Editar ${editing.ticker}` : 'Adicionar ação'}</h2>
        <p className="muted">Ações (PETR4, VALE3) e units (TAEE11) da B3. Use o preço médio da sua nota de corretagem ou do extrato.</p>
        <form className="position-form" onSubmit={save}>
          {editing ? (
            <label>
              Ativo
              <input value={editing.ticker} disabled />
            </label>
          ) : (
            <TickerSearch api={api} value={ticker} onChange={setTicker} />
          )}
          <label>
            Quantidade
            <input inputMode="decimal" value={quantity} onChange={e => setQuantity(e.target.value)} placeholder="100" required pattern="[0-9]+([.,][0-9]{1,8})?" />
          </label>
          <label>
            Preço médio (R$)
            <input inputMode="decimal" value={average} onChange={e => setAverage(e.target.value)} placeholder="32,50" required pattern="[0-9]+([.,][0-9]{1,8})?" />
          </label>
          <button type="submit" className="primary" disabled={busy}>{busy ? (editing ? 'Salvando…' : 'Verificando na B3 e CVM…') : editing ? 'Salvar alterações' : 'Adicionar'}</button>
          {editing ? <button type="button" onClick={reset}>Cancelar</button> : null}
        </form>
        <p className="investment-preview">
          Total investido: <strong>{preview ?? '—'}</strong>
        </p>
        {busy && !editing ? <p className="muted" role="status">A primeira verificação consulta os cadastros oficiais da B3 e da CVM e pode levar até um minuto.</p> : null}
        {message ? <p className="success" role="status">{message}</p> : null}
        {error ? <p className="error" role="alert">{error}</p> : null}
      </section>
      <section>
        <h2>Posições ({portfolio.positions.length})</h2>
        {portfolio.positions.length ? <PositionsTable positions={portfolio.positions} onOpen={onOpen} onEdit={edit} onDelete={remove} /> : <p className="muted">Nenhuma ação cadastrada ainda.</p>}
      </section>
    </>
  );
}
