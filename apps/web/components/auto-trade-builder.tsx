'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  CheckCircle2,
  Link2,
  Play,
  ShieldAlert,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import {
  api,
  type BrokerStatus,
  type MarketChartResponse,
  type MarketKind,
  type OptionChainResponse,
  type SegmentsSummaryResponse,
  type Strategy,
} from '@/lib/api';
import { nifty50Stocks, timeframeCategories, timeframeDetails } from '@/lib/markets';
import { allFoStocks } from '@/lib/fo-stocks';
import { Button } from './ui/button';
import MarketChart from './market-chart';
import MarketSegmentDropdown from './ui/market-segment-dropdown';

const MARKET_OPTIONS: { id: MarketKind; label: string; exchange: 'NSE' | 'NFO' | 'MCX' | 'CDS' }[] = [
  { id: 'equity', label: '01 · Equity (NSE)', exchange: 'NSE' },
  { id: 'index-futures', label: '02 · Index Futures (NFO)', exchange: 'NFO' },
  { id: 'index-options', label: '03 · Index Options (NFO)', exchange: 'NFO' },
  { id: 'commodities', label: '04 · Commodities (MCX)', exchange: 'MCX' },
  { id: 'currency', label: '05 · Currency (CDS)', exchange: 'CDS' },
];

const LOT_SIZES: Record<string, number> = {
  NIFTY: 75,
  BANKNIFTY: 30,
  CRUDEOILM: 10,
  NATURALGASM: 250,
  GOLDM: 10,
  SILVERM: 5,
  CRUDEOIL: 100,
  NATURALGAS: 1250,
  GOLD: 100,
  SILVER: 30,
  COPPER: 2500,
  USDINR: 1000,
  EURINR: 1000,
  GBPINR: 1000,
  JPYINR: 1000,
};

type ConditionType =
  | 'IMMEDIATE'
  | 'LIMIT'
  | 'CANDLE_BREAKOUT'
  | 'PRICE_GTE'
  | 'PRICE_LTE'
  | 'SUPERTREND_BULLISH'
  | 'SUPERTREND_BEARISH'
  | 'MA_CROSS_9_26'
  | 'MA_CROSS_10_31'
  | 'MA_CROSS_10_50'
  | 'MA_CROSS_20_50'
  | 'MA_CROSS_50_100'
  | 'MA_CROSS_100_200';

const CONDITION_META: { id: ConditionType; label: string; hint: string }[] = [
  { id: 'IMMEDIATE', label: 'Immediate (Market)', hint: 'Worker executes immediately on next 2s cycle at live price' },
  { id: 'LIMIT', label: 'Limit', hint: 'Wait in background until live price reaches your limit price (≤ for BUY, ≥ for SELL)' },
  { id: 'CANDLE_BREAKOUT', label: 'Candle High/Low Breakout', hint: 'Enter BUY on previous candle High breakout, or SELL on previous candle Low breakout across any selected timeframe' },
  { id: 'PRICE_GTE', label: 'Price ≥ Target', hint: 'Wait in background until live price reaches or exceeds target price' },
  { id: 'PRICE_LTE', label: 'Price ≤ Target', hint: 'Wait in background until live price drops to or below threshold' },
  { id: 'SUPERTREND_BULLISH', label: 'Supertrend Bullish', hint: 'Wait for Supertrend (10,3) bullish regime on chosen candle timeframe' },
  { id: 'SUPERTREND_BEARISH', label: 'Supertrend Bearish', hint: 'Wait for Supertrend (10,3) bearish regime on chosen candle timeframe' },
  { id: 'MA_CROSS_9_26', label: 'MA CROSS (9, 26)', hint: 'Wait for 9/26 Moving Average crossover on chosen candle timeframe' },
  { id: 'MA_CROSS_10_31', label: 'MA CROSS (10, 31)', hint: 'Wait for 10/31 Moving Average crossover on chosen candle timeframe' },
  { id: 'MA_CROSS_10_50', label: 'MA CROSS (10, 50)', hint: 'Wait for 10/50 Moving Average crossover on chosen candle timeframe' },
  { id: 'MA_CROSS_20_50', label: 'MA CROSS (20, 50)', hint: 'Wait for 20/50 Moving Average crossover on chosen candle timeframe' },
  { id: 'MA_CROSS_50_100', label: 'MA CROSS (50, 100)', hint: 'Wait for 50/100 Moving Average crossover on chosen candle timeframe' },
  { id: 'MA_CROSS_100_200', label: 'MA CROSS (100, 200)', hint: 'Wait for 100/200 Moving Average crossover on chosen candle timeframe' },
];

function makeIdempotencyKey(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  return `mm-${Date.now()}-${Math.random().toString(36).slice(2, 12)}`.padEnd(20, '0');
}

function isoWithOffset(date: Date): string {
  return date.toISOString().replace('Z', '+00:00');
}

export default function AutoTradeBuilder({
  onLaunched,
}: {
  onLaunched?: (sessionId: string) => void;
}) {
  const [market, setMarket] = useState<MarketKind>('equity');
  const [symbol, setSymbol] = useState('RELIANCE');
  const [expiry, setExpiry] = useState('');
  const [strike, setStrike] = useState('');
  const [optionType, setOptionType] = useState<'CE' | 'PE'>('CE');
  const [commDerivativeType, setCommDerivativeType] = useState<'FUT' | 'OPT'>('FUT');
  const [commExpiry, setCommExpiry] = useState<'CURRENT' | 'NEXT'>('CURRENT');

  const [side, setSide] = useState<'BUY' | 'SELL'>('BUY');
  const [product, setProduct] = useState<'MIS' | 'NRML' | 'CNC'>('MIS');
  const [lots, setLots] = useState(1);
  const [equityQty, setEquityQty] = useState(10);

  const [mode, setMode] = useState<'paper' | 'live'>('paper');
  const [confirmLive, setConfirmLive] = useState(false);

  const [conditionType, setConditionType] = useState<ConditionType>('IMMEDIATE');
  const [timeframe, setTimeframe] = useState<string>('5m');
  const [threshold, setThreshold] = useState('');

  const [targetProfit, setTargetProfit] = useState('1500');
  const [maxLoss, setMaxLoss] = useState('750');
  const [trailingStopLoss, setTrailingStopLoss] = useState('');
  const [durationMinutes, setDurationMinutes] = useState(360);
  const [tradeName, setTradeName] = useState('');

  const [broker, setBroker] = useState<BrokerStatus | null>(null);
  const [summary, setSummary] = useState<SegmentsSummaryResponse | null>(null);
  const [chain, setChain] = useState<OptionChainResponse | null>(null);
  const [liveSnapshot, setLiveSnapshot] = useState<MarketChartResponse | null>(null);

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [launchedInfo, setLaunchedInfo] = useState<{
    sessionId: string;
    label: string;
    mode: 'paper' | 'live';
  } | null>(null);

  // Merge Nifty 50 + F&O equities for autocomplete datalist
  const equityUniverseList = useMemo(() => {
    const map = new Map<string, string>();
    for (const s of nifty50Stocks) map.set(s.symbol, s.name);
    for (const s of allFoStocks) {
      if (!map.has(s.symbol)) map.set(s.symbol, s.name);
    }
    return Array.from(map.entries()).map(([sym, name]) => ({ symbol: sym, name }));
  }, []);

  // Read URL params if navigated from Markets & Charts
  useEffect(() => {
    const qs = new URLSearchParams(location.search);
    const m = qs.get('market') as MarketKind | null;
    const s = qs.get('symbol') || qs.get('underlying');
    const exp = qs.get('expiry');
    const st = qs.get('strike');
    const ot = qs.get('option_type') as 'CE' | 'PE' | null;

    if (m && MARKET_OPTIONS.some(o => o.id === m)) {
      setMarket(m);
      if (m === 'index-futures' || m === 'index-options') {
        setSymbol(s === 'BANKNIFTY' ? 'BANKNIFTY' : 'NIFTY');
      } else if (m === 'commodities') {
        setSymbol(s && ['CRUDEOIL', 'NATURALGAS', 'GOLD', 'SILVER', 'COPPER', 'CRUDEOILM', 'NATURALGASM', 'GOLDM', 'SILVERM'].includes(s) ? s : 'CRUDEOILM');
        if (ot === 'CE' || ot === 'PE') {
          setCommDerivativeType('OPT');
          setOptionType(ot);
        }
        if (exp === 'CURRENT' || exp === 'NEXT') {
          setCommExpiry(exp);
        }
      } else if (m === 'currency') {
        setSymbol(s && ['USDINR', 'EURINR', 'GBPINR', 'JPYINR'].includes(s) ? s : 'USDINR');
      } else if (s) {
        setSymbol(s.toUpperCase());
      }
    } else if (s) {
      setSymbol(s.toUpperCase());
    }
    if (exp) setExpiry(exp);
    if (st) setStrike(st);
    if (ot === 'CE' || ot === 'PE') setOptionType(ot);
  }, []);

  // Load broker & segments summary
  useEffect(() => {
    api<BrokerStatus>('/broker').then(setBroker).catch(() => null);
    api<SegmentsSummaryResponse>('/market/segments-summary')
      .then(data => setSummary(data))
      .catch(() => null);
  }, []);

  // Load option chain when market === 'index-options'
  useEffect(() => {
    if (market !== 'index-options') return;
    const underlying = symbol === 'BANKNIFTY' ? 'BANKNIFTY' : 'NIFTY';
    const qs = new URLSearchParams({ underlying });
    if (expiry) qs.set('expiry', expiry);
    api<OptionChainResponse>(`/market/option-chain?${qs.toString()}`)
      .then(data => {
        setChain(data);
        if (!expiry && data.expiry) setExpiry(data.expiry);
        if (!strike && data.atm_strike) setStrike(String(data.atm_strike));
      })
      .catch(() => null);
  }, [market, symbol, expiry, strike]);

  // Reset symbol defaults cleanly when market switches manually
  function handleMarketChange(nextMarket: MarketKind) {
    setMarket(nextMarket);
    setError('');
    setLaunchedInfo(null);
    if (nextMarket === 'equity') {
      setSymbol('RELIANCE');
      setExpiry('');
      setStrike('');
    } else if (nextMarket === 'index-futures') {
      setSymbol('NIFTY');
      setExpiry(summary?.index_futures?.[0]?.expiries?.[0] || '');
      setStrike('');
    } else if (nextMarket === 'index-options') {
      setSymbol('NIFTY');
      setExpiry('');
      setStrike('');
      setOptionType('CE');
    } else if (nextMarket === 'commodities') {
      setSymbol('CRUDEOILM');
      setCommDerivativeType('FUT');
      setCommExpiry('CURRENT');
      setExpiry('CURRENT');
      setStrike('');
    } else if (nextMarket === 'currency') {
      setSymbol('USDINR');
      setExpiry('');
      setStrike('');
    }
  }

  // Fetch live price snapshot whenever selected contract changes
  const refreshPricePreview = useCallback(async () => {
    const cleanSymbol = symbol.trim().toUpperCase();
    if (!cleanSymbol) return;
    try {
      const qs = new URLSearchParams({ market, symbol: cleanSymbol, interval: timeframe });
      if ((market === 'index-futures' || market === 'index-options') && expiry) qs.set('expiry', expiry);
      if (market === 'commodities') {
        qs.set('expiry', commExpiry);
        if (commDerivativeType === 'OPT') {
          qs.set('option_type', optionType);
          if (strike) qs.set('strike', strike);
        }
      }
      if (market === 'index-options' && strike) {
        qs.set('strike', strike);
        qs.set('option_type', optionType);
      }
      const snap = await api<MarketChartResponse>(`/market/chart?${qs.toString()}`);
      setLiveSnapshot(snap);
      if (!threshold && snap.price > 0) {
        setThreshold(String(snap.price));
      }
    } catch {
      // Chart component also handles visual display
    }
  }, [market, symbol, timeframe, expiry, commExpiry, commDerivativeType, strike, optionType, threshold]);

  useEffect(() => {
    void refreshPricePreview();
  }, [refreshPricePreview]);

  const exchange = MARKET_OPTIONS.find(m => m.id === market)?.exchange || 'NSE';
  const lotSize = useMemo(() => {
    if (market === 'equity') return 1;
    return liveSnapshot?.lot_size || LOT_SIZES[symbol.toUpperCase()] || 1;
  }, [market, symbol, liveSnapshot]);

  const totalQty = market === 'equity' ? Math.max(1, equityQty) : Math.max(1, lots) * lotSize;
  const estPrice = liveSnapshot?.price || 0;
  const estNotional = estPrice * totalQty;
  const liveVolume =
    liveSnapshot?.volume && liveSnapshot.volume > 0
      ? liveSnapshot.volume
      : liveSnapshot?.bars?.length
        ? liveSnapshot.bars[liveSnapshot.bars.length - 1]?.volume ?? null
        : null;

  const isOption = market === 'index-options' || (market === 'commodities' && commDerivativeType === 'OPT');
  const contractType: 'equity' | 'future' | 'call' | 'put' =
    market === 'equity'
      ? 'equity'
      : isOption
        ? optionType === 'PE'
          ? 'put'
          : 'call'
        : 'future';

  async function handleLaunch(e: React.FormEvent) {
    e.preventDefault();
    setError('');
    setLaunchedInfo(null);

    const cleanSymbol = symbol.trim().toUpperCase().replace(/\.NS$/i, '');
    if (!cleanSymbol) {
      setError('Enter a valid trading symbol.');
      return;
    }
    const targetNum = Number(targetProfit);
    const lossNum = Number(maxLoss);
    if (!Number.isFinite(targetNum) || targetNum <= 0) {
      setError('Profit Target (₹) must be greater than 0.');
      return;
    }
    if (!Number.isFinite(lossNum) || lossNum <= 0) {
      setError('Stop Loss (₹) must be greater than 0.');
      return;
    }
    let tslNum: number | null = null;
    if (trailingStopLoss && trailingStopLoss.trim() !== '') {
      tslNum = Number(trailingStopLoss);
      if (!Number.isFinite(tslNum) || tslNum <= 0) {
        setError('Trailing Stop Loss (₹) must be a positive number.');
        return;
      }
    }
    if ((conditionType === 'LIMIT' || conditionType === 'PRICE_GTE' || conditionType === 'PRICE_LTE') && (!threshold || Number(threshold) <= 0)) {
      setError('Enter a positive limit or trigger price for your entry condition.');
      return;
    }
    if (mode === 'live') {
      if (broker?.status !== 'connected') {
        setError('Connect Zerodha Kite before launching Real Money auto-trades.');
        return;
      }
      if (!confirmLive) {
        setError('Tick the real-money confirmation checkbox to send orders to Zerodha.');
        return;
      }
    }

    const now = new Date();
    const exitAt = new Date(now.getTime() + durationMinutes * 60 * 1000);
    const stopEntryAt = new Date(now.getTime() + Math.max(5, Math.floor(durationMinutes * 0.8)) * 60 * 1000);

    const effectiveExpiry = market === 'commodities' ? commExpiry : expiry || null;
    const effectiveStrike = isOption && strike ? String(strike) : null;
    const effectiveOptionType = isOption ? optionType : null;

    const autoLabel =
      tradeName.trim() ||
      `${side} ${cleanSymbol}${isOption && strike ? ` ${strike}${optionType}` : ''} (${mode === 'live' ? 'LIVE' : 'PAPER'})`;

    const payload: Record<string, unknown> = {
      name: autoLabel.slice(0, 120),
      description: `Condition: ${conditionType} | Target ₹${targetNum} | Max Loss ₹${lossNum}`,
      market,
      exchange,
      mode,
      confirm_live: mode === 'live' && confirmLive,
      symbol: cleanSymbol,
      tradingsymbol: liveSnapshot?.tradingsymbol || null,
      contract_type: contractType,
      product,
      side,
      lots: market === 'equity' ? 1 : lots,
      lot_size: lotSize,
      quantity: totalQty,
      timeframe,
      condition_type: conditionType === 'LIMIT' ? (side === 'BUY' ? 'PRICE_LTE' : 'PRICE_GTE') : conditionType,
      atr_period: 10,
      st_multiplier: '3',
      expiry: effectiveExpiry,
      strike: effectiveStrike,
      option_type: effectiveOptionType,
      start_at: isoWithOffset(now),
      stop_entry_at: isoWithOffset(stopEntryAt),
      exit_at: isoWithOffset(exitAt),
      timezone: 'Asia/Kolkata',
      target: String(targetNum),
      max_loss: String(lossNum),
      trailing_stop_loss: tslNum !== null ? String(tslNum) : null,
      max_position_value: String(Math.max(10000000, Math.ceil(estNotional * 2.5 || 10000000))),
      per_trade_loss: String(lossNum),
      fees_per_fill: mode === 'live' ? '20' : '0',
      slippage: '0',
      fill_quantity: totalQty,
      latency_ticks: 0,
      fault: 'none',
    };

    if (conditionType === 'LIMIT' || conditionType === 'PRICE_GTE' || conditionType === 'PRICE_LTE') {
      const operator =
        conditionType === 'LIMIT' ? (side === 'BUY' ? 'lte' : 'gte') : conditionType === 'PRICE_GTE' ? 'gte' : 'lte';
      payload.entry_rule = {
        version: 1,
        field: 'market_price',
        operator,
        threshold: String(threshold),
        timeframe,
        max_age_seconds: 60,
      };
    }

    setSubmitting(true);
    try {
      const strat = await api<Strategy>('/strategies', {
        method: 'POST',
        body: JSON.stringify(payload),
      });
      const sess = await api<{ id: string }>(`/strategies/${strat.id}/sessions`, {
        method: 'POST',
        headers: {
          'Idempotency-Key': makeIdempotencyKey(),
        },
        body: JSON.stringify({}),
      });
      setLaunchedInfo({
        sessionId: sess.id,
        label: autoLabel,
        mode,
      });
      setTradeName('');
      onLaunched?.(sess.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to launch automated trade');
    } finally {
      setSubmitting(false);
    }
  }

  const futuresExpiries =
    summary?.index_futures.find(f => f.symbol === (symbol === 'BANKNIFTY' ? 'BANKNIFTY' : 'NIFTY'))?.expiries || [];

  return (
    <div className="mm-builder-grid">
      {/* Configuration Form */}
      <form className="mm-builder-card" onSubmit={handleLaunch}>
        <div className="mm-builder-head">
          <div className="mm-card-head-titles">
            <span className="mm-eyebrow">BACKGROUND AUTO-TRADER</span>
            <h2>Configure Automated Trade</h2>
            <p>
              Pick your market, entry condition, Profit Target (₹) and Stop Loss (₹). Multiple concurrent
              sessions can run together in the background.
            </p>
          </div>
        </div>

        {/* 1. Execution Mode: Zerodha Live vs Paper */}
        <div className="mm-mode-switch">
          <button
            type="button"
            className={`mm-mode-opt ${mode === 'live' ? 'active live' : ''}`}
            onClick={() => setMode('live')}
          >
            <strong>Zerodha Kite Live (Real Money)</strong>
            <small>
              {broker?.status === 'connected'
                ? `Connected as ${broker.account}`
                : 'Connect Zerodha account first'}
            </small>
          </button>
          <button
            type="button"
            className={`mm-mode-opt ${mode === 'paper' ? 'active paper' : ''}`}
            onClick={() => {
              setMode('paper');
              setConfirmLive(false);
            }}
          >
            <strong>Paper Test (Real Data · Virtual Money)</strong>
            <small>Live market candles &amp; real P&amp;L simulation without risking capital</small>
          </button>
        </div>

        {mode === 'live' && broker?.status !== 'connected' && (
          <div className="mm-warn-banner">
            <AlertTriangle size={16} />
            <div>
              <strong>Zerodha Kite is not connected.</strong>
              <span> Configure your API Key &amp; sign in to Zerodha before placing real-money orders.</span>
            </div>
            <Link href="/dashboard/broker" className="button outline">
              <Link2 size={14} /> Connect Zerodha
            </Link>
          </div>
        )}

        {/* 2. Market + Instrument */}
        <div className="mm-form-grid">
          <MarketSegmentDropdown
            value={market}
            onChange={handleMarketChange}
          />

          {market === 'equity' && (
            <label>
              <span>NSE Stock Symbol</span>
              <input
                list="mm-equity-symbols"
                value={symbol}
                onChange={e => setSymbol(e.target.value.toUpperCase())}
                placeholder="e.g. RELIANCE, HDFCBANK, TCS"
                required
              />
              <datalist id="mm-equity-symbols">
                {equityUniverseList.map(item => (
                  <option key={item.symbol} value={item.symbol}>{item.name}</option>
                ))}
              </datalist>
            </label>
          )}

          {(market === 'index-futures' || market === 'index-options') && (
            <label>
              <span>Index</span>
              <select
                value={symbol === 'BANKNIFTY' ? 'BANKNIFTY' : 'NIFTY'}
                onChange={e => {
                  setSymbol(e.target.value);
                  setStrike('');
                  setExpiry('');
                }}
              >
                <option value="NIFTY">NIFTY (Lot {LOT_SIZES.NIFTY})</option>
                <option value="BANKNIFTY">BANKNIFTY (Lot {LOT_SIZES.BANKNIFTY})</option>
              </select>
            </label>
          )}

          {market === 'commodities' && (
            <label>
              <span>MCX Commodity Contract</span>
              <select value={symbol} onChange={e => setSymbol(e.target.value)}>
                <optgroup label="Mini Futures &amp; Options (User Specified)">
                  <option value="CRUDEOILM">Crude Oil Mini (CRUDEOILM · Lot 10 BBL)</option>
                  <option value="NATURALGASM">Natural Gas Mini (NATURALGASM · Lot 250 mmBtu)</option>
                  <option value="GOLDM">Gold Mini (GOLDM · Lot 10 / 100g)</option>
                  <option value="SILVERM">Silver Mini (SILVERM · Lot 5 / 5kg)</option>
                </optgroup>
                <optgroup label="Standard Contracts">
                  <option value="CRUDEOIL">Crude Oil Standard (CRUDEOIL · Lot 100 BBL)</option>
                  <option value="NATURALGAS">Natural Gas Standard (NATURALGAS · Lot 1250 mmBtu)</option>
                  <option value="GOLD">Gold Standard (GOLD · Lot 100 / 1kg)</option>
                  <option value="SILVER">Silver Standard (SILVER · Lot 30 / 30kg)</option>
                  <option value="COPPER">Copper (COPPER · Lot 2500 / 2.5 MT)</option>
                </optgroup>
              </select>
            </label>
          )}

          {market === 'currency' && (
            <label>
              <span>CDS Currency Pair</span>
              <select value={symbol} onChange={e => setSymbol(e.target.value)}>
                <option value="USDINR">USDINR (Lot 1000)</option>
                <option value="EURINR">EURINR (Lot 1000)</option>
                <option value="GBPINR">GBPINR (Lot 1000)</option>
                <option value="JPYINR">JPYINR (Lot 1000)</option>
              </select>
            </label>
          )}
        </div>

        {/* Expiry / Strike for Derivatives */}
        {market === 'index-futures' && (
          <div className="mm-form-grid">
            <label>
              <span>Futures Expiry</span>
              <select value={expiry} onChange={e => setExpiry(e.target.value)}>
                {futuresExpiries.map(exp => (
                  <option key={exp} value={exp}>{exp}</option>
                ))}
                {futuresExpiries.length === 0 && <option value="">Current Near Expiry</option>}
              </select>
            </label>
          </div>
        )}

        {market === 'index-options' && (
          <div className="mm-form-grid cols-3">
            <label>
              <span>Option Expiry</span>
              <select
                value={expiry}
                onChange={e => {
                  setExpiry(e.target.value);
                  setStrike('');
                }}
              >
                {(chain?.expiries || []).map(exp => (
                  <option key={exp} value={exp}>{exp}</option>
                ))}
              </select>
            </label>
            <label>
              <span>Strike Price</span>
              <select value={strike} onChange={e => setStrike(e.target.value)}>
                {(chain?.chain || []).map(row => (
                  <option key={row.strike} value={String(row.strike)}>
                    {row.strike} {row.is_atm ? '(ATM)' : ''} — CE ₹{row.ce.ltp ?? '—'} / PE ₹{row.pe.ltp ?? '—'}
                  </option>
                ))}
              </select>
            </label>
            <label>
              <span>Option Type</span>
              <div className="mm-side-pills">
                <button
                  type="button"
                  className={optionType === 'CE' ? 'active buy' : ''}
                  onClick={() => setOptionType('CE')}
                >
                  CE (Call)
                </button>
                <button
                  type="button"
                  className={optionType === 'PE' ? 'active sell' : ''}
                  onClick={() => setOptionType('PE')}
                >
                  PE (Put)
                </button>
              </div>
            </label>
          </div>
        )}

        {/* Expiry & Derivatives for Commodities */}
        {market === 'commodities' && (
          <div className="mm-form-grid cols-3">
            <label>
              <span>Contract Structure</span>
              <div className="mm-side-pills">
                <button
                  type="button"
                  className={commDerivativeType === 'FUT' ? 'active buy' : ''}
                  onClick={() => setCommDerivativeType('FUT')}
                >
                  Futures
                </button>
                <button
                  type="button"
                  className={commDerivativeType === 'OPT' ? 'active buy' : ''}
                  onClick={() => setCommDerivativeType('OPT')}
                >
                  Options (CE / PE)
                </button>
              </div>
            </label>

            <label>
              <span>Expiry Cycle</span>
              <div className="mm-side-pills">
                <button
                  type="button"
                  className={commExpiry === 'CURRENT' ? 'active buy' : ''}
                  onClick={() => setCommExpiry('CURRENT')}
                >
                  Current Month
                </button>
                <button
                  type="button"
                  className={commExpiry === 'NEXT' ? 'active buy' : ''}
                  onClick={() => setCommExpiry('NEXT')}
                >
                  Next Month
                </button>
              </div>
            </label>

            {commDerivativeType === 'OPT' ? (
              <label>
                <span>Option Type</span>
                <div className="mm-side-pills">
                  <button
                    type="button"
                    className={optionType === 'CE' ? 'active buy' : ''}
                    onClick={() => setOptionType('CE')}
                  >
                    CE (Call)
                  </button>
                  <button
                    type="button"
                    className={optionType === 'PE' ? 'active sell' : ''}
                    onClick={() => setOptionType('PE')}
                  >
                    PE (Put)
                  </button>
                </div>
              </label>
            ) : (
              <label>
                <span>Settlement Cycle</span>
                <input
                  type="text"
                  disabled
                  value={commExpiry === 'CURRENT' ? 'Near Monthly Expiry' : 'Next Monthly Expiry'}
                />
              </label>
            )}
          </div>
        )}

        {market === 'commodities' && commDerivativeType === 'OPT' && (
          <div className="mm-form-grid">
            <label>
              <span>Option Strike Price (MCX ₹)</span>
              <input
                type="number"
                placeholder="e.g. 5800, 6000, 250, 75000 (leave blank for ATM)"
                value={strike}
                onChange={e => setStrike(e.target.value)}
              />
              <small className="mm-field-hint">
                Leave blank to automatically track At-The-Money (ATM) contract derived from live MCX spot price.
              </small>
            </label>
          </div>
        )}

        {/* 3. Single-Line Trade Controls: Direction, Quantity, Product, Entry, Timeframe, Target, SL, Trail, Duration, Label */}
        <div className="mm-single-line-row">
          <label className="mm-sl-dir">
            <span>Direction</span>
            <div className="mm-side-pills">
              <button
                type="button"
                className={side === 'BUY' ? 'active buy' : ''}
                onClick={() => setSide('BUY')}
              >
                <TrendingUp size={12} /> BUY
              </button>
              <button
                type="button"
                className={side === 'SELL' ? 'active sell' : ''}
                onClick={() => setSide('SELL')}
              >
                <TrendingDown size={12} /> SELL
              </button>
            </div>
          </label>

          {market === 'equity' ? (
            <label className="mm-sl-qty">
              <span>Qty</span>
              <input
                type="number"
                min={1}
                max={500000}
                value={equityQty}
                onChange={e => setEquityQty(Math.max(1, Number(e.target.value) || 1))}
                required
              />
            </label>
          ) : (
            <label className="mm-sl-qty" title={`Lots (× ${lotSize} = ${totalQty} qty)`}>
              <span>Lots</span>
              <input
                type="number"
                min={1}
                max={500}
                value={lots}
                onChange={e => setLots(Math.max(1, Number(e.target.value) || 1))}
                required
              />
            </label>
          )}

          <label className="mm-sl-prod">
            <span>Product</span>
            <select value={product} onChange={e => setProduct(e.target.value as 'MIS' | 'NRML' | 'CNC')}>
              <option value="MIS">MIS</option>
              <option value="NRML">NRML</option>
              {market === 'equity' && <option value="CNC">CNC</option>}
            </select>
          </label>

          <label className="mm-sl-entry" title={CONDITION_META.find(c => c.id === conditionType)?.hint}>
            <span>Entry Condition</span>
            <select
              value={conditionType}
              onChange={e => setConditionType(e.target.value as ConditionType)}
            >
              {CONDITION_META.map(c => {
                const tfLabel = timeframeDetails[timeframe]?.shortLabel || timeframe;
                const label =
                  c.id === 'CANDLE_BREAKOUT'
                    ? `${tfLabel} ${side === 'BUY' ? 'High' : 'Low'} Breakout`
                    : c.id === 'SUPERTREND_BULLISH'
                      ? `${tfLabel} Supertrend Bullish Breakout`
                      : c.id === 'SUPERTREND_BEARISH'
                        ? `${tfLabel} Supertrend Bearish Breakout`
                        : c.label;
                return (
                  <option key={c.id} value={c.id}>
                    {label}
                  </option>
                );
              })}
            </select>
          </label>

          <label
            className="mm-sl-vol"
            title={liveVolume != null ? `Live Volume: ${liveVolume.toLocaleString('en-IN')}` : 'Live Volume unavailable'}
          >
            <span>Volume</span>
            <input
              type="text"
              readOnly
              value={liveVolume != null ? liveVolume.toLocaleString('en-IN') : '—'}
              aria-label="Live Volume"
            />
          </label>

          <label className="mm-sl-tf">
            <span>Timeframe</span>
            <select
              value={timeframe}
              onChange={e => setTimeframe(e.target.value)}
            >
              {timeframeCategories.map(cat => (
                <optgroup key={cat.key} label={`${cat.label} — ${cat.description}`}>
                  {cat.items.map(tf => {
                    const meta = timeframeDetails[tf];
                    return (
                      <option key={tf} value={tf} title={meta.fullLabel}>
                        {meta.shortLabel}
                      </option>
                    );
                  })}
                </optgroup>
              ))}
            </select>
          </label>

          <label className="mm-sl-num">
            <span>Target (₹)</span>
            <input
              type="number"
              step="10"
              min="1"
              value={targetProfit}
              onChange={e => setTargetProfit(e.target.value)}
              required
            />
          </label>

          <label className="mm-sl-num">
            <span>SL (₹)</span>
            <input
              type="number"
              step="10"
              min="1"
              value={maxLoss}
              onChange={e => setMaxLoss(e.target.value)}
              required
            />
          </label>

          <label className="mm-sl-num">
            <span>Trail (₹)</span>
            <input
              type="number"
              step="10"
              min="1"
              placeholder="Opt."
              value={trailingStopLoss}
              onChange={e => setTrailingStopLoss(e.target.value)}
            />
          </label>

          <label className="mm-sl-dur">
            <span>Duration</span>
            <select
              value={String(durationMinutes)}
              onChange={e => setDurationMinutes(Number(e.target.value))}
            >
              <option value="30">30 Min</option>
              <option value="60">1 Hr</option>
              <option value="180">3 Hrs</option>
              <option value="360">6 Hrs</option>
              <option value="720">12 Hrs</option>
              <option value="900">15 Hrs</option>
            </select>
          </label>

          <label className="mm-sl-label">
            <span>Session Label</span>
            <input
              value={tradeName}
              onChange={e => setTradeName(e.target.value)}
              placeholder="Label"
            />
          </label>
        </div>

        <small className="mm-field-hint">
          {conditionType === 'CANDLE_BREAKOUT'
            ? side === 'BUY'
              ? `Wait in background until live price breaks above previous ${timeframeDetails[timeframe]?.shortLabel || timeframe} candle High`
              : `Wait in background until live price breaks below previous ${timeframeDetails[timeframe]?.shortLabel || timeframe} candle Low`
            : conditionType === 'SUPERTREND_BULLISH'
              ? `Wait in background for ${timeframeDetails[timeframe]?.shortLabel || timeframe} Supertrend (10,3) Bullish breakout`
              : conditionType === 'SUPERTREND_BEARISH'
                ? `Wait in background for ${timeframeDetails[timeframe]?.shortLabel || timeframe} Supertrend (10,3) Bearish breakout`
                : conditionType.startsWith('MA_CROSS_')
                  ? `Wait in background for ${timeframeDetails[timeframe]?.shortLabel || timeframe} ${CONDITION_META.find(c => c.id === conditionType)?.label} ${side === 'BUY' ? 'bullish (BUY)' : 'bearish (SELL)'} crossover`
                  : CONDITION_META.find(c => c.id === conditionType)?.hint}
        </small>

        {(conditionType === 'LIMIT' || conditionType === 'PRICE_GTE' || conditionType === 'PRICE_LTE') && (
          <div className="mm-form-grid">
            <label>
              <span>
                {conditionType === 'LIMIT'
                  ? side === 'BUY'
                    ? 'Limit Price (₹) — Buy when price ≤'
                    : 'Limit Price (₹) — Sell when price ≥'
                  : `Trigger Price (₹) — ${conditionType === 'PRICE_GTE' ? 'Enter when price ≥' : 'Enter when price ≤'}`}
              </span>
              <input
                type="number"
                step="0.05"
                min="0.05"
                value={threshold}
                onChange={e => setThreshold(e.target.value)}
                placeholder={estPrice ? String(estPrice) : 'Enter price'}
                required
              />
            </label>
          </div>
        )}

        <div className="mm-builder-chart-wide">
          <MarketChart
            market={market}
            symbol={symbol.trim().toUpperCase() || 'RELIANCE'}
            expiry={market === 'index-futures' || market === 'index-options' ? expiry || undefined : undefined}
            strike={market === 'index-options' && strike ? Number(strike) : undefined}
            optionType={market === 'index-options' && strike ? optionType : undefined}
            initialInterval={timeframe}
            showTradeAction={false}
            height={340}
          />
        </div>

        <div className="mm-rule-summary">
          <h3><Activity size={16} /> Background Execution Plan</h3>
          <ul>
            <li>
              <span>Contract</span>
              <strong>{liveSnapshot?.tradingsymbol || symbol.toUpperCase()} ({exchange})</strong>
            </li>
            <li>
              <span>Order</span>
              <strong>{side} {totalQty} qty ({product}) · {mode === 'live' ? 'ZERODHA REAL' : 'PAPER TEST'}</strong>
            </li>
            <li>
              <span>Entry Rule</span>
              <strong>
                {conditionType === 'CANDLE_BREAKOUT'
                  ? `${timeframeDetails[timeframe]?.shortLabel || timeframe} ${side === 'BUY' ? 'HIGH' : 'LOW'} BREAKOUT`
                  : conditionType === 'SUPERTREND_BULLISH'
                    ? `${timeframeDetails[timeframe]?.shortLabel || timeframe} SUPERTREND BULLISH BREAKOUT`
                    : conditionType === 'SUPERTREND_BEARISH'
                      ? `${timeframeDetails[timeframe]?.shortLabel || timeframe} SUPERTREND BEARISH BREAKOUT`
                      : conditionType.startsWith('MA_CROSS_')
                        ? `${timeframeDetails[timeframe]?.shortLabel || timeframe} ${CONDITION_META.find(c => c.id === conditionType)?.label}`
                        : conditionType}
                {(conditionType === 'LIMIT' || conditionType === 'PRICE_GTE' || conditionType === 'PRICE_LTE') && threshold ? ` @ ₹${threshold}` : ''}
              </strong>
            </li>
            <li>
              <span>Auto-Exit Profit</span>
              <strong className="pos">+ ₹{Number(targetProfit || 0).toLocaleString('en-IN')}</strong>
            </li>
            <li>
              <span>Auto-Exit Stop Loss</span>
              <strong className="neg">- ₹{Number(maxLoss || 0).toLocaleString('en-IN')}</strong>
            </li>
            {trailingStopLoss && Number(trailingStopLoss) > 0 && (
              <li>
                <span>Trailing Stop Loss</span>
                <strong className="accent">₹{Number(trailingStopLoss).toLocaleString('en-IN')} trail</strong>
              </li>
            )}
          </ul>
        </div>

        {mode === 'live' && (
          <label className="mm-live-confirm">
            <input
              type="checkbox"
              checked={confirmLive}
              onChange={e => setConfirmLive(e.target.checked)}
            />
            <span>
              <ShieldAlert size={15} /> I confirm real-money orders may execute on Zerodha account{' '}
              <strong>{broker?.account || 'connected user'}</strong> when my condition triggers.
            </span>
          </label>
        )}

        {error && (
          <div className="error" role="alert">
            {error}
          </div>
        )}

        {launchedInfo && (
          <div className="mm-launch-success" role="status">
            <CheckCircle2 size={18} />
            <div>
              <strong>Running in Background: {launchedInfo.label}</strong>
              <span>
                Mode: {launchedInfo.mode === 'live' ? 'ZERODHA LIVE' : 'PAPER TEST'} · Worker is monitoring
                your entry &amp; Profit/Loss exits. You can launch another trade right away.
              </span>
            </div>
            <Link href="/dashboard/sessions" className="button primary">
              View Trades &amp; P&amp;L <ArrowUpRight size={14} />
            </Link>
          </div>
        )}

        <div className="mm-submit-row">
          <div className="mm-est-box">
            <span>Est. Notional</span>
            <strong>₹ {estNotional > 0 ? estNotional.toLocaleString('en-IN', { maximumFractionDigits: 0 }) : '—'}</strong>
          </div>
          <Button type="submit" disabled={submitting || (mode === 'live' && broker?.status !== 'connected')}>
            <Play size={15} />
            {submitting
              ? 'Starting Auto-Trade…'
              : mode === 'live'
                ? 'Launch LIVE Auto-Trade on Zerodha'
                : 'Launch Paper Auto-Trade in Background'}
          </Button>
        </div>
      </form>
    </div>
  );
}
