export async function api<T = unknown>(path: string, options: RequestInit = {}): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body) headers.set('Content-Type', 'application/json');
  if (options.method && options.method !== 'GET') {
    const me = await fetch('/api/me', { cache: 'no-store' });
    if (me.ok) headers.set('X-CSRF-Token', (await me.json()).csrf);
  }
  const response = await fetch(`/api${path}`, { ...options, headers, cache: 'no-store' });
  if (!response.ok) {
    const body = await response.json().catch(() => ({ detail: response.statusText }));
    const errMessage =
      body.detail || body.message || (typeof body === 'string' ? body : response.statusText || 'Request failed');
    throw new Error(typeof errMessage === 'string' ? errMessage : JSON.stringify(errMessage));
  }
  return response.json();
}

export type MarketKind = 'equity' | 'index-futures' | 'index-options' | 'commodities' | 'currency';

export type Session = {
  id: string;
  state: string;
  created: string;
  config: {
    name: string;
    market?: string;
    exchange?: string;
    mode?: 'paper' | 'live';
    symbol: string;
    tradingsymbol?: string | null;
    side?: 'BUY' | 'SELL';
    product?: 'MIS' | 'NRML' | 'CNC';
    quantity?: number;
    lots?: number;
    lot_size?: number;
    timeframe?: string;
    condition_type?: string;
    expiry?: string | null;
    strike?: string | null;
    option_type?: 'CE' | 'PE' | null;
    target: string;
    max_loss: string;
    start_at: string;
    stop_entry_at: string;
    exit_at: string;
  };
  data: {
    quantity?: number;
    entered?: number;
    entry_price?: string | null;
    exit_price?: string | null;
    closed_at?: string | null;
    outcome?: 'PROFIT' | 'LOSS' | 'CANCELLED' | 'STOPPED' | 'BREAKEVEN' | string | null;
    entry_cancelled?: boolean;
    estimated_net?: string;
    realized?: string;
    unrealized?: string;
    fees?: string;
    price?: string | null;
    tradingsymbol?: string;
    last_tick?: string;
    last_reconciliation?: string;
    protective_action?: string | null;
    source?: string;
    st_direction?: number | null;
    supertrend_value?: string | null;
    mode?: 'paper' | 'live';
    broker_order_id?: string | null;
    feed_warning?: string;
  };
};

export type Strategy = {
  id: string;
  name: string;
  version: number;
  config: {
    market?: string;
    symbol?: string;
    side?: string;
    mode?: string;
    condition_type?: string;
    entry_rule: unknown;
    quantity: number;
    target: string;
    max_loss: string;
  };
};

export type Entry = { id: string; created: string; session_id: string; [key: string]: unknown };

export type BrokerStatus = {
  status: string;
  account: string | null;
  expires: string | null;
  configured: boolean;
  config_source?: string;
  expected_user: string | null;
  api_key_masked: string | null;
  redirect_url: string;
  encryption_ready: boolean;
  execution: string;
  compliance: string;
};

export type ChartBar = {
  time: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
};

export type SupertrendPoint = {
  time: string;
  value: string | null;
  direction: number | null;
};

export type MarketChartResponse = {
  market: MarketKind;
  exchange: string;
  symbol: string;
  tradingsymbol: string;
  interval: string;
  price: number;
  prev_close: number;
  pct_change: number;
  volume: number;
  lot_size: number;
  tick_size: string;
  expiry?: string | null;
  strike?: number | null;
  option_type?: 'CE' | 'PE' | null;
  bars: ChartBar[];
  supertrend: SupertrendPoint[];
  signal: 'BULLISH' | 'BEARISH' | 'NEUTRAL' | 'UNAVAILABLE';
  st_direction: number | null;
  supertrend_value: string | null;
  sma20: string | null;
  source: string;
  source_status?: 'ZERODHA' | 'PUBLIC REFERENCE' | 'MIXED / FALLBACK' | 'SYNTHETIC' | 'UNAVAILABLE';
  quote_source?: string;
  candles_source?: string;
  is_synthetic?: boolean;
  is_stale?: boolean;
  last_bar_time?: string | null;
  incremental?: boolean;
  kite_connected: boolean;
  feed_ok: boolean;
  fetched_at: string;
};

export type OptionChainResponse = {
  underlying: 'NIFTY' | 'BANKNIFTY';
  spot: number;
  spot_change_pct: number;
  expiry: string;
  expiries: string[];
  atm_strike: number;
  lot_size: number;
  source: string;
  kite_connected: boolean;
  chain: {
    strike: number;
    is_atm: boolean;
    ce: { tradingsymbol: string; ltp: number | null; delta?: number; oi: number | null; volume: number | null; lot_size: number };
    pe: { tradingsymbol: string; ltp: number | null; delta?: number; oi: number | null; volume: number | null; lot_size: number };
  }[];
};

export type SegmentsSummaryResponse = {
  index_futures: {
    symbol: string;
    name: string;
    exchange: string;
    price: number | null;
    pct_change: number | null;
    lot_size: number;
    tick_size: string;
    signal: string;
    expiries: string[];
    tradingsymbol: string;
    source: string;
    feed_ok: boolean;
  }[];
  commodities: {
    symbol: string;
    name: string;
    exchange: string;
    unit: string;
    price: number | null;
    pct_change: number | null;
    lot_size: number;
    tick_size: string;
    signal: string;
    supertrend_value: string | null;
    tradingsymbol: string;
    chartink_url: string;
    source: string;
    feed_ok: boolean;
  }[];
  currency: {
    symbol: string;
    name: string;
    exchange: string;
    price: number | null;
    pct_change: number | null;
    lot_size: number;
    tick_size: string;
    signal: string;
    tradingsymbol: string;
    source: string;
    feed_ok: boolean;
  }[];
  kite_connected: boolean;
  fetched_at: string;
};
