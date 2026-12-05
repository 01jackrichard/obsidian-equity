'use client';

import { useEffect, useState, useCallback } from 'react';
import {
  Laptop,
  CheckCircle,
  AlertCircle,
  RefreshCw,
  Power,
  Trash2,
  Globe,
  Plus,
  Download,
  X,
  Loader2,
  Database,
  ShieldCheck,
  Unplug,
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
  connection_only?: boolean;
  execution_enabled?: boolean;
  readiness_reason?: string;
  broker_connected: boolean;
  active_sessions_count: number;
  last_heartbeat: string | null;
  registered_at: string;
  database_status?: string;
  diagnostics?: {
    overall_healthy?: boolean;
    checks?: Array<{ name: string; status: string; details: string; remediation?: string }>;
  };
  metrics: Record<string, any>;
}

interface EnrollmentState {
  enrollment_id: string;
  enrollment_token?: string;
  device_name: string;
  device_id?: string | null;
  stage: string;
  steps: Record<string, string>;
  diagnostics?: { overall_healthy?: boolean; checks?: Array<{ name: string; status: string; details: string }> };
  error?: string | null;
  expires_in_minutes?: number;
  expires_at?: string;
}

const ONBOARDING_STEPS: Array<{ key: string; label: string }> = [
  { key: 'device_registration', label: 'Device registration' },
  { key: 'agent_installation', label: 'Agent installation' },
  { key: 'dependency_installation', label: 'Dependency installation' },
  { key: 'credential_provisioning', label: 'Secure credential provisioning' },
  { key: 'device_pairing', label: 'Device pairing' },
  { key: 'database_connection', label: 'Database connection' },
  { key: 'cloud_api_connection', label: 'Cloud API connection' },
  { key: 'health_verification', label: 'Final health verification' },
];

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

  const [modalOpen, setModalOpen] = useState(false);
  const [newDeviceName, setNewDeviceName] = useState('');
  const [creatingEnrollment, setCreatingEnrollment] = useState(false);
  const [downloadingInstaller, setDownloadingInstaller] = useState(false);
  const [enrollment, setEnrollment] = useState<EnrollmentState | null>(null);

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

  useEffect(() => {
    if (!modalOpen || !enrollment?.enrollment_id) return;
    if (['COMPLETED', 'FAILED', 'EXPIRED'].includes(enrollment.stage)) return;
    const timer = setInterval(async () => {
      try {
        const latest = await api<EnrollmentState>(`/agent/enrollments/${enrollment.enrollment_id}`);
        setEnrollment(prev => prev ? { ...prev, ...latest } : latest);
        if (latest.stage === 'COMPLETED') {
          await loadDevices();
        }
      } catch {
        // ignore transient poll errors
      }
    }, 2000);
    return () => clearInterval(timer);
  }, [modalOpen, enrollment?.enrollment_id, enrollment?.stage, loadDevices]);

  function openNewDeviceModal(prefillName = '') {
    setNewDeviceName(prefillName);
    setEnrollment(null);
    setError('');
    setModalOpen(true);
  }

  async function handleCreateEnrollment(e?: React.FormEvent) {
    if (e) e.preventDefault();
    const name = newDeviceName.trim();
    if (!name) {
      setError('Please enter a device name.');
      return;
    }
    setCreatingEnrollment(true);
    setError('');
    try {
      const res = await api<EnrollmentState>('/agent/enrollments', {
        method: 'POST',
        body: JSON.stringify({ device_name: name }),
      });
      setEnrollment(res);
    } catch (err: any) {
      setError(err?.message || 'Failed to start device onboarding.');
    } finally {
      setCreatingEnrollment(false);
    }
  }

  async function handleDownloadInstaller() {
    if (!enrollment?.enrollment_id || !enrollment?.enrollment_token) return;
    setDownloadingInstaller(true);
    setError('');
    try {
      const headers: Record<string, string> = { 'Content-Type': 'application/json' };
      const me = await fetch('/api/me', { cache: 'no-store', credentials: 'include' });
      if (me.ok) {
        const meJson = await me.json();
        if (meJson?.csrf) headers['X-CSRF-Token'] = meJson.csrf;
      }
      const res = await fetch(`/api/agent/enrollments/${enrollment.enrollment_id}/installer`, {
        method: 'POST',
        credentials: 'include',
        headers,
        cache: 'no-store',
        body: JSON.stringify({ enrollment_token: enrollment.enrollment_token }),
      });
      if (!res.ok) {
        const txt = await res.text();
        throw new Error(txt || 'Failed to download installer.');
      }
      const blob = await res.blob();
      const disp = res.headers.get('content-disposition') || '';
      const match = disp.match(/filename="([^"]+)"/i);
      const filename = match ? match[1] : `ObsidianEquity-Setup-${enrollment.device_name}.cmd`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err: any) {
      setError(err?.message || 'Installer download failed.');
    } finally {
      setDownloadingInstaller(false);
    }
  }

  async function handleDisconnect(deviceId: string) {
    setError('');
    try {
      const res = await api<{ message: string }>(`/agent/devices/${deviceId}/disconnect`, {
        method: 'POST',
      });
      setSuccess(res.message || 'Device disconnected.');
      await loadDevices();
    } catch (err: any) {
      setError(err?.message || 'Disconnect failed.');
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

  const activeSummaryDevice =
    devices.find(d => d.is_lease_holder) ||
    devices.find(d => d.configured_role === 'ACTIVE') ||
    devices[0];

  return (
    <div className="mm-page-stack">
      {/* Hero / System Overview Banner */}
      <section className="mm-overview-hero">
        <div className="mm-hero-copy">
          <span className="mm-eyebrow">PORTABLE EXECUTION CONTROL PLANE</span>
          <h1>Execution Devices</h1>
          <p>
            Connect your Windows trading laptop in one click: click New Device, download the installer,
            and run it. Credentials are provisioned securely over HTTPS and protected with Windows DPAPI.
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
              onClick={() => openNewDeviceModal('')}
            >
              <Plus size={14} /> New Device
            </button>
            <button
              type="button"
              className="mm-hero-btn mm-hero-btn-outline"
              onClick={loadDevices}
            >
              <RefreshCw size={14} className={loading ? 'spinning' : ''} /> Refresh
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
              {activeSummaryDevice ? `${activeSummaryDevice.status} (${activeSummaryDevice.device_name})` : 'STOPPED'}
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

      {/* Registered Execution Devices Table */}
      <section className="mm-card">
        <div className="mm-card-head">
          <h3>Registered Execution Devices ({devices.length})</h3>
          <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
            Single Active Leader fenced via 30s lease · Explicit user authorization required
          </span>
        </div>
        <div className="mm-table-wrap">
          <table className="mm-table">
            <thead>
              <tr>
                <th>Device &amp; OS</th>
                <th>Connection Status</th>
                <th>Public IP &amp; Version</th>
                <th>Database &amp; Diagnostics</th>
                <th>Last Heartbeat</th>
                <th style={{ textAlign: 'right' }}>Controls</th>
              </tr>
            </thead>
            <tbody>
              {devices.map(dev => {
                const st = (dev.status || 'OFFLINE').toUpperCase();
                const isOnline = ['ACTIVE', 'CONNECTED', 'STARTING', 'STOPPING'].includes(st);
                const badgeColor =
                  st === 'ACTIVE' ? '#10b981' :
                  st === 'CONNECTED' ? '#3b82f6' :
                  st === 'ERROR' ? '#ef4444' :
                  st === 'STOPPING' || st === 'STARTING' ? '#f59e0b' :
                  st === 'PAIRED' || st === 'REGISTERED' ? '#8b5cf6' : '#9ca3af';
                const dbStatus = (dev.database_status || 'UNVERIFIED').toUpperCase();
                const diagOk = dev.diagnostics?.overall_healthy;
                return (
                  <tr key={dev.device_id}>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                        <Laptop size={16} color={badgeColor} />
                        <div>
                          <strong>{dev.device_name}</strong>
                          <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                            {dev.os_info || 'Windows'} · Role: {dev.configured_role}
                          </div>
                        </div>
                      </div>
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
                      <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '3px' }}>
                        {dev.connection_only
                          ? 'Connection-only monitor (no trading)'
                          : `${dev.active_sessions_count} active session${dev.active_sessions_count === 1 ? '' : 's'}`}
                      </div>
                      {dev.readiness_reason && (
                        <div
                          style={{
                            fontSize: '0.7rem',
                            color: st === 'ERROR' ? '#ef4444' : dev.execution_enabled ? '#10b981' : '#f59e0b',
                            marginTop: '2px',
                          }}
                        >
                          {dev.readiness_reason}
                        </div>
                      )}
                    </td>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                        <Globe size={14} color="#60a5fa" />
                        <span style={{ fontFamily: 'monospace', fontWeight: 500 }}>
                          {dev.public_ip || '—'}
                        </span>
                      </div>
                      <small style={{ color: 'var(--text-muted)', fontSize: '0.7rem' }}>
                        Agent v{dev.agent_version || '1.0.0'}
                      </small>
                    </td>
                    <td>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontSize: '0.8rem' }}>
                        <Database size={13} color={dbStatus === 'VERIFIED' ? '#10b981' : dbStatus === 'FAILED' ? '#ef4444' : '#9ca3af'} />
                        <span>DB: {dbStatus}</span>
                      </div>
                      <small style={{ color: diagOk === true ? '#10b981' : diagOk === false ? '#ef4444' : 'var(--text-muted)', fontSize: '0.72rem' }}>
                        {diagOk === true ? 'Diagnostics: PASS' : diagOk === false ? 'Diagnostics: ACTION REQUIRED' : 'Diagnostics: Pending'}
                      </small>
                    </td>
                    <td>
                      <div style={{ fontSize: '0.8rem', color: 'var(--text-bright)' }}>
                        {dev.last_heartbeat ? new Date(dev.last_heartbeat).toLocaleTimeString('en-IN') : 'No heartbeat yet'}
                      </div>
                      <small style={{ color: 'var(--text-muted)', fontSize: '0.7rem' }}>
                        {dev.device_id.slice(0, 12)}...
                      </small>
                    </td>
                    <td style={{ textAlign: 'right' }}>
                      <div style={{ display: 'inline-flex', gap: '6px', flexWrap: 'wrap', justifyContent: 'flex-end' }}>
                        {(st === 'ERROR' || st === 'OFFLINE' || st === 'PAIRED' || st === 'REGISTERED') && (
                          <button
                            type="button"
                            className="button secondary"
                            style={{ padding: '4px 8px', fontSize: '0.75rem' }}
                            onClick={() => openNewDeviceModal(dev.device_name)}
                            title="Re-run onboarding installer"
                          >
                            <RefreshCw size={12} /> Retry
                          </button>
                        )}
                        {isOnline ? (
                          <button
                            type="button"
                            className="button secondary"
                            style={{ padding: '4px 8px', fontSize: '0.75rem' }}
                            onClick={() => handleDisconnect(dev.device_id)}
                            title="Disconnect device and place on standby"
                          >
                            <Unplug size={12} /> Disconnect
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="button primary"
                            style={{ padding: '4px 8px', fontSize: '0.75rem' }}
                            onClick={() => handleStartAgent(dev.device_id)}
                            title="Prepare manual start for Execution Agent"
                          >
                            <Power size={12} /> Start
                          </button>
                        )}
                        {dev.configured_role !== 'ACTIVE' && st !== 'REVOKED' && (
                          <button
                            type="button"
                            className="button secondary"
                            style={{ padding: '4px 8px', fontSize: '0.75rem' }}
                            onClick={() => handleActivate(dev.device_id)}
                            title="Promote this device to Active execution owner"
                          >
                            <ShieldCheck size={12} /> Activate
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
                    No execution devices registered yet. Click &quot;New Device&quot; above to add your Windows laptop.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </section>

      {/* One-Click New Device Onboarding Modal */}
      {modalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="New Device Onboarding"
          style={{
            position: 'fixed',
            inset: 0,
            background: 'rgba(0,0,0,0.72)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            zIndex: 1000,
            padding: '1rem',
          }}
        >
          <div className="mm-card" style={{ width: '100%', maxWidth: '560px', padding: '1.25rem', position: 'relative' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
              <h3 style={{ margin: 0 }}>New Device Onboarding</h3>
              <button
                type="button"
                className="button secondary"
                style={{ padding: '4px 8px' }}
                onClick={() => setModalOpen(false)}
                aria-label="Close onboarding modal"
              >
                <X size={15} />
              </button>
            </div>

            {!enrollment ? (
              <form onSubmit={handleCreateEnrollment}>
                <p style={{ margin: '0 0 0.9rem', fontSize: '0.9rem', color: 'var(--text-muted)' }}>
                  Enter a name for your Windows laptop. We will generate a single-use installer that automatically
                  installs dependencies, provisions DPAPI credentials, verifies PostgreSQL TLS, and connects.
                </p>
                <label style={{ display: 'block', fontSize: '0.82rem', marginBottom: '0.4rem', color: 'var(--text-bright)' }}>
                  Device Name
                </label>
                <input
                  type="text"
                  value={newDeviceName}
                  onChange={e => setNewDeviceName(e.target.value)}
                  placeholder="e.g. Node-Design"
                  maxLength={64}
                  autoFocus
                  style={{
                    width: '100%',
                    padding: '0.6rem 0.75rem',
                    borderRadius: '6px',
                    border: '1px solid var(--border)',
                    background: 'rgba(0,0,0,0.35)',
                    color: 'var(--text-bright)',
                    marginBottom: '1rem',
                  }}
                />
                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
                  <button type="button" className="button secondary" onClick={() => setModalOpen(false)}>
                    Cancel
                  </button>
                  <button type="submit" className="button primary" disabled={creatingEnrollment}>
                    {creatingEnrollment ? 'Preparing...' : 'Continue'}
                  </button>
                </div>
              </form>
            ) : (
              <div>
                <div style={{ marginBottom: '1rem', padding: '0.75rem', borderRadius: '6px', background: 'rgba(59,130,246,0.08)', border: '1px solid rgba(59,130,246,0.3)' }}>
                  <div style={{ fontWeight: 600, marginBottom: '0.35rem' }}>
                    1. Download &amp; run the installer on &ldquo;{enrollment.device_name}&rdquo;
                  </div>
                  <p style={{ margin: '0 0 0.75rem', fontSize: '0.84rem', color: 'var(--text-muted)' }}>
                    Double-click the downloaded <code>.cmd</code> file on your new Windows laptop and approve the Windows security prompt. Everything else runs automatically.
                  </p>
                  <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                    <button
                      type="button"
                      className="button primary"
                      onClick={handleDownloadInstaller}
                      disabled={downloadingInstaller || enrollment.stage === 'EXPIRED'}
                    >
                      <Download size={14} /> {downloadingInstaller ? 'Downloading...' : 'Download Installer'}
                    </button>
                    {(enrollment.stage === 'FAILED' || enrollment.stage === 'EXPIRED') && (
                      <button
                        type="button"
                        className="button secondary"
                        onClick={() => handleCreateEnrollment()}
                      >
                        <RefreshCw size={14} /> Retry
                      </button>
                    )}
                  </div>
                </div>

                {enrollment.error && (
                  <div className="error" role="alert" style={{ marginBottom: '0.9rem' }}>
                    <AlertCircle size={14} style={{ marginRight: '6px', verticalAlign: 'middle' }} />
                    {enrollment.error}
                  </div>
                )}

                <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '0.5rem', textTransform: 'uppercase', letterSpacing: '0.4px' }}>
                  Live Onboarding Progress ({enrollment.stage})
                </div>
                <div style={{ display: 'grid', gap: '0.45rem', marginBottom: '1rem' }}>
                  {ONBOARDING_STEPS.map(s => {
                    const st = enrollment.steps?.[s.key] || 'pending';
                    return (
                      <div
                        key={s.key}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          justifyContent: 'space-between',
                          padding: '0.45rem 0.65rem',
                          borderRadius: '6px',
                          background: 'rgba(255,255,255,0.02)',
                          border: '1px solid var(--border)',
                          fontSize: '0.84rem',
                        }}
                      >
                        <span>{s.label}</span>
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: '5px', fontWeight: 500 }}>
                          {st === 'done' && <><CheckCircle size={14} color="#10b981" /> Done</>}
                          {st === 'in_progress' && <><Loader2 size={14} color="#60a5fa" className="spinning" /> Running</>}
                          {st === 'failed' && <><AlertCircle size={14} color="#ef4444" /> Failed</>}
                          {st === 'pending' && <span style={{ color: 'var(--text-muted)' }}>Pending</span>}
                        </span>
                      </div>
                    );
                  })}
                </div>

                <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
                  {enrollment.stage === 'COMPLETED' ? (
                    <button type="button" className="button primary" onClick={() => setModalOpen(false)}>
                      Done
                    </button>
                  ) : (
                    <button type="button" className="button secondary" onClick={() => setModalOpen(false)}>
                      Close
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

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
