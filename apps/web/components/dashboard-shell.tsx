"use client";
import Link from 'next/link';
import {usePathname} from 'next/navigation';
import {useEffect,useState} from 'react';
import {
  LayoutDashboard,ChartNoAxesCombined,Layers,Activity,Link2,
  BarChart3,Settings,ChevronRight,LogOut,Menu,X,OctagonX,AlertTriangle,
  CheckCircle2,PanelLeftClose,PanelLeftOpen,TrendingUp
} from 'lucide-react';
import {Brand} from './public-nav';
import {sections,topSections,bottomSections,titles,shortTitles,route} from '@/lib/navigation';
import {api, type BrokerStatus} from '@/lib/api';
import {Button} from './ui/button';

const iconMap: Record<string, React.ComponentType<{size?: number; className?: string}>> = {
  overview: LayoutDashboard,
  markets: ChartNoAxesCombined,
  trade: Layers,
  'stock-auto-trade': TrendingUp,
  sessions: Activity,
  zerodha: Link2,
  'master-dashboard': BarChart3,
  settings: Settings,
};

export default function DashboardShell({children}: {children: React.ReactNode}) {
  const path = usePathname();
  const slug = path.split('/')[2] || 'overview';
  const section = sections.find(s => s.pages.includes(slug)) || sections[0];
  const [email, setEmail] = useState('');
  const [broker, setBroker] = useState<BrokerStatus | null>(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(false);
  const [collapsed, setCollapsed] = useState(false);

  // Initialize and persist sidebar collapsed state
  useEffect(() => {
    try {
      const saved = localStorage.getItem('obsidian_sidebar_collapsed');
      if (saved === 'true') setCollapsed(true);
    } catch {
      // ignore SSR/storage restrictions
    }
  }, []);

  const toggleCollapsed = () => {
    setCollapsed(prev => {
      const next = !prev;
      try {
        localStorage.setItem('obsidian_sidebar_collapsed', String(next));
      } catch {
        // ignore
      }
      return next;
    });
  };

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'b') {
        e.preventDefault();
        toggleCollapsed();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  // Universal Square Off All modal state
  const [showSquareOffModal, setShowSquareOffModal] = useState(false);
  const [squareOffBusy, setSquareOffBusy] = useState(false);
  const [squareOffResult, setSquareOffResult] = useState<{message: string; requested: number} | null>(null);
  const [squareOffError, setSquareOffError] = useState('');

  useEffect(() => {
    api<{email: string}>('/me')
      .then(r => setEmail(r.email))
      .catch(e => setError(e.message));
    api<BrokerStatus>('/broker')
      .then(setBroker)
      .catch(() => null);
  }, []);

  useEffect(() => {
    setOpen(false);
  }, [path]);

  useEffect(() => {
    if (!open && !showSquareOffModal) return;
    const close = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false);
        if (!squareOffBusy) setShowSquareOffModal(false);
      }
    };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [open, showSquareOffModal, squareOffBusy]);

  async function handleConfirmSquareOff() {
    setSquareOffBusy(true);
    setSquareOffError('');
    setSquareOffResult(null);
    try {
      const res = await api<{message: string; requested: number}>('/positions/square-off-all', {
        method: 'POST'
      });
      setSquareOffResult(res);
    } catch (e) {
      setSquareOffError(e instanceof Error ? e.message : 'Failed to request emergency exits');
    } finally {
      setSquareOffBusy(false);
    }
  }

  if (error) {
    return (
      <main className="auth-required">
        <Brand />
        <h1>Access your workspace.</h1>
        <p>{error}</p>
        <Link className="button primary" href="/login">Sign in →</Link>
      </main>
    );
  }

  return (
    <div className={`dashboard organized-workspace ${collapsed ? 'sidebar-collapsed' : ''}`}>
      {open && <button className="nav-scrim" aria-label="Close navigation" onClick={() => setOpen(false)} />}
      <aside id="workspace-navigation" className={'sidebar ' + (open ? 'mobile-open' : '')}>
        <div className="sidebar-top-header">
          <Brand />
          <button
            type="button"
            className="sidebar-collapse-toggle inside-sidebar"
            onClick={toggleCollapsed}
            title="Collapse sidebar (Ctrl+B)"
            aria-label="Collapse sidebar"
          >
            <PanelLeftClose size={18} />
          </button>
        </div>

        <div className="sidebar-scroll-body">
          {/* Top 4 Workspace items + Dedicated Zerodha */}
          <div className="nav-caption">TRADING WORKSPACE</div>
        <nav aria-label="Trading workspace navigation" className="nav-group-top">
          {topSections.map(s => {
            const Icon = iconMap[s.home] || LayoutDashboard;
            const isZerodha = s.home === 'zerodha';
            return (
              <Link
                aria-current={s === section ? 'page' : undefined}
                className={s === section ? 'active' : ''}
                href={route(s.home)}
                key={s.home}
                onClick={() => setOpen(false)}
              >
                <Icon size={18} />
                <span>{s.label}</span>
                {isZerodha && (
                  <span
                    className={`sidebar-kite-indicator ${broker?.status === 'connected' ? 'live' : 'paper'}`}
                    title={broker?.status === 'connected' ? `Connected: ${broker.account}` : 'Paper Mode Active'}
                  />
                )}
                <ChevronRight size={14} className="nav-arrow" />
              </Link>
            );
          })}
        </nav>

        {/* Bottom Management & Controls: Master Dashboard + Settings */}
        <div className="nav-caption nav-caption-admin">MANAGEMENT &amp; CONTROLS</div>
        <nav aria-label="Management navigation" className="nav-group-bottom">
          {bottomSections.map(s => {
            const Icon = iconMap[s.home] || Settings;
            return (
              <Link
                aria-current={s === section ? 'page' : undefined}
                className={s === section ? 'active' : ''}
                href={route(s.home)}
                key={s.home}
                onClick={() => setOpen(false)}
              >
                <Icon size={18} />
                <span>{s.label}</span>
                <ChevronRight size={14} className="nav-arrow" />
              </Link>
            );
          })}
        </nav>

        <div className="nav-help">
          <span className="status-dot" />{' '}
          {broker?.status === 'connected' ? `Zerodha Live (${broker.account})` : 'Hybrid · Paper Default'}
          <small>
            {broker?.status === 'connected'
              ? 'Paper & real-money execution ready.'
              : 'Real market data active. Connect Kite for live orders.'}
          </small>
          </div>
        </div>

        <div className="sidebar-bottom">
          <span className="avatar">{email[0]?.toUpperCase() || '…'}</span>
          <div>
            <strong title={email}>{email || 'Loading account…'}</strong>
            <small>Administrator</small>
          </div>
          <button
            aria-label="Sign out"
            onClick={() =>
              api('/auth/logout', {method: 'POST'})
                .then(() => (location.href = '/login'))
                .catch(e => setError(e.message))
            }
          >
            <LogOut size={17} />
          </button>
        </div>
      </aside>

      <div className="dashboard-main">
        <header className="dashboard-header">
          <button
            className="mobile-menu"
            aria-label={open ? 'Close menu' : 'Open menu'}
            aria-expanded={open}
            aria-controls="workspace-navigation"
            onClick={() => setOpen(!open)}
          >
            {open ? <X /> : <Menu />}
          </button>

          {/* ChatGPT-style Sidebar Expand Button (only rendered when sidebar is collapsed) */}
          {collapsed && (
            <button
              type="button"
              className="sidebar-collapse-toggle desktop-toggle"
              onClick={toggleCollapsed}
              title="Expand sidebar (Ctrl+B)"
              aria-label="Expand sidebar"
            >
              <PanelLeftOpen size={18} />
            </button>
          )}

          <div className="header-breadcrumbs">
            <span>{section.label}</span>
            {slug !== section.home && (
              <>
                <ChevronRight size={14} />
                <strong>{shortTitles[slug] || titles[slug]}</strong>
              </>
            )}
          </div>

          <div className="header-actions-group">
            <button
              type="button"
              className="square-off-header-btn"
              onClick={() => {
                setSquareOffResult(null);
                setSquareOffError('');
                setShowSquareOffModal(true);
              }}
              title="Emergency Panic Kill Switch: Square Off All Open Positions & Halt All Entries"
            >
              <OctagonX size={15} />
              <span>KILL SWITCH</span>
            </button>
            <span className={`mode-pill ${broker?.status === 'connected' ? 'live' : ''}`}>
              {broker?.status === 'connected' ? `KITE LIVE · ${broker.account}` : 'PAPER TEST · REAL DATA'}
            </span>
          </div>
        </header>

        <main className="workspace" id="main-content">
          {email ? children : <p className="loading">Loading your workspace…</p>}
        </main>
      </div>

      {/* Universal Square Off All Confirmation Modal */}
      {showSquareOffModal && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="square-off-title">
          <div className="modal-card square-off-dialog">
            <div className="modal-head">
              <div className="modal-danger-badge">
                <AlertTriangle size={20} />
              </div>
              <div>
                <h3 id="square-off-title">EMERGENCY KILL SWITCH: SQUARE OFF ALL</h3>
                <p>Universal Emergency Exit Protocol</p>
              </div>
            </div>

            <div className="modal-body-warning">
              <p>
                <strong>Warning:</strong> This will instantly trigger market exit orders for{' '}
                <strong>EVERY open intraday position across all markets</strong> (Equities, Index Futures, Index Options, MCX Commodities &amp; Currency), and halt all active auto-trade bots.
              </p>
              <ul>
                <li>Active market entries will be stopped immediately.</li>
                <li>All pending broker limit &amp; SL-M orders will be cancelled.</li>
                <li>Open positions will be aggressively liquidated at current market price.</li>
              </ul>
            </div>

            {squareOffError && (
              <div className="modal-alert-error" role="alert">
                <AlertTriangle size={15} />
                <span>{squareOffError}</span>
              </div>
            )}

            {squareOffResult && (
              <div className="modal-alert-success" role="status">
                <CheckCircle2 size={15} />
                <span>{squareOffResult.message} ({squareOffResult.requested} exits submitted)</span>
              </div>
            )}

            <div className="modal-actions-row">
              <Button
                type="button"
                variant="outline"
                disabled={squareOffBusy}
                onClick={() => setShowSquareOffModal(false)}
              >
                Cancel / Keep Running
              </Button>
              <Button
                type="button"
                variant="danger"
                disabled={squareOffBusy}
                onClick={handleConfirmSquareOff}
              >
                {squareOffBusy ? 'Liquidating All Positions…' : 'CONFIRM PANIC SQUARE OFF NOW'}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
