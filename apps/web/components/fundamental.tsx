"use client";
import { useEffect, useState, useCallback } from 'react';
import Link from 'next/link';
import {
  ShieldCheck, ShieldAlert, Clock, TrendingUp, AlertTriangle,
  CheckCircle2, RefreshCw, OctagonX, Check, Lock, ArrowUpRight
} from 'lucide-react';
import { api } from '@/lib/api';
import { Button } from './ui/button';

type Plan = {
  active: boolean;
  open_time: string;
  close_time: string;
  daily_target: string;
  daily_loss: string;
  volume_enabled: boolean;
  minimum_volume: number;
  ma_enabled: boolean;
  ma_period: number;
};

type SessionSummary = {
  id: string;
  state: string;
  quantity: number;
  residual: number;
  realized: string;
  unrealized: string;
  fees: string;
  estimated_net: string;
  protective_action: string | null;
  created: string;
};

type FundamentalResponse = {
  config: Plan;
  saved: boolean;
  active: boolean;
  automatic_enforcement: boolean;
  status: string;
  today: string;
  ist_time: string;
  account_pnl: {
    realized: string;
    unrealized: string;
    fees: string;
    net: string;
  };
  lockout: {
    date: string;
    reason: string;
    locked_at: string;
    net: string;
  } | null;
  managed_sessions: {
    total_active: number;
    open_positions: number;
    sessions: SessionSummary[];
  };
};

const defaults: Plan = {
  active: false,
  open_time: '09:00',
  close_time: '23:15',
  daily_target: '1000',
  daily_loss: '1000',
  volume_enabled: false,
  minimum_volume: 100000,
  ma_enabled: false,
  ma_period: 10
};

export default function Fundamental() {
  const [data, setData] = useState<FundamentalResponse | null>(null);
  const [plan, setPlan] = useState<Plan>(defaults);
  const [isEditing, setIsEditing] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const [confirmExit, setConfirmExit] = useState(false);
  const [confirmReset, setConfirmReset] = useState(false);

  const refresh = useCallback(async (forcePlanSync = false) => {
    try {
      const res = await api<FundamentalResponse>('/fundamental');
      setData(res);
      if (!isEditing || forcePlanSync) {
        setPlan(res.config);
      }
      setError('');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to load Fundamental plan');
    } finally {
      setLoaded(true);
    }
  }, [isEditing]);

  useEffect(() => {
    void refresh();
    const timer = setInterval(() => void refresh(), 4000);
    return () => clearInterval(timer);
  }, [refresh]);

  const update = <K extends keyof Plan>(k: K, v: Plan[K]) => {
    setIsEditing(true);
    setPlan(p => ({ ...p, [k]: v }));
    setMessage('');
  };

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      const res = await api<{ message: string; active: boolean }>('/fundamental', {
        method: 'POST',
        body: JSON.stringify(plan)
      });
      setMessage(res.message);
      setIsEditing(false);
      await refresh(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Save failed');
    } finally {
      setBusy(false);
    }
  }

  async function toggleEnforcement() {
    setBusy(true);
    setError('');
    try {
      const res = await api<{ message: string; active: boolean }>('/fundamental/toggle', {
        method: 'POST'
      });
      setMessage(res.message);
      await refresh(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Toggle failed');
    } finally {
      setBusy(false);
    }
  }

  async function resetLockout() {
    setBusy(true);
    setError('');
    try {
      const res = await api<{ message: string }>('/fundamental/reset-lockout', {
        method: 'POST'
      });
      setMessage(res.message);
      setConfirmReset(false);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Lockout reset failed');
    } finally {
      setBusy(false);
    }
  }

  async function exitAll() {
    setBusy(true);
    setError('');
    try {
      const res = await api<{ message: string }>('/fundamental/exit-all', {
        method: 'POST'
      });
      setMessage(res.message);
      setConfirmExit(false);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Exit request failed');
    } finally {
      setBusy(false);
    }
  }

  const pnl = data?.account_pnl || { realized: '0', unrealized: '0', fees: '0', net: '0' };
  const lockout = data?.lockout;
  const status = data?.status || 'INACTIVE';
  const isActive = plan.active;
  const sessions = data?.managed_sessions?.sessions || [];

  return (
    <div className="fundamental-page">
      <div className="page-heading">
        <div>
          <div className="eyebrow">DAILY GUARDRAILS / PAPER EXECUTION</div>
          <h1>Fundamental</h1>
          <p>Enforce account-wide daily limits, IST session hours, and stock conditions across managed paper sessions.</p>
        </div>
        <div className="actions" style={{ flexWrap: 'wrap', gap: 10 }}>
          <Button variant="outline" onClick={() => void refresh()} aria-label="Refresh Fundamental">
            <RefreshCw size={15} />
          </Button>
          <Button
            variant={isActive ? 'outline' : 'default'}
            disabled={busy || !loaded}
            onClick={() => void toggleEnforcement()}
            style={{ whiteSpace: 'nowrap' }}
          >
            {isActive ? <ShieldCheck size={16} /> : <ShieldAlert size={16} />}
            {isActive ? 'Enforcement: Active' : 'Activate Paper Enforcement'}
          </Button>
          <Link className="button outline" href="/dashboard/open-positions" style={{ whiteSpace: 'nowrap' }}>
            View positions →
          </Link>
        </div>
      </div>

      {/* Real-time Status Card */}
      {lockout ? (
        <div className="notice" style={{ borderColor: '#8b2635', background: '#1c0e12', color: '#ffb3ba' }}>
          <div style={{ display: 'flex', alignItems: 'flex-start', justifyContent: 'space-between', gap: 16 }}>
            <div>
              <strong style={{ display: 'flex', alignItems: 'center', gap: 8, fontSize: 16 }}>
                <Lock size={18} /> Daily Lockout Active · {lockout.reason.replaceAll('_', ' ')}
              </strong>
              <p style={{ margin: '6px 0 0', fontSize: 14 }}>
                Daily limit reached today ({data?.today} IST). New entries are stopped and sessions were requested to exit.
                Persists across worker restarts. Resets automatically at 00:00:00 Asia/Kolkata tomorrow.
              </p>
            </div>
            {confirmReset ? (
              <div style={{ display: 'flex', gap: 8 }}>
                <Button variant="danger" disabled={busy} onClick={() => void resetLockout()}>
                  Confirm unlock
                </Button>
                <Button variant="outline" onClick={() => setConfirmReset(false)}>
                  Cancel
                </Button>
              </div>
            ) : (
              <Button variant="outline" disabled={busy} onClick={() => setConfirmReset(true)}>
                Reset today&apos;s lockout
              </Button>
            )}
          </div>
        </div>
      ) : isActive ? (
        <div className="notice" style={{ borderColor: '#2c4b75', background: '#0c1322', color: '#b9d2ff' }}>
          <strong style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <ShieldCheck size={17} /> Paper Mode Enforcement Active
          </strong>
          <p style={{ margin: '4px 0 0', fontSize: 14 }}>
            Trading worker actively evaluates your daily target, daily loss limit, and IST hours.
            Status: <strong>{status.replaceAll('_', ' ')}</strong> · IST Time: <strong>{data?.ist_time}</strong>.
          </p>
        </div>
      ) : (
        <div className="notice">
          <strong>Planning Mode</strong> Saved daily limits are currently stored as preferences. Click &ldquo;Activate Paper Enforcement&rdquo; to have the worker enforce these daily account-level guardrails.
        </div>
      )}

      {error && <div className="error" role="alert">{error}</div>}
      {message && <div className="notice" role="status">{message}</div>}

      {/* Account Daily P&L and Guardrail Metrics */}
      <div className="fundamental-metrics" style={{ margin: '24px 0' }}>
        <div className="panel" style={{ padding: 20 }}>
          <span style={{ color: '#a0a8be', fontSize: 13 }}>Daily Net P&L</span>
          <strong style={{ fontSize: 26, display: 'block', marginTop: 8, color: Number(pnl.net) >= 0 ? '#b6ffd1' : '#ff9ea8' }}>
            ₹ {pnl.net}
          </strong>
          <small style={{ color: '#8891a8', display: 'block', marginTop: 6, fontSize: 12 }}>
            Realized ₹ {pnl.realized} · Unrealized ₹ {pnl.unrealized} · Costs ₹ {pnl.fees}
          </small>
        </div>
        <div className="panel" style={{ padding: 20 }}>
          <span style={{ color: '#a0a8be', fontSize: 13 }}>Daily Profit Target</span>
          <strong style={{ fontSize: 26, display: 'block', marginTop: 8 }}>₹ {plan.daily_target}</strong>
          <small style={{ color: '#8891a8', display: 'block', marginTop: 6, fontSize: 12 }}>
            Account lockout at target
          </small>
        </div>
        <div className="panel" style={{ padding: 20 }}>
          <span style={{ color: '#a0a8be', fontSize: 13 }}>Daily Stop-Loss Limit</span>
          <strong style={{ fontSize: 26, display: 'block', marginTop: 8 }}>₹ {plan.daily_loss}</strong>
          <small style={{ color: '#8891a8', display: 'block', marginTop: 6, fontSize: 12 }}>
            Account lockout at max loss
          </small>
        </div>
        <div className="panel" style={{ padding: 20 }}>
          <span style={{ color: '#a0a8be', fontSize: 13 }}>IST Session Window</span>
          <strong style={{ fontSize: 26, display: 'block', marginTop: 8 }}>{plan.open_time} – {plan.close_time}</strong>
          <small style={{ color: '#8891a8', display: 'block', marginTop: 6, fontSize: 12 }}>
            Current: {data?.ist_time || '—'} IST · Rollover 00:00
          </small>
        </div>
      </div>

      <form onSubmit={save}>
        <fieldset disabled={!loaded || busy} style={{ border: 0, padding: 0, margin: 0 }}>
          <section className="panel">
            <h2>01 / Session hours · Asia/Kolkata</h2>
            <p>Define your active paper trading window in IST. Entries are paused before open time, and square-off is triggered at close time.</p>
            <div className="form-grid">
              <label>
                Open time · IST
                <input
                  type="time"
                  value={plan.open_time}
                  onChange={e => update('open_time', e.target.value)}
                  required
                />
              </label>
              <label>
                Close / square-off time · IST
                <input
                  type="time"
                  value={plan.close_time}
                  onChange={e => update('close_time', e.target.value)}
                  required
                />
              </label>
            </div>
            <div className="field-note" style={{ marginTop: 14 }}>
              Daily rollover: At 00:00:00 Asia/Kolkata, daily P&L and lockouts cleanly reset for the new IST calendar date.
            </div>
          </section>

          <section className="panel" style={{ marginTop: 24 }}>
            <h2>02 / Account-level daily profit & loss limits</h2>
            <p>Aggregated across all managed paper sessions for today. Distinct from per-strategy and per-trade stop-losses.</p>
            <div className="form-grid">
              <label>
                Daily profit target (₹)
                <input
                  type="number"
                  min="0.01"
                  max="100000000"
                  step="0.01"
                  list="daily-targets"
                  value={plan.daily_target}
                  onChange={e => update('daily_target', e.target.value)}
                  required
                />
              </label>
              <label>
                Daily stop-loss (₹)
                <input
                  type="number"
                  min="0.01"
                  max="100000000"
                  step="0.01"
                  value={plan.daily_loss}
                  onChange={e => update('daily_loss', e.target.value)}
                  required
                />
              </label>
            </div>
            <datalist id="daily-targets">
              {[1000, 1500, 2000, 3000, 4000, 5000, 6000, 7000, 8000, 9000, 10000, 15000, 20000, 25000, 50000].map(v => (
                <option key={v} value={v} />
              ))}
            </datalist>
            <div className="field-note" style={{ marginTop: 14 }}>
              Cost treatment: Net daily P&L accounts for realized trade P&L, mark-to-market unrealized P&L, and configured transaction fees.
            </div>
          </section>

          <section className="panel" style={{ marginTop: 24 }}>
            <h2>03 / Stock conditions & candle filters</h2>
            <p>Filters require validated candle data attached to strategies. The system never invents fake volume or uses synthetic ticks as stock candles.</p>
            <div className="form-grid">
              <label>
                Volume condition
                <select
                  value={String(plan.volume_enabled)}
                  onChange={e => update('volume_enabled', e.target.value === 'true')}
                >
                  <option value="false">Off</option>
                  <option value="true">Enforced on strategies with candle data</option>
                </select>
              </label>
              <label>
                Volume greater than
                <input
                  type="number"
                  min="1"
                  max="1000000000"
                  step="1"
                  value={plan.minimum_volume}
                  onChange={e => update('minimum_volume', Number(e.target.value))}
                  required
                />
              </label>
              <label>
                Price above moving average
                <select
                  value={String(plan.ma_enabled)}
                  onChange={e => update('ma_enabled', e.target.value === 'true')}
                >
                  <option value="false">Off</option>
                  <option value="true">Enforced on strategies with candle data</option>
                </select>
              </label>
              <label>
                Moving-average period
                <input
                  type="number"
                  min="2"
                  max="500"
                  step="1"
                  value={plan.ma_period}
                  onChange={e => update('ma_period', Number(e.target.value))}
                  required
                />
              </label>
            </div>
            <div className="field-note" style={{ marginTop: 14 }}>
              Provenance guarantee: If volume or moving average conditions are enabled and candle data is missing, entries pause safely.
            </div>
          </section>

          <div style={{ marginTop: 24, display: 'flex', gap: 14 }}>
            <Button type="submit">{busy ? 'Saving…' : 'Save Fundamental plan'}</Button>
            <Button
              type="button"
              variant="outline"
              disabled={busy}
              onClick={() => void toggleEnforcement()}
            >
              {isActive ? 'Deactivate enforcement' : 'Activate paper enforcement'}
            </Button>
          </div>
        </fieldset>
      </form>

      {/* Managed Sessions & Residual Quantities */}
      <section className="panel" style={{ marginTop: 32 }}>
        <div className="panel-heading">
          <h2>Managed paper sessions · Live reconciliation</h2>
          <span className="tag">{sessions.length} SESSIONS TODAY</span>
        </div>
        <p style={{ margin: '0 0 16px' }}>
          Positions are never marked completed until residual quantities are verified at zero by the simulation ledger.
        </p>

        {sessions.length > 0 ? (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Session ID</th>
                  <th>State</th>
                  <th>Residual Quantity</th>
                  <th>Realized</th>
                  <th>Unrealized</th>
                  <th>Estimated Net</th>
                  <th>Protective Action</th>
                </tr>
              </thead>
              <tbody>
                {sessions.map(s => {
                  const isFlat = s.state === 'COMPLETED' || (s.quantity === 0 && s.state !== 'ACTIVE');
                  const isExiting = s.state === 'EXITING' || s.state === 'RECONCILING';
                  return (
                    <tr key={s.id}>
                      <td style={{ fontFamily: 'monospace', fontSize: 13 }}>{s.id.slice(0, 12)}…</td>
                      <td>
                        <span className="tag" style={{ fontSize: 11 }}>
                          {s.state.replaceAll('_', ' ')}
                        </span>
                      </td>
                      <td>
                        {isFlat ? (
                          <strong style={{ color: '#88e0a8', display: 'flex', alignItems: 'center', gap: 6 }}>
                            <CheckCircle2 size={15} /> Flat confirmed (0)
                          </strong>
                        ) : isExiting ? (
                          <strong style={{ color: '#ffbe76' }}>
                            Exiting ({s.residual || s.quantity} pending)
                          </strong>
                        ) : (
                          <span>{s.quantity} units open</span>
                        )}
                      </td>
                      <td>₹ {s.realized}</td>
                      <td>₹ {s.unrealized}</td>
                      <td style={{ color: Number(s.estimated_net) >= 0 ? '#b6ffd1' : '#ff9ea8' }}>
                        ₹ {s.estimated_net}
                      </td>
                      <td>{s.protective_action?.replaceAll('_', ' ') || '—'}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="empty" style={{ padding: '24px 0' }}>
            <p>No managed paper sessions recorded for today yet.</p>
          </div>
        )}

        <div style={{ marginTop: 24, paddingTop: 20, borderTop: '1px solid #282a35' }}>
          <h3>Manual emergency paper exit</h3>
          <p>
            Immediately cancel pending entries and request the independent worker to exit all active simulated positions.
            Does not mutate live broker accounts.
          </p>
          {confirmExit ? (
            <div style={{ marginTop: 12 }}>
              <p style={{ color: '#ffb3ba', marginBottom: 12 }}>
                Confirm request to exit all managed paper sessions? Exits will process with simulated fills until residual quantity reaches zero.
              </p>
              <div className="actions">
                <Button variant="danger" disabled={busy} onClick={() => void exitAll()}>
                  Confirm paper exit
                </Button>
                <Button variant="outline" onClick={() => setConfirmExit(false)}>
                  Cancel
                </Button>
              </div>
            </div>
          ) : (
            <Button
              variant="danger"
              disabled={busy || !loaded}
              onClick={() => setConfirmExit(true)}
            >
              <OctagonX size={16} /> Exit all managed paper sessions
            </Button>
          )}
        </div>
      </section>
    </div>
  );
}
