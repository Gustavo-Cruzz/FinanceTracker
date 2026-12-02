'use client';
import {useEffect, useRef, useState} from 'react';
import type {Api} from '../lib/api';

type Result = {symbol: string; name: string; sub_type: string | null; sector: string | null; logo_url: string | null};
const VALID = /^[A-Z][A-Z0-9]{3}([3-8]|11)$/;

/** Ticker input with suggestions from the brapi catalog. Typing a code directly always works. */
export default function TickerSearch({api, value, onChange}: {api: Api; value: string; onChange: (ticker: string) => void}) {
  const [results, setResults] = useState<Result[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const term = value.trim();
    if (term.length < 2) {
      setResults([]);
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(() => {
      api<Result[]>(`tickers/search?q=${encodeURIComponent(term)}`, {signal: controller.signal})
        .then(rows => {
          if (!controller.signal.aborted) {
            setResults(rows.filter(r => VALID.test(r.symbol)));
            setActive(0);
          }
        })
        .catch(() => setResults([]));
    }, 220);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [api, value]);
  useEffect(() => {
    const close = (event: MouseEvent) => {
      if (box.current && !box.current.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, []);
  function choose(result: Result) {
    onChange(result.symbol);
    setOpen(false);
  }
  const showList = open && results.length > 0 && !(results.length === 1 && results[0].symbol === value);
  return (
    <div className="ticker-search" ref={box}>
      <label>
        Ativo
        <input
          name="ticker"
          value={value}
          placeholder="Ex.: PETR4, TAEE11 ou Itaú"
          autoComplete="off"
          required
          role="combobox"
          aria-expanded={showList}
          aria-controls="ticker-options"
          onFocus={() => setOpen(true)}
          onChange={e => {
            onChange(e.target.value.toUpperCase());
            setOpen(true);
          }}
          onKeyDown={e => {
            if (!showList) return;
            if (e.key === 'ArrowDown') {
              e.preventDefault();
              setActive(a => Math.min(results.length - 1, a + 1));
            } else if (e.key === 'ArrowUp') {
              e.preventDefault();
              setActive(a => Math.max(0, a - 1));
            } else if (e.key === 'Enter') {
              e.preventDefault();
              choose(results[active]);
            } else if (e.key === 'Escape') setOpen(false);
          }}
        />
      </label>
      {showList ? (
        <ul id="ticker-options" role="listbox">
          {results.map((r, i) => (
            <li key={r.symbol} role="option" aria-selected={i === active} className={i === active ? 'active' : ''} onMouseDown={e => e.preventDefault()} onClick={() => choose(r)} onMouseEnter={() => setActive(i)}>
              {r.logo_url ? <img src={r.logo_url} alt="" width={22} height={22} /> : <span className="logo-placeholder">{r.symbol.slice(0, 2)}</span>}
              <b>{r.symbol}</b>
              <span>{r.name}</span>
              {r.sub_type === 'unit' ? <em>Unit</em> : null}
            </li>
          ))}
        </ul>
      ) : null}
      {value && !VALID.test(value) ? <small>Use o código completo da ação, por exemplo PETR4, VALE3 ou TAEE11.</small> : null}
    </div>
  );
}
