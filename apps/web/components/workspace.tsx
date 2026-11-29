'use client';

import { useCallback, useEffect, useState } from 'react';
import Link from 'next/link';
import {
  Activity,
  AlertTriangle,
  ArrowUpRight,
  Bell,
  BookOpen,
  CheckCircle2,
  Coins,
  Copy,
  Flame,
  KeyRound,
  Layers,
  Link2,
  Play,
  RefreshCw,
  ShieldCheck,
  TrendingDown,
  TrendingUp,
  Unlink,
  Wallet,
} from 'lucide-react';
import { api, type BrokerStatus, type Entry, type Session, type Strategy } from '@/lib/api';
import { route } from '@/lib/navigation';
import { Button } from './ui/button';
import AutoTradeBuilder from './auto-trade-builder';
import Fundamental from './fundamental';
import MarketsView from './markets-view';
import SecuritySettings from './security-settings';
import ZerodhaPage from './zerodha-page';
import SettingsPage from './settings-page';
import PersonalisedDashboard from './personalised-dashboard';
import ExecutionNodesPage from './execution-nodes';
import Nifty50Screener from './nifty50-screener';

const TERMINAL_STATES = new Set([
  'COMPLETED',
  'STOPPED',
  'FAILED',
  'MANUAL_INTERVENTION_REQUIRED',
  'EXITED',
  'CANCELLED',
  'REJECTED',
]);

const isTerminal = (s: Session): boolean =>
  TERMINAL_STATES.has(s.state) ||
  (s.state === 'ENTRY_PAUSED' && Boolean(s.data.entry_cancelled) && num(s.data.quantity, 0) === 0 && num(s.data.entered, 0) === 0);

function num(v: unknown, fallback = 0): number {
  const n = Number(v);
  return Number.isFinite(n) ? n : fallback;
}

function fmtInr(v: unknown): string {
  const n = num(v, NaN);
  if (Number.isNaN(n)) return '—';
  const sign = n > 0 ? '+' : n < 0 ? '-' : '';
  return `${sign}₹${Math.abs(n).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function fmtPrice(v: unknown): string {
  const n = num(v, NaN);
  if (Number.isNaN(n)) return '—';
  return `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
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

export default function Workspace({ slug }: { slug: string }) {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [broker, setBroker] = useState<BrokerStatus | null>(null);
  const [orders, setOrders] = useState<Entry[]>([]);
  const [trades, setTrades] = useState<Entry[]>([]);
  const [notifications, setNotifications] = useState<Entry[]>([]);
  const [audit, setAudit] = useState<Entry[]>([]);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  // Sub-tabs
  const [sessionsTab, setSessionsTab] = useState<'pnl' | 'orders' | 'risk'>(() =>
    slug === 'fundamental' || slug === 'risk-centre'
      ? 'risk'
      : slug === 'order-book' || slug === 'trade-book'
        ? 'orders'
        : 'pnl'
  );
  const [brokerTab, setBrokerTab] = useState<'kite' | 'security' | 'activity'>(() =>
    slug === 'security-settings'
      ? 'security'
      : slug === 'notifications' || slug === 'audit-logs'
        ? 'activity'
        : 'kite'
  );

  // Kite app setup form state
  const [kiteApiKey, setKiteApiKey] = useState('');
  const [kiteApiSecret, setKiteApiSecret] = useState('');
  const [kiteClientId, setKiteClientId] = useState('');
  const [kiteBusy, setKiteBusy] = useState(false);

  // Live Zerodha resource inspection state
  const [kiteResource, setKiteResource] = useState<'profile' | 'funds' | 'positions' | 'orders' | 'trades' | 'holdings'>('funds');
  const [kiteResourceData, setKiteResourceData] = useState<unknown>(null);
  const [kiteResourceError, setKiteResourceError] = useState('');
  const [kiteResourceLoading, setKiteResourceLoading] = useState(false);

  // MFA Gate + User Invite state
  const [mfaGateRequired, setMfaGateRequired] = useState(false);
  const [inviteEmail, setInviteEmail] = useState('01jackrichard@gmail.com');
  const [inviteUrl, setInviteUrl] = useState('');
  const [inviteBusy, setInviteBusy] = useState(false);

  const [stoppingId, setStoppingId] = useState<string | null>(null);
  const [clearingPaused, setClearingPaused] = useState(false);

  // Check MFA requirement once on mount to prevent hitting rate limits
  useEffect(() => {
    api<{ enabled: boolean; required: boolean }>('/security/mfa')
      .then(mfaStatus => {
        if (mfaStatus?.required && !mfaStatus.enabled) {
          setMfaGateRequired(true);
          setLoading(false);
        } else {
          setMfaGateRequired(false);
        }
      })
      .catch(() => null);
  }, []);

  const loadWorkspaceData = useCallback(async () => {
    try {
      const [sessList, brk] = await Promise.all([
        api<Session[]>('/sessions'),
        api<BrokerStatus>('/broker'),
      ]);
      setSessions(sessList);
      setBroker(brk);
      if (brk.expected_user && !kiteClientId) {
        setKiteClientId(brk.expected_user);
      }

      if (slug === 'trade' || slug === 'create-strategy' || slug === 'strategy-lab' || slug === 'strategies') {
        const strats = await api<Strategy[]>('/strategies').catch(() => []);
        setStrategies(strats);
      }
      if (
        slug === 'sessions' ||
        slug === 'automation-sessions' ||
        slug === 'active-session-monitor' ||
        slug === 'trading-terminal' ||
        slug === 'open-positions' ||
        slug === 'order-book' ||
        slug === 'trade-book' ||
        slug === 'portfolio' ||
        slug === 'analytics'
      ) {
        const [ord, trd] = await Promise.all([
          api<Entry[]>('/records/order').catch(() => []),
          api<Entry[]>('/records/trade').catch(() => []),
        ]);
        setOrders(ord);
        setTrades(trd);
      }
      if (
        slug === 'broker' ||
        slug === 'broker-connections' ||
        slug === 'account-settings' ||
        slug === 'security-settings' ||
        slug === 'funds-margins' ||
        slug === 'notifications' ||
        slug === 'audit-logs'
      ) {
        const [notif, aud] = await Promise.all([
          api<Entry[]>('/records/notification').catch(() => []),
          api<Entry[]>('/records/audit').catch(() => []),
        ]);
        setNotifications(notif);
        setAudit(aud);
      }
      setError('');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to refresh workspace');
    } finally {
      setLoading(false);
    }
  }, [slug, kiteClientId]);

  useEffect(() => {
    void loadWorkspaceData();
    const timer = setInterval(() => void loadWorkspaceData(), 3000);
    return () => clearInterval(timer);
  }, [loadWorkspaceData]);

  const loadKiteResource = useCallback(
    async (resource: typeof kiteResource) => {
      if (broker?.status !== 'connected') return;
      setKiteResource(resource);
      setKiteResourceLoading(true);
      setKiteResourceError('');
      try {
        const data = await api<unknown>(`/broker/${resource}`);
        setKiteResourceData(data);
      } catch (e) {
        setKiteResourceError(e instanceof Error ? e.message : 'Unable to fetch Zerodha account resource');
      } finally {
        setKiteResourceLoading(false);
      }
    },
    [broker?.status]
  );

  useEffect(() => {
    if (
      (slug === 'broker' || slug === 'broker-connections' || slug === 'funds-margins') &&
      broker?.status === 'connected' &&
      kiteResourceData === null
    ) {
      void loadKiteResource('funds');
    }
  }, [slug, broker?.status, kiteResourceData, loadKiteResource]);

  async function handleStopSession(id: string) {
    setStoppingId(id);
    setMessage('');
    setError('');
    try {
      const res = await api<{ message: string }>(`/sessions/${id}/stop`, { method: 'POST' });
      setMessage(res.message || 'Stop requested. Worker will square off and record P&L.');
      await loadWorkspaceData();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to stop session');
    } finally {
      setStoppingId(null);
    }
  }

  async function handleClearAllPaused(pausedList: Session[]) {
    if (pausedList.length === 0) return;
    setClearingPaused(true);
    setMessage('');
    setError('');
    try {
      const res = await api<{ cleared: number; message: string }>('/sessions/clear-paused', { method: 'POST' });
      setMessage(res.message || `Cleared ${res.cleared} paused session(s).`);
      await loadWorkspaceData();
    } catch {
      try {
        await Promise.all(pausedList.map(s => api(`/sessions/${s.id}/stop`, { method: 'POST' })));
        setMessage(`Dismissed ${pausedList.length} paused session(s).`);
        await loadWorkspaceData();
      } catch (err) {
        setError(err instanceof Error ? err.message : 'Unable to clear paused sessions');
      }
    } finally {
      setClearingPaused(false);
    }
  }

  async function handleSaveKiteConfig(e: React.FormEvent) {
    e.preventDefault();
    setKiteBusy(true);
    setMessage('');
    setError('');
    try {
      const res = await api<{ message: string }>('/broker/config', {
        method: 'POST',
        body: JSON.stringify({
          api_key: kiteApiKey.trim(),
          api_secret: kiteApiSecret.trim(),
          expected_user: kiteClientId.trim().toUpperCase(),
        }),
      });
      setMessage(res.message);
      setKiteApiKey('');
      setKiteApiSecret('');
      await loadWorkspaceData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to save Zerodha credentials');
    } finally {
      setKiteBusy(false);
    }
  }

  async function handleKiteConnect() {
    setKiteBusy(true);
    setError('');
    try {
      const res = await api<{ url: string }>('/broker/connect', { method: 'POST' });
      location.href = res.url;
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to initiate Zerodha login');
      setKiteBusy(false);
    }
  }

  async function handleKiteDisconnect() {
    setKiteBusy(true);
    setError('');
    setMessage('');
    try {
      await api('/broker/disconnect', { method: 'POST' });
      setMessage('Zerodha Kite session disconnected.');
      setKiteResourceData(null);
      await loadWorkspaceData();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to disconnect Zerodha');
    } finally {
      setKiteBusy(false);
    }
  }

  async function handleInviteUser(e: React.FormEvent) {
    e.preventDefault();
    setInviteBusy(true);
    setInviteUrl('');
    setError('');
    try {
      const res = await api<{ registration_url: string; expires_in_hours: number }>('/invitations', {
        method: 'POST',
        body: JSON.stringify({ email: inviteEmail.trim(), role: 'administrator' }),
      });
      setInviteUrl(res.registration_url);
      setMessage(`Invitation link generated for ${inviteEmail.trim()} (valid ${res.expires_in_hours}h).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to create invitation');
    } finally {
      setInviteBusy(false);
    }
  }

  const activeSessions = sessions.filter(s => !isTerminal(s));
  const finishedSessions = sessions.filter(s => isTerminal(s));
  const openPositionCount = activeSessions.filter(s => s.state === 'POSITION_OPEN').length;
  const pausedSessions = activeSessions.filter(s => s.state === 'ENTRY_PAUSED');

  const totalRealizedPnl = finishedSessions.reduce(
    (sum, s) => sum + num(s.data.realized ?? s.data.estimated_net, 0),
    0
  );
  const totalUnrealizedPnl = activeSessions.reduce(
    (sum, s) => sum + num(s.data.estimated_net ?? s.data.unrealized, 0),
    0
  );

  if (mfaGateRequired) {
    return (
      <div className="mm-page-stack">
        <div className="mm-warn-banner">
          <AlertTriangle size={18} />
          <div>
            <strong>One-Time Two-Step Verification Setup Required</strong>
            <span>
              Enable your authenticator app (Google Authenticator, Authy, or Bitwarden) below to unlock
              live market charts, Zerodha connection, and auto-trading.
            </span>
          </div>
        </div>
        <SecuritySettings />
      </div>
    );
  }

  // Route 1: MARKETS & CHARTS
  if (slug === 'markets' || slug === 'market-watch' || slug === 'instrument-explorer' || slug === 'options-chain') {
    return <MarketsView />;
  }

  // Route 2: AUTO-TRADE BUILDER
  if (slug === 'trade' || slug === 'create-strategy' || slug === 'strategy-lab' || slug === 'strategies') {
    return (
      <div className="mm-page-stack">
        <AutoTradeBuilder onLaunched={() => void loadWorkspaceData()} />
        {strategies.length > 0 && (
          <section className="mm-card">
            <div className="mm-card-head">
              <h3>Recent Configured Strategies ({strategies.length})</h3>
              <Link href={route('sessions')} className="mm-link">
                Monitor Running &amp; Completed Trades <ArrowUpRight size={14} />
              </Link>
            </div>
            <div className="mm-table-wrap">
              <table className="mm-table">
                <thead>
                  <tr>
                    <th>Strategy</th>
                    <th>Market</th>
                    <th>Symbol</th>
                    <th>Side / Qty</th>
                    <th>Condition</th>
                    <th>Target / Stop</th>
                  </tr>
                </thead>
                <tbody>
                  {strategies.slice(0, 8).map(st => (
                    <tr key={st.id}>
                      <td><strong>{st.name}</strong></td>
                      <td>{(st.config.market || 'synthetic').toUpperCase()}</td>
                      <td><code>{st.config.symbol || '—'}</code></td>
                      <td>{st.config.side || 'BUY'} × {st.config.quantity}</td>
                      <td>{st.config.condition_type || 'RULE'}</td>
                      <td>+{fmtPrice(st.config.target)} / -{fmtPrice(st.config.max_loss)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        )}
      </div>
    );
  }

  // Route 2B: AUTO TRADE NIFTY 50 STOCKS
  if (slug === 'nifty50-auto-trade') {
    return (
      <div className="mm-page-stack">
        <section className="mm-card">
          <div className="mm-card-head">
            <div className="mm-card-head-titles">
              <span className="mm-eyebrow">NIFTY 50 CONSTITUENTS · AUTOMATED EQUITY</span>
              <h2>Auto trade NIFTY 50 Stocks</h2>
              <p>
                Monitor live Nifty 50 stock quotes and launch automated equity trades directly into
                the background execution engine.
              </p>
            </div>
            <Link href={route('trade')} className="mm-link">
              Open Auto-Trade Builder <ArrowUpRight size={14} />
            </Link>
          </div>
          <Nifty50Screener />
        </section>
      </div>
    );
  }

  // Route 2C: AUTO TRADE ALL F&O STOCKS
  if (slug === 'fo-auto-trade') {
    return (
      <div className="mm-page-stack">
        <section className="mm-card">
          <div className="mm-card-head">
            <div className="mm-card-head-titles">
              <span className="mm-eyebrow">ALL F&amp;O CONSTITUENTS · AUTOMATED EQUITY</span>
              <h2>Auto trade All F&amp;O Stocks</h2>
              <p>
                Monitor all 218 F&amp;O-eligible NSE stocks and launch automated equity trades
                directly into the background execution engine.
              </p>
            </div>
            <Link href={route('trade')} className="mm-link">
              Open Auto-Trade Builder <ArrowUpRight size={14} />
            </Link>
          </div>
          <Nifty50Screener initialUniverse="all_fo" />
        </section>
      </div>
    );
  }

  // Route 2D: AUTO TRADE NIFTY 500 STOCKS
  if (slug === 'nifty500-auto-trade') {
    return (
      <div className="mm-page-stack">
        <section className="mm-card">
          <div className="mm-card-head">
            <div className="mm-card-head-titles">
              <span className="mm-eyebrow">NIFTY 500 CONSTITUENTS · AUTOMATED EQUITY</span>
              <h2>Auto trade Nifty 500 stocks</h2>
              <p>
                Monitor all 500+ Nifty 500 NSE stocks and launch automated equity trades directly
                into the background execution engine.
              </p>
            </div>
            <Link href={route('trade')} className="mm-link">
              Open Auto-Trade Builder <ArrowUpRight size={14} />
            </Link>
          </div>
          <Nifty50Screener initialUniverse="nifty500" />
        </section>
      </div>
    );
  }

  // Route 3: TRADES & P&L
  if (
    slug === 'sessions' ||
    slug === 'automation-sessions' ||
    slug === 'active-session-monitor' ||
    slug === 'trading-terminal' ||
    slug === 'open-positions' ||
    slug === 'order-book' ||
    slug === 'trade-book' ||
    slug === 'portfolio' ||
    slug === 'analytics' ||
    slug === 'fundamental' ||
    slug === 'risk-centre'
  ) {
    return (
      <div className="mm-page-stack">
        <div className="mm-subtabs">
          <button
            type="button"
            className={sessionsTab === 'pnl' ? 'active' : ''}
            onClick={() => setSessionsTab('pnl')}
          >
            <Activity size={15} /> Live &amp; Finished Trades ({sessions.length})
          </button>
          <button
            type="button"
            className={sessionsTab === 'orders' ? 'active' : ''}
            onClick={() => setSessionsTab('orders')}
          >
            <BookOpen size={15} /> Orders &amp; Fills ({orders.length})
          </button>
          <button
            type="button"
            className={sessionsTab === 'risk' ? 'active' : ''}
            onClick={() => setSessionsTab('risk')}
          >
            <ShieldCheck size={15} /> Daily Risk Rules
          </button>
          <div className="mm-subtabs-right">
            <Link href={route('trade')} className="button primary">
              <Play size={14} /> New Auto-Trade
            </Link>
          </div>
        </div>

        {message && <div className="notice" role="status">{message}</div>}
        {error && <div className="error" role="alert">{error}</div>}

        {sessionsTab === 'risk' ? (
          <Fundamental />
        ) : sessionsTab === 'orders' ? (
          <div className="mm-card">
            <div className="mm-card-head">
              <h3>Recorded Orders &amp; Executed Fills</h3>
              <button
                type="button"
                className="mm-refresh-btn-refined"
                onClick={() => void loadWorkspaceData()}
                title="Refresh recorded orders"
                aria-label="Refresh recorded orders"
              >
                <RefreshCw size={14} className={loading ? 'spinning' : ''} />
              </button>
            </div>
            <div className="mm-table-wrap">
              <table className="mm-table">
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Symbol</th>
                    <th>Side / Qty</th>
                    <th>Price</th>
                    <th>Status / Detail</th>
                  </tr>
                </thead>
                <tbody>
                  {trades.map(t => (
                    <tr key={t.id}>
                      <td>{timeIst(t.created)}</td>
                      <td><code>{String(t.symbol || t.tradingsymbol || '—')}</code></td>
                      <td>{String(t.side || 'BUY')} × {String(t.quantity || '—')}</td>
                      <td>{fmtPrice(t.price)}</td>
                      <td><span className="mm-outcome profit">FILL</span></td>
                    </tr>
                  ))}
                  {orders.map(o => (
                    <tr key={o.id}>
                      <td>{timeIst(o.created)}</td>
                      <td><code>{String(o.symbol || o.tradingsymbol || '—')}</code></td>
                      <td>{String(o.side || 'BUY')} × {String(o.quantity || '—')}</td>
                      <td>{fmtPrice(o.price)}</td>
                      <td><span className="mm-state-pill">{String(o.status || 'ORDER')}</span></td>
                    </tr>
                  ))}
                  {orders.length === 0 && trades.length === 0 && (
                    <tr>
                      <td colSpan={5} className="empty">No orders or fills recorded yet.</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          <>
            {/* Summary Strip */}
            <div className="mm-kpi-grid">
              <div className="mm-kpi-card">
                <span>Running in Background</span>
                <strong>{activeSessions.length}</strong>
                <small>{openPositionCount} open position{openPositionCount === 1 ? '' : 's'}</small>
              </div>
              <div className="mm-kpi-card">
                <span>Open Unrealized Net P&amp;L</span>
                <strong className={totalUnrealizedPnl >= 0 ? 'pos' : 'neg'}>{fmtInr(totalUnrealizedPnl)}</strong>
                <small>Updated every 3 seconds</small>
              </div>
              <div className="mm-kpi-card">
                <span>Finished Realized Net P&amp;L</span>
                <strong className={totalRealizedPnl >= 0 ? 'pos' : 'neg'}>{fmtInr(totalRealizedPnl)}</strong>
                <small>{finishedSessions.length} completed trade{finishedSessions.length === 1 ? '' : 's'}</small>
              </div>
              <div className="mm-kpi-card">
                <span>Win / Loss Record</span>
                <strong>
                  {finishedSessions.filter(s => num(s.data.realized ?? s.data.estimated_net) > 0).length}W /{' '}
                  {finishedSessions.filter(s => num(s.data.realized ?? s.data.estimated_net) < 0).length}L
                </strong>
                <small>Automatic target &amp; stop exits</small>
              </div>
            </div>

            {/* Active Background Auto-Trades */}
            <section className="mm-card">
              <div className="mm-card-head">
                <h3>Active Background Auto-Trades ({activeSessions.length})</h3>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  {pausedSessions.length > 0 && (
                    <Button
                      type="button"
                      variant="outline"
                      disabled={clearingPaused}
                      onClick={() => void handleClearAllPaused(pausedSessions)}
                    >
                      {clearingPaused ? 'Clearing…' : `Clear Paused (${pausedSessions.length})`}
                    </Button>
                  )}
                  <button
                    type="button"
                    className="mm-refresh-btn-refined"
                    onClick={() => void loadWorkspaceData()}
                    title="Refresh active auto-trades"
                    aria-label="Refresh active auto-trades"
                  >
                    <RefreshCw size={14} className={loading ? 'spinning' : ''} />
                  </button>
                </div>
              </div>
              <div className="mm-table-wrap">
                <table className="mm-table">
                  <thead>
                    <tr>
                      <th>Instrument</th>
                      <th>Mode</th>
                      <th>State</th>
                      <th>Condition</th>
                      <th>Entry / Live</th>
                      <th>Target / SL</th>
                      <th>Live P&amp;L</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {activeSessions.map(s => {
                      const net = num(s.data.estimated_net ?? s.data.unrealized, 0);
                      const liveMode = (s.data.mode || s.config.mode) === 'live';
                      return (
                        <tr key={s.id}>
                          <td>
                            <strong>{s.config.tradingsymbol || s.config.symbol}</strong>
                            <small className="mm-row-sub">
                              {s.config.side || 'BUY'} × {s.config.quantity} ({s.config.market || 'synthetic'})
                            </small>
                          </td>
                          <td>
                            <span className={`mm-mode-tag ${liveMode ? 'live' : 'paper'}`}>
                              {liveMode ? 'ZERODHA LIVE' : 'PAPER TEST'}
                            </span>
                          </td>
                          <td>
                            <span className="mm-state-pill">{s.state.replaceAll('_', ' ')}</span>
                            {s.data.protective_action && (
                              <div style={{ marginTop: '4px', fontSize: '11px', color: '#f59e0b', maxWidth: '200px', lineHeight: 1.2 }}>
                                {s.data.protective_action}
                              </div>
                            )}
                          </td>
                          <td>
                            <small>{s.config.condition_type || 'RULE'}</small>
                            {s.data.feed_warning && <small className="neg">{s.data.feed_warning}</small>}
                          </td>
                          <td>
                            <div>In: {fmtPrice(s.data.entry_price)}</div>
                            <small>LTP: {fmtPrice(s.data.price)}</small>
                          </td>
                          <td>
                            <span className="pos">+{fmtPrice(s.config.target)}</span>
                            <br />
                            <span className="neg">-{fmtPrice(s.config.max_loss)}</span>
                          </td>
                          <td className={net > 0 ? 'pos bold' : net < 0 ? 'neg bold' : 'bold'}>
                            {fmtInr(net)}
                          </td>
                          <td>
                            <Button
                              type="button"
                              variant={s.state === 'ENTRY_PAUSED' ? 'outline' : 'danger'}
                              disabled={stoppingId === s.id}
                              onClick={() => void handleStopSession(s.id)}
                            >
                              {stoppingId === s.id ? 'Updating…' : s.state === 'ENTRY_PAUSED' ? 'Dismiss' : 'Exit Now'}
                            </Button>
                          </td>
                        </tr>
                      );
                    })}
                    {activeSessions.length === 0 && (
                      <tr>
                        <td colSpan={8} className="empty">
                          No active background trades right now. Launch one in Auto-Trade Builder!
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </section>

            {/* Completed Profit & Loss Ledger */}
            <section className="mm-card">
              <div className="mm-card-head">
                <h3>Finished Trades — Profit &amp; Loss Outcome ({finishedSessions.length})</h3>
              </div>
              <div className="mm-table-wrap">
                <table className="mm-table">
                  <thead>
                    <tr>
                      <th>Closed</th>
                      <th>Instrument</th>
                      <th>Mode</th>
                      <th>Entry → Exit</th>
                      <th>Exit Reason</th>
                      <th>Final Net ₹</th>
                      <th>Outcome</th>
                    </tr>
                  </thead>
                  <tbody>
                    {finishedSessions.map(s => {
                      const realized = num(s.data.realized ?? s.data.estimated_net, 0);
                      const isProfit = s.data.outcome ? s.data.outcome === 'PROFIT' : realized >= 0;
                      const liveMode = (s.data.mode || s.config.mode) === 'live';
                      return (
                        <tr key={s.id}>
                          <td>{timeIst(s.data.closed_at || s.created)}</td>
                          <td>
                            <strong>{s.config.tradingsymbol || s.config.symbol}</strong>
                            <small className="mm-row-sub">
                              {s.config.side || 'BUY'} × {s.config.quantity}
                            </small>
                          </td>
                          <td>
                            <span className={`mm-mode-tag ${liveMode ? 'live' : 'paper'}`}>
                              {liveMode ? 'ZERODHA LIVE' : 'PAPER TEST'}
                            </span>
                          </td>
                          <td>
                            {fmtPrice(s.data.entry_price)} → {fmtPrice(s.data.exit_price)}
                          </td>
                          <td>
                            <small>{s.data.protective_action || s.state}</small>
                          </td>
                          <td className={realized > 0 ? 'pos bold' : realized < 0 ? 'neg bold' : 'bold'}>
                            {fmtInr(realized)}
                          </td>
                          <td>
                            <span className={`mm-outcome ${s.data.outcome === 'CANCELLED' || s.data.outcome === 'STOPPED' || (!s.data.entry_price && realized === 0) ? 'neutral' : (isProfit ? 'profit' : 'loss')}`}>
                              {s.data.outcome === 'CANCELLED' || s.data.outcome === 'STOPPED' ? s.data.outcome : (!s.data.entry_price && realized === 0 ? 'CANCELLED' : (isProfit ? 'PROFIT' : 'LOSS'))}
                            </span>
                          </td>
                        </tr>
                      );
                    })}
                    {finishedSessions.length === 0 && (
                      <tr>
                        <td colSpan={7} className="empty">
                          Completed trades will appear here automatically with final Profit / Loss once finished.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </section>
          </>
        )}
      </div>
    );
  }

  // Dedicated Zerodha Page
  if (
    slug === 'zerodha' ||
    slug === 'broker' ||
    slug === 'broker-connections' ||
    slug === 'funds-margins'
  ) {
    return <ZerodhaPage />;
  }

  // Dedicated Website Settings Page
  if (
    slug === 'settings' ||
    slug === 'account-settings' ||
    slug === 'security-settings' ||
    slug === 'notifications' ||
    slug === 'audit-logs'
  ) {
    return <SettingsPage />;
  }

  // Dedicated Execution Node Page
  if (slug === 'devices' || slug === 'execution-nodes') {
    return <ExecutionNodesPage />;
  }

  // Personalised Master Dashboard
  if (
    slug === 'master-dashboard' ||
    slug === 'dashboard' ||
    slug === 'executive-dashboard'
  ) {
    return <PersonalisedDashboard />;
  }

  // Route 5: OVERVIEW (Default home `/dashboard`)
  return (
    <div className="mm-page-stack">
      {/* Live Workspace Hero Banner */}
      <section className="mm-overview-hero">
        <div className="mm-hero-copy">
          <span className="mm-eyebrow">HYBRID EXECUTION TERMINAL</span>
          <h1>Welcome to Obsidian Equity</h1>
          <p>
            Inspect live candlestick charts across all 5 Indian markets, run unlimited parallel
            background auto-trades on real prices, and review every completed Profit &amp; Loss outcome.
          </p>
        </div>
        <div className="mm-hero-badges">
          <div className={`mm-status-box ${broker?.status === 'connected' ? 'live' : 'paper'}`}>
            <div className="mm-status-pill-head">
              <span className={`mm-status-dot ${broker?.status === 'connected' ? 'live' : 'paper'}`} />
              <strong>
                {broker?.status === 'connected'
                  ? `ZERODHA LIVE CONNECTED · ${broker.account}`
                  : 'PAPER TEST MODE · REAL MARKET PRICES'}
              </strong>
            </div>
            <small>
              {broker?.status === 'connected'
                ? 'Choose Paper Test or Zerodha Real Money per trade'
                : 'Real market data enabled. Connect Zerodha anytime for real orders.'}
            </small>
          </div>
          <div className="mm-hero-cta">
            <Link href={route('trade')} className="mm-hero-btn mm-hero-btn-primary">
              <Play size={14} /> Launch Auto-Trade
            </Link>
            <Link href={route('broker')} className="mm-hero-btn mm-hero-btn-outline">
              <Link2 size={14} /> {broker?.status === 'connected' ? 'Zerodha Account' : 'Connect Zerodha'}
            </Link>
          </div>
        </div>
      </section>

      {error && <div className="error" role="alert">{error}</div>}

      {/* 4 Crisp KPIs */}
      <div className="mm-kpi-grid">
        <div className="mm-kpi-card">
          <span>Active Background Trades</span>
          <strong>{loading ? '…' : activeSessions.length}</strong>
          <small>{openPositionCount} open position{openPositionCount === 1 ? '' : 's'}</small>
        </div>
        <div className="mm-kpi-card">
          <span>Live Unrealized P&amp;L</span>
          <strong className={totalUnrealizedPnl >= 0 ? 'pos' : 'neg'}>{fmtInr(totalUnrealizedPnl)}</strong>
          <small>Auto-exits on Profit Target / SL</small>
        </div>
        <div className="mm-kpi-card">
          <span>Finished Realized P&amp;L</span>
          <strong className={totalRealizedPnl >= 0 ? 'pos' : 'neg'}>{fmtInr(totalRealizedPnl)}</strong>
          <small>{finishedSessions.length} completed trades</small>
        </div>
        <div className="mm-kpi-card">
          <span>Zerodha Kite Broker</span>
          <strong>{broker?.status === 'connected' ? broker.account : 'Paper Default'}</strong>
          <small>{broker?.configured ? 'Kite app configured' : 'Configure in Zerodha tab'}</small>
        </div>
      </div>

      {/* 5 Linear Market Launch Tiles */}
      <section className="mm-card">
        <div className="mm-card-head">
          <h3>5 Live Markets — Charts &amp; Instruments</h3>
          <Link href={route('markets')} className="mm-link">
            Open Full Markets Terminal <ArrowUpRight size={14} />
          </Link>
        </div>
        <div className="mm-five-tiles">
          {[
            { id: 'equity', num: '01', name: 'Equity', exch: 'NSE', detail: 'Nifty 50 + All 218 F&O stocks' },
            { id: 'index-futures', num: '02', name: 'Index Futures', exch: 'NFO', detail: 'Nifty & BankNifty Futures + Expiry' },
            { id: 'index-options', num: '03', name: 'Index Options', exch: 'NFO', detail: 'Expiry & Strike CE/PE Chain' },
            { id: 'commodities', num: '04', name: 'Commodities', exch: 'MCX', detail: 'Crude Oil, Gas, Gold, Silver' },
            { id: 'currency', num: '05', name: 'Currency', exch: 'CDS', detail: 'USD/INR, EUR/INR, GBP/INR, JPY/INR' },
          ].map(tile => (
            <Link key={tile.id} href={`/dashboard/markets?market=${tile.id}`} className="mm-tile">
              <div className="mm-tile-top">
                <span>{tile.num}</span>
                <b>{tile.exch}</b>
              </div>
              <strong>{tile.name}</strong>
              <small>{tile.detail}</small>
            </Link>
          ))}
        </div>
      </section>

      {/* Recent Trades Split */}
      <div className="mm-overview-split">
        <section className="mm-card">
          <div className="mm-card-head">
            <h3>Running Background Trades ({activeSessions.length})</h3>
            <Link href={route('sessions')} className="mm-link">Manage All <ArrowUpRight size={14} /></Link>
          </div>
          <div className="mm-table-wrap">
            <table className="mm-table">
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>State</th>
                  <th>Entry / Live</th>
                  <th>Net P&amp;L</th>
                </tr>
              </thead>
              <tbody>
                {activeSessions.slice(0, 6).map(s => {
                  const net = num(s.data.estimated_net ?? s.data.unrealized, 0);
                  return (
                    <tr key={s.id}>
                      <td>
                        <strong>{s.config.tradingsymbol || s.config.symbol}</strong>
                        <small className="mm-row-sub">{s.config.side || 'BUY'} × {s.config.quantity}</small>
                      </td>
                      <td><span className="mm-state-pill">{s.state.replaceAll('_', ' ')}</span></td>
                      <td>{fmtPrice(s.data.entry_price)} / {fmtPrice(s.data.price)}</td>
                      <td className={net >= 0 ? 'pos bold' : 'neg bold'}>{fmtInr(net)}</td>
                    </tr>
                  );
                })}
                {activeSessions.length === 0 && (
                  <tr>
                    <td colSpan={4} className="empty">No active background sessions.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>

        <section className="mm-card">
          <div className="mm-card-head">
            <h3>Recent Completed P&amp;L ({finishedSessions.length})</h3>
            <Link href={route('sessions')} className="mm-link">Full Ledger <ArrowUpRight size={14} /></Link>
          </div>
          <div className="mm-table-wrap">
            <table className="mm-table">
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Reason</th>
                  <th>Net ₹</th>
                  <th>Result</th>
                </tr>
              </thead>
              <tbody>
                {finishedSessions.slice(0, 6).map(s => {
                  const realized = num(s.data.realized ?? s.data.estimated_net, 0);
                  const isProfit = s.data.outcome ? s.data.outcome === 'PROFIT' : realized >= 0;
                  return (
                    <tr key={s.id}>
                      <td><strong>{s.config.tradingsymbol || s.config.symbol}</strong></td>
                      <td><small>{s.data.protective_action || s.state}</small></td>
                      <td className={realized >= 0 ? 'pos bold' : 'neg bold'}>{fmtInr(realized)}</td>
                      <td>
                        <span className={`mm-outcome ${isProfit ? 'profit' : 'loss'}`}>
                          {isProfit ? 'PROFIT' : 'LOSS'}
                        </span>
                      </td>
                    </tr>
                  );
                })}
                {finishedSessions.length === 0 && (
                  <tr>
                    <td colSpan={4} className="empty">Finished trade profits &amp; losses will show here.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}
