"use client";

import { useEffect, useState, useCallback, useRef } from 'react';
import {
  Link2,
  Unlink,
  ArrowUpRight,
  RefreshCw,
  Copy,
  Check,
  CheckCircle2,
  AlertTriangle,
  KeyRound,
  Wallet,
  Layers,
  Activity,
  User,
  ShieldCheck,
  Eye,
  EyeOff,
  ExternalLink,
  ChevronDown,
  ChevronUp,
  Info,
  Clock,
  TrendingUp,
  Zap
} from 'lucide-react';
import { api, type BrokerStatus } from '@/lib/api';
import { Button } from './ui/button';

function fmtPrice(v: unknown): string {
  const n = Number(v);
  if (!Number.isFinite(n)) return '—';
  return `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function fmtInr(v: unknown): string {
  const n = Number(v);
  if (!Number.isFinite(n)) return '—';
  const sign = n > 0 ? '+' : n < 0 ? '-' : '';
  return `${sign}₹${Math.abs(n).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function timeIst(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('en-IN', {
    timeZone: 'Asia/Kolkata',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export default function ZerodhaPage() {
  const [broker, setBroker] = useState<BrokerStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [copied, setCopied] = useState(false);
  const [kiteBusy, setKiteBusy] = useState(false);

  // Form states for API Screen
  const [kiteApiKey, setKiteApiKey] = useState('');
  const [kiteApiSecret, setKiteApiSecret] = useState('');
  const [kiteClientId, setKiteClientId] = useState('');
  const [showSecret, setShowSecret] = useState(false);
  const [showEditCredentials, setShowEditCredentials] = useState(false);

  // Connected state tabs & data
  const [operationalTab, setOperationalTab] = useState<'positions' | 'orders' | 'holdings'>('positions');
  const [fundsData, setFundsData] = useState<any>(null);
  const [positionsData, setPositionsData] = useState<any>(null);
  const [ordersData, setOrdersData] = useState<any[]>([]);
  const [holdingsData, setHoldingsData] = useState<any[]>([]);
  const [resourceLoading, setResourceLoading] = useState(false);
  const [showConfigAccordion, setShowConfigAccordion] = useState(false);

  // Instant Direct Order States
  const [orderExchange, setOrderExchange] = useState<'MCX' | 'NSE' | 'NFO' | 'BSE' | 'BFO' | 'CDS'>('MCX');
  const [orderSymbol, setOrderSymbol] = useState('');
  const [orderSide, setOrderSide] = useState<'BUY' | 'SELL'>('BUY');
  const [orderQty, setOrderQty] = useState('1');
  const [orderProduct, setOrderProduct] = useState<'NRML' | 'MIS' | 'CNC'>('NRML');
  const [orderType, setOrderType] = useState<'MARKET' | 'LIMIT'>('MARKET');
  const [orderPrice, setOrderPrice] = useState('');
  const [confirmLiveOrder, setConfirmLiveOrder] = useState(false);
  const [placingOrder, setPlacingOrder] = useState(false);
  const orderAttempt = useRef<{ payload: string; key: string } | null>(null);
  const orderRequestInFlight = useRef(false);
  const [orderSuccessMsg, setOrderSuccessMsg] = useState('');
  const [orderErrorMsg, setOrderErrorMsg] = useState('');

  const fetchBrokerStatus = useCallback(async () => {
    try {
      const data = await api<BrokerStatus>('/broker');
      setBroker(data);
      if (data?.expected_user && !kiteClientId) {
        setKiteClientId(data.expected_user);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to fetch Zerodha status');
    } finally {
      setLoading(false);
    }
  }, [kiteClientId]);

  const fetchConnectedResources = useCallback(async () => {
    if (broker?.status !== 'connected') return;
    setResourceLoading(true);
    try {
      const [fundsRes, posRes, ordRes, holdRes] = await Promise.allSettled([
        api('/broker/funds'),
        api('/broker/positions'),
        api('/broker/orders'),
        api('/broker/holdings'),
      ]);
      if (fundsRes.status === 'fulfilled') setFundsData(fundsRes.value);
      if (posRes.status === 'fulfilled') setPositionsData(posRes.value);
      if (ordRes.status === 'fulfilled' && Array.isArray(ordRes.value)) setOrdersData(ordRes.value);
      if (holdRes.status === 'fulfilled' && Array.isArray(holdRes.value)) setHoldingsData(holdRes.value);
    } catch {
      // Non-critical background refresh
    } finally {
      setResourceLoading(false);
    }
  }, [broker?.status]);

  useEffect(() => {
    fetchBrokerStatus();
    const interval = setInterval(fetchBrokerStatus, 15000);
    return () => clearInterval(interval);
  }, [fetchBrokerStatus]);

  useEffect(() => {
    if (broker?.status === 'connected') {
      fetchConnectedResources();
    }
  }, [broker?.status, fetchConnectedResources]);

  // Copy redirect URL
  const handleCopyRedirect = () => {
    const url =
      broker?.redirect_url ||
      (typeof window !== 'undefined' ? `${window.location.origin}/api/broker/callback` : '');
    if (!url) return;
    navigator.clipboard.writeText(url).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    });
  };

  // Direct 1-Click Connect (when credentials already configured)
  const handleDirectConnect = async () => {
    setKiteBusy(true);
    setError('');
    setMessage('');
    try {
      const res = await api<{ url?: string; login_url?: string }>('/broker/connect', { method: 'POST' });
      const targetUrl = res?.url || res?.login_url;
      if (targetUrl) {
        window.location.href = targetUrl;
      } else {
        throw new Error('No login redirect URL returned by broker service');
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to initiate Zerodha login');
      setKiteBusy(false);
    }
  };

  // Save Credentials & Immediately Connect with Zerodha
  const handleSaveAndConnect = async (e: React.FormEvent) => {
    e.preventDefault();
    setKiteBusy(true);
    setError('');
    setMessage('');

    const key = kiteApiKey.trim();
    const secret = kiteApiSecret.trim();
    const client = (kiteClientId.trim() || broker?.expected_user || '').toUpperCase();

    // If already configured and user did not provide new keys, proceed with 1-click connect
    if (broker?.configured && !key && !secret) {
      return handleDirectConnect();
    }

    // Validation
    if (!key && !broker?.configured) {
      setError('Please enter your Kite Connect API Key.');
      setKiteBusy(false);
      return;
    }
    if (!secret && !broker?.configured) {
      setError('Please enter your Kite Connect API Secret.');
      setKiteBusy(false);
      return;
    }
    if (!client) {
      setError('Please enter your Zerodha Client ID (e.g. AB1234).');
      setKiteBusy(false);
      return;
    }

    try {
      // Save new credentials if provided
      if (key || secret) {
        await api('/broker/config', {
          method: 'POST',
          body: JSON.stringify({
            api_key: key || broker?.api_key_masked || '',
            api_secret: secret,
            expected_user: client,
          }),
        });
        setMessage('Credentials encrypted & saved! Redirecting to Zerodha login…');
      }

      // Launch Zerodha Kite OAuth login
      const res = await api<{ url?: string; login_url?: string }>('/broker/connect', { method: 'POST' });
      const targetUrl = res?.url || res?.login_url;
      if (targetUrl) {
        window.location.href = targetUrl;
      } else {
        throw new Error('No login URL returned by broker service');
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to save & connect to Zerodha');
      setKiteBusy(false);
    }
  };

  // Save Credentials Only (without immediately opening login)
  const handleSaveOnly = async (e: React.FormEvent) => {
    e.preventDefault();
    setKiteBusy(true);
    setError('');
    setMessage('');

    const key = kiteApiKey.trim();
    const secret = kiteApiSecret.trim();
    const client = (kiteClientId.trim() || broker?.expected_user || '').toUpperCase();

    if (!key && !broker?.configured) {
      setError('Please enter your Kite Connect API Key.');
      setKiteBusy(false);
      return;
    }
    if (!secret && !broker?.configured) {
      setError('Please enter your Kite Connect API Secret.');
      setKiteBusy(false);
      return;
    }
    if (!client) {
      setError('Please enter your Zerodha Client ID (e.g. AB1234).');
      setKiteBusy(false);
      return;
    }

    if (!key) {
      setError('Please enter your Kite Connect API Key when updating credentials.');
      setKiteBusy(false);
      return;
    }

    try {
      await api('/broker/config', {
        method: 'POST',
        body: JSON.stringify({
          api_key: key,
          api_secret: secret,
          expected_user: client,
        }),
      });
      setKiteApiSecret('');
      setShowEditCredentials(false);
      setMessage('Zerodha Kite credentials encrypted and saved securely! You can now connect in 1 click.');
      await fetchBrokerStatus();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to save Kite credentials');
    } finally {
      setKiteBusy(false);
    }
  };

  // Disconnect Zerodha (safely revert to Paper Mode)
  const handleDisconnect = async () => {
    if (!confirm('Are you sure you want to disconnect Zerodha? Live auto-trading will safely fall back to simulated Paper Mode.')) return;
    setKiteBusy(true);
    setError('');
    setMessage('');
    try {
      await api('/broker/disconnect', { method: 'POST' });
      setFundsData(null);
      setPositionsData(null);
      setOrdersData([]);
      setHoldingsData([]);
      setMessage('Zerodha disconnected. System restored safely to Paper Mode.');
      await fetchBrokerStatus();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to disconnect Zerodha');
    } finally {
      setKiteBusy(false);
    }
  };

  const handleQuickSquareOff = (position: any) => {
    const qty = Math.abs(Number(position.quantity || 1));
    const isLong = Number(position.quantity) > 0;
    setOrderExchange(position.exchange || 'MCX');
    setOrderSymbol(position.tradingsymbol || '');
    setOrderSide(isLong ? 'SELL' : 'BUY');
    setOrderQty(String(qty));
    setOrderProduct(position.product || 'NRML');
    setOrderType('MARKET');
    setOrderPrice('');
    setConfirmLiveOrder(false);
    setOrderErrorMsg('');
    setOrderSuccessMsg('');
    const formEl = document.getElementById('zerodha-direct-order-form');
    if (formEl) formEl.scrollIntoView({ behavior: 'smooth' });
  };

  const handlePlaceDirectOrder = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!confirmLiveOrder) {
      setOrderErrorMsg('Please check the confirmation box to authorize live order execution.');
      return;
    }
    const cleanSym = orderSymbol.trim().toUpperCase();
    if (!cleanSym) {
      setOrderErrorMsg('Please enter a trading symbol.');
      return;
    }
    const qty = parseInt(orderQty, 10);
    if (isNaN(qty) || qty <= 0) {
      setOrderErrorMsg('Please enter a valid positive quantity.');
      return;
    }
    if (orderRequestInFlight.current) return;
    orderRequestInFlight.current = true;
    setPlacingOrder(true);
    setOrderErrorMsg('');
    setOrderSuccessMsg('');
    try {
      const payload = JSON.stringify({
          exchange: orderExchange,
          tradingsymbol: cleanSym,
          transaction_type: orderSide,
          quantity: qty,
          product: orderProduct,
          order_type: orderType,
          price: orderType === 'LIMIT' && orderPrice ? orderPrice.trim() : null,
          confirm_live: true,
        });
      if (orderAttempt.current && orderAttempt.current.payload !== payload) {
        throw new Error('The prior order outcome is unresolved. Check its broker status before changing this request.');
      }
      orderAttempt.current ??= { payload, key: crypto.randomUUID() };
      const res = await api<{ success: boolean; order_id: string; message: string }>('/broker/order', {
        method: 'POST',
        headers: { 'Idempotency-Key': orderAttempt.current.key },
        body: payload,
      });
      orderAttempt.current = null;
      setOrderSuccessMsg(res.message || `Order #${res.order_id} placed successfully!`);
      setConfirmLiveOrder(false);
      void fetchConnectedResources();
    } catch (err) {
      setOrderErrorMsg(err instanceof Error ? err.message : 'Failed to place live order on Zerodha');
    } finally {
      orderRequestInFlight.current = false;
      setPlacingOrder(false);
    }
  };

  const isConnected = broker?.status === 'connected';
  const redirectUrl = broker?.redirect_url || 'https://web-production-dd552f1c.up.railway.app/api/broker/callback';

  // Extract net positions & compute total P&L matching Zerodha Kite portfolio
  const netPositions = (Array.isArray(positionsData?.net) && positionsData.net.length > 0
    ? positionsData.net
    : Array.isArray(positionsData?.day)
    ? positionsData.day
    : []) as any[];

  const totalPositionsPnl = netPositions.reduce((acc: number, p: any) => {
    const pnlVal = Number(p.pnl ?? p.m2m ?? 0);
    return acc + (Number.isFinite(pnlVal) ? pnlVal : 0);
  }, 0);

  const displayedPnl = netPositions.length > 0
    ? totalPositionsPnl
    : Number(fundsData?.equity?.utilised?.m2m_unrealised ?? fundsData?.equity?.utilised?.pnl ?? 0);

  return (
    <div className="mm-page-stack zerodha-dedicated-suite">
      {/* Dedicated Zerodha Header Hero Banner */}
      <div className="mm-overview-hero zerodha-hero-card">
        <div className="mm-hero-copy">
          <span className="mm-eyebrow">OFFICIAL BROKER INTEGRATION · ZERODHA KITE CONNECT</span>
          <h2>Zerodha Integration Gateway</h2>
          <p>
            Connect your Zerodha Kite Connect developer credentials for direct DMA routing, real-time tick streaming, and automated execution.
          </p>
        </div>

        <div className="zerodha-hero-actions">
          <div className="mm-status-pill-head">
            <span className={`mm-status-dot ${isConnected ? 'live' : 'paper'}`} />
            <span>
              {isConnected
                ? `KITE CONNECTED · ${broker?.account || 'ACTIVE'}`
                : 'PAPER TEST MODE · NOT CONNECTED'}
            </span>
          </div>

          <div className="zerodha-action-btns">
            {isConnected ? (
              <Button
                type="button"
                variant="danger"
                disabled={kiteBusy}
                onClick={handleDisconnect}
                className="mm-hero-btn mm-hero-btn-outline"
              >
                <Unlink size={15} /> Disconnect Zerodha
              </Button>
            ) : broker?.configured ? (
              <button
                type="button"
                disabled={kiteBusy}
                onClick={handleDirectConnect}
                className="zerodha-hero-connect-btn"
              >
                <ArrowUpRight size={15} /> Connect with Zerodha
              </button>
            ) : null}

            <button
              type="button"
              className="mm-refresh-btn-refined"
              onClick={() => {
                fetchBrokerStatus();
                if (isConnected) fetchConnectedResources();
              }}
              title="Refresh broker status"
              aria-label="Refresh broker status"
            >
              <RefreshCw size={15} className={loading || resourceLoading ? 'spinning' : ''} />
            </button>
          </div>
        </div>
      </div>

      {message && (
        <div className="notice" role="status">
          <CheckCircle2 size={16} /> <span>{message}</span>
        </div>
      )}
      {error && (
        <div className="error" role="alert">
          <AlertTriangle size={16} /> <span>{error}</span>
        </div>
      )}

      {/* =========================================================================
          STATE 1: CONNECTED VIEW (The Necessary Things Only)
          ========================================================================= */}
      {isConnected ? (
        <div className="zerodha-connected-view">
          {/* Active Session Overview Card */}
          <div className="zerodha-connected-card">
            <div className="zerodha-connected-info">
              <span className="zerodha-connected-badge">
                <CheckCircle2 size={14} /> LIVE DMA EXECUTION ACTIVE
              </span>
              <h3 className="zerodha-connected-title">
                Connected Account: {broker?.account}
              </h3>
              <div className="zerodha-connected-meta">
                <span>
                  <Clock size={13} /> Session Reset: {broker?.expires ? timeIst(broker.expires) : 'Daily 06:00 AM IST (SEBI)'}
                </span>
                <span>
                  <KeyRound size={13} /> Masked Key: {broker?.api_key_masked || 'Active'}
                </span>
                <span>
                  <TrendingUp size={13} /> Total P&amp;L:{' '}
                  <strong className={displayedPnl >= 0 ? 'mm-profit-text' : 'mm-loss-text'} style={{ marginLeft: 4 }}>
                    {fmtInr(displayedPnl)}
                  </strong>
                </span>
                <span>
                  <ShieldCheck size={13} /> Direct Zerodha Kite DMA
                </span>
              </div>
            </div>

            <Button
              type="button"
              variant="outline"
              disabled={kiteBusy}
              onClick={handleDisconnect}
              className="mm-hero-btn mm-hero-btn-outline"
            >
              <Unlink size={14} /> Disconnect
            </Button>
          </div>

          {/* Live Trading Funds & Margin */}
          <section className="mm-card" style={{ marginBottom: 20 }}>
            <div className="mm-card-head">
              <div className="mm-card-head-titles">
                <span className="mm-eyebrow">ZERODHA ACCOUNT BALANCE</span>
                <h3>Trading Margins &amp; Funds</h3>
              </div>
              <button
                type="button"
                className="mm-refresh-btn-refined"
                onClick={fetchConnectedResources}
                disabled={resourceLoading}
                title="Refresh funds"
                aria-label="Refresh funds"
              >
                <RefreshCw size={14} className={resourceLoading ? 'spinning' : ''} />
              </button>
            </div>

            {resourceLoading && !fundsData ? (
              <p className="loading">Fetching live funds from Zerodha Kite…</p>
            ) : fundsData ? (
              <div className="zerodha-funds-grid">
                <div className="funds-stat-box highlight">
                  <span>Available Cash Margin</span>
                  <strong>{fmtPrice(fundsData.equity?.net || fundsData.net || 0)}</strong>
                  <small>Free cash ready for new orders</small>
                </div>
                <div className={`funds-stat-box ${displayedPnl >= 0 ? 'profit-highlight' : 'loss-highlight'}`}>
                  <span>Total P&amp;L</span>
                  <strong className={displayedPnl >= 0 ? 'mm-profit-text' : 'mm-loss-text'}>
                    {fmtInr(displayedPnl)}
                  </strong>
                  <small>
                    {netPositions.length > 0
                      ? `${netPositions.length} active position${netPositions.length === 1 ? '' : 's'} (MTM)`
                      : 'Live open positions MTM'}
                  </small>
                </div>
                <div className="funds-stat-box">
                  <span>Used Margin</span>
                  <strong>{fmtPrice(fundsData.equity?.utilised?.debits || fundsData.utilised?.debits || 0)}</strong>
                  <small>Margin debited in open intraday/F&amp;O trades</small>
                </div>
                <div className="funds-stat-box">
                  <span>Collateral Value</span>
                  <strong>{fmtPrice(fundsData.equity?.collateral || fundsData.collateral || 0)}</strong>
                  <small>Margin from pledged demat stocks</small>
                </div>
                <div className="funds-stat-box">
                  <span>Total Available Buying Power</span>
                  <strong>{fmtPrice(fundsData.equity?.available?.cash || fundsData.available?.cash || 0)}</strong>
                  <small>Combined equity &amp; derivative buying power</small>
                </div>
              </div>
            ) : (
              <div className="zerodha-funds-grid">
                <div className="funds-stat-box highlight">
                  <span>Available Margin</span>
                  <strong>Active on Kite</strong>
                  <small>Real orders will route directly to broker</small>
                </div>
                <div className={`funds-stat-box ${displayedPnl >= 0 ? 'profit-highlight' : 'loss-highlight'}`}>
                  <span>Total P&amp;L</span>
                  <strong className={displayedPnl >= 0 ? 'mm-profit-text' : 'mm-loss-text'}>
                    {fmtInr(displayedPnl)}
                  </strong>
                  <small>Live open positions MTM</small>
                </div>
              </div>
            )}
          </section>

          {/* Operational View: Positions vs Orders */}
          <section className="mm-card" style={{ marginBottom: 20 }}>
            <div className="mm-card-head">
              <div className="mm-card-head-titles">
                <span className="mm-eyebrow">LIVE BROKER ACTIVITY</span>
                <h3>Zerodha Operational Book</h3>
              </div>
              <div className="zerodha-tab-switcher">
                <button
                  type="button"
                  className={`zerodha-tab-btn ${operationalTab === 'positions' ? 'active' : ''}`}
                  onClick={() => setOperationalTab('positions')}
                >
                  <Layers size={14} /> Open Positions
                </button>
                <button
                  type="button"
                  className={`zerodha-tab-btn ${operationalTab === 'orders' ? 'active' : ''}`}
                  onClick={() => setOperationalTab('orders')}
                >
                  <Activity size={14} /> Today's Orders
                </button>
                <button
                  type="button"
                  className={`zerodha-tab-btn ${operationalTab === 'holdings' ? 'active' : ''}`}
                  onClick={() => setOperationalTab('holdings')}
                >
                  <Wallet size={14} /> Holdings ({holdingsData.length})
                </button>
              </div>
            </div>

            {operationalTab === 'positions' ? (
              positionsData && (positionsData.net?.length > 0 || positionsData.day?.length > 0) ? (
                <>
                  <div className="zerodha-positions-pnl-banner">
                    <div className="zerodha-pnl-banner-head">
                      <span>Total P&amp;L</span>
                      <strong className={totalPositionsPnl >= 0 ? 'mm-profit-text' : 'mm-loss-text'}>
                        {fmtInr(totalPositionsPnl)}
                      </strong>
                    </div>
                    <span className="zerodha-pnl-banner-sub">
                      Across {netPositions.length} active Zerodha Kite position{netPositions.length === 1 ? '' : 's'}
                    </span>
                  </div>

                  <div className="mm-table-wrap">
                    <table className="mm-table">
                    <thead>
                      <tr>
                        <th>Symbol</th>
                        <th>Product</th>
                        <th>Qty</th>
                        <th>Avg Price</th>
                        <th>LTP</th>
                        <th>Total P&amp;L</th>
                        <th>Action</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(positionsData.net || positionsData.day || []).map((p: any, idx: number) => {
                        const totalPnl = Number(p.pnl ?? p.unrealised ?? p.m2m ?? 0);
                        const dayMtm = Number(p.m2m ?? 0);
                        return (
                          <tr key={idx}>
                            <td><strong>{p.tradingsymbol}</strong> <small>({p.exchange})</small></td>
                            <td><span className="mm-mode-tag" style={{ background: 'rgba(56, 189, 248, 0.1)', color: '#38bdf8', borderColor: 'rgba(56, 189, 248, 0.3)', padding: '2px 7px', fontSize: '11px', borderRadius: '4px' }}>{p.product}</span></td>
                            <td>{p.quantity}</td>
                            <td>{fmtPrice(p.average_price)}</td>
                            <td>{fmtPrice(p.last_price)}</td>
                            <td>
                              <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 2 }}>
                                <span className={`mm-outcome ${totalPnl >= 0 ? 'profit' : 'loss'}`}>
                                  {fmtInr(totalPnl)}
                                </span>
                                {p.m2m !== undefined && p.m2m !== null && Math.abs(Number(p.m2m) - totalPnl) > 0.01 && (
                                  <small style={{ fontSize: '10px', color: dayMtm >= 0 ? '#34d399' : '#f87171', opacity: 0.9, fontWeight: 500 }}>
                                    Day: {fmtInr(dayMtm)}
                                  </small>
                                )}
                              </div>
                            </td>
                            <td>
                              <button
                                type="button"
                                className="zerodha-quick-exit-btn"
                                onClick={() => handleQuickSquareOff(p)}
                                title="Pre-fill instant square-off order in console below"
                              >
                                <Zap size={11} /> Square Off
                              </button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </>
            ) : (
                <p className="empty">No active open positions on Zerodha right now.</p>
              )
            ) : operationalTab === 'orders' ? (
              ordersData && ordersData.length > 0 ? (
                <div className="mm-table-wrap">
                  <table className="mm-table">
                    <thead>
                      <tr>
                        <th>Time</th>
                        <th>Order ID</th>
                        <th>Symbol</th>
                        <th>Type</th>
                        <th>Side</th>
                        <th>Qty</th>
                        <th>Price</th>
                        <th>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {ordersData.map((o: any, idx: number) => (
                        <tr key={idx}>
                          <td>{timeIst(o.order_timestamp)}</td>
                          <td><code style={{ fontSize: '0.8rem' }}>{o.order_id}</code></td>
                          <td><strong>{o.tradingsymbol}</strong></td>
                          <td><span className="mm-mode-tag paper">{o.order_type}</span></td>
                          <td><span className={`badge ${o.transaction_type === 'BUY' ? 'buy' : 'sell'}`}>{o.transaction_type}</span></td>
                          <td>{o.filled_quantity} / {o.quantity}</td>
                          <td>{fmtPrice(o.average_price || o.price)}</td>
                          <td>
                            <span className={`mm-state-pill ${o.status === 'COMPLETE' ? 'filled' : o.status === 'REJECTED' ? 'rejected' : 'running'}`}>
                              {o.status}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="empty">No broker orders placed through Zerodha today.</p>
              )
            ) : holdingsData && holdingsData.length > 0 ? (
              <div className="mm-table-wrap">
                <table className="mm-table">
                  <thead>
                    <tr>
                      <th>Symbol</th>
                      <th>Qty</th>
                      <th>Avg Price</th>
                      <th>LTP</th>
                      <th>Day Change</th>
                      <th>Total P&amp;L</th>
                    </tr>
                  </thead>
                  <tbody>
                    {holdingsData.map((h: any, idx: number) => {
                      const qty = Number(h.quantity ?? 0) + Number(h.t1_quantity ?? 0);
                      const pnl = Number(h.pnl ?? 0);
                      const dayPct = Number(h.day_change_percentage ?? 0);
                      return (
                        <tr key={idx}>
                          <td><strong>{h.tradingsymbol}</strong> <small>({h.exchange || 'NSE'})</small></td>
                          <td>{qty}</td>
                          <td>{fmtPrice(h.average_price)}</td>
                          <td>{fmtPrice(h.last_price)}</td>
                          <td>
                            <span className={`mm-outcome ${dayPct >= 0 ? 'profit' : 'loss'}`}>
                              {dayPct >= 0 ? '+' : ''}{dayPct.toFixed(2)}%
                            </span>
                          </td>
                          <td>
                            <span className={`mm-outcome ${pnl >= 0 ? 'profit' : 'loss'}`}>
                              {fmtInr(pnl)}
                            </span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="empty">No equity holdings found in Zerodha Demat account.</p>
            )}
          </section>

          {/* Instant Direct Order Execution Console */}
          <section className="zerodha-order-card" id="zerodha-direct-order-form">
            <div className="zerodha-order-card-head">
              <div className="mm-card-head-titles">
                <span className="mm-eyebrow" style={{ color: '#38bdf8' }}>DIRECT DMA ORDER ROUTING</span>
                <h3 style={{ margin: 0, fontSize: 16, color: '#f8fafc' }}>Instant Live Order Execution</h3>
              </div>
              <span className="mm-mode-tag live" style={{ padding: '4px 8px', fontSize: 11 }}>
                REAL MONEY · ZERODHA KITE
              </span>
            </div>

            {orderSuccessMsg && (
              <div className="notice" role="status" style={{ marginBottom: 16 }}>
                <CheckCircle2 size={16} />
                <span>{orderSuccessMsg}</span>
              </div>
            )}
            {orderErrorMsg && (
              <div className="error" role="alert" style={{ marginBottom: 16 }}>
                <AlertTriangle size={16} />
                <span>{orderErrorMsg}</span>
              </div>
            )}

            <form onSubmit={handlePlaceDirectOrder}>
              <div className="zerodha-order-grid">
                {/* 1. Side BUY / SELL */}
                <div className="zerodha-order-field">
                  <span className="zerodha-order-label">Order Side</span>
                  <div className="zerodha-order-toggle-group">
                    <button
                      type="button"
                      className={`zerodha-order-toggle-btn ${orderSide === 'BUY' ? 'active-buy' : ''}`}
                      onClick={() => setOrderSide('BUY')}
                    >
                      BUY
                    </button>
                    <button
                      type="button"
                      className={`zerodha-order-toggle-btn ${orderSide === 'SELL' ? 'active-sell' : ''}`}
                      onClick={() => setOrderSide('SELL')}
                    >
                      SELL
                    </button>
                  </div>
                </div>

                {/* 2. Exchange */}
                <div className="zerodha-order-field">
                  <span className="zerodha-order-label">Exchange</span>
                  <select
                    className="zerodha-order-input"
                    value={orderExchange}
                    onChange={(e: any) => setOrderExchange(e.target.value)}
                  >
                    <option value="MCX">MCX (Commodities)</option>
                    <option value="NSE">NSE (Equities)</option>
                    <option value="NFO">NFO (Derivatives)</option>
                    <option value="BSE">BSE (Equities)</option>
                    <option value="BFO">BFO (Sensex F&amp;O)</option>
                    <option value="CDS">CDS (Currency)</option>
                  </select>
                </div>

                {/* 3. Trading Symbol */}
                <div className="zerodha-order-field">
                  <span className="zerodha-order-label">Trading Symbol</span>
                  <input
                    type="text"
                    className="zerodha-order-input"
                    placeholder="e.g. CRUDEOILM26DEC8200PE"
                    value={orderSymbol}
                    onChange={e => setOrderSymbol(e.target.value.toUpperCase())}
                    required
                  />
                </div>

                {/* 4. Quantity */}
                <div className="zerodha-order-field">
                  <span className="zerodha-order-label">Quantity</span>
                  <input
                    type="number"
                    min="1"
                    className="zerodha-order-input"
                    value={orderQty}
                    onChange={e => setOrderQty(e.target.value)}
                    required
                  />
                </div>

                {/* 5. Product */}
                <div className="zerodha-order-field">
                  <span className="zerodha-order-label">Product</span>
                  <div className="zerodha-order-toggle-group">
                    <button
                      type="button"
                      className={`zerodha-order-toggle-btn ${orderProduct === 'NRML' ? 'active-neutral' : ''}`}
                      onClick={() => setOrderProduct('NRML')}
                    >
                      NRML (Carry)
                    </button>
                    <button
                      type="button"
                      className={`zerodha-order-toggle-btn ${orderProduct === 'MIS' ? 'active-neutral' : ''}`}
                      onClick={() => setOrderProduct('MIS')}
                    >
                      MIS (Intra)
                    </button>
                    <button
                      type="button"
                      className={`zerodha-order-toggle-btn ${orderProduct === 'CNC' ? 'active-neutral' : ''}`}
                      onClick={() => setOrderProduct('CNC')}
                    >
                      CNC (Delivery)
                    </button>
                  </div>
                </div>

                {/* 6. Order Type */}
                <div className="zerodha-order-field">
                  <span className="zerodha-order-label">Order Type</span>
                  <div className="zerodha-order-toggle-group">
                    <button
                      type="button"
                      className={`zerodha-order-toggle-btn ${orderType === 'MARKET' ? 'active-neutral' : ''}`}
                      onClick={() => setOrderType('MARKET')}
                    >
                      MARKET
                    </button>
                    <button
                      type="button"
                      className={`zerodha-order-toggle-btn ${orderType === 'LIMIT' ? 'active-neutral' : ''}`}
                      onClick={() => setOrderType('LIMIT')}
                    >
                      LIMIT
                    </button>
                  </div>
                </div>

                {/* 7. Limit Price (if LIMIT) */}
                {orderType === 'LIMIT' && (
                  <div className="zerodha-order-field">
                    <span className="zerodha-order-label">Limit Price (₹)</span>
                    <input
                      type="text"
                      className="zerodha-order-input"
                      placeholder="e.g. 565.00"
                      value={orderPrice}
                      onChange={e => setOrderPrice(e.target.value)}
                      required={orderType === 'LIMIT'}
                    />
                  </div>
                )}
              </div>

              {/* Confirmation Checkbox */}
              <label className="zerodha-order-confirm-row" style={{ cursor: 'pointer' }}>
                <input
                  type="checkbox"
                  checked={confirmLiveOrder}
                  onChange={e => setConfirmLiveOrder(e.target.checked)}
                  style={{ accentColor: '#10b981', width: 16, height: 16 }}
                />
                <span>
                  <strong>Live Execution Confirmation:</strong> I confirm this is a <strong>REAL MONEY</strong> order to be placed immediately on my connected Zerodha account ({broker?.account || 'Kite'}). Validity is set to DAY.
                </span>
              </label>

              {/* Submit Button */}
              <button
                type="submit"
                disabled={placingOrder || !confirmLiveOrder}
                className={`zerodha-order-submit-btn ${orderSide === 'BUY' ? 'buy' : 'sell'}`}
              >
                {placingOrder ? (
                  <>
                    <RefreshCw size={16} className="spinning" />
                    Placing Order on Zerodha Kite...
                  </>
                ) : (
                  <>
                    <Zap size={16} />
                    Place Live {orderSide} Order ({orderQty} × {orderSymbol || 'SYMBOL'})
                  </>
                )}
              </button>
            </form>
          </section>

          {/* Collapsible API Configuration Accordion */}
          <section className="mm-card">
            <div className="mm-card-head">
              <button
                type="button"
                className="zerodha-accordion-btn"
                onClick={() => setShowConfigAccordion(!showConfigAccordion)}
              >
                <div className="mm-card-head-titles">
                  <span className="mm-eyebrow">DEVELOPER CREDENTIALS</span>
                  <h3>Kite Connect App Configuration</h3>
                </div>
                <div style={{ color: '#38bdf8', display: 'flex', alignItems: 'center', gap: 6, fontSize: 13 }}>
                  <span>{showConfigAccordion ? 'Hide Configuration' : 'View / Edit Configuration'}</span>
                  {showConfigAccordion ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
                </div>
              </button>
            </div>

            {showConfigAccordion && (
              <div style={{ marginTop: 16 }}>
                <div className="zerodha-redirect-card" style={{ marginBottom: 16 }}>
                  <div className="zerodha-redirect-header">
                    <span>Redirect Callback URL</span>
                    <button
                      type="button"
                      className={`zerodha-copy-btn ${copied ? 'copied' : ''}`}
                      onClick={handleCopyRedirect}
                    >
                      {copied ? <Check size={12} /> : <Copy size={12} />}
                      {copied ? 'Copied URL!' : 'Copy URL'}
                    </button>
                  </div>
                  <div className="zerodha-redirect-url-row">
                    <code>{redirectUrl}</code>
                  </div>
                </div>

                <form className="zerodha-form-col" onSubmit={handleSaveOnly}>
                  <div className="zerodha-field">
                    <div className="zerodha-field-head">
                      <span className="zerodha-field-label">Kite Connect API Key</span>
                    </div>
                    <div className="zerodha-input-wrap">
                      <input
                        type="text"
                        placeholder={broker?.api_key_masked || "e.g. 7q8z9x0y1a2b3c4d"}
                        value={kiteApiKey}
                        onChange={e => setKiteApiKey(e.target.value)}
                      />
                    </div>
                  </div>

                  <div className="zerodha-field">
                    <div className="zerodha-field-head">
                      <span className="zerodha-field-label">Kite Connect API Secret</span>
                      <button
                        type="button"
                        className="zerodha-toggle-secret-btn"
                        onClick={() => setShowSecret(!showSecret)}
                      >
                        {showSecret ? <EyeOff size={13} /> : <Eye size={13} />}
                        {showSecret ? 'Hide' : 'Show'}
                      </button>
                    </div>
                    <div className="zerodha-input-wrap">
                      <input
                        type={showSecret ? 'text' : 'password'}
                        placeholder="•••••••••••••••••••••••••••••••• (Leave blank to keep existing)"
                        value={kiteApiSecret}
                        onChange={e => setKiteApiSecret(e.target.value)}
                      />
                    </div>
                  </div>

                  <div className="zerodha-field">
                    <div className="zerodha-field-head">
                      <span className="zerodha-field-label">Expected Zerodha Client ID</span>
                    </div>
                    <div className="zerodha-input-wrap">
                      <input
                        type="text"
                        placeholder="e.g. AB1234"
                        value={kiteClientId}
                        onChange={e => setKiteClientId(e.target.value)}
                      />
                    </div>
                  </div>

                  <div className="zerodha-actions-row">
                    <button
                      type="submit"
                      disabled={kiteBusy}
                      className="zerodha-save-btn-secondary"
                    >
                      {kiteBusy ? 'Saving…' : 'Update Credentials'}
                    </button>
                  </div>
                </form>
              </div>
            )}
          </section>
        </div>
      ) : (
        /* =========================================================================
           STATE 2: DISCONNECTED VIEW (Clean API Screen & Connect Front & Center!)
           ========================================================================= */
        <div className="zerodha-disconnected-view">
          {/* Main API Entry & Connect Card */}
          <section className="mm-card">
            <div className="mm-card-head">
              <div className="mm-card-head-titles">
                <span className="mm-eyebrow">API CREDENTIALS &amp; INSTANT CONNECT</span>
                <h3>Connect Zerodha Kite Connect API</h3>
              </div>
            </div>

            {broker?.configured ? (
              <div className="zerodha-saved-connect-card">
                <div className="zerodha-saved-head">
                  <div className="zerodha-saved-badge">
                    <ShieldCheck size={14} /> CREDENTIALS SAVED &amp; ENCRYPTED IN DATABASE
                  </div>
                  <h3>Daily 1-Click Zerodha Authorization</h3>
                  <p>
                    Your Kite Connect developer credentials are saved and encrypted with AES-256 in your database. Per SEBI Indian regulations, broker trading sessions expire daily at 06:00 AM IST. <strong>You do not need to re-enter your API keys</strong>—simply click below each morning to authorize live DMA routing for the day.
                  </p>
                </div>

                <div className="zerodha-saved-creds-grid">
                  <div className="zerodha-saved-cred-item">
                    <span className="zerodha-saved-cred-label">Zerodha Client ID</span>
                    <strong className="zerodha-saved-cred-value">{broker.expected_user || 'Configured'}</strong>
                    <span className="zerodha-saved-cred-sub">Authorized User ID</span>
                  </div>
                  <div className="zerodha-saved-cred-item">
                    <span className="zerodha-saved-cred-label">API Key</span>
                    <strong className="zerodha-saved-cred-value">{broker.api_key_masked || 'Configured'}</strong>
                    <span className="zerodha-saved-cred-sub">Kite Developer Key</span>
                  </div>
                  <div className="zerodha-saved-cred-item">
                    <span className="zerodha-saved-cred-label">API Secret</span>
                    <strong className="zerodha-saved-cred-value">••••••••••••</strong>
                    <span className="zerodha-saved-cred-sub" style={{ color: '#38bdf8' }}>Encrypted in Database</span>
                  </div>
                  <div className="zerodha-saved-cred-item">
                    <span className="zerodha-saved-cred-label">Storage Security</span>
                    <strong className="zerodha-saved-cred-value">AES-256 (Fernet)</strong>
                    <span className="zerodha-saved-cred-sub" style={{ color: '#34d399' }}>Server Key Active</span>
                  </div>
                </div>

                <div className="zerodha-daily-connect-action">
                  <button
                    type="button"
                    disabled={kiteBusy}
                    onClick={handleDirectConnect}
                    className="zerodha-daily-connect-btn"
                  >
                    <ArrowUpRight size={18} />
                    {kiteBusy ? 'Connecting to Zerodha Kite…' : 'Connect with Zerodha'}
                  </button>
                  <span className="zerodha-daily-connect-hint">
                    Instant 1-Click login: Launches Zerodha Kite without re-typing any API keys or secrets.
                  </span>
                </div>

                <div className="zerodha-edit-toggle-row">
                  <button
                    type="button"
                    onClick={() => setShowEditCredentials(!showEditCredentials)}
                    className="zerodha-edit-toggle-btn"
                  >
                    <KeyRound size={13} />
                    <span>{showEditCredentials ? 'Hide Credential Editor' : 'Update or Change Saved API Credentials'}</span>
                    {showEditCredentials ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                  </button>
                </div>

                {showEditCredentials && (
                  <div className="zerodha-edit-creds-drawer">
                    <div className="zerodha-redirect-card" style={{ marginBottom: 16 }}>
                      <div className="zerodha-redirect-header">
                        <span>Redirect Callback URL</span>
                        <button
                          type="button"
                          className={`zerodha-copy-btn ${copied ? 'copied' : ''}`}
                          onClick={handleCopyRedirect}
                        >
                          {copied ? <Check size={12} /> : <Copy size={12} />}
                          {copied ? 'Copied URL!' : 'Copy URL'}
                        </button>
                      </div>
                      <div className="zerodha-redirect-url-row">
                        <code>{redirectUrl}</code>
                      </div>
                    </div>

                    <form className="zerodha-form-col" onSubmit={handleSaveAndConnect}>
                      <div className="zerodha-field">
                        <div className="zerodha-field-head">
                          <span className="zerodha-field-label">Kite Connect API Key</span>
                        </div>
                        <div className="zerodha-input-wrap">
                          <input
                            type="text"
                            placeholder={broker?.api_key_masked || "e.g. 7q8z9x0y1a2b3c4d"}
                            value={kiteApiKey}
                            onChange={e => setKiteApiKey(e.target.value)}
                          />
                        </div>
                      </div>

                      <div className="zerodha-field">
                        <div className="zerodha-field-head">
                          <span className="zerodha-field-label">Kite Connect API Secret</span>
                          <button
                            type="button"
                            className="zerodha-toggle-secret-btn"
                            onClick={() => setShowSecret(!showSecret)}
                          >
                            {showSecret ? <EyeOff size={13} /> : <Eye size={13} />}
                            {showSecret ? 'Hide' : 'Show'}
                          </button>
                        </div>
                        <div className="zerodha-input-wrap">
                          <input
                            type={showSecret ? 'text' : 'password'}
                            placeholder="•••••••••••••••••••••••••••••••• (Leave blank to keep existing)"
                            value={kiteApiSecret}
                            onChange={e => setKiteApiSecret(e.target.value)}
                          />
                        </div>
                      </div>

                      <div className="zerodha-field">
                        <div className="zerodha-field-head">
                          <span className="zerodha-field-label">Zerodha Client ID (User ID)</span>
                        </div>
                        <div className="zerodha-input-wrap">
                          <input
                            type="text"
                            placeholder={broker?.expected_user || "e.g. AB1234"}
                            value={kiteClientId}
                            onChange={e => setKiteClientId(e.target.value)}
                          />
                        </div>
                      </div>

                      <div className="zerodha-actions-row">
                        <button
                          type="submit"
                          disabled={kiteBusy}
                          className="zerodha-connect-btn-primary"
                        >
                          <ArrowUpRight size={16} />
                          {kiteBusy ? 'Saving…' : 'Save & Reconnect'}
                        </button>
                        <button
                          type="button"
                          disabled={kiteBusy}
                          onClick={handleSaveOnly}
                          className="zerodha-save-btn-secondary"
                        >
                          Save Credentials Only
                        </button>
                        <button
                          type="button"
                          onClick={() => setShowEditCredentials(false)}
                          className="zerodha-save-btn-secondary"
                          style={{ border: 'none', background: 'transparent', color: '#64748b' }}
                        >
                          Cancel
                        </button>
                      </div>
                    </form>
                  </div>
                )}
              </div>
            ) : (
              <>
                <p style={{ color: '#94a3b8', fontSize: '0.88rem', margin: '4px 0 16px 0' }}>
                  Enter your Kite Connect developer credentials from{' '}
                  <a
                    href="https://developers.kite.trade"
                    target="_blank"
                    rel="noreferrer"
                    style={{ color: '#38bdf8', textDecoration: 'underline' }}
                  >
                    developers.kite.trade
                  </a>{' '}
                  to link your Zerodha account for live autonomous trading. Credentials are encrypted and saved permanently in your database so you only need to enter them once.
                </p>

                {/* Full-width Redirect Callback URL Banner */}
                <div className="zerodha-redirect-card">
                  <div className="zerodha-redirect-header">
                    <span>Redirect Callback URL</span>
                    <button
                      type="button"
                      className={`zerodha-copy-btn ${copied ? 'copied' : ''}`}
                      onClick={handleCopyRedirect}
                    >
                      {copied ? <Check size={12} /> : <Copy size={12} />}
                      {copied ? 'Copied URL!' : 'Copy URL'}
                    </button>
                  </div>
                  <div className="zerodha-redirect-url-row">
                    <code>{redirectUrl}</code>
                  </div>
                  <span style={{ fontSize: 11, color: '#64748b' }}>
                    Paste this exact URL into your Kite app settings at developers.kite.trade
                  </span>
                </div>

                <div className="zerodha-connect-grid" style={{ marginTop: 0 }}>
                  {/* Left Column: API Form */}
                  <form className="zerodha-form-col" onSubmit={handleSaveAndConnect}>
                    <div className="zerodha-field">
                      <div className="zerodha-field-head">
                        <span className="zerodha-field-label">Kite Connect API Key *</span>
                      </div>
                      <div className="zerodha-input-wrap">
                        <input
                          type="text"
                          placeholder={broker?.api_key_masked || "e.g. 7q8z9x0y1a2b3c4d"}
                          value={kiteApiKey}
                          onChange={e => setKiteApiKey(e.target.value)}
                          required={!broker?.configured}
                        />
                      </div>
                      <span className="zerodha-field-hint">Found on your Kite Connect developer app details page</span>
                    </div>

                    <div className="zerodha-field">
                      <div className="zerodha-field-head">
                        <span className="zerodha-field-label">Kite Connect API Secret *</span>
                        <button
                          type="button"
                          className="zerodha-toggle-secret-btn"
                          onClick={() => setShowSecret(!showSecret)}
                        >
                          {showSecret ? <EyeOff size={13} /> : <Eye size={13} />}
                          {showSecret ? 'Hide Secret' : 'Show Secret'}
                        </button>
                      </div>
                      <div className="zerodha-input-wrap">
                        <input
                          type={showSecret ? 'text' : 'password'}
                          placeholder={broker?.configured ? "•••••••••••••••••••••••••••••••• (Saved)" : "Paste your 32-character API Secret"}
                          value={kiteApiSecret}
                          onChange={e => setKiteApiSecret(e.target.value)}
                          required={!broker?.configured}
                        />
                      </div>
                      <span className="zerodha-field-hint">Encrypted with server Fernet key before database storage</span>
                    </div>

                    <div className="zerodha-field">
                      <div className="zerodha-field-head">
                        <span className="zerodha-field-label">Zerodha Client ID (User ID) *</span>
                      </div>
                      <div className="zerodha-input-wrap">
                        <input
                          type="text"
                          placeholder="e.g. AB1234"
                          value={kiteClientId}
                          onChange={e => setKiteClientId(e.target.value)}
                          required={!broker?.expected_user}
                        />
                      </div>
                      <span className="zerodha-field-hint">Your 6-character Zerodha account login ID</span>
                    </div>

                    <div className="zerodha-actions-row">
                      <button
                        type="submit"
                        disabled={kiteBusy}
                        className="zerodha-connect-btn-primary"
                      >
                        <ArrowUpRight size={16} />
                        {kiteBusy ? 'Connecting…' : 'Save & Connect with Zerodha'}
                      </button>

                      <button
                        type="button"
                        disabled={kiteBusy}
                        onClick={handleSaveOnly}
                        className="zerodha-save-btn-secondary"
                      >
                        Save Credentials Only
                      </button>
                    </div>
                  </form>

                  {/* Right Column: 3-Step Setup Guide */}
                  <div className="zerodha-guide-col">
                    <div className="zerodha-steps-box">
                      <h4>Quick 3-Step Connection Guide</h4>
                      <div className="zerodha-step-item">
                        <span className="zerodha-step-num">1</span>
                        <span>
                          Log in to <strong style={{ color: '#f1f5f9' }}>developers.kite.trade</strong> and create a Personal Kite Connect app.
                        </span>
                      </div>
                      <div className="zerodha-step-item">
                        <span className="zerodha-step-num">2</span>
                        <span>
                          Paste the <strong style={{ color: '#f1f5f9' }}>Redirect Callback URL</strong> from above into your app configuration.
                        </span>
                      </div>
                      <div className="zerodha-step-item">
                        <span className="zerodha-step-num">3</span>
                        <span>
                          Copy your <strong style={{ color: '#f1f5f9' }}>API Key &amp; API Secret</strong>, enter them on the left, and click <strong style={{ color: '#38bdf8' }}>Save &amp; Connect</strong>!
                        </span>
                      </div>
                    </div>
                  </div>
                </div>
              </>
            )}
          </section>

          {/* Reassuring Paper Mode Banner */}
          <div className="zerodha-unconnected-notice">
            <Info size={18} style={{ color: '#38bdf8', flexShrink: 0, marginTop: 2 }} />
            <div>
              <strong>Currently Operating in Simulated Paper Trading Mode</strong>
              <p>
                Live market ticks from NSE, NFO, MCX, and CDS are active. You can build, backtest, and test auto-trading strategies with zero financial risk. Connecting Zerodha Kite will unlock live real-money order routing directly to the exchanges.
              </p>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
