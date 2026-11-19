'use client';
import {useEffect, useState} from 'react';
import Link from 'next/link';
import {
  ArrowUpRight, ArrowRight, BarChart3, Globe2, Landmark, Flame, Gem,
  Layers3, Search, LockKeyhole, ExternalLink, Activity, RefreshCw,
  TrendingUp, Radio, AlertCircle, CheckCircle2
} from 'lucide-react';
import {
  markets, chartinkScreeners, type CommodityScannerItem
} from '@/lib/markets';
import {api} from '@/lib/api';
import {Button} from './ui/button';
import Nifty50Screener from './nifty50-screener';

export default function MarketDesk({
  initial = 'commodities',
  publicView = false
}: {
  initial?: string;
  publicView?: boolean;
}) {
  const [selected, setSelected] = useState(initial);
  const [query, setQuery] = useState('');
  const [customStock, setCustomStock] = useState('');
  const [scanners, setScanners] = useState<CommodityScannerItem[]>([]);
  const [scannerBusy, setScannerBusy] = useState<Record<string, boolean>>({});
  const [scannerMessage, setScannerMessage] = useState('');
  const [refreshingScans, setRefreshingScans] = useState(false);

  const market = markets.find(m => m.id === selected) || markets[3];

  useEffect(() => {
    const id = new URLSearchParams(location.search).get('market');
    if (markets.some(m => m.id === id)) setSelected(id!);
  }, []);

  // Fetch commodity scanners when on commodities tab
  async function loadScanners() {
    if (publicView) return;
    try {
      const res = await api<{commodities: CommodityScannerItem[]}>('/scanners/commodities');
      setScanners(res.commodities);
    } catch {
      // Ignored if user not signed in
    }
  }

  useEffect(() => {
    if (selected === 'commodities') {
      void loadScanners();
    }
  }, [selected, publicView]);

  async function toggleCommodityScan(symbol: CommodityScannerItem['symbol'], currentActive: boolean) {
    if (publicView) {
      location.href = '/login';
      return;
    }
    setScannerBusy(b => ({...b, [symbol]: true}));
    setScannerMessage('');
    try {
      const res = await api<{message: string; item: CommodityScannerItem}>('/scanners/commodities/toggle', {
        method: 'POST',
        body: JSON.stringify({
          symbol,
          active: !currentActive,
          timeframe: '5m',
          condition: 'supertrend_cross'
        })
      });
      setScannerMessage(res.message);
      setScanners(prev => prev.map(item => (item.symbol === symbol ? res.item : item)));
    } catch (e) {
      setScannerMessage(e instanceof Error ? e.message : 'Toggle failed');
    } finally {
      setScannerBusy(b => ({...b, [symbol]: false}));
    }
  }

  async function handleScanNow() {
    if (publicView) return;
    setRefreshingScans(true);
    setScannerMessage('');
    try {
      const res = await api<{commodities: CommodityScannerItem[]; scanned_at: string}>('/scanners/commodities/scan-now', {
        method: 'POST'
      });
      setScanners(res.commodities);
      setScannerMessage(`Real-time commodity scans updated (${new Date(res.scanned_at).toLocaleTimeString('en-IN', {timeZone: 'Asia/Kolkata'})} IST)`);
    } catch (e) {
      setScannerMessage(e instanceof Error ? e.message : 'Scan evaluation failed');
    } finally {
      setRefreshingScans(false);
    }
  }

  const shown = market.instruments.filter(i =>
    (i.name + ' ' + i.id).toLowerCase().includes(query.toLowerCase())
  );

  return (
    <div className="market-desk">
      <div className="market-intro">
        <div>
          <div className="eyebrow">ONE WORKSPACE. MULTI-MARKET INFRASTRUCTURE.</div>
          <h1>Markets & technical scanners</h1>
          <p>
            Configure quantitative rules, monitor real-time commodity technical scanners, or explore
            top Indian stocks with direct Chartink.com screener links.
          </p>
        </div>
      </div>

      {/* Market Segments Bar */}
      <div className="market-tabs" role="tablist" aria-label="Market segments">
        {markets.map((m, i) => {
          const Icon = [Landmark, BarChart3, Layers3, Gem, Globe2][i];
          return (
            <button
              key={m.id}
              role="tab"
              aria-selected={m.id === selected}
              onClick={() => {
                setSelected(m.id);
                setQuery('');
              }}
            >
              <Icon size={17} />
              {m.label}
              <span>{m.exchange}</span>
            </button>
          );
        })}
      </div>

      <section className="market-section">
        <div className="market-section-heading">
          <div>
            <div className="eyebrow">
              {market.exchange} / {market.id === 'commodities' ? 'MCX SCANNER DESK' : 'RESEARCH WORKSPACE'}
            </div>
            <h2>
              {market.label}
              <span>{market.caption}</span>
            </h2>
            <p>{market.description}</p>
          </div>
          <label className="market-search">
            <Search size={15} />
            <input
              aria-label="Search instruments"
              placeholder="Find an instrument…"
              value={query}
              onChange={e => setQuery(e.target.value)}
            />
          </label>
        </div>

        {/* COMMODITY DEDICATED SCANNERS DESK */}
        {market.id === 'commodities' && (
          <div className="commodity-scanner-hub">
            <div className="scanner-banner">
              <div className="scanner-banner-left">
                <Radio className="pulse-icon" size={20} />
                <div>
                  <strong>Real-Time MCX Commodity Scanners</strong>
                  <p>
                    Scan ON/OFF toggles for Crude Oil, Natural Gas, Gold, and Silver. Scans evaluate Supertrend trend flips,
                    ATR volatility channels, and volume triggers.
                  </p>
                </div>
              </div>
              <div className="scanner-banner-actions">
                {!publicView && (
                  <Button
                    type="button"
                    variant="outline"
                    disabled={refreshingScans}
                    onClick={() => void handleScanNow()}
                  >
                    <RefreshCw size={14} className={refreshingScans ? 'spinning' : ''} />
                    {refreshingScans ? 'Evaluating…' : 'Scan Now'}
                  </Button>
                )}
                <span className="scanner-counter">
                  Active:{' '}
                  <strong>
                    {scanners.filter(s => s.active).length} / {scanners.length || 4}
                  </strong>
                </span>
              </div>
            </div>

            {scannerMessage && (
              <div className="notice scanner-notice" role="status">
                <CheckCircle2 size={16} />
                {scannerMessage}
              </div>
            )}

            <div className="commodity-scanner-grid">
              {['CRUDEOIL', 'NATURALGAS', 'GOLD', 'SILVER'].map(sym => {
                const live = scanners.find(s => s.symbol === sym);
                const info =
                  sym === 'CRUDEOIL'
                    ? {name: 'Crude Oil', segment: 'Energy', unit: '100 BBL', chartink: 'https://chartink.com/stocks/crudeoil.html', defaultPrice: '6,420.00'}
                    : sym === 'NATURALGAS'
                    ? {name: 'Natural Gas', segment: 'Energy', unit: '1250 mmBtu', chartink: 'https://chartink.com/stocks/naturalgas.html', defaultPrice: '245.50'}
                    : sym === 'GOLD'
                    ? {name: 'Gold (1kg)', segment: 'Precious Metals', unit: '1 KG', chartink: 'https://chartink.com/stocks/gold.html', defaultPrice: '76,500.00'}
                    : {name: 'Silver (30kg)', segment: 'Precious Metals', unit: '30 KG', chartink: 'https://chartink.com/stocks/silver.html', defaultPrice: '89,400.00'};

                const isActive = live?.active || false;
                const signal = live?.signal || 'PAUSED';
                const status = live?.status || 'STANDBY';
                const price = live?.price || info.defaultPrice;
                const isBusy = scannerBusy[sym] || false;

                return (
                  <article key={sym} className={`scanner-card ${isActive ? 'card-active' : ''}`}>
                    <div className="scanner-card-header">
                      <div>
                        <span className="segment-badge">{info.segment}</span>
                        <h3>{info.name}</h3>
                        <small className="contract-unit">{info.unit} · MCX</small>
                      </div>
                      <div className="scan-toggle-container">
                        <button
                          type="button"
                          className={`scan-toggle-switch ${isActive ? 'is-on' : 'is-off'}`}
                          disabled={isBusy}
                          onClick={() => void toggleCommodityScan(sym as CommodityScannerItem['symbol'], isActive)}
                          aria-label={`Toggle scan for ${info.name}`}
                          title={`Click to turn scan ${isActive ? 'OFF' : 'ON'}`}
                        >
                          <span className="toggle-slider" />
                          <span className="toggle-text">{isActive ? 'SCAN ON' : 'SCAN OFF'}</span>
                        </button>
                      </div>
                    </div>

                    <div className="scanner-card-price">
                      <div className="price-item">
                        <span>Current Ref Price</span>
                        <strong>₹ {price}</strong>
                      </div>
                      <div className="signal-item">
                        <span>Scanner Status</span>
                        <div className={`status-badge ${status.toLowerCase()}`}>
                          {isActive && <span className="status-dot green pulse" />}
                          <strong>{status}</strong>
                        </div>
                      </div>
                    </div>

                    <div className="scanner-signal-box">
                      <div className="signal-row">
                        <span className="signal-label">Technical Signal:</span>
                        <strong className={`signal-tag ${signal.toLowerCase()}`}>
                          {signal}
                        </strong>
                        {live?.strength && live.strength !== 'None' && (
                          <span className="strength-tag">{live.strength}</span>
                        )}
                      </div>
                      <p className="scanner-summary">
                        {live?.summary || (isActive ? 'Evaluating real-time price signals…' : 'Scanner is standby. Toggle ON to activate Supertrend monitoring.')}
                      </p>
                      {live?.indicator_value && live.indicator_value !== 'N/A' && (
                        <div className="indicator-pill">{live.indicator_value}</div>
                      )}
                    </div>

                    <div className="scanner-card-footer">
                      <a
                        href={info.chartink}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="chartink-link"
                        title="Open technical chart on Chartink.com"
                      >
                        Chartink.com Chart <ExternalLink size={13} />
                      </a>
                      <Link
                        href={`/dashboard/strategy-lab?market=commodities&underlying=${sym}`}
                        className="button primary tiny"
                      >
                        Strategy Lab <ArrowUpRight size={14} />
                      </Link>
                    </div>
                  </article>
                );
              })}
            </div>
          </div>
        )}

        {/* EQUITY DEDICATED NIFTY 50 SCREENER & CHARTINK HUB */}
        {market.id === 'equity' && (
          <div className="equity-hub">
            {/* Official Nifty 50 Chartink-style Screener Table */}
            <Nifty50Screener publicView={publicView} />

            {/* Quick Chartink Stock Search */}
            <div className="chartink-quick-launcher">
              <div className="launcher-copy">
                <BarChart3 size={20} />
                <div>
                  <strong>Chartink.com Custom Stock Technical Analyzer</strong>
                  <p>Type any NSE stock symbol (beyond Nifty 50) to open its live interactive technical chart on Chartink.com.</p>
                </div>
              </div>
              <form
                className="launcher-form"
                onSubmit={e => {
                  e.preventDefault();
                  if (!customStock.trim()) return;
                  const sym = customStock.trim().toLowerCase();
                  window.open(`https://chartink.com/stocks/${sym}.html`, '_blank', 'noopener,noreferrer');
                }}
              >
                <input
                  type="text"
                  placeholder="e.g. TATAPOWER, HAL, ZOMATO"
                  value={customStock}
                  onChange={e => setCustomStock(e.target.value.toUpperCase())}
                  maxLength={30}
                />
                <Button type="submit" variant="default">
                  Open Chartink Chart <ExternalLink size={14} />
                </Button>
              </form>
            </div>

            {/* Dedicated Chartink Screener Hub */}
            <div className="chartink-screeners-section">
              <div className="section-title">
                <div>
                  <div className="eyebrow">CHARTINK.COM CURATED SCREENERS</div>
                  <h2>Pre-Configured Technical Screeners</h2>
                  <p>Execute professional multi-timeframe and momentum screeners directly on Chartink.com.</p>
                </div>
                <span className="tag">CHARTINK INTEGRATION</span>
              </div>

              <div className="screeners-grid">
                {chartinkScreeners.map(screener => (
                  <div key={screener.title} className="screener-card">
                    <div className="screener-top">
                      <span className="screener-badge">{screener.badge}</span>
                      <span className="screener-freq">{screener.frequency}</span>
                    </div>
                    <h4>{screener.title}</h4>
                    <p>{screener.description}</p>
                    <a
                      href={screener.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="screener-run-link"
                    >
                      Run Screener on Chartink <ExternalLink size={13} />
                    </a>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* DEFAULT CARD VIEW FOR OTHER MARKETS (Index futures, Index options, Currency) */}
        {market.id !== 'commodities' && market.id !== 'equity' && (
          <div className="instrument-cards">
            {shown.map(instrument => {
              const Icon = BarChart3;
              return (
                <article key={instrument.id}>
                  <div className="instrument-card-top">
                    <span className="instrument-glyph">
                      <Icon size={23} />
                    </span>
                    <span className="tag">{market.exchange}</span>
                  </div>
                  <small>{instrument.detail.toUpperCase()}</small>
                  <h3>{instrument.name}</h3>
                  <div className="quote-placeholder">
                    <strong>—</strong>
                    <span>Authorized feed not connected</span>
                  </div>
                  <div className="instrument-card-bottom">
                    <span>Research available</span>
                    <Link
                      href={'/dashboard/strategy-lab?market=' + market.id + '&underlying=' + instrument.id}
                      aria-label={'Configure ' + instrument.name}
                    >
                      Configure <ArrowUpRight size={16} />
                    </Link>
                  </div>
                </article>
              );
            })}
            {!shown.length && <div className="empty">No instruments match this search.</div>}
          </div>
        )}

        {/* Strategy Lab CTA banner */}
        <div className="research-callout">
          <div className="research-callout-art">
            <Layers3 size={40} />
            <span>ST / 01</span>
          </div>
          <div>
            <div className="eyebrow">STRATEGY LAB</div>
            <h3>Bring structure to the idea.</h3>
            <p>
              Choose a timeframe, set your lots and risk units, then test explicit Supertrend or price
              rules against labelled data.
            </p>
          </div>
          <Link
            className="button primary"
            href={'/dashboard/strategy-lab?market=' + market.id + '&underlying=' + market.instruments[0].id}
          >
            Open strategy lab <ArrowRight size={16} />
          </Link>
        </div>

        <div className="market-disclosure">
          <LockKeyhole size={14} />
          <span>
            Directory labels and simulated feeds are for quantitative research. Live quotes, current lot sizes
            and expiry selection require authorized broker metadata. All live execution is strictly locked.
          </span>
        </div>

        {publicView && (
          <p className="market-signin">
            Saved strategies and backtests stay in your private workspace. <Link href="/login">Sign in ↗</Link>
          </p>
        )}
      </section>
    </div>
  );
}
