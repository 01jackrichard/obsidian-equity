'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import {
  CandlestickSeries,
  ColorType,
  HistogramSeries,
  LineSeries,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type UTCTimestamp,
} from 'lightweight-charts';
import { ArrowUpRight, RefreshCw, TrendingDown, TrendingUp } from 'lucide-react';
import { api, type MarketChartResponse, type MarketKind } from '@/lib/api';
import { timeframes as INTERVALS, timeframeDetails } from '@/lib/markets';

function formatIstClock(iso?: string | null): string {
  if (!iso) return '';
  const ts = Date.parse(iso);
  if (!Number.isFinite(ts)) return '';
  return new Date(ts).toLocaleTimeString('en-IN', {
    timeZone: 'Asia/Kolkata',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

function getSourceBadge(data: MarketChartResponse | null): { label: string; tone: string } {
  if (!data) return { label: 'LOADING', tone: 'sim' };
  const status = data.source_status;
  if (status === 'ZERODHA' || (!status && data.source?.startsWith('ZERODHA_KITE'))) {
    return { label: 'ZERODHA', tone: 'live' };
  }
  if (status === 'SYNTHETIC' || data.is_synthetic || data.source?.startsWith('SYNTHETIC')) {
    return { label: 'SYNTHETIC · NON-MARKET', tone: 'sim' };
  }
  if (
    status === 'MIXED / FALLBACK' ||
    data.source === 'SPOT_DERIVED_OPTION_REF' ||
    data.source === 'COMMODITY_OPTION_BS_REF' ||
    data.source === 'ZERODHA_QUOTE_YAHOO_CANDLES_FALLBACK'
  ) {
    return { label: 'MIXED / FALLBACK', tone: 'sim' };
  }
  if (status === 'UNAVAILABLE' || !data.feed_ok) {
    return { label: 'UNAVAILABLE', tone: 'sim' };
  }
  return { label: 'PUBLIC REFERENCE', tone: 'public' };
}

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
  const chartRef = useRef<IChartApi | null>(null);
  const candleSeriesRef = useRef<ISeriesApi<'Candlestick'> | null>(null);
  const volumeSeriesRef = useRef<ISeriesApi<'Histogram'> | null>(null);
  const stSeriesRef = useRef<ISeriesApi<'Line'> | null>(null);
  const lastBarTimeRef = useRef<number | null>(null);
  const lastStTimeRef = useRef<number | null>(null);
  const fittedContextRef = useRef<string>('');
  const abortRef = useRef<AbortController | null>(null);

  const contextKey = `${market}|${symbol}|${interval}|${chartSource}|${expiry || ''}|${strike ?? ''}|${optionType || ''}`;
  const contextKeyRef = useRef<string>(contextKey);
  contextKeyRef.current = contextKey;

  const loadChart = useCallback(
    async (forceFull = false) => {
      abortRef.current?.abort();
      const controller = new AbortController();
      abortRef.current = controller;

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

        const canIncremental =
          !forceFull &&
          fittedContextRef.current === contextKey &&
          lastBarTimeRef.current !== null &&
          candleSeriesRef.current !== null;
        if (canIncremental && lastBarTimeRef.current !== null) {
          qs.set('since', String(lastBarTimeRef.current));
        }

        const res = await api<MarketChartResponse>(`/market/chart?${qs.toString()}`, {
          signal: controller.signal,
        });
        if (controller.signal.aborted) return;
        setData(res);
        setError('');
      } catch (e) {
        if (e instanceof DOMException && e.name === 'AbortError') return;
        setError(e instanceof Error ? e.message : 'Unable to load chart');
        if (forceFull || fittedContextRef.current !== contextKey) {
          setData(null);
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    },
    [market, symbol, interval, chartSource, expiry, strike, optionType, contextKey]
  );

  // Reset incremental cursor when context changes
  useEffect(() => {
    lastBarTimeRef.current = null;
    lastStTimeRef.current = null;
    fittedContextRef.current = '';
    setLoading(true);
    void loadChart(true);

    const timer = setInterval(() => {
      if (typeof document !== 'undefined' && document.hidden) return;
      void loadChart(false);
    }, 8000);

    return () => {
      clearInterval(timer);
      abortRef.current?.abort();
    };
  }, [loadChart]);

  // Chart creation lifecycle — independent of data polling
  useEffect(() => {
    const el = containerRef.current;
    if (!el || error) return;

    const chart = createChart(el, {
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
      rightPriceScale: {
        borderColor: '#252b3b',
        scaleMargins: { top: 0.08, bottom: 0.24 },
      },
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

    const candles = chart.addSeries(CandlestickSeries, {
      upColor: '#34d399',
      downColor: '#f87171',
      wickUpColor: '#34d399',
      wickDownColor: '#f87171',
      borderVisible: false,
    });

    const volumeSeries = chart.addSeries(HistogramSeries, {
      priceFormat: { type: 'volume' },
      priceScaleId: 'volume',
      lastValueVisible: false,
      priceLineVisible: false,
    });
    chart.priceScale('volume').applyOptions({
      scaleMargins: { top: 0.78, bottom: 0 },
    });

    const stLine = chart.addSeries(LineSeries, {
      color: '#f59e0b',
      lineWidth: 2,
      priceLineVisible: false,
      title: 'Supertrend (10,3)',
    });

    chartRef.current = chart;
    candleSeriesRef.current = candles;
    volumeSeriesRef.current = volumeSeries;
    stSeriesRef.current = stLine;
    // Force full data hydration if chart was remounted (e.g., recovering from error state)
    fittedContextRef.current = '';

    return () => {
      chart.remove();
      chartRef.current = null;
      candleSeriesRef.current = null;
      volumeSeriesRef.current = null;
      stSeriesRef.current = null;
      lastBarTimeRef.current = null;
      lastStTimeRef.current = null;
      fittedContextRef.current = '';
    };
  }, [height, error]);

  // Apply data updates incrementally without destroying chart or resetting user zoom
  useEffect(() => {
    const chart = chartRef.current;
    const candles = candleSeriesRef.current;
    const volumeSeries = volumeSeriesRef.current;
    const stLine = stSeriesRef.current;
    if (error || !chart || !candles || !volumeSeries || !stLine || !data || !data.bars.length) return;

    const seenTimes = new Set<number>();
    const candleData: { time: UTCTimestamp; open: number; high: number; low: number; close: number }[] = [];
    const volData: { time: UTCTimestamp; value: number; color: string }[] = [];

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
      volData.push({
        time: t as UTCTimestamp,
        value: Number.isFinite(b.volume) ? Math.max(0, b.volume) : 0,
        color: b.close >= b.open ? 'rgba(52, 211, 153, 0.35)' : 'rgba(248, 113, 113, 0.35)',
      });
    }
    candleData.sort((a, b) => a.time - b.time);
    volData.sort((a, b) => a.time - b.time);

    if (!candleData.length) return;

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

    stLine.applyOptions({
      color: data.signal === 'BULLISH' ? '#34d399' : '#f59e0b',
    });

    const isSameContext = fittedContextRef.current === contextKeyRef.current;
    const canIncrementalUpdate =
      Boolean(data.incremental) &&
      isSameContext &&
      lastBarTimeRef.current !== null &&
      candleData[0].time >= lastBarTimeRef.current;

    if (canIncrementalUpdate) {
      for (const bar of candleData) {
        if (lastBarTimeRef.current === null || bar.time >= lastBarTimeRef.current) {
          candles.update(bar);
          lastBarTimeRef.current = bar.time;
        }
      }
      for (const vb of volData) {
        volumeSeries.update(vb);
      }
      for (const pt of stPoints) {
        if (lastStTimeRef.current === null || pt.time >= lastStTimeRef.current) {
          stLine.update(pt);
          lastStTimeRef.current = pt.time;
        }
      }
    } else {
      candles.setData(candleData);
      volumeSeries.setData(volData);
      stLine.setData(stPoints);
      lastBarTimeRef.current = candleData[candleData.length - 1].time;
      lastStTimeRef.current = stPoints.length ? stPoints[stPoints.length - 1].time : null;
      if (!isSameContext) {
        chart.timeScale().fitContent();
        fittedContextRef.current = contextKeyRef.current;
      }
    }
  }, [data, error]);

  const tradeParams = new URLSearchParams({ market, symbol });
  if (expiry) tradeParams.set('expiry', expiry);
  if (strike) tradeParams.set('strike', String(strike));
  if (optionType) tradeParams.set('option_type', optionType);

  const isUp = (data?.pct_change ?? 0) >= 0;
  const sourceBadge = getSourceBadge(data);
  const updatedTime = formatIstClock(data?.fetched_at);

  return (
    <div className="mm-chart-card">
      <div className="mm-chart-header">
        <div className="mm-chart-title">
          <div className="mm-chart-badges">
            <span className="mm-badge">{data?.exchange || market.toUpperCase()}</span>
            <span
              className={`mm-badge ${sourceBadge.tone}`}
              title={`Quote: ${data?.quote_source || 'N/A'} | Candles: ${data?.candles_source || 'N/A'}`}
            >
              {sourceBadge.label}
            </span>
            {data?.is_stale && !data?.is_synthetic ? (
              <span className="mm-badge sim" title="Latest quote/candle may be delayed">
                STALE
              </span>
            ) : null}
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
          {data?.volume != null && data.volume > 0 ? (
            <div className="mm-vol-box" title="Live Traded Volume">
              <span>VOLUME</span>
              <strong>{data.volume.toLocaleString('en-IN')}</strong>
            </div>
          ) : null}
          {data?.lot_size ? <span>Lot: {data.lot_size}</span> : null}
          {data?.supertrend_value ? <span>ST: ₹{data.supertrend_value}</span> : null}
          {updatedTime ? <span title="Last refreshed (IST)">{updatedTime}</span> : null}
          <button
            type="button"
            className="mm-refresh-btn-refined"
            onClick={() => void loadChart(true)}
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
