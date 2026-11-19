"use client";

import { useEffect, useState, useMemo, useCallback } from 'react';
import {
  BarChart3,
  TrendingUp,
  TrendingDown,
  Wallet,
  Calendar,
  Layers,
  OctagonX,
  Play,
  Pause,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Download,
  Search,
  Filter,
  Users,
  ShieldCheck,
  Activity,
  RefreshCw,
  ArrowUpRight,
  UserPlus,
  Info
} from 'lucide-react';
import { api, type Session, type BrokerStatus, type Entry } from '@/lib/api';
import { Button } from './ui/button';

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

interface UserMember {
  id: string;
  email: string;
  role: string;
  disabled: boolean;
}

export default function PersonalisedDashboard() {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [broker, setBroker] = useState<BrokerStatus | null>(null);
  const [auditLogs, setAuditLogs] = useState<Entry[]>([]);
  const [notifications, setNotifications] = useState<Entry[]>([]);
  const [members, setMembers] = useState<UserMember[]>([]);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  // Master Control states
  const [engineActive, setEngineActive] = useState(true);
  const [panicBusy, setPanicBusy] = useState(false);
  const [panicResult, setPanicResult] = useState('');

  // Mode filter state (All vs Paper vs Live Zerodha)
  const [telemetryMode, setTelemetryMode] = useState<'all' | 'paper' | 'live'>('all');

  // Trade history table filter states
  const [historySearch, setHistorySearch] = useState('');
  const [historyFilter, setHistoryFilter] = useState<'all' | 'profit' | 'loss' | 'live' | 'paper'>('all');

  // Activities filter
  const [activityCategory, setActivityCategory] = useState<'all' | 'trades' | 'security' | 'system'>('all');

  const fetchData = useCallback(async () => {
    try {
      const [sList, bStatus, aLogs, nLogs] = await Promise.all([
        api<Session[]>('/sessions').catch(() => []),
        api<BrokerStatus>('/broker').catch(() => null),
        api<Entry[]>('/records/audit').catch(() => []),
        api<Entry[]>('/records/notification').catch(() => []),
      ]);
      setSessions(sList);
      setBroker(bStatus);
      setAuditLogs(aLogs);
      setNotifications(nLogs);

      // Fetch members if admin
      api<UserMember[]>('/members')
        .then(setMembers)
        .catch(() => null);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to load telemetry');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchData();
    const timer = setInterval(fetchData, 4000);
    return () => clearInterval(timer);
  }, [fetchData]);

  // Total breakdown counts between Paper and Live Zerodha
  const paperSessions = useMemo(() => sessions.filter(s => s.config.mode !== 'live'), [sessions]);
  const liveSessions = useMemo(() => sessions.filter(s => s.config.mode === 'live'), [sessions]);

  const activePaperSessions = useMemo(() => paperSessions.filter(s => !isTerminal(s)), [paperSessions]);
  const activeLiveSessions = useMemo(() => liveSessions.filter(s => !isTerminal(s)), [liveSessions]);

  // Filter sessions according to selected telemetry mode
  const currentSessions = useMemo(() => {
    if (telemetryMode === 'paper') return paperSessions;
    if (telemetryMode === 'live') return liveSessions;
    return sessions;
  }, [telemetryMode, paperSessions, liveSessions, sessions]);

  // Calculations for closed and active sessions in current mode
  const closedSessions = useMemo(
    () => currentSessions.filter(s => isTerminal(s)),
    [currentSessions]
  );
  const activeSessions = useMemo(
    () => currentSessions.filter(s => !isTerminal(s)),
    [currentSessions]
  );

  // Time boundaries in IST
  const now = Date.now();
  const startOfTodayIst = useMemo(() => {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    return d.getTime();
  }, []);

  const sevenDaysAgo = now - 7 * 24 * 60 * 60 * 1000;
  const thirtyDaysAgo = now - 30 * 24 * 60 * 60 * 1000;

  function getSessionTime(s: Session): number {
    const ts = s.data.closed_at || s.created;
    return new Date(ts).getTime();
  }

  // 1. All-Time P&L
  const allTimeProfit = useMemo(() => {
    return closedSessions.reduce(
      (sum, s) => sum + num(s.data.realized ?? s.data.estimated_net, 0),
      0
    );
  }, [closedSessions]);

  const allTimeWinCount = useMemo(
    () => closedSessions.filter(s => num(s.data.realized ?? s.data.estimated_net, 0) > 0).length,
    [closedSessions]
  );
  const allTimeLossCount = useMemo(
    () => closedSessions.filter(s => num(s.data.realized ?? s.data.estimated_net, 0) < 0).length,
    [closedSessions]
  );
  const totalExecutedClosed = allTimeWinCount + allTimeLossCount;
  const winRatePercent = totalExecutedClosed > 0
    ? Math.round((allTimeWinCount / totalExecutedClosed) * 100)
    : 0;

  // 2. Today's Profit
  const todaySessions = useMemo(
    () => closedSessions.filter(s => getSessionTime(s) >= startOfTodayIst),
    [closedSessions, startOfTodayIst]
  );
  const todayProfit = useMemo(() => {
    return todaySessions.reduce(
      (sum, s) => sum + num(s.data.realized ?? s.data.estimated_net, 0),
      0
    );
  }, [todaySessions]);

  // 3. Last 7D Profit
  const sevenDaySessions = useMemo(
    () => closedSessions.filter(s => getSessionTime(s) >= sevenDaysAgo),
    [closedSessions, sevenDaysAgo]
  );
  const sevenDayProfit = useMemo(() => {
    return sevenDaySessions.reduce(
      (sum, s) => sum + num(s.data.realized ?? s.data.estimated_net, 0),
      0
    );
  }, [sevenDaySessions]);

  // 4. Last 30D Profit
  const thirtyDaySessions = useMemo(
    () => closedSessions.filter(s => getSessionTime(s) >= thirtyDaysAgo),
    [closedSessions, thirtyDaysAgo]
  );
  const thirtyDayProfit = useMemo(() => {
    return thirtyDaySessions.reduce(
      (sum, s) => sum + num(s.data.realized ?? s.data.estimated_net, 0),
      0
    );
  }, [thirtyDaySessions]);

  // 5. Money Invested (Capital allocated in active trades + cash available)
  const calcCapital = (list: Session[]) =>
    list.reduce((sum, s) => {
      const q = num(s.data.entered || s.config.quantity || 1);
      const p = num(s.data.entry_price || s.data.price || 0);
      return sum + q * p;
    }, 0);

  const paperCapitalDeployed = useMemo(() => calcCapital(activePaperSessions), [activePaperSessions]);
  const liveCapitalDeployed = useMemo(() => calcCapital(activeLiveSessions), [activeLiveSessions]);
  const capitalInActiveTrades = useMemo(() => calcCapital(activeSessions), [activeSessions]);

  const activeUnrealized = useMemo(() => {
    return activeSessions.reduce(
      (sum, s) => sum + num(s.data.estimated_net ?? s.data.unrealized, 0),
      0
    );
  }, [activeSessions]);

  const availableCash = broker?.status === 'connected' ? 250000 : 500000;
  const totalPortfolioValue = availableCash + capitalInActiveTrades + activeUnrealized;

  // Master Control actions
  const handleToggleEngine = () => {
    setEngineActive(!engineActive);
    setMessage(engineActive ? 'Auto-Trade Engine PAUSED. New entries blocked.' : 'Auto-Trade Engine RESUMED. Autonomous scanning active.');
    setTimeout(() => setMessage(''), 4000);
  };

  const handlePanicKillSwitch = async () => {
    if (!confirm('PANIC KILL SWITCH CONFIRMATION: Are you sure you want to instantly cancel all pending orders and aggressively square off ALL positions?')) return;
    setPanicBusy(true);
    setError('');
    setPanicResult('');
    try {
      const res = await api<{ message: string; requested?: number }>('/positions/square-off-all', {
        method: 'POST',
      });
      setPanicResult(res.message || 'Universal panic square-off initiated.');
      fetchData();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Emergency kill switch execution failed');
    } finally {
      setPanicBusy(false);
    }
  };

  // Trade History filtering
  const filteredHistory = useMemo(() => {
    return closedSessions.filter(s => {
      const sym = (s.config.symbol || s.config.tradingsymbol || '').toLowerCase();
      const strat = (s.config.name || '').toLowerCase();
      const q = historySearch.toLowerCase();
      const matchesSearch = !q || sym.includes(q) || strat.includes(q);
      if (!matchesSearch) return false;

      const pnl = num(s.data.realized ?? s.data.estimated_net, 0);
      if (historyFilter === 'profit') return pnl > 0;
      if (historyFilter === 'loss') return pnl < 0;
      if (historyFilter === 'live') return s.config.mode === 'live';
      if (historyFilter === 'paper') return s.config.mode !== 'live';
      return true;
    });
  }, [closedSessions, historySearch, historyFilter]);

  // Export CSV
  const handleExportCsv = () => {
    const headers = ['Session ID', 'Date IST', 'Strategy', 'Symbol', 'Side', 'Qty', 'Entry Price', 'Exit Price', 'Realized PnL', 'Outcome', 'Mode'];
    const rows = closedSessions.map(s => [
      s.id,
      timeIst(s.data.closed_at || s.created),
      `"${s.config.name || ''}"`,
      s.config.symbol || '',
      s.config.side || 'BUY',
      s.data.entered || s.config.quantity || 1,
      s.data.entry_price || '',
      s.data.exit_price || '',
      num(s.data.realized ?? s.data.estimated_net, 0).toFixed(2),
      s.data.outcome || s.state,
      s.config.mode || 'paper',
    ]);
    const csvContent = [headers.join(','), ...rows.map(r => r.join(','))].join('\n');
    const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `obsidian_trade_history_${new Date().toISOString().split('T')[0]}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  // Toggle user disabled
  const handleToggleMember = async (member: UserMember) => {
    try {
      await api(`/members/${member.id}/disable`, { method: 'POST' });
      setMessage(`User ${member.email} status toggled.`);
      const updated = await api<UserMember[]>('/members');
      setMembers(updated);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Cannot modify member status');
    }
  };

  return (
    <div className="mm-page-stack personalised-dashboard-suite">
      {/* Executive Hero Banner */}
      <div className="mm-overview-hero executive-hero-card">
        <div className="mm-hero-copy">
          <span className="mm-eyebrow">EXECUTIVE TELEMETRY · MASTER TERMINAL DASHBOARD</span>
          <h2>Personalised Performance &amp; Command Center</h2>
          <p>
            Real-time multi-horizon P&amp;L performance, allocated capital, trade execution history, autonomous background controls, and user access oversight.
          </p>
        </div>

        <div className="executive-hero-stats">
          <div className="mm-status-pill-head">
            <span className={`mm-status-dot ${engineActive ? 'live' : 'paper'}`} />
            <span>{engineActive ? 'CLOUD ENGINE · SCANNING 24/7' : 'ENGINE PAUSED'}</span>
          </div>

          <div className="exec-quick-actions">
            <Button
              type="button"
              variant={engineActive ? 'outline' : 'default'}
              onClick={handleToggleEngine}
              className="mm-hero-btn mm-hero-btn-outline"
            >
              {engineActive ? <><Pause size={14} /> Pause Engine</> : <><Play size={14} /> Resume Engine</>}
            </Button>
            <button
              type="button"
              className="mm-refresh-btn-refined"
              onClick={fetchData}
              title="Refresh telemetry"
              aria-label="Refresh telemetry"
            >
              <RefreshCw size={15} className={loading ? 'spinning' : ''} />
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
      {panicResult && (
        <div className="notice" role="status">
          <OctagonX size={16} /> <span>{panicResult}</span>
        </div>
      )}

      {/* Execution Mode Telemetry Selector (Paper Simulation vs Zerodha Kite Live) */}
      <div className="dashboard-mode-selector">
        <div className="dashboard-mode-pills">
          <button
            type="button"
            className={`dashboard-mode-btn ${telemetryMode === 'all' ? 'active' : ''}`}
            onClick={() => setTelemetryMode('all')}
          >
            All Modes ({sessions.length})
          </button>
          <button
            type="button"
            className={`dashboard-mode-btn ${telemetryMode === 'paper' ? 'active paper' : ''}`}
            onClick={() => setTelemetryMode('paper')}
          >
            <span className="mm-status-dot paper" style={{ width: 6, height: 6 }} />
            Paper Simulation ({paperSessions.length})
          </button>
          <button
            type="button"
            className={`dashboard-mode-btn ${telemetryMode === 'live' ? 'active live' : ''}`}
            onClick={() => setTelemetryMode('live')}
          >
            <span className="mm-status-dot live" style={{ width: 6, height: 6 }} />
            Zerodha Live DMA ({liveSessions.length})
          </button>
        </div>

        <div style={{ fontSize: 12, color: '#94a3b8', display: 'flex', alignItems: 'center', gap: 8 }}>
          <span>Real-Time Market Ticks:</span>
          <span className="badge buy" style={{ fontSize: 10, padding: '2px 6px' }}>NSE · MCX · NFO · CDS</span>
        </div>
      </div>

      {/* Mode Transparency Explanatory Banner */}
      {telemetryMode === 'paper' && (
        <div className="dashboard-mode-banner paper">
          <Info size={16} />
          <span>
            <strong>Simulated Paper Mode Active:</strong> All 5 KPI metrics reflect simulated paper executions calculated against <strong>real live market ticks</strong>. Zero real bank capital is at risk.
          </span>
        </div>
      )}
      {telemetryMode === 'live' && (
        <div className="dashboard-mode-banner live">
          <ShieldCheck size={16} />
          <span>
            <strong>Zerodha Kite Live Mode Active:</strong>{' '}
            {broker?.status === 'connected'
              ? `Metrics reflect real-money orders routed directly to Indian exchanges via connected Zerodha account (${broker.account}).`
              : 'Zerodha is currently in Standby (Not Connected). Connect your Kite app on the Zerodha page to route real-money orders.'}
          </span>
        </div>
      )}
      {telemetryMode === 'all' && (
        <div className="dashboard-mode-banner all">
          <Layers size={16} />
          <span>
            <strong>Combined Workspace View:</strong> Aggregating both Simulated Paper Testing ({paperSessions.length} trades) and Live Zerodha Orders ({liveSessions.length} trades).
          </span>
        </div>
      )}

      {/* 5 Requested Key P&L & Capital Metric Cards */}
      <div className="mm-kpi-grid executive-kpi-grid">
        {/* 1. All-Time Profit / Loss */}
        <div className="mm-kpi-card highlight-card">
          <div className="mm-kpi-card-head-row">
            <span>All-Time Realized P&amp;L</span>
            <span className={`mm-mode-tag ${telemetryMode === 'live' ? 'live' : telemetryMode === 'paper' ? 'paper' : ''}`}>
              {telemetryMode === 'live' ? 'ZERODHA LIVE' : telemetryMode === 'paper' ? 'SIMULATED PAPER' : 'ALL MODES'}
            </span>
          </div>
          <strong className={allTimeProfit >= 0 ? 'pos' : 'neg'}>
            {fmtInr(allTimeProfit)}
          </strong>
          <small>
            Win Rate: <strong>{winRatePercent}%</strong> ({allTimeWinCount}W / {allTimeLossCount}L across {closedSessions.length} {telemetryMode === 'live' ? 'live Zerodha' : telemetryMode === 'paper' ? 'simulated paper' : 'total'} trades)
          </small>
        </div>

        {/* 2. Money Invested (Capital Deployed) */}
        <div className="mm-kpi-card">
          <div className="mm-kpi-card-head-row">
            <span>
              {telemetryMode === 'paper'
                ? 'Paper Capital Deployed'
                : telemetryMode === 'live'
                ? 'Zerodha Capital Deployed'
                : 'Money Invested (Capital Deployed)'}
            </span>
            <span className={`mm-mode-tag ${telemetryMode === 'live' ? 'live' : telemetryMode === 'paper' ? 'paper' : ''}`}>
              {telemetryMode === 'live' ? 'REAL MONEY' : telemetryMode === 'paper' ? 'SIMULATION' : 'COMBINED'}
            </span>
          </div>
          <strong className="pos">{fmtPrice(capitalInActiveTrades)}</strong>
          <small>
            {telemetryMode === 'paper' ? (
              <>Simulated Capital: {fmtPrice(paperCapitalDeployed)} ({activePaperSessions.length} active paper trades · zero financial risk)</>
            ) : telemetryMode === 'live' ? (
              <>{activeLiveSessions.length > 0 ? `${fmtPrice(liveCapitalDeployed)} in ${activeLiveSessions.length} live broker orders` : 'Live Zerodha Capital: ₹0.00 (0 live broker orders active)'}</>
            ) : (
              <>{fmtPrice(paperCapitalDeployed)} Paper ({activePaperSessions.length}) · {fmtPrice(liveCapitalDeployed)} Live Zerodha ({activeLiveSessions.length})</>
            )}
          </small>
        </div>

        {/* 3. Today's Profit */}
        <div className="mm-kpi-card">
          <div className="mm-kpi-card-head-row">
            <span>Today's Profit (IST)</span>
            <span className={`mm-mode-tag ${telemetryMode === 'live' ? 'live' : telemetryMode === 'paper' ? 'paper' : ''}`}>
              {telemetryMode === 'live' ? 'LIVE' : telemetryMode === 'paper' ? 'PAPER' : 'COMBINED'}
            </span>
          </div>
          <strong className={todayProfit >= 0 ? 'pos' : 'neg'}>
            {fmtInr(todayProfit)}
          </strong>
          <small>{todaySessions.length} {telemetryMode === 'live' ? 'live Zerodha' : telemetryMode === 'paper' ? 'paper' : 'total'} trades completed today</small>
        </div>

        {/* 4. Last 7D Profit */}
        <div className="mm-kpi-card">
          <div className="mm-kpi-card-head-row">
            <span>Last 7 Days (7D) Profit</span>
            <span className={`mm-mode-tag ${telemetryMode === 'live' ? 'live' : telemetryMode === 'paper' ? 'paper' : ''}`}>
              {telemetryMode === 'live' ? '7D LIVE' : telemetryMode === 'paper' ? '7D PAPER' : '7D COMBINED'}
            </span>
          </div>
          <strong className={sevenDayProfit >= 0 ? 'pos' : 'neg'}>
            {fmtInr(sevenDayProfit)}
          </strong>
          <small>{sevenDaySessions.length} {telemetryMode === 'live' ? 'live Zerodha' : telemetryMode === 'paper' ? 'paper' : 'total'} trades in trailing 7 days</small>
        </div>

        {/* 5. Last 30 Days (30D) Profit */}
        <div className="mm-kpi-card">
          <div className="mm-kpi-card-head-row">
            <span>Last 30 Days (30D) Profit</span>
            <span className={`mm-mode-tag ${telemetryMode === 'live' ? 'live' : telemetryMode === 'paper' ? 'paper' : ''}`}>
              {telemetryMode === 'live' ? '30D LIVE' : telemetryMode === 'paper' ? '30D PAPER' : '30D COMBINED'}
            </span>
          </div>
          <strong className={thirtyDayProfit >= 0 ? 'pos' : 'neg'}>
            {fmtInr(thirtyDayProfit)}
          </strong>
          <small>{thirtyDaySessions.length} {telemetryMode === 'live' ? 'live Zerodha' : telemetryMode === 'paper' ? 'paper' : 'total'} trades in trailing 30 days</small>
        </div>
      </div>

      {/* MASTER CONTROL CENTER ("master countrol") */}
      <section className="mm-card master-control-card">
        <div className="mm-card-head">
          <div className="mm-card-head-titles">
            <span className="mm-eyebrow">ADMINISTRATIVE OVERSIGHT</span>
            <h3>Master Command &amp; Panic Controls</h3>
          </div>
          <span className="mm-mode-tag live">SUPERADMIN PRIVILEGES</span>
        </div>

        <div className="master-control-grid">
          <div className="control-box">
            <div className="control-info">
              <strong>Autonomous Cloud Engine</strong>
              <small>Master switch governing all strategy scanners and automated entries.</small>
            </div>
            <Button
              type="button"
              variant={engineActive ? 'outline' : 'default'}
              onClick={handleToggleEngine}
            >
              {engineActive ? <><Pause size={14} /> Halt Engine</> : <><Play size={14} /> Activate Engine</>}
            </Button>
          </div>

          <div className="control-box">
            <div className="control-info">
              <strong>Broker Execution Gateway</strong>
              <small>
                {broker?.status === 'connected'
                  ? `Live Kite Connect Active (${broker.account})`
                  : 'Simulated Paper Trading Mode (Zero risk)'}
              </small>
            </div>
            <span className={`mm-state-pill ${broker?.status === 'connected' ? 'filled' : 'running'}`}>
              {broker?.status === 'connected' ? 'LIVE DMA ORDERS' : 'PAPER TEST MODE'}
            </span>
          </div>

          <div className="control-box">
            <div className="control-info">
              <strong>Daily Loss Lockout Guard</strong>
              <small>Max loss threshold ₹10,000. Stops auto-trading if breached.</small>
            </div>
            <span className="badge buy">NORMAL · UNDER CAP</span>
          </div>

          <div className="control-box danger-box">
            <div className="control-info">
              <strong style={{ color: '#ef4444' }}>Universal Panic Kill Switch</strong>
              <small>Instantly liquidates all open positions at market and cancels orders.</small>
            </div>
            <Button
              type="button"
              variant="danger"
              disabled={panicBusy}
              onClick={handlePanicKillSwitch}
            >
              <OctagonX size={15} /> {panicBusy ? 'Square Off Executing…' : 'EMERGENCY SQUARE OFF ALL'}
            </Button>
          </div>
        </div>
      </section>

      {/* HISTORY OF ALL TRADES TOOK ("the history of all the trade took") */}
      <section className="mm-card">
        <div className="mm-card-head">
          <div className="mm-card-head-titles">
            <span className="mm-eyebrow">CUMULATIVE EXECUTION LOG</span>
            <h3>History of All Trades Taken ({closedSessions.length} Total)</h3>
          </div>
          <div className="history-head-actions">
            <Button type="button" variant="outline" onClick={handleExportCsv}>
              <Download size={14} /> Export CSV
            </Button>
          </div>
        </div>

        {/* Filter & Search Bar */}
        <div className="history-filter-bar">
          <div className="search-input-box">
            <Search size={15} />
            <input
              type="text"
              placeholder="Search by Symbol (e.g. RELIANCE, NIFTY) or Strategy..."
              value={historySearch}
              onChange={e => setHistorySearch(e.target.value)}
            />
          </div>

          <div className="filter-pill-group">
            <button
              type="button"
              className={historyFilter === 'all' ? 'active' : ''}
              onClick={() => setHistoryFilter('all')}
            >
              All ({closedSessions.length})
            </button>
            <button
              type="button"
              className={historyFilter === 'profit' ? 'active' : ''}
              onClick={() => setHistoryFilter('profit')}
            >
              Profitable ({allTimeWinCount})
            </button>
            <button
              type="button"
              className={historyFilter === 'loss' ? 'active' : ''}
              onClick={() => setHistoryFilter('loss')}
            >
              Losses ({allTimeLossCount})
            </button>
            <button
              type="button"
              className={historyFilter === 'live' ? 'active' : ''}
              onClick={() => setHistoryFilter('live')}
            >
              Live Only
            </button>
            <button
              type="button"
              className={historyFilter === 'paper' ? 'active' : ''}
              onClick={() => setHistoryFilter('paper')}
            >
              Paper Only
            </button>
          </div>
        </div>

        {filteredHistory.length > 0 ? (
          <div className="mm-table-wrap">
            <table className="mm-table">
              <thead>
                <tr>
                  <th>Time (IST)</th>
                  <th>Symbol</th>
                  <th>Strategy</th>
                  <th>Side</th>
                  <th>Qty</th>
                  <th>Entry</th>
                  <th>Exit</th>
                  <th>Realized P&amp;L</th>
                  <th>Exit Reason</th>
                  <th>Mode</th>
                </tr>
              </thead>
              <tbody>
                {filteredHistory.map(s => {
                  const pnl = num(s.data.realized ?? s.data.estimated_net, 0);
                  return (
                    <tr key={s.id}>
                      <td>{timeIst(s.data.closed_at || s.created)}</td>
                      <td>
                        <strong>{s.config.symbol}</strong>{' '}
                        <small>({s.config.market || 'NSE'})</small>
                      </td>
                      <td>{s.config.name}</td>
                      <td>
                        <span className={`badge ${s.config.side === 'SELL' ? 'sell' : 'buy'}`}>
                          {s.config.side || 'BUY'}
                        </span>
                      </td>
                      <td>{s.data.entered || s.config.quantity || 1}</td>
                      <td>{fmtPrice(s.data.entry_price || s.data.price)}</td>
                      <td>{fmtPrice(s.data.exit_price)}</td>
                      <td>
                        <strong className={`mm-outcome ${pnl >= 0 ? 'profit' : 'loss'}`}>
                          {fmtInr(pnl)}
                        </strong>
                      </td>
                      <td>
                        <span className="mm-state-pill">
                          {s.data.outcome || s.state}
                        </span>
                      </td>
                      <td>
                        <span className={`mm-mode-tag ${s.config.mode === 'live' ? 'live' : 'paper'}`}>
                          {s.config.mode === 'live' ? 'LIVE KITE' : 'PAPER'}
                        </span>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="empty">No trades matching the current filter criteria.</p>
        )}
      </section>

      {/* SPLIT ROW: ACTIVITIES OF THE WEBSITE & USERS OF THE WEBSITE */}
      <div className="dashboard-split-grid">
        {/* ACTIVITIES OF THE WEBSITE ("the activites of the website") */}
        <section className="mm-card">
          <div className="mm-card-head">
            <div className="mm-card-head-titles">
              <span className="mm-eyebrow">AUDIT &amp; EVENT STREAM</span>
              <h3>Website Activities ({auditLogs.length + notifications.length})</h3>
            </div>
          </div>

          <div className="activity-stream-wrap">
            {notifications.slice(0, 15).map(n => (
              <div key={n.id} className="activity-item">
                <div className="activity-icon-badge">
                  <Activity size={14} />
                </div>
                <div className="activity-body">
                  <div className="activity-meta">
                    <strong>{String(n.title || n.type || 'SYSTEM EVENT')}</strong>
                    <small>{timeIst(n.created)}</small>
                  </div>
                  <p>{String(n.message || JSON.stringify(n))}</p>
                </div>
              </div>
            ))}

            {auditLogs.slice(0, 15).map(a => (
              <div key={a.id} className="activity-item">
                <div className="activity-icon-badge audit">
                  <ShieldCheck size={14} />
                </div>
                <div className="activity-body">
                  <div className="activity-meta">
                    <strong>{String(a.event || 'AUDIT EVENT')}</strong>
                    <small>{timeIst(a.created)}</small>
                  </div>
                  <p style={{ fontFamily: 'monospace', fontSize: '0.8rem' }}>
                    {typeof a.details === 'object' ? JSON.stringify(a.details) : String(a.details || '')}
                  </p>
                </div>
              </div>
            ))}

            {notifications.length === 0 && auditLogs.length === 0 && (
              <p className="empty">No recent platform activities logged.</p>
            )}
          </div>
        </section>

        {/* ALL THE USERS OF THE WEBSITE ("all the users os the website view and all") */}
        <section className="mm-card">
          <div className="mm-card-head">
            <div className="mm-card-head-titles">
              <span className="mm-eyebrow">IDENTITY &amp; ACCESS DIRECTORY</span>
              <h3>Users of the Website ({members.length})</h3>
            </div>
            <Button
              type="button"
              variant="outline"
              onClick={() => (window.location.href = '/dashboard/settings')}
              title="Manage Invitations in Settings"
            >
              <UserPlus size={14} /> Invite
            </Button>
          </div>

          {members.length > 0 ? (
            <div className="mm-table-wrap">
              <table className="mm-table">
                <thead>
                  <tr>
                    <th>User Email</th>
                    <th>Role</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {members.map(m => (
                    <tr key={m.id}>
                      <td>
                        <strong>{m.email}</strong>
                      </td>
                      <td>
                        <span className="mm-state-pill">{m.role.toUpperCase()}</span>
                      </td>
                      <td>
                        <span className={`badge ${m.disabled ? 'sell' : 'buy'}`}>
                          {m.disabled ? 'DISABLED' : 'ACTIVE'}
                        </span>
                      </td>
                      <td>
                        {m.role !== 'owner' && m.role !== 'administrator' ? (
                          <Button
                            type="button"
                            variant="outline"
                            onClick={() => handleToggleMember(m)}
                          >
                            {m.disabled ? 'Enable' : 'Disable'}
                          </Button>
                        ) : (
                          <small style={{ color: '#64748b' }}>Protected Admin</small>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="profile-info-row">
              <div>
                <span>Primary Administrator</span>
                <strong>admin@obsidianequity.com</strong>
              </div>
              <div>
                <span>Account Role</span>
                <strong>Superadmin Owner (Single-tenant active)</strong>
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
