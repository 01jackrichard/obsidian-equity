'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import { CandlestickSeries, ColorType, LineSeries, createChart, type UTCTimestamp } from 'lightweight-charts';
import { ArrowUpRight, RefreshCw, TrendingDown, TrendingUp } from 'lucide-react';
import { api, type MarketChartResponse, type MarketKind } from '@/lib/api';
import { timeframes as INTERVALS, timeframeDetails } from '@/lib/markets';

export default function MarketChart({
  market,
  symbol,
  expiry,
  strike,
  optionType,
  initialInterval = '5m',
  showTradeAction = true,
  height = 340,
}: {
  market: MarketKind;
  symbol: string;
  expiry?: string | null;
  strike?: number | null;
  optionType?: 'CE' | 'PE' | null;
  initialInterval?: string;
  showTradeAction?: boolean;
  height?: number;
}) {
  const [interval, setIntervalState] = useState<string>(initialInterval);
  const [chartSource, setChartSource] = useState<'tradingview' | 'zerodha'>('tradingview');
  const [data, setData] = useState<MarketChartResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const containerRef = useRef<HTMLDivElement>(null);

  const loadChart = useCallback(async () => {
    try {
      const qs = new URLSearchParams({
        market,
        symbol,
        interval,
        feed: chartSource,
      });
      if (expiry) qs.set('expiry', expiry);
      if (strike) qs.set('strike', String(strike));
      if (optionType) qs.set('option_type', optionType);
      const res = await api<MarketChartResponse>(`/market/chart?${qs.toString()}`);
      setData(res);
      setError('');
    } catch (e) {
      setData(null);
      setError(e instanceof Error ? e.message : 'Unable to load chart');
    } finally {
      setLoading(false);
    }
  }, [market, symbol, interval, chartSource, expiry, strike, optionType]);

  useEffect(() => {
    setLoading(true);
    void loadChart();
    const timer = setInterval(() => void loadChart(), 8000);
    return () => clearInterval(timer);
  }, [loadChart]);

  useEffect(() => {
    if (error || !containerRef.current || !data || !data.bars.length) return;
    const chart = createChart(containerRef.current, {
      autoSize: true,
      height,
      layout: {
        background: { type: ColorType.Solid, color: '#090b10' },
        textColor: '#9ba6ba',
        fontSize: 12,
      },
      grid: {
        vertLines: { color: '#181c26' },
        horzLines: { color: '#181c26' },
      },
      rightPriceScale: { borderColor: '#252b3b' },
      timeScale: { borderColor: '#252b3b', timeVisible: true },
      localization: {
        timeFormatter: (t: number) =>
          new Date(t * 1000).toLocaleString('en-IN', {
            timeZone: 'Asia/Kolkata',
            month: 'short',
            day: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
          }),
      },
    });

    const seenTimes = new Set<number>();
    const candleData: { time: UTCTimestamp; open: number; high: number; low: number; close: number }[] = [];
    for (const b of data.bars) {
      const t = Math.floor(Date.parse(b.time) / 1000);
      if (!Number.isFinite(t) || seenTimes.has(t)) continue;
      seenTimes.add(t);
      candleData.push({
        time: t as UTCTimestamp,
        open: b.open,
        high: b.high,
        low: b.low,
        close: b.close,
      });
    }
    candleData.sort((a, b) => a.time - b.time);

    const candles = chart.addSeries(CandlestickSeries, {
      upColor: '#34d399',
      downColor: '#f87171',
      wickUpColor: '#34d399',
      wickDownColor: '#f87171',
      borderVisible: false,
    });
    candles.setData(candleData);

    const stPoints: { time: UTCTimestamp; value: number }[] = [];
    const seenSt = new Set<number>();
    for (const pt of data.supertrend || []) {
      if (pt.value == null) continue;
      const t = Math.floor(Date.parse(pt.time) / 1000);
      if (!Number.isFinite(t) || seenSt.has(t)) continue;
      seenSt.add(t);
      stPoints.push({ time: t as UTCTimestamp, value: Number(pt.value) });
    }
    stPoints.sort((a, b) => a.time - b.time);
    if (stPoints.length) {
      const stLine = chart.addSeries(LineSeries, {
        color: data.signal === 'BULLISH' ? '#34d399' : '#f59e0b',
        lineWidth: 2,
        priceLineVisible: false,
        title: 'Supertrend (10,3)',
      });
      stLine.setData(stPoints);
    }

    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [data, height, error]);

  const tradeParams = new URLSearchParams({ market, symbol });
  if (expiry) tradeParams.set('expiry', expiry);
  if (strike) tradeParams.set('strike', String(strike));
  if (optionType) tradeParams.set('option_type', optionType);

  const isUp = (data?.pct_change ?? 0) >= 0;

  return (
    <div className="mm-chart-card">
      <div className="mm-chart-header">
        <div className="mm-chart-title">
          <div className="mm-chart-badges">
            <span className="mm-badge">{data?.exchange || market.toUpperCase()}</span>
            <span className={`mm-badge ${data?.kite_connected ? 'live' : 'sim'}`}>
              {data?.source === 'ZERODHA_KITE_LIVE'
                ? 'ZERODHA KITE LIVE'
                : data?.source === 'SPOT_DERIVED_OPTION_REF'
                ? 'REAL SPOT · OPTION REF'
                : 'REAL MARKET FEED'}
            </span>
            {data?.signal && data.signal !== 'UNAVAILABLE' && (
              <span className={`mm-signal-pill ${data.signal.toLowerCase()}`}>
                {data.signal === 'BULLISH' ? <TrendingUp size={13} /> : <TrendingDown size={13} />}
                Supertrend: {data.signal}
              </span>
            )}
          </div>
          <h3>{data?.tradingsymbol || symbol}</h3>
        </div>

        <div className="mm-chart-price-block">
          <strong className="mm-price-main">
            {data?.price != null ? `₹ ${data.price.toLocaleString('en-IN', { maximumFractionDigits: 4 })}` : '—'}
          </strong>
          {data?.pct_change != null && (
            <span className={`mm-pct ${isUp ? 'pos' : 'neg'}`}>
              {isUp ? '+' : ''}
              {data.pct_change.toFixed(2)}%
            </span>
          )}
        </div>
      </div>

      <div className="mm-chart-toolbar">
        <div className="mm-tf-group" role="group" aria-label="Chart timeframe">
          {INTERVALS.map(tf => (
            <button
              key={tf}
              type="button"
              className={`mm-tf-btn ${interval === tf ? 'active' : ''}`}
              onClick={() => setIntervalState(tf)}
              title={timeframeDetails[tf]?.description || `${tf} candles`}
            >
              {timeframeDetails[tf]?.shortLabel || tf}
            </button>
          ))}
        </div>

        <div className="mm-chart-meta">
          <div className="mm-feed-switch" role="group" aria-label="Chart source">
            <button
              type="button"
              className={`mm-feed-btn ${chartSource === 'tradingview' ? 'active' : ''}`}
              onClick={() => {
                setError('');
                setChartSource('tradingview');
              }}
            >
              TradingView
            </button>
            <button
              type="button"
              className={`mm-feed-btn ${chartSource === 'zerodha' ? 'active zerodha' : ''}`}
              onClick={() => {
                setError('');
                setData(null);
                setChartSource('zerodha');
              }}
            >
              Zerodha Live
            </button>
          </div>
          {data?.lot_size ? <span>Lot: {data.lot_size}</span> : null}
          {data?.supertrend_value ? <span>ST: ₹{data.supertrend_value}</span> : null}
          <button
            type="button"
            className="mm-refresh-btn-refined"
            onClick={() => void loadChart()}
            title="Refresh quote & candles"
            aria-label="Refresh quote & candles"
          >
            <RefreshCw size={14} className={loading ? 'spinning' : ''} />
          </button>
          {showTradeAction && (
            <Link href={`/dashboard/trade?${tradeParams.toString()}`} className="button primary tiny">
              Automate Trade <ArrowUpRight size={14} />
            </Link>
          )}
        </div>
      </div>

      {error ? (
        <div className="mm-chart-error-box" style={{ height }}>
          <p>{error}</p>
          {chartSource === 'zerodha' && (
            <div className="mm-chart-error-actions">
              <Link href="/dashboard/zerodha" className="button primary tiny">
                Connect Zerodha <ArrowUpRight size={14} />
              </Link>
              <button
                type="button"
                className="mm-tf-btn"
                onClick={() => {
                  setError('');
                  setChartSource('tradingview');
                }}
              >
                Switch to TradingView
              </button>
            </div>
          )}
        </div>
      ) : (
        <div className="mm-chart-canvas" ref={containerRef} style={{ height }} />
      )}
    </div>
  );
}
