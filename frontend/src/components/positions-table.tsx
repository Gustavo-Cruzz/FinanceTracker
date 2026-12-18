'use client';
import {useState} from 'react';
import type {Position} from '../lib/types';
import {dateBR, money, percent, quantity, signedMoney, timeBR, tone} from '../lib/format';

type Key = 'ticker' | 'market_value' | 'gain_percent' | 'day_change_percent' | 'allocation_percent';

export function AssetLogo({ticker, url}: {ticker: string; url: string | null}) {
  return url ? <img className="asset-logo" src={url} alt="" width={30} height={30} loading="lazy" /> : <span className="asset-logo placeholder" aria-hidden="true">{ticker.slice(0, 2)}</span>;
}

export function priceNote(p: Position) {
  if (!p.price_date) return 'Aguardando primeira cotação';
  if (p.source === 'brapi' && p.price_time) return `${timeBR(p.price_time)} · atraso do provedor`;
  return `Fechamento ${dateBR(p.price_date)}`;
}

export default function PositionsTable({positions, onOpen, onEdit, onDelete}: {positions: Position[]; onOpen: (ticker: string) => void; onEdit?: (p: Position) => void; onDelete?: (p: Position) => void}) {
  const [sort, setSort] = useState<{key: Key; desc: boolean}>({key: 'market_value', desc: true});
  const rows = [...positions].sort((a, b) => {
    if (sort.key === 'ticker') return sort.desc ? b.ticker.localeCompare(a.ticker) : a.ticker.localeCompare(b.ticker);
    const av = a[sort.key] === null ? -Infinity : Number(a[sort.key]);
    const bv = b[sort.key] === null ? -Infinity : Number(b[sort.key]);
    return sort.desc ? bv - av : av - bv;
  });
  const header = (key: Key, label: string, numeric = true) => (
    <th className={numeric ? 'num' : ''} aria-sort={sort.key === key ? (sort.desc ? 'descending' : 'ascending') : 'none'}>
      <button type="button" className="sort" onClick={() => setSort(s => ({key, desc: s.key === key ? !s.desc : key !== 'ticker'}))}>
        {label}
        {sort.key === key ? (sort.desc ? ' ↓' : ' ↑') : ''}
      </button>
    </th>
  );
  if (!positions.length) return null;
  return (
    <div className="table">
      <table className="positions">
        <thead>
          <tr>
            {header('ticker', 'Ativo', false)}
            <th className="num">Quantidade</th>
            <th className="num">Preço médio</th>
            <th className="num">Cotação</th>
            {header('day_change_percent', 'Hoje')}
            {header('market_value', 'Valor atual')}
            {header('gain_percent', 'Resultado')}
            {header('allocation_percent', 'Peso')}
            {onEdit || onDelete ? <th><span className="sr-only">Ações</span></th> : null}
          </tr>
        </thead>
        <tbody>
          {rows.map(p => (
            <tr key={p.id}>
              <td>
                <button type="button" className="asset-cell" onClick={() => onOpen(p.ticker)} title={`Abrir ${p.ticker}`}>
                  <AssetLogo ticker={p.ticker} url={p.logo_url} />
                  <span>
                    <b>{p.ticker}</b>
                    <small>{p.company}</small>
                  </span>
                </button>
              </td>
              <td className="num">{quantity(p.quantity)}</td>
              <td className="num">{money(p.average_price)}</td>
              <td className="num">
                {money(p.price, 'Sem cotação')}
                <small className={p.stale ? 'warn-text' : ''}>{priceNote(p)}</small>
              </td>
              <td className={`num ${tone(p.day_change_percent)}`}>{percent(p.day_change_percent, {signed: true})}</td>
              <td className="num">{money(p.market_value)}</td>
              <td className={`num ${tone(p.unrealized_gain)}`}>
                {signedMoney(p.unrealized_gain)}
                <small className={tone(p.gain_percent)}>{percent(p.gain_percent, {signed: true})}</small>
              </td>
              <td className="num">{percent(p.allocation_percent, {digits: 1})}</td>
              {onEdit || onDelete ? (
                <td className="actions">
                  {p.ledger_managed ? <small title="Corrija em Aportes">Calculada pelas operações</small> : null}
                  {onEdit && !p.ledger_managed ? <button type="button" onClick={() => onEdit(p)}>Editar</button> : null}
                  {onDelete && !p.ledger_managed ? <button type="button" className="delete" onClick={() => onDelete(p)}>Excluir</button> : null}
                </td>
              ) : null}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
