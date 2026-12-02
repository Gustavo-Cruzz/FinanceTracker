type Num = string | number | null | undefined;

const asNumber = (value: Num) => (value === null || value === undefined || value === '' ? null : Number(value));

export function money(value: Num, fallback = '—') {
  const n = asNumber(value);
  return n === null || !Number.isFinite(n) ? fallback : n.toLocaleString('pt-BR', {style: 'currency', currency: 'BRL'});
}

export function signedMoney(value: Num, fallback = '—') {
  const n = asNumber(value);
  if (n === null || !Number.isFinite(n)) return fallback;
  return (n > 0 ? '+' : '') + money(n);
}

export function compactMoney(value: Num, fallback = '—') {
  const n = asNumber(value);
  return n === null || !Number.isFinite(n) ? fallback : n.toLocaleString('pt-BR', {style: 'currency', currency: 'BRL', notation: 'compact', maximumFractionDigits: 1});
}

/** Value already expressed in percent units (12.5 → "12,50%"). */
export function percent(value: Num, {signed = false, digits = 2, fallback = '—'} = {}) {
  const n = asNumber(value);
  if (n === null || !Number.isFinite(n)) return fallback;
  const text = n.toLocaleString('pt-BR', {minimumFractionDigits: digits, maximumFractionDigits: digits}) + '%';
  return signed && n > 0 ? '+' + text : text;
}

/** Ratio expressed as a fraction (0.125 → "12,50%"). */
export function ratioPercent(value: Num, options: {signed?: boolean; digits?: number; fallback?: string} = {}) {
  const n = asNumber(value);
  return percent(n === null ? null : n * 100, options);
}

export function decimal(value: Num, digits = 2, fallback = '—') {
  const n = asNumber(value);
  return n === null || !Number.isFinite(n) ? fallback : n.toLocaleString('pt-BR', {minimumFractionDigits: digits, maximumFractionDigits: digits});
}

export function quantity(value: Num) {
  const n = asNumber(value);
  return n === null ? '—' : n.toLocaleString('pt-BR', {maximumFractionDigits: 8});
}

function toDate(value: string) {
  return new Date(value.length === 10 ? value + 'T12:00:00' : value);
}

export function dateBR(value: string | null | undefined, fallback = '—') {
  return value ? toDate(value).toLocaleDateString('pt-BR') : fallback;
}

export function dateTimeBR(value: string | null | undefined, fallback = '—') {
  return value ? toDate(value).toLocaleString('pt-BR', {dateStyle: 'short', timeStyle: 'short'}) : fallback;
}

export function timeBR(value: string | null | undefined) {
  return value ? toDate(value).toLocaleTimeString('pt-BR', {hour: '2-digit', minute: '2-digit'}) : '—';
}

export function relativeTime(value: string | null | undefined) {
  if (!value) return 'nunca';
  const minutes = Math.round((Date.now() - toDate(value).getTime()) / 60000);
  if (minutes < 1) return 'agora';
  if (minutes < 60) return `há ${minutes} min`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `há ${hours} h`;
  const days = Math.round(hours / 24);
  return days === 1 ? 'ontem' : `há ${days} dias`;
}

/** CSS class for gains and losses. */
export function tone(value: Num) {
  const n = asNumber(value);
  return n === null || n === 0 ? '' : n > 0 ? 'up' : 'down';
}
