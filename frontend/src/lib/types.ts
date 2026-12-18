export type Position = {
  id: number;
  ticker: string;
  company_id: number;
  company: string;
  sector: string | null;
  logo_url: string | null;
  ledger_managed: boolean;
  quantity: string;
  average_price: string;
  invested: string;
  price: string | null;
  price_date: string | null;
  price_time: string | null;
  source: string | null;
  stale: boolean;
  market_value: string | null;
  unrealized_gain: string | null;
  gain_percent: string | null;
  day_change: string | null;
  day_change_percent: string | null;
  dividends_12m_per_share: string | null;
  income_12m: string | null;
  dividend_yield: string | null;
  allocation_percent: string | null;
};

export type Portfolio = {
  positions: Position[];
  invested: string;
  market_value: string | null;
  known_market_value: string;
  unrealized_gain: string | null;
  gain_percent: string | null;
  day_change: string | null;
  day_change_percent: string | null;
  income_12m: string | null;
  complete: boolean;
  allocation_partial: boolean;
  by_sector: {sector: string; market_value: string; allocation_percent: string}[];
};

export type Alert = {code: string; message: string; severity: string; reference_date?: string};

export type HealthSummary = {
  company_id: number;
  tickers: string[];
  name: string;
  classification: string;
  score: string | null;
  partial: boolean;
  pending: boolean;
  alerts: Alert[];
  missing: string[];
  stale: boolean;
};

export type Stage = {job_type: string; label: string; status: string; started_at: string; finished_at: string | null; problems: string[]};

export type Status = {
  now: string;
  next_daily_sync: string;
  initial_sync_pending: boolean;
  market_open: boolean;
  brapi: {
    token_configured: boolean;
    plan: string;
    plan_label: string;
    refresh_minutes: number;
    history_range: string;
    dividends: boolean;
    budget: {limit: number; used: number; remaining: number; spendable: number; daily: number; period: string} | null;
    last_error: string | null;
    auto_refresh_minutes: number | null;
    last_quote_at: string | null;
  };
  stages: Stage[];
  problems: number;
};

export type PortfolioHistory = {
  points: {date: string; market_value: string; invested: string}[];
  tickers: string[];
  complete: boolean;
  note?: string;
};

export type Snapshot = {id: number; snapshot_date: string; captured_at: string; market_value: string | null; invested: string; unrealized_gain: string | null; complete: boolean};

export type LedgerTicker = {
  ticker: string;
  status: 'ok' | 'closed' | 'registering' | 'unregistered' | 'divergent' | 'error';
  message: string | null;
  quantity: string;
  average_price: string;
  realized: string;
  registered_quantity: string | null;
  registered_average_price: string | null;
  suggestion: {event_date: string; quantity: string; unit_cost: string | null} | null;
  bought: string;
  sold: string;
  net: string;
  trades: number;
};

export type IgnoredRow = {line: number; ticker: string; date: string; reason: string};

export type ImportPreview = {
  import_id: number | null;
  confirmed: boolean;
  added: number;
  duplicates: number;
  first_date: string | null;
  last_date: string | null;
  ignored: IgnoredRow[];
  tickers: Omit<LedgerTicker, 'bought' | 'sold' | 'net' | 'trades'>[];
};

export type Trade = {id: number; ticker: string; trade_date: string; side: 'buy' | 'sell'; quantity: string; price: string; fees: string; institution: string | null; source: string};

export type Ledger = {
  bought: string;
  sold: string;
  net: string;
  realized: string;
  complete: boolean;
  first_date: string | null;
  last_date: string | null;
  trade_count: number;
  without_fees: number;
  registering: boolean;
  months: {month: string; bought: string; sold: string; net: string; realized: string}[];
  tickers: LedgerTicker[];
  events: {id: number; ticker: string; event_date: string; kind: 'opening' | 'split' | 'bonus' | 'rename'; quantity: string | null; unit_cost: string | null; factor: string | null; target_ticker: string | null; note: string | null}[];
  imports: {id: number; filename: string; imported_at: string; added: number; duplicates: number; ignored: IgnoredRow[]}[];
};
