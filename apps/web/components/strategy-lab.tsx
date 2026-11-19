"use client";
import {useEffect, useRef, useState} from 'react';
import {
  ArrowUpRight, Play, Save, Upload, FlaskConical, ChevronRight, Check,
  Layers3, FileJson, AlertCircle, Clock, ExternalLink
} from 'lucide-react';
import Link from 'next/link';
import {api} from '@/lib/api';
import {
  markets, timeframes, timeframeLabel, timeframeDetails, timeframeCategories,
  equityStocks, type Blueprint, type Candle, type ReplayResult
} from '@/lib/markets';
import {Button} from './ui/button';
import ResearchChart from './research-chart';

type Dataset = {
  source: 'synthetic' | 'uploaded';
  contract_symbol: string;
  data_underlying: string;
  data_contract_type: string;
  data_timeframe: string;
  lot_size: number;
  tick_size: string;
  bars: Candle[];
};

type History = {
  id: string;
  created: string;
  source: string;
  contract_symbol: string;
  configuration: Blueprint;
  metrics: ReplayResult['metrics'];
};

const initial: Blueprint = {
  name: 'My Supertrend research',
  market: 'commodities',
  underlying: 'GOLD',
  contract_type: 'future',
  side: 'BUY',
  timeframe: '5m',
  lots: 1,
  rule: 'supertrend',
  atr_period: 10,
  multiplier: '3',
  threshold: null,
  target: '10',
  stop: '10',
  units: 'points',
  notes: ''
};

export default function StrategyLab() {
  const [step, setStep] = useState(0);
  const [tab, setTab] = useState<'configure' | 'results' | 'saved'>('configure');
  const formRef = useRef<HTMLFormElement>(null);

  function validate(all = false) {
    const sections = Array.from(formRef.current?.querySelectorAll('.lab-config>section') || []);
    for (let i = 0; i < sections.length; i++) {
      if (!all && i !== step) continue;
      const fields = sections[i].querySelectorAll<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>(
        'input,select,textarea'
      );
      for (const field of fields) {
        if (!field.checkValidity()) {
          setStep(i);
          setTab('configure');
          requestAnimationFrame(() => {
            field.reportValidity();
            field.focus();
          });
          return false;
        }
      }
    }
    return true;
  }

  const [config, setConfig] = useState<Blueprint>(initial);
  const [source, setSource] = useState<'synthetic' | 'uploaded'>('synthetic');
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [capital, setCapital] = useState('100000');
  const [fee, setFee] = useState('0');
  const [slippage, setSlippage] = useState('0.05');
  const [result, setResult] = useState<ReplayResult | null>(null);
  const [resultBars, setResultBars] = useState<Candle[]>([]);
  const [view, setView] = useState<'price' | 'equity' | 'drawdown'>('price');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState<History[]>([]);
  const [saved, setSaved] = useState<{id: string; config: Blueprint}[]>([]);

  const market = markets.find(m => m.id === config.market) || markets[3];
  const update = <K extends keyof Blueprint>(key: K, value: Blueprint[K]) => {
    setConfig(c => ({...c, [key]: value}));
    setMessage('');
  };

  async function refresh() {
    const [h, s] = await Promise.all([
      api<History[]>('/research/backtests'),
      api<{id: string; config: Blueprint}[]>('/research/blueprints')
    ]);
    setHistory(h);
    setSaved(s);
  }

  useEffect(() => {
    const params = new URLSearchParams(location.search);
    const selected = markets.find(m => m.id === params.get('market'));
    if (selected) {
      const symbol = params.get('underlying');
      setConfig(c => ({
        ...c,
        market: selected.id,
        contract_type: selected.types[0],
        underlying: selected.instruments.some(i => i.id === symbol) ? symbol! : selected.instruments[0].id
      }));
    }
    void refresh().catch(e => setError(e.message));
  }, []);

  function chooseMarket(id: string) {
    const m = markets.find(x => x.id === id)!;
    setConfig(c => ({
      ...c,
      market: id,
      underlying: m.instruments[0].id,
      contract_type: m.types[0]
    }));
    setMessage('');
  }

  async function save() {
    if (!validate(true)) return;
    setBusy(true);
    setError('');
    try {
      const response = await api<{message: string}>('/research/blueprints', {
        method: 'POST',
        body: JSON.stringify(config)
      });
      setMessage(response.message);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to save');
    } finally {
      setBusy(false);
    }
  }

  async function upload(file: File | undefined) {
    setError('');
    setDataset(null);
    if (!file) return;
    if (file.size > 2_000_000) {
      setError('Use a JSON dataset smaller than 2 MB.');
      return;
    }
    try {
      const value = JSON.parse(await file.text());
      if (
        !Array.isArray(value.bars) ||
        !value.bars.length ||
        !value.contract_symbol ||
        !value.data_underlying ||
        !value.data_contract_type ||
        !value.data_timeframe ||
        !Number.isInteger(value.lot_size) ||
        typeof value.tick_size !== 'string'
      ) {
        throw new Error(
          'Dataset must contain bars and explicit contract_symbol, data_underlying, data_contract_type, data_timeframe, lot_size and decimal-string tick_size.'
        );
      }
      setDataset({...value, source: 'uploaded'});
      setMessage(`${value.bars.length} supplied candles loaded. Server validation runs before replay.`);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Invalid JSON');
    }
  }

  async function run(event: React.FormEvent) {
    event.preventDefault();
    if (step !== 3) {
      if (validate()) setStep(s => Math.min(3, s + 1));
      return;
    }
    if (!validate(true)) return;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      let data = dataset;
      if (source === 'synthetic') {
        const sample = await api<{
          contract_symbol: string;
          lot_size: number;
          tick_size: string;
          bars: Candle[];
        }>('/research/sample?timeframe=' + config.timeframe);
        data = {
          ...sample,
          source: 'synthetic',
          data_underlying: config.underlying,
          data_contract_type: config.contract_type,
          data_timeframe: config.timeframe
        };
      }
      if (!data) throw new Error('Upload a dataset with verified contract metadata first.');
      const replay = await api<ReplayResult>('/research/backtests', {
        method: 'POST',
        body: JSON.stringify({
          contract_symbol: data.contract_symbol,
          data_underlying: data.data_underlying,
          data_contract_type: data.data_contract_type,
          data_timeframe: data.data_timeframe,
          lot_size: data.lot_size,
          tick_size: data.tick_size,
          bars: data.bars,
          source,
          blueprint: config,
          capital,
          fee_per_order: fee,
          slippage
        })
      });
      setResult(replay);
      setResultBars(data.bars);
      setView('price');
      setTab('results');
      setMessage('Backtest complete and saved privately. No broker order was submitted.');
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Replay failed');
    } finally {
      setBusy(false);
    }
  }

  async function loadResult(id: string) {
    setBusy(true);
    try {
      const r = await api<ReplayResult & {inputs?: Dataset}>('/research/backtests/' + id);
      setResult(r);
      setResultBars(r.inputs?.bars || []);
      setView('equity');
      setTab('results');
      setMessage('Showing the saved run, with its original configuration.');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not load result');
    } finally {
      setBusy(false);
    }
  }

  async function downloadSample() {
    try {
      const sample = await api<{
        contract_symbol: string;
        lot_size: number;
        tick_size: string;
        bars: Candle[];
      }>('/research/sample?timeframe=' + config.timeframe);
      const content = {
        ...sample,
        data_underlying: config.underlying,
        data_contract_type: config.contract_type,
        data_timeframe: config.timeframe
      };
      const blob = new Blob([JSON.stringify(content, null, 2)], {type: 'application/json'});
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = 'matrix-SYNTHETIC-format-example.json';
      anchor.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Download failed');
    }
  }

  return (
    <div className="strategy-lab guided-lab" data-view={tab} data-step={step}>
      <div className="lab-heading">
        <div>
          <div className="eyebrow">STRATEGIES</div>
          <h1>Strategy workspace</h1>
          <p>Set up your rules, test an idea, or return to a saved configuration.</p>
        </div>
        <Link className="button outline" href="/dashboard/markets">
          Explore markets <ArrowUpRight size={15} />
        </Link>
      </div>

      <div className="lab-safety">
        <FlaskConical size={16} />
        <strong>RESEARCH ONLY</strong>
        <span>No live orders. A saved configuration does not activate a strategy.</span>
      </div>

      <nav className="lab-view-tabs" aria-label="Strategy workspace views">
        {(['configure', 'results', 'saved'] as const).map(v => (
          <button type="button" key={v} aria-pressed={tab === v} onClick={() => setTab(v)}>
            {v === 'configure' ? 'Configure' : v === 'results' ? 'Test results' : 'Saved setups & runs'}
          </button>
        ))}
      </nav>

      <form ref={formRef} noValidate onSubmit={run}>
        <div className="setup-steps" aria-label="Setup steps">
          {['Instrument', 'Signal & timeframe', 'Lots & risk', 'Review & test'].map((name, i) => (
            <button
              type="button"
              key={name}
              aria-current={step === i ? 'step' : undefined}
              onClick={() => setStep(i)}
            >
              <span>{i + 1}</span>
              {name}
            </button>
          ))}
        </div>

        <div className="lab-columns">
          <div className="lab-config">
            {/* Step 01: Market & Instrument */}
            <section className="panel" hidden={step !== 0}>
              <div className="panel-heading">
                <h2>
                  <span className="step-number">01</span> Market & instrument
                </h2>
                <span className="tag">YOUR CONTEXT</span>
              </div>
              <div className="segment-buttons">
                {markets.map(m => (
                  <button
                    type="button"
                    key={m.id}
                    className={config.market === m.id ? 'selected' : ''}
                    onClick={() => chooseMarket(m.id)}
                  >
                    {m.label}
                  </button>
                ))}
              </div>

              {config.market === 'equity' && (
                <div className="equity-presets-strip">
                  <div className="strip-title">
                    <span>Popular liquid stocks</span>
                    <small>Click to select instantly or search custom symbol below</small>
                  </div>
                  <div className="stock-chips">
                    {equityStocks.map(s => (
                      <button
                        type="button"
                        key={s.symbol}
                        className={`stock-chip ${config.underlying === s.symbol ? 'selected' : ''}`}
                        onClick={() => update('underlying', s.symbol)}
                      >
                        <strong>{s.symbol}</strong>
                        <small>{s.sector.split(' ')[0]}</small>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <div className="form-grid">
                <label>
                  Underlying
                  {config.market === 'equity' ? (
                    <input
                      value={config.underlying}
                      onChange={e => update('underlying', e.target.value.toUpperCase())}
                      placeholder="e.g. RELIANCE, TCS, INFY"
                      required
                      maxLength={40}
                    />
                  ) : (
                    <select value={config.underlying} onChange={e => update('underlying', e.target.value)}>
                      {market.instruments.map(i => (
                        <option key={i.id} value={i.id}>
                          {i.name}
                        </option>
                      ))}
                    </select>
                  )}
                </label>
                <label>
                  Contract type
                  <select
                    value={config.contract_type}
                    onChange={e => update('contract_type', e.target.value as Blueprint['contract_type'])}
                  >
                    {market.types.map(t => (
                      <option key={t}>{t}</option>
                    ))}
                  </select>
                </label>
              </div>

              <div className="side-selector-group">
                <span className="field-label">Order direction (Buy or Sell)</span>
                <div className="side-toggle-row" role="radiogroup" aria-label="Order direction">
                  <button
                    type="button"
                    role="radio"
                    aria-checked={config.side === 'BUY'}
                    className={`side-btn buy ${config.side === 'BUY' ? 'selected' : ''}`}
                    onClick={() => update('side', 'BUY')}
                  >
                    <strong>BUY (Long)</strong>
                    <small>Enter long · profit on price rise</small>
                  </button>
                  <button
                    type="button"
                    role="radio"
                    aria-checked={config.side === 'SELL'}
                    className={`side-btn sell ${config.side === 'SELL' ? 'selected' : ''}`}
                    onClick={() => update('side', 'SELL')}
                  >
                    <strong>SELL (Short)</strong>
                    <small>Enter short · profit on price drop</small>
                  </button>
                </div>
              </div>

              <div className="field-note">
                Live expiry, strike and lot metadata are not connected. Research labels never authorize a live contract.
              </div>
            </section>

            {/* Step 02: Signal & Timeframe */}
            <section className="panel" hidden={step !== 1}>
              <div className="panel-heading">
                <h2>
                  <span className="step-number">02</span> Signal & timeframe
                </h2>
                <span className="tag">EXPLICIT RULES</span>
              </div>

              <label>
                Strategy name
                <input
                  value={config.name}
                  onChange={e => update('name', e.target.value)}
                  minLength={3}
                  maxLength={120}
                  required
                />
              </label>

              <div className="rule-choice">
                <button
                  type="button"
                  className={config.rule === 'supertrend' ? 'selected' : ''}
                  onClick={() => update('rule', 'supertrend')}
                >
                  <Layers3 size={18} />
                  <strong>Supertrend</strong>
                  <small>Confirmed trend flips</small>
                </button>
                <button
                  type="button"
                  className={config.rule === 'price_threshold' ? 'selected' : ''}
                  onClick={() => update('rule', 'price_threshold')}
                >
                  <ChevronRight size={18} />
                  <strong>Price threshold</strong>
                  <small>Your explicit price</small>
                </button>
              </div>

              {/* Timeframe Unit Reference & Grouped Picker */}
              <div className="timeframe-section">
                <label>Candle timeframe</label>

                {/* Explicit Unit Legend */}
                <div className="timeframe-legend-box">
                  <div className="legend-head">
                    <Clock size={15} />
                    <strong>Timeframe Unit Guide</strong>
                  </div>
                  <p>
                    <strong>m</strong> = minutes (1m = 1 min, 3m = 3 min) · <strong>h</strong> = hours ·{' '}
                    <strong>d</strong> = days · <strong>w</strong> = weeks · <strong>mo</strong> = calendar months (1mo = 1 month)
                  </p>
                </div>

                {/* Grouped Category Buttons */}
                <div className="timeframe-picker-grid">
                  {timeframeCategories.map(cat => (
                    <div key={cat.key} className="timeframe-cat-group">
                      <span className="cat-header">{cat.label}</span>
                      <div className="cat-buttons">
                        {cat.items.map(t => {
                          const meta = timeframeDetails[t];
                          const isSel = config.timeframe === t;
                          return (
                            <button
                              type="button"
                              key={t}
                              className={`timeframe-pill ${isSel ? 'selected' : ''}`}
                              aria-pressed={isSel}
                              onClick={() => update('timeframe', t)}
                              title={meta?.description}
                            >
                              <strong>{meta?.shortLabel || t}</strong>
                              <small>{meta ? meta.fullLabel.split(' ')[1] || meta.fullLabel : ''}</small>
                            </button>
                          );
                        })}
                      </div>
                    </div>
                  ))}
                </div>

                {/* Active Selection Feedback */}
                <div className="active-timeframe-status">
                  <Check size={14} />
                  <span>
                    Active: <strong>{timeframeDetails[config.timeframe]?.fullLabel || config.timeframe}</strong> (
                    {timeframeDetails[config.timeframe]?.description})
                  </span>
                </div>
              </div>

              {config.rule === 'supertrend' ? (
                <>
                  <div className="form-grid">
                    <label>
                      ATR period
                      <input
                        type="number"
                        value={config.atr_period}
                        min={2}
                        max={100}
                        step={1}
                        onChange={e => update('atr_period', Number(e.target.value))}
                        required
                      />
                    </label>
                    <label>
                      ATR multiplier
                      <input
                        type="number"
                        value={config.multiplier}
                        min="0.01"
                        max="20"
                        step="0.01"
                        onChange={e => update('multiplier', e.target.value)}
                        required
                      />
                    </label>
                  </div>
                  <div className="rule-description">
                    <Check size={14} />
                    <p>
                      {config.side === 'SELL' ? (
                        <>
                          <strong>SELL (Short)</strong> entry after a completed bullish-to-bearish flip. Signal fills at
                          the <strong>next candle open</strong>. Exit on bullish flip, risk level or end of data. Wilder
                          ATR; no signal during warmup.
                        </>
                      ) : (
                        <>
                          <strong>BUY (Long)</strong> entry after a completed bearish-to-bullish flip. Signal fills at
                          the <strong>next candle open</strong>. Exit on bearish flip, risk level or end of data. Wilder
                          ATR; no signal during warmup.
                        </>
                      )}
                    </p>
                  </div>
                  <small>10 / 3 is an editable demonstration template, not a recommendation.</small>
                </>
              ) : (
                <label>
                  {config.side === 'SELL'
                    ? 'Enter SELL (short) when candle close is ≤'
                    : 'Enter BUY (long) when candle close is ≥'}
                  <input
                    type="number"
                    min="0.000001"
                    step="0.000001"
                    value={config.threshold || ''}
                    onChange={e => update('threshold', e.target.value || null)}
                    placeholder="Enter your threshold"
                    required
                  />
                </label>
              )}
            </section>

            {/* Step 03: Lots & Risk */}
            <section className="panel" hidden={step !== 2}>
              <div className="panel-heading">
                <h2>
                  <span className="step-number">03</span> Size & risk
                </h2>
                <div className="inline-side-switch" role="group" aria-label="Order side">
                  <button
                    type="button"
                    className={`pill-side buy ${config.side === 'BUY' ? 'active' : ''}`}
                    onClick={() => update('side', 'BUY')}
                  >
                    BUY (Long)
                  </button>
                  <button
                    type="button"
                    className={`pill-side sell ${config.side === 'SELL' ? 'active' : ''}`}
                    onClick={() => update('side', 'SELL')}
                  >
                    SELL (Short)
                  </button>
                </div>
              </div>
              <div className="form-grid">
                <label>
                  Number of lots
                  <select value={config.lots} onChange={e => update('lots', Number(e.target.value))}>
                    {Array.from({length: 20}, (_, i) => (
                      <option key={i + 1} value={i + 1}>
                        {i + 1} {i ? 'lots' : 'lot'}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Target / stop unit
                  <select
                    value={config.units}
                    onChange={e => update('units', e.target.value as Blueprint['units'])}
                  >
                    <option value="points">Price points per unit</option>
                    <option value="rupees">₹ gross per trade</option>
                    <option value="percent">Percent of entry price</option>
                  </select>
                </label>
                <label>
                  Profit target ({config.units})
                  <input
                    type="number"
                    min="0.0001"
                    step="0.0001"
                    value={config.target}
                    onChange={e => update('target', e.target.value)}
                    required
                  />
                </label>
                <label>
                  Stop loss ({config.units})
                  <input
                    type="number"
                    min="0.0001"
                    step="0.0001"
                    value={config.stop}
                    onChange={e => update('stop', e.target.value)}
                    required
                  />
                </label>
              </div>
              <div className="field-note">
                Quantity = lots × the dataset’s declared lot size. Synthetic examples use a fictional lot size of 1.
                This is never substituted for exchange lot sizes.
              </div>
            </section>

            {/* Step 04: Review & Test */}
            <section className="panel" hidden={step !== 3}>
              <div className="panel-heading">
                <h2>
                  <span className="step-number">04</span> Review test data
                </h2>
              </div>
              <div className="segment-buttons">
                <button
                  type="button"
                  className={source === 'synthetic' ? 'selected' : ''}
                  onClick={() => {
                    setSource('synthetic');
                    setDataset(null);
                  }}
                >
                  Synthetic demo
                </button>
                <button
                  type="button"
                  className={source === 'uploaded' ? 'selected' : ''}
                  onClick={() => {
                    setSource('uploaded');
                    setDataset(null);
                  }}
                >
                  Your OHLCV dataset
                </button>
              </div>
              {source === 'uploaded' ? (
                <div className="dataset-upload">
                  <Upload size={22} />
                  <label>
                    Import candle JSON
                    <input
                      type="file"
                      accept="application/json,.json"
                      onChange={e => void upload(e.target.files?.[0])}
                    />
                  </label>
                  <p>
                    Up to 5,000 candles / 2 MB. Required contract and timeframe metadata must match your configuration.
                    Prices must be decimal strings.
                  </p>
                  <button className="text-link" type="button" onClick={() => void downloadSample()}>
                    Download synthetic format example ↗
                  </button>
                  {dataset && (
                    <div className="tag">
                      {dataset.contract_symbol} · {dataset.bars.length} CANDLES
                    </div>
                  )}
                </div>
              ) : (
                <div className="synthetic-note">
                  <FlaskConical size={20} />
                  <div>
                    <strong>160 fictional candles</strong>
                    <p>
                      A repeatable demonstration series ({timeframeLabel(config.timeframe)}). It does not represent{' '}
                      {config.underlying} live prices or market returns.
                    </p>
                  </div>
                </div>
              )}
              <div className="form-grid">
                <label>
                  Starting simulation capital (₹)
                  <input
                    type="number"
                    min="1"
                    max="1000000000"
                    value={capital}
                    onChange={e => setCapital(e.target.value)}
                    required
                  />
                </label>
                <label>
                  Estimated cost per order (₹)
                  <input
                    type="number"
                    min="0"
                    step="0.01"
                    value={fee}
                    onChange={e => setFee(e.target.value)}
                    required
                  />
                </label>
                <label>
                  Slippage per unit (price points)
                  <input
                    type="number"
                    min="0"
                    step="0.000001"
                    value={slippage}
                    onChange={e => setSlippage(e.target.value)}
                    required
                  />
                </label>
              </div>
              <label>
                Research notes
                <textarea
                  value={config.notes}
                  onChange={e => update('notes', e.target.value)}
                  maxLength={2000}
                  placeholder="Document the hypothesis, conditions, and any limitations."
                />
              </label>
            </section>
          </div>

          {/* Sticky Summary Aside */}
          <aside className="lab-summary">
            <section className="panel summary-sticky">
              <div className="eyebrow">CONFIGURATION SUMMARY</div>
              <h2>
                {config.underlying}
                <span>{config.contract_type}</span>
              </h2>
              <dl>
                <div>
                  <dt>Market</dt>
                  <dd>{market.label}</dd>
                </div>
                <div>
                  <dt>Direction</dt>
                  <dd>
                    <span className={`summary-side-badge ${config.side === 'SELL' ? 'is-sell' : 'is-buy'}`}>
                      {config.side === 'SELL' ? 'SELL (Short)' : 'BUY (Long)'}
                    </span>
                  </dd>
                </div>
                <div>
                  <dt>Rule</dt>
                  <dd>{config.rule === 'supertrend' ? 'Supertrend' : 'Price threshold'}</dd>
                </div>
                <div>
                  <dt>Timeframe</dt>
                  <dd>{timeframeLabel(config.timeframe)}</dd>
                </div>
                <div>
                  <dt>Lots</dt>
                  <dd>{config.lots}</dd>
                </div>
                <div>
                  <dt>Target</dt>
                  <dd>
                    {config.target} {config.units}
                  </dd>
                </div>
                <div>
                  <dt>Stop loss</dt>
                  <dd>
                    {config.stop} {config.units}
                  </dd>
                </div>
                <div>
                  <dt>Source</dt>
                  <dd>{source === 'synthetic' ? 'Synthetic demo' : 'User-supplied'}</dd>
                </div>
              </dl>

              {step === 3 ? (
                <Button key="submit-run-test-btn" type="submit" disabled={busy}>
                  <Play size={15} />
                  {busy ? 'Working…' : 'Submit & run test'}
                </Button>
              ) : (
                <Button
                  key="continue-step-btn"
                  type="button"
                  onClick={e => {
                    e.preventDefault();
                    e.stopPropagation();
                    if (validate()) setStep(s => Math.min(3, s + 1));
                  }}
                >
                  Continue →
                </Button>
              )}

              {step > 0 && (
                <Button type="button" variant="ghost" onClick={() => setStep(step - 1)}>
                  ← Previous step
                </Button>
              )}

              <Button type="button" variant="outline" disabled={busy || step !== 3} onClick={() => void save()}>
                <Save size={15} />
                Save configuration
              </Button>

              <div className="field-note">
                A backtest is a simulation. Results do not predict future returns. No live or paper broker session is
                started here.
              </div>
            </section>
          </aside>
        </div>
      </form>

      <div className="saved-setup-list">
        {saved.length > 0 && (
          <section className="panel saved-configs">
            <h2>Saved configurations</h2>
            {saved.slice(0, 6).map(s => (
              <button
                type="button"
                key={s.id}
                onClick={() => {
                  setConfig({...initial, ...s.config, side: s.config.side || 'BUY'});
                  setTab('configure');
                  setStep(0);
                  setMessage('Loaded saved configuration. Editing creates a new version on save.');
                }}
              >
                <span>{s.config.name}</span>
                <small>
                  {s.config.side || 'BUY'} · {s.config.underlying} · {timeframeLabel(s.config.timeframe)}
                </small>
                <ArrowUpRight size={14} />
              </button>
            ))}
          </section>
        )}
        {!saved.length && (
          <div className="panel empty">
            <h3>No saved setups yet</h3>
            <p>Complete the four setup steps, then save your configuration.</p>
          </div>
        )}
      </div>

      {error && (
        <div className="error" role="alert">
          <AlertCircle size={16} />
          {error}
        </div>
      )}
      {message && (
        <div className="notice" role="status">
          {message}
        </div>
      )}

      {tab === 'results' && !result && (
        <section className="panel empty">
          <h3>Your test results will appear here</h3>
          <p>Complete a setup and run a test, or open a previous run from Saved setups & runs.</p>
          <button className="button outline" onClick={() => setTab('configure')}>
            Configure strategy →
          </button>
        </section>
      )}

      {result && (
        <section className="replay-results">
          <div className="panel-heading">
            <div>
              <div className="eyebrow">SAVED REPLAY / {result.source.toUpperCase()}</div>
              <h2>Results, with context.</h2>
              <p>
                {result.configuration.name} · {result.configuration.side || 'BUY'} · {result.contract_symbol} · {result.quantity} units
              </p>
            </div>
            <span className="tag">NOT LIVE PERFORMANCE</span>
          </div>

          <div className="metric-grid">
            {[
              ['Net simulated P&L', '₹ ' + result.metrics.net, 'After configured costs'],
              ['Closed trades', String(result.metrics.trades), `${result.metrics.wins} wins / ${result.metrics.losses} losses`],
              ['Maximum drawdown', '₹ ' + result.metrics.max_drawdown, 'Marked at each candle close'],
              ['Estimated costs', '₹ ' + result.metrics.costs, 'Actual statutory charges not included']
            ].map(([label, value, note]) => (
              <div className="metric" key={label}>
                <span>{label}</span>
                <strong>{value}</strong>
                <small>{note}</small>
              </div>
            ))}
          </div>

          <div className="panel">
            <div className="chart-heading">
              <h3>{view === 'price' ? 'Candles & Supertrend' : view === 'equity' ? 'Equity curve' : 'Drawdown'}</h3>
              <div className="segment-buttons">
                {(['price', 'equity', 'drawdown'] as const).map(v => (
                  <button type="button" key={v} className={view === v ? 'selected' : ''} onClick={() => setView(v)}>
                    {v}
                  </button>
                ))}
              </div>
            </div>
            <ResearchChart bars={resultBars} result={result} view={view} />
            <small>Chart timestamps displayed in Asia/Kolkata. Values are visualized from server-calculated results.</small>
          </div>

          <div className="panel">
            <div className="panel-heading">
              <h2>Attributed trade history</h2>
              <span className="tag">{result.trades.length} CLOSED TRADES</span>
            </div>
            {result.trades.length ? (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      {['Side', 'Entry / IST', 'Exit / IST', 'Entry price', 'Exit price', 'Quantity', 'Net P&L', 'Exit reason'].map(
                        t => (
                          <th key={t}>{t}</th>
                        )
                      )}
                    </tr>
                  </thead>
                  <tbody>
                    {result.trades.map((t, i) => (
                      <tr key={i}>
                        <td>
                          <span className={`summary-side-badge ${(t.side || result.configuration.side) === 'SELL' ? 'is-sell' : 'is-buy'}`}>
                            {t.side || result.configuration.side || 'BUY'}
                          </span>
                        </td>
                        <td>{new Date(t.entry_at).toLocaleString('en-IN', {timeZone: 'Asia/Kolkata'})}</td>
                        <td>{new Date(t.exit_at).toLocaleString('en-IN', {timeZone: 'Asia/Kolkata'})}</td>
                        <td>{t.entry_price}</td>
                        <td>{t.exit_price}</td>
                        <td>{t.quantity}</td>
                        <td>{t.net}</td>
                        <td>{t.reason.replaceAll('_', ' ')}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="empty">
                <h3>No eligible fills</h3>
                <p>The supplied rule or capital checks did not produce a closed trade. No trade is forced to improve the result.</p>
              </div>
            )}
          </div>

          <details className="panel">
            <summary>Execution assumptions and limitations</summary>
            <ul>
              {result.assumptions.map(a => (
                <li key={a}>{a}</li>
              ))}
            </ul>
          </details>
        </section>
      )}

      {history.length > 0 && (
        <section className="panel replay-history">
          <h2>Previous runs</h2>
          {history.slice(0, 8).map(h => (
            <button type="button" key={h.id} onClick={() => void loadResult(h.id)} disabled={busy}>
              <FileJson size={17} />
              <span>
                <strong>{h.configuration.name}</strong>
                <small>
                  {h.configuration.side || 'BUY'} · {h.configuration.underlying} · {h.source} ·{' '}
                  {new Date(h.created).toLocaleString('en-IN', {timeZone: 'Asia/Kolkata'})}
                </small>
              </span>
              <span>₹ {h.metrics.net}</span>
              <ArrowUpRight size={15} />
            </button>
          ))}
        </section>
      )}
    </div>
  );
}
