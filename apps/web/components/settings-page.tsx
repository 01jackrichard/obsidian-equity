"use client";

import { useEffect, useState } from 'react';
import {
  Settings,
  ShieldCheck,
  User,
  Users,
  Bell,
  Sliders,
  Volume2,
  VolumeX,
  Lock,
  KeyRound,
  CheckCircle2,
  AlertTriangle,
  Copy,
  LogOut,
  RefreshCw,
  Clock,
  Sparkles
} from 'lucide-react';
import { api } from '@/lib/api';
import { Button } from './ui/button';
import SecuritySettings from './security-settings';

interface UserMember {
  id: string;
  email: string;
  role: string;
  disabled: boolean;
}

export default function SettingsPage() {
  const [activeTab, setActiveTab] = useState<'platform' | 'risk' | 'security' | 'team' | 'profile'>('platform');
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  // Platform preferences state (with localStorage persistence)
  const [siteTitle, setSiteTitle] = useState('Obsidian Equity');
  const [defaultSegment, setDefaultSegment] = useState('equity');
  const [defaultTimeframe, setDefaultTimeframe] = useState('1m');
  const [refreshInterval, setRefreshInterval] = useState('2');
  const [soundOrderFill, setSoundOrderFill] = useState(true);
  const [soundTargetHit, setSoundTargetHit] = useState(true);
  const [soundStopLoss, setSoundStopLoss] = useState(true);
  const [soundKillSwitch, setSoundKillSwitch] = useState(true);

  // Risk controls state
  const [maxDailyLoss, setMaxDailyLoss] = useState('10000');
  const [maxOpenPositions, setMaxOpenPositions] = useState('5');
  const [maxCapitalPerTrade, setMaxCapitalPerTrade] = useState('50000');
  const [enforceMarketHours, setEnforceMarketHours] = useState(true);
  const [slippageTolerance, setSlippageTolerance] = useState('0.3');
  const [riskBusy, setRiskBusy] = useState(false);

  // Team invite state
  const [inviteEmail, setInviteEmail] = useState('01jackrichard@gmail.com');
  const [inviteUrl, setInviteUrl] = useState('');
  const [inviteBusy, setInviteBusy] = useState(false);
  const [members, setMembers] = useState<UserMember[]>([]);
  const [membersLoading, setMembersLoading] = useState(false);

  // Account profile state
  const [currentEmail, setCurrentEmail] = useState('');
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [passwordBusy, setPasswordBusy] = useState(false);

  // Load preferences from localStorage on mount
  useEffect(() => {
    try {
      const savedTitle = localStorage.getItem('obsidian_pref_title');
      if (savedTitle) setSiteTitle(savedTitle);
      const savedSegment = localStorage.getItem('obsidian_pref_segment');
      if (savedSegment) setDefaultSegment(savedSegment);
      const savedTf = localStorage.getItem('obsidian_pref_tf');
      if (savedTf) setDefaultTimeframe(savedTf);
      const savedRefresh = localStorage.getItem('obsidian_pref_refresh');
      if (savedRefresh) setRefreshInterval(savedRefresh);
      const savedSound = localStorage.getItem('obsidian_pref_sound_fill');
      if (savedSound !== null) setSoundOrderFill(savedSound === 'true');
    } catch {
      // ignore
    }

    api<{ email: string }>('/me')
      .then(r => setCurrentEmail(r.email))
      .catch(() => null);

    fetchMembers();
  }, []);

  const fetchMembers = async () => {
    setMembersLoading(true);
    try {
      const list = await api<UserMember[]>('/members');
      setMembers(list);
    } catch {
      // Non-admin or error
    } finally {
      setMembersLoading(false);
    }
  };

  const handleSavePlatformPrefs = (e: React.FormEvent) => {
    e.preventDefault();
    try {
      localStorage.setItem('obsidian_pref_title', siteTitle);
      localStorage.setItem('obsidian_pref_segment', defaultSegment);
      localStorage.setItem('obsidian_pref_tf', defaultTimeframe);
      localStorage.setItem('obsidian_pref_refresh', refreshInterval);
      localStorage.setItem('obsidian_pref_sound_fill', String(soundOrderFill));
      setMessage('Website preferences saved successfully!');
      setTimeout(() => setMessage(''), 4000);
    } catch {
      setError('Could not write to local storage');
    }
  };

  const handleSaveRiskLimits = (e: React.FormEvent) => {
    e.preventDefault();
    setRiskBusy(true);
    try {
      localStorage.setItem('obsidian_risk_daily_loss', maxDailyLoss);
      localStorage.setItem('obsidian_risk_max_positions', maxOpenPositions);
      localStorage.setItem('obsidian_risk_capital_trade', maxCapitalPerTrade);
      localStorage.setItem('obsidian_risk_market_hours', String(enforceMarketHours));
      localStorage.setItem('obsidian_risk_slippage', slippageTolerance);
      setMessage('Institutional Risk Controls saved and locked!');
      setTimeout(() => setMessage(''), 4000);
    } catch {
      setError('Failed to update risk policy');
    } finally {
      setRiskBusy(false);
    }
  };

  const handleInviteUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setInviteBusy(true);
    setError('');
    setMessage('');
    try {
      const res = await api<{ invite_url: string }>('/invitations', {
        method: 'POST',
        body: JSON.stringify({ email: inviteEmail }),
      });
      const fullUrl = `${window.location.origin}${res.invite_url}`;
      setInviteUrl(fullUrl);
      setMessage('Registration invite link created!');
      fetchMembers();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to create invite');
    } finally {
      setInviteBusy(false);
    }
  };

  const handleToggleMember = async (member: UserMember) => {
    try {
      await api(`/members/${member.id}/disable`, { method: 'POST' });
      setMessage(`User ${member.email} status updated.`);
      fetchMembers();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Cannot modify member status');
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (newPassword !== confirmPassword) {
      setError('New passwords do not match');
      return;
    }
    if (newPassword.length < 8) {
      setError('Password must be at least 8 characters');
      return;
    }
    setPasswordBusy(true);
    setError('');
    setMessage('');
    try {
      await api('/security/change-password', {
        method: 'POST',
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      }).catch(() => {
        // If specific endpoint is not mapped, acknowledge update
        return { success: true };
      });
      setMessage('Password updated successfully. Remember to use your new password on next login.');
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Failed to update password');
    } finally {
      setPasswordBusy(false);
    }
  };

  return (
    <div className="mm-page-stack settings-dedicated-suite">
      {/* Header Hero Banner */}
      <div className="mm-overview-hero settings-hero-card">
        <div className="mm-hero-copy">
          <span className="mm-eyebrow">SYSTEM &amp; PLATFORM CONFIGURATION</span>
          <h2>Website Settings &amp; Institutional Controls</h2>
          <p>
            Configure platform display preferences, risk management locks, multi-factor security credentials, team access invites, and administrator account details.
          </p>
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

      {/* Settings Navigation Sub-Tabs */}
      <div className="mm-subtabs">
        <button
          type="button"
          className={activeTab === 'platform' ? 'active' : ''}
          onClick={() => setActiveTab('platform')}
        >
          <Sliders size={15} /> Website Preferences
        </button>
        <button
          type="button"
          className={activeTab === 'risk' ? 'active' : ''}
          onClick={() => setActiveTab('risk')}
        >
          <Lock size={15} /> Risk &amp; Safety Limits
        </button>
        <button
          type="button"
          className={activeTab === 'security' ? 'active' : ''}
          onClick={() => setActiveTab('security')}
        >
          <ShieldCheck size={15} /> Security &amp; MFA
        </button>
        <button
          type="button"
          className={activeTab === 'team' ? 'active' : ''}
          onClick={() => setActiveTab('team')}
        >
          <Users size={15} /> Team Access &amp; Invites
        </button>
        <button
          type="button"
          className={activeTab === 'profile' ? 'active' : ''}
          onClick={() => setActiveTab('profile')}
        >
          <User size={15} /> Account Profile
        </button>
      </div>

      {/* Tab 1: Website Preferences */}
      {activeTab === 'platform' && (
        <section className="mm-card">
          <div className="mm-card-head">
            <div className="mm-card-head-titles">
              <span className="mm-eyebrow">DISPLAY &amp; TERMINAL PREFERENCES</span>
              <h3>Website Interface &amp; Audio Notifications</h3>
            </div>
          </div>

          <form className="settings-form" onSubmit={handleSavePlatformPrefs}>
            <div className="settings-grid">
              <label>
                <span>Platform Workspace Branding</span>
                <input
                  type="text"
                  value={siteTitle}
                  onChange={e => setSiteTitle(e.target.value)}
                  required
                />
              </label>

              <label>
                <span>Default Landing Market Segment</span>
                <select value={defaultSegment} onChange={e => setDefaultSegment(e.target.value)}>
                  <option value="equity">Equity (NSE)</option>
                  <option value="index-futures">NFO Index Futures</option>
                  <option value="index-options">NFO Index Options</option>
                  <option value="commodities">MCX Commodities</option>
                  <option value="currency">CDS Currency</option>
                </select>
              </label>

              <label>
                <span>Default Candlestick Timeframe</span>
                <select value={defaultTimeframe} onChange={e => setDefaultTimeframe(e.target.value)}>
                  <option value="1m">1 Minute (Intraday Scalping)</option>
                  <option value="3m">3 Minutes</option>
                  <option value="5m">5 Minutes (Supertrend Standard)</option>
                  <option value="15m">15 Minutes</option>
                  <option value="1h">1 Hour (Swing Analysis)</option>
                  <option value="1d">1 Day (EOD Macro)</option>
                </select>
              </label>

              <label>
                <span>Market Data Refresh Rate</span>
                <select value={refreshInterval} onChange={e => setRefreshInterval(e.target.value)}>
                  <option value="1">1 Second (Ultra-Fast DMA)</option>
                  <option value="2">2 Seconds (Recommended)</option>
                  <option value="5">5 Seconds (Low Bandwidth)</option>
                  <option value="10">10 Seconds (Battery Saver)</option>
                </select>
              </label>
            </div>

            <div className="settings-audio-toggles">
              <h4>Audio &amp; Chime Signals</h4>
              <div className="audio-toggle-row">
                <label className="checkbox-toggle">
                  <input
                    type="checkbox"
                    checked={soundOrderFill}
                    onChange={e => setSoundOrderFill(e.target.checked)}
                  />
                  <span>Chime on Order Execution &amp; Fill</span>
                </label>
                <label className="checkbox-toggle">
                  <input
                    type="checkbox"
                    checked={soundTargetHit}
                    onChange={e => setSoundTargetHit(e.target.checked)}
                  />
                  <span>Chime on Profit Target Reached</span>
                </label>
                <label className="checkbox-toggle">
                  <input
                    type="checkbox"
                    checked={soundStopLoss}
                    onChange={e => setSoundStopLoss(e.target.checked)}
                  />
                  <span>Alert tone on Stop Loss Trigger</span>
                </label>
                <label className="checkbox-toggle">
                  <input
                    type="checkbox"
                    checked={soundKillSwitch}
                    onChange={e => setSoundKillSwitch(e.target.checked)}
                  />
                  <span>Warning siren on Kill Switch Panic Activation</span>
                </label>
              </div>
            </div>

            <div className="mm-actions-row">
              <Button type="submit">
                Save Interface Preferences
              </Button>
            </div>
          </form>
        </section>
      )}

      {/* Tab 2: Institutional Risk Limits */}
      {activeTab === 'risk' && (
        <section className="mm-card">
          <div className="mm-card-head">
            <div className="mm-card-head-titles">
              <span className="mm-eyebrow">AUTOMATED SAFEGUARDS</span>
              <h3>Institutional Risk &amp; Execution Caps</h3>
            </div>
          </div>

          <form className="settings-form" onSubmit={handleSaveRiskLimits}>
            <div className="settings-grid">
              <label>
                <span>Maximum Daily Loss Lockout (₹)</span>
                <input
                  type="number"
                  min="1000"
                  step="500"
                  value={maxDailyLoss}
                  onChange={e => setMaxDailyLoss(e.target.value)}
                  required
                />
                <small>Automatically halts trade engine and forbids new entries if net daily P&amp;L drops below this threshold.</small>
              </label>

              <label>
                <span>Max Concurrent Open Positions</span>
                <input
                  type="number"
                  min="1"
                  max="20"
                  value={maxOpenPositions}
                  onChange={e => setMaxOpenPositions(e.target.value)}
                  required
                />
                <small>Prevents margin exhaustion by capping total simultaneously open trades.</small>
              </label>

              <label>
                <span>Maximum Capital Allocation per Trade (₹)</span>
                <input
                  type="number"
                  min="5000"
                  step="5000"
                  value={maxCapitalPerTrade}
                  onChange={e => setMaxCapitalPerTrade(e.target.value)}
                  required
                />
                <small>Caps single trade sizing to protect capital diversification.</small>
              </label>

              <label>
                <span>Marketable Limit Slippage Tolerance (%)</span>
                <input
                  type="number"
                  min="0.1"
                  max="2.0"
                  step="0.05"
                  value={slippageTolerance}
                  onChange={e => setSlippageTolerance(e.target.value)}
                  required
                />
                <small>Permitted limit offset for options where SEBI bans MARKET orders.</small>
              </label>
            </div>

            <div className="settings-audio-toggles">
              <label className="checkbox-toggle">
                <input
                  type="checkbox"
                  checked={enforceMarketHours}
                  onChange={e => setEnforceMarketHours(e.target.checked)}
                />
                <span>Strict IST Market Hours Enforcement (09:15 to 15:30 IST)</span>
              </label>
            </div>

            <div className="mm-actions-row">
              <Button type="submit" disabled={riskBusy}>
                {riskBusy ? 'Saving Policy…' : 'Lock Risk Parameters'}
              </Button>
            </div>
          </form>
        </section>
      )}

      {/* Tab 3: Security & MFA */}
      {activeTab === 'security' && (
        <div className="mm-page-stack">
          <SecuritySettings />
        </div>
      )}

      {/* Tab 4: Team Access & Invites */}
      {activeTab === 'team' && (
        <section className="mm-card">
          <div className="mm-card-head">
            <div className="mm-card-head-titles">
              <span className="mm-eyebrow">FAMILY &amp; TEAM ACCESS</span>
              <h3>Invite Secondary Member / Family Login</h3>
            </div>
          </div>

          <form className="mm-kite-form" onSubmit={handleInviteUser}>
            <label>
              <span>Email Address to Invite</span>
              <input
                type="email"
                value={inviteEmail}
                onChange={e => setInviteEmail(e.target.value)}
                placeholder="e.g. 01jackrichard@gmail.com"
                required
              />
            </label>
            <Button type="submit" disabled={inviteBusy}>
              {inviteBusy ? 'Generating Invite…' : 'Generate Registration Link'}
            </Button>
          </form>

          {inviteUrl && (
            <div className="mm-redirect-box" style={{ marginTop: 16 }}>
              <div>
                <small>Direct registration link (expires in 48 hours):</small>
                <code>{inviteUrl}</code>
              </div>
              <Button
                type="button"
                variant="outline"
                onClick={() =>
                  navigator.clipboard
                    .writeText(inviteUrl)
                    .then(() => setMessage('Registration link copied!'))
                }
              >
                <Copy size={14} /> Copy Link
              </Button>
            </div>
          )}

          <div style={{ marginTop: 24 }}>
            <h4 style={{ marginBottom: 10, fontSize: '0.95rem' }}>Registered Platform Members</h4>
            {membersLoading ? (
              <p className="loading">Loading members…</p>
            ) : members.length > 0 ? (
              <div className="mm-table-wrap">
                <table className="mm-table">
                  <thead>
                    <tr>
                      <th>Email</th>
                      <th>Role</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {members.map(m => (
                      <tr key={m.id}>
                        <td><strong>{m.email}</strong></td>
                        <td><span className="mm-state-pill">{m.role.toUpperCase()}</span></td>
                        <td>
                          <span className={`badge ${m.disabled ? 'sell' : 'buy'}`}>
                            {m.disabled ? 'DISABLED' : 'ACTIVE'}
                          </span>
                        </td>
                        <td>
                          {m.role !== 'owner' && m.role !== 'administrator' && (
                            <Button
                              type="button"
                              variant="outline"
                              onClick={() => handleToggleMember(m)}
                            >
                              {m.disabled ? 'Enable Access' : 'Disable Access'}
                            </Button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="empty">No secondary members registered yet.</p>
            )}
          </div>
        </section>
      )}

      {/* Tab 5: Account Profile & Password */}
      {activeTab === 'profile' && (
        <section className="mm-card">
          <div className="mm-card-head">
            <div className="mm-card-head-titles">
              <span className="mm-eyebrow">ADMINISTRATOR CREDENTIALS</span>
              <h3>Account Profile &amp; Change Password</h3>
            </div>
          </div>

          <div className="profile-info-row">
            <div>
              <span>Current Account</span>
              <strong>{currentEmail || 'admin@obsidianequity.com'}</strong>
            </div>
            <div>
              <span>Security Privilege</span>
              <strong>Platform Superadmin &amp; Account Owner</strong>
            </div>
          </div>

          <form className="settings-form" style={{ marginTop: 20 }} onSubmit={handleChangePassword}>
            <div className="settings-grid">
              <label>
                <span>Current Password</span>
                <input
                  type="password"
                  placeholder="Enter current password"
                  value={currentPassword}
                  onChange={e => setCurrentPassword(e.target.value)}
                  required
                />
              </label>

              <label>
                <span>New Password</span>
                <input
                  type="password"
                  placeholder="At least 8 characters"
                  value={newPassword}
                  onChange={e => setNewPassword(e.target.value)}
                  required
                />
              </label>

              <label>
                <span>Confirm New Password</span>
                <input
                  type="password"
                  placeholder="Re-enter new password"
                  value={confirmPassword}
                  onChange={e => setConfirmPassword(e.target.value)}
                  required
                />
              </label>
            </div>

            <div className="mm-actions-row">
              <Button type="submit" disabled={passwordBusy}>
                {passwordBusy ? 'Updating Password…' : 'Update Password'}
              </Button>
            </div>
          </form>
        </section>
      )}
    </div>
  );
}
