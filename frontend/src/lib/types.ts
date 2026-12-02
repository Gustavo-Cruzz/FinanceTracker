export type Position = {
  id: number;
  ticker: string;
  company_id: number;
  company: string;
  sector: string | null;
  logo_url: string | null;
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
