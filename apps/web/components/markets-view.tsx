'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import {
  Activity,
  ArrowUpRight,
  BarChart3,
  Coins,
  Flame,
  Layers,
  LockKeyhole,
  Radio,
  RefreshCw,
  Search,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import {
  api,
  type MarketKind,
  type OptionChainResponse,
  type SegmentsSummaryResponse,
} from '@/lib/api';
import { Button } from './ui/button';
import MarketChart from './market-chart';
import Nifty50Screener from './nifty50-screener';

const MARKET_TABS: {
  id: MarketKind;
  num: string;
  label: string;
  exchange: string;
  subtitle: string;
}[] = [
  { id: 'equity', num: '01', label: 'Equity', exchange: 'NSE', subtitle: 'Nifty 50 & All 218 F&O stocks' },
  { id: 'index-futures', num: '02', label: 'Index Futures', exchange: 'NFO', subtitle: 'Nifty & Bank Nifty Futures' },
  { id: 'index-options', num: '03', label: 'Index Options', exchange: 'NFO', subtitle: 'Expiry & Strike CE / PE Chain' },
  { id: 'commodities', num: '04', label: 'Commodities', exchange: 'MCX', subtitle: 'Mini & Standard: Crude, Natural Gas, Gold, Silver (F&O)' },
  { id: 'currency', num: '05', label: 'Currency', exchange: 'CDS', subtitle: 'USD/INR, EUR/INR, GBP/INR, JPY/INR' },
];

type CommodityScannerRow = {
  symbol: string;
  name: string;
  active: boolean;
  price?: number | null;
  pct_change?: number | null;
  signal?: string;
};

function fmtNum(v: number | null | undefined, digits = 2): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  return v.toLocaleString('en-IN', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export default function MarketsView({
  initialMarket = 'equity',
  publicView = false,
}: {
  initialMarket?: MarketKind;
  publicView?: boolean;
}) {
  const [market, setMarket] = useState<MarketKind>(initialMarket);

  // Equity state
  const [equitySymbol, setEquitySymbol] = useState('RELIANCE');
  const [customEquityInput, setCustomEquityInput] = useState('');

  // Index Futures state
  const [futSymbol, setFutSymbol] = useState<'NIFTY' | 'BANKNIFTY' | 'SENSEX'>('NIFTY');
  const [futExpiry, setFutExpiry] = useState<string>('');

  // Index Options state
  const [optUnderlying, setOptUnderlying] = useState<'NIFTY' | 'BANKNIFTY'>('NIFTY');
  const [optExpiry, setOptExpiry] = useState<string>('');
  const [optStrike, setOptStrike] = useState<number | null>(null);
  const [optType, setOptType] = useState<'CE' | 'PE'>('CE');
  const [optionChain, setOptionChain] = useState<OptionChainResponse | null>(null);
  const [chainLoading, setChainLoading] = useState(false);

  // Commodities state (Mini Futures & Options + Standard)
  type CommSymbol =
    | 'CRUDEOILM'
    | 'NATURALGASM'
    | 'GOLDM'
    | 'SILVERM'
    | 'CRUDEOIL'
    | 'NATURALGAS'
    | 'GOLD'
    | 'SILVER'
    | 'COPPER';
  const [commSymbol, setCommSymbol] = useState<CommSymbol>('CRUDEOILM');
  const [commDerivativeType, setCommDerivativeType] = useState<'FUT' | 'OPT'>('FUT');
  const [commExpiry, setCommExpiry] = useState<'CURRENT' | 'NEXT'>('CURRENT');
  const [commOptionType, setCommOptionType] = useState<'CE' | 'PE'>('CE');
  const [commScanners, setCommScanners] = useState<CommodityScannerRow[]>([]);
  const [commBusy, setCommBusy] = useState<Record<string, boolean>>({});

  // Currency state
  const [currSymbol, setCurrSymbol] = useState<'USDINR' | 'EURINR' | 'GBPINR' | 'JPYINR'>('USDINR');

  // Shared segments summary (futures, commodities, currency)
  const [summary, setSummary] = useState<SegmentsSummaryResponse | null>(null);
  const [summaryLoading, setSummaryLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    const param = new URLSearchParams(location.search).get('market') as MarketKind | null;
    if (param && MARKET_TABS.some(t => t.id === param)) {
      setMarket(param);
    }
  }, []);

  const loadSummary = useCallback(async () => {
    if (publicView) return;
    setSummaryLoading(true);
    try {
      const data = await api<SegmentsSummaryResponse>('/market/segments-summary');
      setSummary(data);
      if (!futExpiry) {
        const match = data.index_futures.find(f => f.symbol === futSymbol);
        if (match?.expiries?.[0]) setFutExpiry(match.expiries[0]);
      }
      setError('');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to load live market summary');
    } finally {
      setSummaryLoading(false);
    }
  }, [publicView, futSymbol, futExpiry]);

  const loadOptionChain = useCallback(async () => {
    if (publicView) return;
    setChainLoading(true);
    try {
      const qs = new URLSearchParams({ underlying: optUnderlying });
      if (optExpiry) qs.set('expiry', optExpiry);
      const data = await api<OptionChainResponse>(`/market/option-chain?${qs.toString()}`);
      setOptionChain(data);
      if (!optExpiry && data.expiry) setOptExpiry(data.expiry);
      if (!optStrike && data.atm_strike) setOptStrike(data.atm_strike);
      setError('');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to load option chain');
    } finally {
      setChainLoading(false);
    }
  }, [publicView, optUnderlying, optExpiry, optStrike]);

  const loadCommodityScanners = useCallback(async () => {
    if (publicView) return;
    try {
      const res = await api<{ commodities: CommodityScannerRow[] }>('/scanners/commodities');
      setCommScanners(res.commodities || []);
    } catch {
      // Optional
    }
  }, [publicView]);

  useEffect(() => {
    if (publicView) return;
    void loadSummary();
    const timer = setInterval(() => void loadSummary(), 15000);
    return () => clearInterval(timer);
  }, [publicView, loadSummary]);

  useEffect(() => {
    if (publicView) return;
    if (market === 'index-options') {
      void loadOptionChain();
    } else if (market === 'commodities') {
      void loadCommodityScanners();
    }
  }, [market, publicView, loadOptionChain, loadCommodityScanners]);

  async function toggleCommodityScanner(symbol: string, active: boolean) {
    if (publicView) return;
    setCommBusy(b => ({ ...b, [symbol]: true }));
    try {
      const res = await api<{ item: CommodityScannerRow }>('/scanners/commodities/toggle', {
        method: 'POST',
        body: JSON.stringify({
          symbol,
          active: !active,
          timeframe: '5m',
          condition: 'supertrend_cross',
        }),
      });
      setCommScanners(prev => prev.map(c => (c.symbol === symbol ? res.item : c)));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to update scanner');
    } finally {
      setCommBusy(b => ({ ...b, [symbol]: false }));
    }
  }

  function applyCustomEquity(e: React.FormEvent) {
    e.preventDefault();
    const cleaned = customEquityInput.trim().toUpperCase().replace(/\.NS$/i, '');
    if (cleaned) setEquitySymbol(cleaned);
  }

  const activeTabMeta = MARKET_TABS.find(t => t.id === market) || MARKET_TABS[0];

  if (publicView) {
    return (
      <div className="mm-public-markets">
        <div className="mm-section-head">
          <div className="mm-card-head-titles">
            <span className="mm-eyebrow">5 INTEGRATED MARKETS</span>
            <h1>Live Prices, Candlestick Charts &amp; Automated Trading</h1>
            <p>
              Explore Equity (Nifty 50 &amp; All 218 F&amp;O stocks), Nifty/Bank Nifty Futures &amp; Options,
              MCX Commodities, and Currency derivatives — powered by real market feeds and Zerodha Kite Connect.
            </p>
          </div>
          <Link href="/login" className="button primary">
            Sign in for Live Terminal <ArrowUpRight size={16} />
          </Link>
        </div>

        <div className="mm-five-grid">
          {MARKET_TABS.map(tab => (
            <div key={tab.id} className="mm-market-card">
              <div className="mm-card-top">
                <span className="mm-num">{tab.num}</span>
                <span className="mm-exch">{tab.exchange}</span>
              </div>
              <h3>{tab.label}</h3>
              <p>{tab.subtitle}</p>
              <Link href="/login" className="mm-card-cta">
                Open Live Charts &amp; Trade <ArrowUpRight size={14} />
              </Link>
            </div>
          ))}
        </div>

        <div className="mm-public-note">
          <LockKeyhole size={18} />
          <div>
            <strong>Sign in to inspect live candlestick charts, option chain &amp; background auto-trades</strong>
            <span>
              Market feeds require an authenticated session. Run free real-data Paper Tests by default or
              connect your Zerodha Kite account for real-money execution.
            </span>
          </div>
          <Link href="/login" className="button outline">Sign In</Link>
        </div>
      </div>
    );
  }

  return (
    <div className="mm-markets-wrap">
      {/* 5 Linear Market Tabs */}
      <div className="mm-tabs-bar" role="tablist" aria-label="Trading Markets">
        {MARKET_TABS.map(tab => {
          const active = tab.id === market;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={active}
              className={`mm-tab-btn ${active ? 'active' : ''}`}
              onClick={() => setMarket(tab.id)}
            >
              <span className="mm-tab-num">{tab.num}</span>
              <div>
                <strong>{tab.label}</strong>
                <small>{tab.exchange}</small>
              </div>
            </button>
          );
        })}
      </div>

      <div className="mm-market-subheader">
        <div>
          <h2>
            {activeTabMeta.num} / {activeTabMeta.label} <span>({activeTabMeta.exchange})</span>
          </h2>
          <p>{activeTabMeta.subtitle}</p>
        </div>
        <div className="mm-header-right">
          {summary && (
            <span className={`mm-conn-pill ${summary.kite_connected ? 'kite' : 'yahoo'}`}>
              <Radio size={13} />
              {summary.kite_connected ? 'ZERODHA KITE LIVE FEED' : 'REAL MARKET FEED (PAPER TEST READY)'}
            </span>
          )}
          <button
            type="button"
            className="mm-refresh-btn-refined"
            disabled={summaryLoading}
            onClick={() => void loadSummary()}
            title="Refresh live market data"
            aria-label="Refresh live market data"
          >
            <RefreshCw size={15} className={summaryLoading ? 'spinning' : ''} />
          </button>
        </div>
      </div>

      {error && (
        <div className="error" role="alert">
          {error}
        </div>
      )}

      {/* 01 / EQUITY */}
      {market === 'equity' && (
        <div className="mm-panel-stack">
          <div className="mm-equity-toolbar">
            <form onSubmit={applyCustomEquity} className="mm-symbol-form">
              <Search size={15} />
              <input
                value={customEquityInput}
                onChange={e => setCustomEquityInput(e.target.value)}
                placeholder="Enter any NSE symbol (e.g. TATAMOTORS, ZOMATO, HAL)…"
                aria-label="Custom NSE symbol"
              />
              <button type="submit" className="mm-load-chart-btn">
                <TrendingUp size={14} />
                <span>Load Chart</span>
              </button>
            </form>
            <div className="mm-quick-chips">
              {['RELIANCE', 'HDFCBANK', 'ICICIBANK', 'INFY', 'TCS', 'SBIN', 'TRENT', 'BEL'].map(sym => (
                <button
                  key={sym}
                  type="button"
                  className={`mm-chip ${equitySymbol === sym ? 'active' : ''}`}
                  onClick={() => setEquitySymbol(sym)}
                >
                  {sym}
                </button>
              ))}
            </div>
          </div>

          <MarketChart market="equity" symbol={equitySymbol} height={340} />

          <div className="mm-screener-card">
            <div className="mm-screener-hint">
              <span>Click any stock name or symbol below to load its live candlestick chart above.</span>
            </div>
            <Nifty50Screener
              selectedSymbol={equitySymbol}
              onSelectSymbol={sym => {
                setEquitySymbol(sym);
                window.scrollTo({ top: 0, behavior: 'smooth' });
              }}
            />
          </div>
        </div>
      )}

      {/* 02 / INDEX FUTURES */}
      {market === 'index-futures' && (
        <div className="mm-panel-stack">
          <div className="mm-cards-grid cols-2">
            {(summary?.index_futures || [
              { symbol: 'NIFTY', name: 'Nifty 50 Index Futures', exchange: 'NFO', price: null, pct_change: null, lot_size: 65, tick_size: '0.05', signal: 'NEUTRAL', expiries: [], tradingsymbol: 'NIFTY FUT', source: '', feed_ok: false },
              { symbol: 'BANKNIFTY', name: 'Bank Nifty Index Futures', exchange: 'NFO', price: null, pct_change: null, lot_size: 30, tick_size: '0.05', signal: 'NEUTRAL', expiries: [], tradingsymbol: 'BANKNIFTY FUT', source: '', feed_ok: false },
              { symbol: 'SENSEX', name: 'BSE Sensex Index Futures', exchange: 'BFO', price: null, pct_change: null, lot_size: 20, tick_size: '0.05', signal: 'NEUTRAL', expiries: [], tradingsymbol: 'SENSEX FUT', source: '', feed_ok: false },
            ]).map(fut => {
              const selected = futSymbol === fut.symbol;
              const up = (fut.pct_change ?? 0) >= 0;
              return (
                <div
                  key={fut.symbol}
                  className={`mm-instrument-card ${selected ? 'selected' : ''}`}
                  onClick={() => {
                    setFutSymbol(fut.symbol as 'NIFTY' | 'BANKNIFTY' | 'SENSEX');
                    if (fut.expiries?.[0]) setFutExpiry(fut.expiries[0]);
                  }}
                >
                  <div className="mm-inst-top">
                    <div>
                      <strong>{fut.symbol} FUTURES</strong>
                      <small>{fut.name} · Lot {fut.lot_size}</small>
                    </div>
                    <span className={`mm-signal-tag ${fut.signal.toLowerCase()}`}>{fut.signal}</span>
                  </div>
                  <div className="mm-inst-price">
                    <b>₹ {fmtNum(fut.price)}</b>
                    {fut.pct_change !== null && (
                      <span className={up ? 'pos' : 'neg'}>
                        {up ? <TrendingUp size={13} /> : <TrendingDown size={13} />}
                        {up ? '+' : ''}
                        {fut.pct_change.toFixed(2)}%
                      </span>
                    )}
                  </div>
                  <div className="mm-inst-foot">
                    <code>{fut.tradingsymbol}</code>
                    <Link
                      href={`/dashboard/trade?market=index-futures&symbol=${fut.symbol}&expiry=${encodeURIComponent(futExpiry || fut.expiries?.[0] || '')}`}
                      className="mm-automate-link"
                      onClick={e => e.stopPropagation()}
                    >
                      Automate <ArrowUpRight size={13} />
                    </Link>
                  </div>
                </div>
              );
            })}
          </div>

          <div className="mm-control-strip">
            <label>
              <span>Contract</span>
              <select
                value={futSymbol}
                onChange={e => setFutSymbol(e.target.value as 'NIFTY' | 'BANKNIFTY' | 'SENSEX')}
              >
                <option value="NIFTY">NIFTY FUTURES (Lot 65)</option>
                <option value="BANKNIFTY">BANKNIFTY FUTURES (Lot 30)</option>
                <option value="SENSEX">SENSEX FUTURES (Lot 20)</option>
              </select>
            </label>
            <label>
              <span>Expiry</span>
              <select value={futExpiry} onChange={e => setFutExpiry(e.target.value)}>
                {(summary?.index_futures.find(f => f.symbol === futSymbol)?.expiries || []).map(exp => (
                  <option key={exp} value={exp}>{exp}</option>
                ))}
              </select>
            </label>
          </div>

          <MarketChart market="index-futures" symbol={futSymbol} expiry={futExpiry || undefined} height={340} />
        </div>
      )}

      {/* 03 / INDEX OPTIONS */}
      {market === 'index-options' && (
        <div className="mm-panel-stack">
          <div className="mm-control-strip">
            <div className="mm-seg-btns">
              {(['NIFTY', 'BANKNIFTY'] as const).map(idx => (
                <button
                  key={idx}
                  type="button"
                  className={`mm-chip ${optUnderlying === idx ? 'active' : ''}`}
                  onClick={() => {
                    setOptUnderlying(idx);
                    setOptExpiry('');
                    setOptStrike(null);
                  }}
                >
                  {idx}
                </button>
              ))}
            </div>
            <label>
              <span>Expiry Date</span>
              <select
                value={optExpiry}
                onChange={e => {
                  setOptExpiry(e.target.value);
                  setOptStrike(null);
                }}
              >
                {(optionChain?.expiries || []).map(exp => (
                  <option key={exp} value={exp}>{exp}</option>
                ))}
              </select>
            </label>
            {optionChain && (
              <div className="mm-spot-summary">
                <span>Spot: <strong>₹ {fmtNum(optionChain.spot)}</strong></span>
                <span>ATM: <strong>{optionChain.atm_strike}</strong></span>
                <span>Lot: <strong>{optionChain.lot_size}</strong></span>
                <span className={`mm-source-pill ${optionChain.kite_connected ? 'kite' : 'sim'}`}>
                  {optionChain.source === 'ZERODHA_KITE_LIVE' ? 'ZERODHA LIVE CHAIN' : 'SPOT-DERIVED ESTIMATE'}
                </span>
              </div>
            )}
            <button
              type="button"
              className="mm-refresh-btn-refined"
              disabled={chainLoading}
              onClick={() => void loadOptionChain()}
              title="Refresh Option Chain"
              aria-label="Refresh Option Chain"
            >
              <RefreshCw size={15} className={chainLoading ? 'spinning' : ''} />
            </button>
          </div>

          {/* Option Chart for selected strike or underlying */}
          <MarketChart
            market="index-options"
            symbol={optUnderlying}
            expiry={optExpiry || undefined}
            strike={optStrike}
            optionType={optStrike ? optType : undefined}
            height={340}
          />

          {/* 21-strike Option Chain */}
          <div className="mm-chain-card">
            <div className="mm-chain-head">
              <h3>
                <Layers size={16} /> {optUnderlying} Option Chain ({optExpiry || 'Current Expiry'})
              </h3>
              <small>Click CE or PE LTP to inspect chart, or click Trade to configure target &amp; stop-loss.</small>
            </div>
            <div className="mm-chain-table-wrap">
              <table className="mm-chain-table">
                <thead>
                  <tr>
                    <th>Trade CE</th>
                    <th>CE OI</th>
                    <th>CE LTP</th>
                    <th className="strike-col">STRIKE</th>
                    <th>PE LTP</th>
                    <th>PE OI</th>
                    <th>Trade PE</th>
                  </tr>
                </thead>
                <tbody>
                  {(optionChain?.chain || []).map(row => {
                    const isSelectedCe = optStrike === row.strike && optType === 'CE';
                    const isSelectedPe = optStrike === row.strike && optType === 'PE';
                    return (
                      <tr key={row.strike} className={row.is_atm ? 'is-atm' : ''}>
                        <td>
                          <Link
                            href={`/dashboard/trade?market=index-options&symbol=${optUnderlying}&expiry=${encodeURIComponent(optionChain?.expiry || '')}&strike=${row.strike}&option_type=CE`}
                            className="mm-opt-btn ce"
                          >
                            Buy/Sell CE
                          </Link>
                        </td>
                        <td className="num">{row.ce.oi ? row.ce.oi.toLocaleString('en-IN') : '—'}</td>
                        <td className="num">
                          <button
                            type="button"
                            className={`mm-ltp-btn ${isSelectedCe ? 'active' : ''}`}
                            onClick={() => {
                              setOptStrike(row.strike);
                              setOptType('CE');
                            }}
                          >
                            ₹ {fmtNum(row.ce.ltp)}
                          </button>
                        </td>
                        <td className="strike-col">
                          <strong>{row.strike}</strong>
                          {row.is_atm && <span className="mm-atm-tag">ATM</span>}
                        </td>
                        <td className="num">
                          <button
                            type="button"
                            className={`mm-ltp-btn ${isSelectedPe ? 'active' : ''}`}
                            onClick={() => {
                              setOptStrike(row.strike);
                              setOptType('PE');
                            }}
                          >
                            ₹ {fmtNum(row.pe.ltp)}
                          </button>
                        </td>
                        <td className="num">{row.pe.oi ? row.pe.oi.toLocaleString('en-IN') : '—'}</td>
                        <td>
                          <Link
                            href={`/dashboard/trade?market=index-options&symbol=${optUnderlying}&expiry=${encodeURIComponent(optionChain?.expiry || '')}&strike=${row.strike}&option_type=PE`}
                            className="mm-opt-btn pe"
                          >
                            Buy/Sell PE
                          </Link>
                        </td>
                      </tr>
                    );
                  })}
                  {(!optionChain || optionChain.chain.length === 0) && (
                    <tr>
                      <td colSpan={7} className="empty">
                        {chainLoading ? 'Loading live option strikes…' : 'Option chain unavailable'}
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* 04 / COMMODITIES (MCX) */}
      {market === 'commodities' && (
        <div className="mm-panel-stack">
          {/* Commodity Contract & Expiry Controls */}
          <div className="mm-option-controls" style={{ marginBottom: 16 }}>
            <label>
              <span>Derivative Structure</span>
              <div className="mm-chips-row">
                <button
                  type="button"
                  className={`mm-chip ${commDerivativeType === 'FUT' ? 'active' : ''}`}
                  onClick={() => setCommDerivativeType('FUT')}
                >
                  Futures (FUT)
                </button>
                <button
                  type="button"
                  className={`mm-chip ${commDerivativeType === 'OPT' ? 'active' : ''}`}
                  onClick={() => setCommDerivativeType('OPT')}
                >
                  Options (CE / PE)
                </button>
              </div>
            </label>

            <label>
              <span>Expiry Cycle</span>
              <div className="mm-chips-row">
                <button
                  type="button"
                  className={`mm-chip ${commExpiry === 'CURRENT' ? 'active' : ''}`}
                  onClick={() => setCommExpiry('CURRENT')}
                >
                  Current Month
                </button>
                <button
                  type="button"
                  className={`mm-chip ${commExpiry === 'NEXT' ? 'active' : ''}`}
                  onClick={() => setCommExpiry('NEXT')}
                >
                  Next Month
                </button>
              </div>
            </label>

            {commDerivativeType === 'OPT' && (
              <label>
                <span>Option Type</span>
                <div className="mm-chips-row">
                  <button
                    type="button"
                    className={`mm-chip ${commOptionType === 'CE' ? 'active' : ''}`}
                    onClick={() => setCommOptionType('CE')}
                  >
                    CE (Call)
                  </button>
                  <button
                    type="button"
                    className={`mm-chip ${commOptionType === 'PE' ? 'active' : ''}`}
                    onClick={() => setCommOptionType('PE')}
                  >
                    PE (Put)
                  </button>
                </div>
              </label>
            )}
          </div>

          {/* Commodity Cards Grid (Mini Futures & Options + Standard) */}
          <div className="mm-cards-grid cols-4">
            {(summary?.commodities || [
              { symbol: 'CRUDEOILM', name: 'Crude Oil Mini', exchange: 'MCX', unit: '10 BBL', price: null, pct_change: null, lot_size: 10, tick_size: '1.00', signal: 'NEUTRAL', supertrend_value: null, tradingsymbol: 'CRUDEOILM', chartink_url: '', source: '', feed_ok: false },
              { symbol: 'NATURALGASM', name: 'Natural Gas Mini', exchange: 'MCX', unit: '250 mmBtu', price: null, pct_change: null, lot_size: 250, tick_size: '0.10', signal: 'NEUTRAL', supertrend_value: null, tradingsymbol: 'NATURALGASM', chartink_url: '', source: '', feed_ok: false },
              { symbol: 'GOLDM', name: 'Gold Mini', exchange: 'MCX', unit: '100 g', price: null, pct_change: null, lot_size: 10, tick_size: '1.00', signal: 'NEUTRAL', supertrend_value: null, tradingsymbol: 'GOLDM', chartink_url: '', source: '', feed_ok: false },
              { symbol: 'SILVERM', name: 'Silver Mini', exchange: 'MCX', unit: '5 KG', price: null, pct_change: null, lot_size: 5, tick_size: '1.00', signal: 'NEUTRAL', supertrend_value: null, tradingsymbol: 'SILVERM', chartink_url: '', source: '', feed_ok: false },
              { symbol: 'CRUDEOIL', name: 'Crude Oil', exchange: 'MCX', unit: '100 BBL', price: null, pct_change: null, lot_size: 100, tick_size: '1.00', signal: 'NEUTRAL', supertrend_value: null, tradingsymbol: 'CRUDEOIL', chartink_url: '', source: '', feed_ok: false },
              { symbol: 'NATURALGAS', name: 'Natural Gas', exchange: 'MCX', unit: '1250 mmBtu', price: null, pct_change: null, lot_size: 1250, tick_size: '0.10', signal: 'NEUTRAL', supertrend_value: null, tradingsymbol: 'NATURALGAS', chartink_url: '', source: '', feed_ok: false },
              { symbol: 'GOLD', name: 'Gold', exchange: 'MCX', unit: '1 KG (INR/10g)', price: null, pct_change: null, lot_size: 100, tick_size: '1.00', signal: 'NEUTRAL', supertrend_value: null, tradingsymbol: 'GOLD', chartink_url: '', source: '', feed_ok: false },
              { symbol: 'SILVER', name: 'Silver', exchange: 'MCX', unit: '30 KG (INR/kg)', price: null, pct_change: null, lot_size: 30, tick_size: '1.00', signal: 'NEUTRAL', supertrend_value: null, tradingsymbol: 'SILVER', chartink_url: '', source: '', feed_ok: false },
              { symbol: 'COPPER', name: 'Copper', exchange: 'MCX', unit: '2.5 MT (INR/kg)', price: null, pct_change: null, lot_size: 2500, tick_size: '0.05', signal: 'NEUTRAL', supertrend_value: null, tradingsymbol: 'COPPER', chartink_url: '', source: '', feed_ok: false },
            ]).map(item => {
              const selected = commSymbol === item.symbol;
              const up = (item.pct_change ?? 0) >= 0;
              const scanner = commScanners.find(c => c.symbol === item.symbol);
              const isMini = item.symbol.endsWith('M');
              return (
                <div
                  key={item.symbol}
                  className={`mm-instrument-card ${selected ? 'selected' : ''}`}
                  onClick={() => setCommSymbol(item.symbol as typeof commSymbol)}
                >
                  <div className="mm-inst-top">
                    <div>
                      <strong>
                        <Flame size={13} /> {item.symbol}
                        {isMini && <span className="mm-mini-tag" style={{ marginLeft: 6, fontSize: 10, padding: '2px 5px', borderRadius: 4, background: 'rgba(217, 119, 6, 0.2)', color: '#f59e0b', fontWeight: 600 }}>MINI</span>}
                      </strong>
                      <small>{item.unit}</small>
                    </div>
                    <span className={`mm-signal-tag ${item.signal.toLowerCase()}`}>{item.signal}</span>
                  </div>
                  <div className="mm-inst-price">
                    <b>₹ {fmtNum(item.price)}</b>
                    {item.pct_change !== null && (
                      <span className={up ? 'pos' : 'neg'}>
                        {up ? '+' : ''}
                        {item.pct_change.toFixed(2)}%
                      </span>
                    )}
                  </div>
                  <div className="mm-inst-foot">
                    <button
                      type="button"
                      className={`mm-scan-btn ${scanner?.active ? 'on' : ''}`}
                      disabled={Boolean(commBusy[item.symbol])}
                      onClick={e => {
                        e.stopPropagation();
                        void toggleCommodityScanner(item.symbol, Boolean(scanner?.active));
                      }}
                    >
                      {scanner?.active ? 'Scanner ON' : 'Scan Off'}
                    </button>
                    <Link
                      href={`/dashboard/trade?market=commodities&symbol=${item.symbol}&expiry=${commExpiry}${commDerivativeType === 'OPT' ? `&option_type=${commOptionType}` : ''}`}
                      className="mm-automate-link"
                      onClick={e => e.stopPropagation()}
                    >
                      Automate <ArrowUpRight size={13} />
                    </Link>
                  </div>
                </div>
              );
            })}
          </div>

          <MarketChart
            market="commodities"
            symbol={commSymbol}
            expiry={commExpiry}
            optionType={commDerivativeType === 'OPT' ? commOptionType : undefined}
            height={340}
          />
        </div>
      )}

      {/* 05 / CURRENCY (CDS) */}
      {market === 'currency' && (
        <div className="mm-panel-stack">
          <div className="mm-cards-grid cols-4">
            {(summary?.currency || [
              { symbol: 'USDINR', name: 'USD / INR', exchange: 'CDS', price: null, pct_change: null, lot_size: 1000, tick_size: '0.0025', signal: 'NEUTRAL', tradingsymbol: 'USDINR', source: '', feed_ok: false },
              { symbol: 'EURINR', name: 'EUR / INR', exchange: 'CDS', price: null, pct_change: null, lot_size: 1000, tick_size: '0.0025', signal: 'NEUTRAL', tradingsymbol: 'EURINR', source: '', feed_ok: false },
              { symbol: 'GBPINR', name: 'GBP / INR', exchange: 'CDS', price: null, pct_change: null, lot_size: 1000, tick_size: '0.0025', signal: 'NEUTRAL', tradingsymbol: 'GBPINR', source: '', feed_ok: false },
              { symbol: 'JPYINR', name: 'JPY / INR', exchange: 'CDS', price: null, pct_change: null, lot_size: 1000, tick_size: '0.0025', signal: 'NEUTRAL', tradingsymbol: 'JPYINR', source: '', feed_ok: false },
            ]).map(item => {
              const selected = currSymbol === item.symbol;
              const up = (item.pct_change ?? 0) >= 0;
              return (
                <div
                  key={item.symbol}
                  className={`mm-instrument-card ${selected ? 'selected' : ''}`}
                  onClick={() => setCurrSymbol(item.symbol as typeof currSymbol)}
                >
                  <div className="mm-inst-top">
                    <div>
                      <strong><Coins size={13} /> {item.symbol}</strong>
                      <small>{item.name} · Lot {item.lot_size}</small>
                    </div>
                    <span className={`mm-signal-tag ${item.signal.toLowerCase()}`}>{item.signal}</span>
                  </div>
                  <div className="mm-inst-price">
                    <b>₹ {fmtNum(item.price, 4)}</b>
                    {item.pct_change !== null && (
                      <span className={up ? 'pos' : 'neg'}>
                        {up ? '+' : ''}
                        {item.pct_change.toFixed(2)}%
                      </span>
                    )}
                  </div>
                  <div className="mm-inst-foot">
                    <code>{item.tradingsymbol}</code>
                    <Link
                      href={`/dashboard/trade?market=currency&symbol=${item.symbol}`}
                      className="mm-automate-link"
                      onClick={e => e.stopPropagation()}
                    >
                      Automate <ArrowUpRight size={13} />
                    </Link>
                  </div>
                </div>
              );
            })}
          </div>

          <MarketChart market="currency" symbol={currSymbol} height={340} />
        </div>
      )}
    </div>
  );
}
