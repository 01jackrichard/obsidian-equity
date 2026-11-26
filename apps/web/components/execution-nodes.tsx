'use client';

import { useEffect, useState, useCallback } from 'react';
import {
  Cpu,
  Laptop,
  Shield,
  Key,
  Copy,
  CheckCircle,
  AlertCircle,
  RefreshCw,
  Power,
  Trash2,
  Terminal,
  Server,
  Globe,
  Radio,
  Clock,
} from 'lucide-react';
import { api } from '@/lib/api';

interface DeviceItem {
  device_id: string;
  device_name: string;
  agent_version: string;
  os_info: string;
  public_ip: string;
  status: string;
  configured_role: string;
  is_lease_holder: boolean;
  broker_connected: boolean;
  active_sessions_count: number;
  last_heartbeat: string | null;
  registered_at: string;
  metrics: Record<string, any>;
}

interface ActiveLease {
  active_device_id?: string;
  fencing_token?: number;
  acquired_at?: string;
  expires_at?: string;
}

interface ActiveAuthorizedStrategy {
  id: string;
  state: string;
  symbol: string;
  mode: string;
  quantity: number;
  authorized_at: string;
}

export default function ExecutionNodesPage() {
  const [devices, setDevices] = useState<DeviceItem[]>([]);
  const [activeLease, setActiveLease] = useState<ActiveLease | null>(null);
  const [activeStrategies, setActiveStrategies] = useState<ActiveAuthorizedStrategy[]>([]);
  const [lastAuthorizedAt, setLastAuthorizedAt] = useState<string | null>(null);
  const [startCommand, setStartCommand] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [success, setSuccess] = useState('');
  
  const [pairingToken, setPairingToken] = useState<string | null>(null);
  const [tokenCopied, setTokenCopied] = useState(false);
  const [cmdCopied, setCmdCopied] = useState(false);
  const [tokenGenerating, setTokenGenerating] = useState(false);

  const loadDevices = useCallback(async () => {
    try {
      const data = await api<{
        devices: DeviceItem[];
        active_lease: ActiveLease;
        active_authorized_strategies?: ActiveAuthorizedStrategy[];
        last_authorized_at?: string | null;
      }>('/agent/devices');
      setDevices(data.devices || []);
      setActiveLease(data.active_lease || null);
      setActiveStrategies(data.active_authorized_strategies || []);
      setLastAuthorizedAt(data.last_authorized_at || null);
      setError('');
    } catch (err: any) {
      setError(err?.message || 'Failed to fetch registered execution devices.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDevices();
    const interval = setInterval(loadDevices, 10000);
    return () => clearInterval(interval);
  }, [loadDevices]);

  async function handleGeneratePairingToken() {
    setTokenGenerating(true);
    setError('');
    try {
      const res = await api<{ pairing_token: string; expires_in_minutes: number }>('/agent/pairing-token', {
        method: 'POST',
      });
      setPairingToken(res.pairing_token);
      setSuccess(`Generated pairing token. Valid for ${res.expires_in_minutes} minutes.`);
    } catch (err: any) {
      setError(err?.message || 'Failed to generate pairing token.');
    } finally {
      setTokenGenerating(false);
    }
  }

  async function handleActivate(deviceId: string) {
    setError('');
    try {
      const res = await api<{ message: string }>(`/agent/devices/${deviceId}/activate`, {
        method: 'POST',
      });
      setSuccess(res.message);
      await loadDevices();
    } catch (err: any) {
      setError(err?.message || 'Activation failed.');
    }
  }

  async function handleDeactivate(deviceId: string) {
    setError('');
    try {
      await api(`/agent/devices/${deviceId}/deactivate`, { method: 'POST' });
      setSuccess('Device put into STANDBY mode.');
      await loadDevices();
    } catch (err: any) {
      setError(err?.message || 'Deactivation failed.');
    }
  }

  async function handleStartAgent(deviceId: string) {
    setError('');
    try {
      const res = await api<{ prepared: boolean; command: string; script_command: string }>(
        `/agent/devices/${deviceId}/start-prepare`,
        { method: 'POST' }
      );
      setStartCommand(res.script_command || res.command);
      setSuccess('Execution node prepared. Run the manual start command on your laptop (no strategy is auto-authorized).');
      await loadDevices();
    } catch (err: any) {
      setError(err?.message || 'Failed to prepare agent start.');
    }
  }

  async function handleSafeStopAgent(deviceId: string) {
    setError('');
    try {
      const check = await api<{
        safe_to_stop: boolean;
        warning?: string | null;
        active_strategies: any[];
        open_orders: any[];
        open_positions: any[];
      }>(`/agent/devices/${deviceId}/stop-check`);

      let confirmedWithExposure = false;
      if (!check.safe_to_stop) {
        const ok = confirm(
          `WARNING — UNRESOLVED EXPOSURE DETECTED:\n\n${check.warning}\n\n` +
          `Active strategies: ${check.active_strategies.length}, ` +
          `Open orders: ${check.open_orders.length}, ` +
          `Open positions: ${check.open_positions.length}.\n\n` +
          `Stopping the agent will NOT close open broker positions. Are you sure you want to stop the Execution Agent?`
        );
        if (!ok) return;
        confirmedWithExposure = true;
      }

      const res = await api<{ message: string }>(`/agent/devices/${deviceId}/stop`, {
        method: 'POST',
        body: JSON.stringify({ confirm_with_exposure: confirmedWithExposure }),
      });
      setSuccess(res.message);
      await loadDevices();
    } catch (err: any) {
      setError(err?.message || 'Safe stop failed.');
    }
  }

  async function handleRevoke(deviceId: string) {
    if (!confirm('Are you sure you want to permanently revoke this execution device?')) {
      return;
    }
    setError('');
    try {
      await api(`/agent/devices/${deviceId}`, { method: 'DELETE' });
      setSuccess('Execution device revoked successfully.');
      await loadDevices();
    } catch (err: any) {
      setError(err?.message || 'Revocation failed.');
    }
  }

  function copyToClipboard(text: string, type: 'token' | 'cmd') {
    navigator.clipboard.writeText(text);
    if (type === 'token') {
      setTokenCopied(true);
      setTimeout(() => setTokenCopied(false), 2000);
    } else {
      setCmdCopied(true);
      setTimeout(() => setCmdCopied(false), 2000);
    }
  }

  return (
    <div className="mm-page-stack">
      {/* Hero / System Overview Banner */}
      <section className="mm-overview-hero">
        <div className="mm-hero-copy">
          <span className="mm-eyebrow">PORTABLE EXECUTION CONTROL PLANE</span>
          <h1>Execution Machines &amp; Dedicated Nodes</h1>
          <p>
            Your web interface and PostgreSQL remain safely hosted on Railway, while the automated
            trading worker runs locally on your dedicated Windows machine (e.g. Lenovo LOQ) with a static
            public IPv4 address for Zerodha Kite Connect IP-whitelisting.
          </p>
        </div>
        <div className="mm-hero-badges">
          <div className="mm-status-box live">
            <div className="mm-status-pill-head">
              <span className="mm-status-dot live" />
              <strong>
                {activeLease?.active_device_id ? 'EXECUTION LEASE ACTIVE' : 'AWAITING ACTIVE LEADER'}
              </strong>
            </div>
            <small>
              {activeLease?.active_device_id
                ? `Fencing Token #${activeLease.fencing_token} · 30s Auto-Renewal`
                : 'No device currently holds active trading lease'}
            </small>
          </div>
          <div className="mm-hero-cta">
            <button
              type="button"
              className="mm-hero-btn mm-hero-btn-primary"
              onClick={handleGeneratePairingToken}
              disabled={tokenGenerating}
            >
              <Key size={14} /> {tokenGenerating ? 'Generating...' : 'Pair New Machine'}
            </button>
            <button
              type="button"
              className="mm-hero-btn mm-hero-btn-outline"
              onClick={loadDevices}
            >
              <RefreshCw size={14} className={loading ? 'spinning' : ''} /> Refresh Status
            </button>
          </div>
        </div>
      </section>

      {error && <div className="error" role="alert">{error}</div>}
      {success && <div className="notice" role="status">{success}</div>}

      {/* User-Controlled Execution Summary */}
      <section className="mm-card" style={{ padding: '1rem' }}>
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '1rem' }}>
          <div>
            <small style={{ color: 'var(--text-muted)' }}>AGENT STATUS</small>
            <div style={{ fontWeight: 600, marginTop: '4px' }}>
              {devices[0]?.status || 'STOPPED'}
            </div>
          </div>
          <div>
            <small style={{ color: 'var(--text-muted)' }}>ACTIVE AUTHORIZED STRATEGIES</small>
            <div style={{ fontWeight: 600, marginTop: '4px' }}>
              {activeStrategies.length}
            </div>
          </div>
          <div>
            <small style={{ color: 'var(--text-muted)' }}>LAST USER AUTHORIZATION</small>
            <div style={{ fontWeight: 600, marginTop: '4px', fontSize: '0.85rem' }}>
              {lastAuthorizedAt ? new Date(lastAuthorizedAt).toLocaleString('en-IN') : 'None yet'}
            </div>
          </div>
          <div>
            <small style={{ color: 'var(--text-muted)' }}>EXECUTION LEASE OWNER</small>
            <div style={{ fontWeight: 600, marginTop: '4px', fontSize: '0.85rem', fontFamily: 'monospace' }}>
              {activeLease?.active_device_id ? `${activeLease.active_device_id.slice(0, 12)}... (#${activeLease.fencing_token})` : 'None (Stopped)'}
            </div>
          </div>
        </div>
        {startCommand && (
          <div style={{ marginTop: '0.9rem', padding: '0.75rem', borderRadius: '6px', background: 'rgba(0,0,0,0.35)', border: '1px solid var(--border)' }}>
            <small style={{ color: 'var(--text-muted)', display: 'block', marginBottom: '4px' }}>
              Run this command on your Windows laptop to start the agent manually:
            </small>
            <code style={{ fontSize: '0.8rem', color: '#60a5fa' }}>{startCommand}</code>
          </div>
        )}
      </section>

      {/* Pairing Token Callout Card */}
      {pairingToken && (
        <section className="mm-card" style={{ borderColor: 'rgba(59, 130, 246, 0.4)' }}>
          <div className="mm-card-head">
            <h3>Machine Pairing Token (Single-Use · Valid 15m)</h3>
          </div>
          <div style={{ padding: '0 1rem 1rem' }}>
            <p style={{ margin: '0 0 0.75rem', fontSize: '0.9rem', color: 'var(--text-muted)' }}>
              Copy this token and run the configure script in PowerShell on your local execution machine:
            </p>
            <div style={{ display: 'flex', gap: '0.5rem', alignItems: 'center', marginBottom: '0.75rem' }}>
              <input
                type="text"
                readOnly
                value={pairingToken}
                style={{
                  fontFamily: 'monospace',
                  background: 'rgba(0,0,0,0.3)',
                  border: '1px solid var(--border)',
                  color: 'var(--text-bright)',
                  padding: '0.5rem 0.75rem',
                  borderRadius: '6px',
                  flex: 1,
                  fontSize: '1rem',
                  letterSpacing: '1px',
                }}
              />
              <button
                type="button"
                className="button secondary"
                onClick={() => copyToClipboard(pairingToken, 'token')}
              >
                {tokenCopied ? <CheckCircle size={15} color="#10b981" /> : <Copy size={15} />}
                {tokenCopied ? 'Copied' : 'Copy Token'}
              </button>
            </div>
            <div style={{ background: 'rgba(0,0,0,0.4)', padding: '0.75rem 1rem', borderRadius: '6px', border: '1px solid var(--border)' }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.4rem' }}>
                <span style={{ fontSize: '0.75rem', color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.5px' }}>
                  Quick PowerShell Command:
                </span>
                <button
                  type="button"
                  style={{ background: 'transparent', border: 'none', color: 'var(--accent)', cursor: 'pointer', fontSize: '0.8rem', display: 'flex', alignItems: 'center', gap: '4px' }}
                  onClick={() => copyToClipboard(`.\\scripts\\configure.ps1`, 'cmd')}
                >
                  {cmdCopied ? <CheckCircle size={13} color="#10b981" /> : <Copy size={13} />}
                  {cmdCopied ? 'Copied' : 'Copy'}
                </button>
              </div>
              <code style={{ fontSize: '0.85rem', color: '#60a5fa' }}>
                cd C:\Work\Webtrade\services\local-execution-agent; .\scripts\configure.ps1
              </code>
            </div>
          </div>
        </section>
      )}

      {/* Registered Execution Devices Table */}
      <section className="mm-card">
        <div className="mm-card-head">
          <h3>Registered Execution Devices ({devices.length})</h3>
          <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
            Single Active Leader fenced via 30s lease
          </span>
        </div>
        <div className="mm-table-wrap">
          <table className="mm-table">
            <thead>
              <tr>
                <th>Machine &amp; Hardware ID</th>
                <th>Public IPv4</th>
                <th>Status / Role</th>
                <th>Broker &amp; Sessions</th>
                <th>Telemetry / Heartbeat</th>
                <th style={{ textAlign: 'right' }}>Actions</th>
              </tr>
            </thead>
            <tbody>
              {devices.map(dev => {
                const isLeader = dev.is_lease_holder;
                const st = (dev.status || 'STOPPED').toUpperCase();
                const isOnline = ['ACTIVE', 'CONNECTED', 'STARTING', 'STOPPING'].includes(st);
                const badgeColor =
                  st === 'ACTIVE' ? '#10b981' :
                  st === 'ERROR' ? '#ef4444' :
                  st === 'STOPPING' || st === 'STARTING' ? '#f59e0b' :
                  st === 'CONNECTED' ? '#3b82f6' : '#9ca3af';
                return (
                  <tr key={dev.device_id}>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                        <Laptop size={16} color={badgeColor} />
                        <div>
                          <strong>{dev.device_name}</strong>
                          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', fontFamily: 'monospace' }}>
                            {dev.device_id.slice(0, 18)}...
                          </div>
                        </div>
                      </div>
                    </td>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <Globe size={14} color="#60a5fa" />
                        <span style={{ fontFamily: 'monospace', fontWeight: 500 }}>
                          {dev.public_ip || '—'}
                        </span>
                      </div>
                      <small style={{ color: 'var(--text-muted)', fontSize: '0.7rem' }}>
                        Zerodha Whitelist
                      </small>
                    </td>
                    <td>
                      <span
                        className="mm-status-box"
                        style={{
                          display: 'inline-flex',
                          padding: '2px 8px',
                          fontSize: '0.75rem',
                          borderColor: badgeColor,
                          color: badgeColor,
                        }}
                      >
                        <span className="mm-status-dot" style={{ background: badgeColor }} /> {st}
                      </span>
                    </td>
                    <td>
                      <div style={{ fontSize: '0.85rem' }}>
                        <span>{dev.active_sessions_count} active session{dev.active_sessions_count === 1 ? '' : 's'}</span>
                      </div>
                      <small style={{ color: dev.broker_connected ? '#10b981' : 'var(--text-muted)', fontSize: '0.75rem' }}>
                        {dev.broker_connected ? '● Kite Connected' : '○ Broker Disconnected'}
                      </small>
                    </td>
                    <td>
                      <div style={{ fontSize: '0.8rem', color: 'var(--text-bright)' }}>
                        {dev.last_heartbeat ? new Date(dev.last_heartbeat).toLocaleTimeString('en-IN') : 'No heartbeat'}
                      </div>
                      <small style={{ color: 'var(--text-muted)', fontSize: '0.7rem' }}>
                        {dev.os_info} · v{dev.agent_version}
                      </small>
                    </td>
                    <td style={{ textAlign: 'right' }}>
                      <div style={{ display: 'inline-flex', gap: '6px' }}>
                        {!isOnline ? (
                          <button
                            type="button"
                            className="button primary"
                            style={{ padding: '4px 8px', fontSize: '0.75rem' }}
                            onClick={() => handleStartAgent(dev.device_id)}
                            title="Prepare manual start for Execution Agent"
                          >
                            <Power size={12} /> Start Execution Agent
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="button secondary"
                            style={{ padding: '4px 8px', fontSize: '0.75rem' }}
                            onClick={() => handleSafeStopAgent(dev.device_id)}
                            title="Run pre-stop exposure check and stop Execution Agent"
                          >
                            Stop Execution Agent
                          </button>
                        )}
                        <button
                          type="button"
                          className="button danger"
                          style={{ padding: '4px 8px', fontSize: '0.75rem' }}
                          onClick={() => handleRevoke(dev.device_id)}
                          title="Revoke device access"
                        >
                          <Trash2 size={12} />
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
              {devices.length === 0 && (
                <tr>
                  <td colSpan={6} className="empty">
                    No execution machines registered yet. Click &quot;Pair New Machine&quot; above to connect your local trading computer.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* Migration & Architecture Guide */}
      <section className="mm-card">
        <div className="mm-card-head">
          <h3>Portable Execution Architecture &amp; Migration Guide</h3>
        </div>
        <div style={{ padding: '0 1.25rem 1.25rem', color: 'var(--text-muted)', fontSize: '0.9rem', lineHeight: '1.6' }}>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(280px, 1fr))', gap: '1rem', marginTop: '0.5rem' }}>
            <div style={{ background: 'rgba(255,255,255,0.02)', padding: '1rem', borderRadius: '8px', border: '1px solid var(--border)' }}>
              <strong style={{ color: 'var(--text-bright)', display: 'block', marginBottom: '0.4rem' }}>
                1. Dedicated Execution Machine
              </strong>
              <span>
                Runs locally on Windows under Python 3.10+. Encrypts credentials with Windows DPAPI. Gated by a 30-second cloud lease token to guarantee that two machines cannot trade simultaneously.
              </span>
            </div>
            <div style={{ background: 'rgba(255,255,255,0.02)', padding: '1rem', borderRadius: '8px', border: '1px solid var(--border)' }}>
              <strong style={{ color: 'var(--text-bright)', display: 'block', marginBottom: '0.4rem' }}>
                2. Portability &amp; Secondary Machines
              </strong>
              <span>
                To migrate execution to another laptop or desktop (e.g. travel or backup machine), install the agent package, pair with a new token, and click &quot;Activate&quot;. The old machine smoothly steps down to Standby.
              </span>
            </div>
            <div style={{ background: 'rgba(255,255,255,0.02)', padding: '1rem', borderRadius: '8px', border: '1px solid var(--border)' }}>
              <strong style={{ color: 'var(--text-bright)', display: 'block', marginBottom: '0.4rem' }}>
                3. Zerodha Kite IP Whitelisting
              </strong>
              <span>
                Zerodha Kite Connect enforces outbound IP whitelisting for live trading. Copy the machine&apos;s Public IPv4 displayed above and register it directly in your Zerodha Developer Console app settings.
              </span>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
