'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { PricingSection, type PricingPlan, type BillingCycle } from '@/components/ui/pricing-section';
import { Lightning, RocketLaunch, Tag, Sparkle } from '@phosphor-icons/react';
import { ArrowRight, CheckCircle2, Copy, Shield, Key, Mail, Terminal, UserPlus } from 'lucide-react';

const defaultPlans: PricingPlan[] = [
  {
    id: 'starter',
    name: 'Starter / Paper Simulation',
    description: 'Everything you need to test and refine deterministic trading strategies.',
    price: { monthly: 0, annually: 0 },
    accent: '#3b5bff',
    cta: { label: 'Redeem Invitation', href: '#invitation' },
    features: [
      { label: '3 active paper strategies', icon: <RocketLaunch weight="fill" /> },
      { label: 'Deterministic execution engine', icon: <Lightning weight="fill" /> },
      { label: 'Synthetic tick feeds & historical replay', icon: <Sparkle weight="fill" /> },
      { label: 'Strict server-side risk boundaries', icon: <Tag weight="fill" /> },
      { label: 'Financial event audit trail', icon: <Sparkle weight="fill" /> },
    ],
  },
  {
    id: 'pro',
    name: 'Pro Live Trader',
    description: 'For active traders running live automated strategies via Zerodha.',
    price: { monthly: 29, annually: 24 },
    accent: '#b4b4bb',
    featured: true,
    badge: 'Popular',
    cta: { label: 'Connect Broker', href: '#invitation' },
    features: [
      { label: 'Unlimited automated strategies', icon: <Lightning weight="fill" /> },
      { label: 'Direct Zerodha Kite Connect V3 API', icon: <RocketLaunch weight="fill" /> },
      { label: 'Real-time NSE, NFO, MCX & CDS ticks', icon: <Sparkle weight="fill" /> },
      { label: 'Live 21-strike Option Chain & Spot quotes', icon: <Sparkle weight="fill" /> },
      { label: 'AES-256-GCM encrypted broker secrets', icon: <Tag weight="fill" /> },
      { label: 'Dedicated execution worker process', icon: <Lightning weight="fill" /> },
    ],
  },
  {
    id: 'master',
    name: 'Master Workspace',
    description: 'Dedicated multi-tenant workspace with team invitations and governance.',
    price: { monthly: 99, annually: 79 },
    accent: '#34b553',
    cta: { label: 'Master Invitation', href: '#invitation' },
    features: [
      { label: 'Unlimited team member accounts', icon: <RocketLaunch weight="fill" /> },
      { label: 'Master Account Invite Generator tool', icon: <Lightning weight="fill" /> },
      { label: 'Role-based access (Owner, Admin, Operator)', icon: <Tag weight="fill" /> },
      { label: 'PostgreSQL financial ledger & audit exports', icon: <Sparkle weight="fill" /> },
      { label: 'TOTP / Multi-factor authentication (MFA)', icon: <Tag weight="fill" /> },
      { label: 'Dedicated cloud container isolation', icon: <Sparkle weight="fill" /> },
    ],
  },
];

export function PricingView() {
  // Invitation redemption state
  const [tokenInput, setTokenInput] = useState('');

  // Master Account invite tool state
  const [inviteEmail, setInviteEmail] = useState('');
  const [inviteRole, setInviteRole] = useState<'operator' | 'analyst' | 'administrator'>('operator');
  const [generatedLink, setGeneratedLink] = useState('');
  const [inviteError, setInviteError] = useState('');
  const [inviteSuccess, setInviteSuccess] = useState('');
  const [inviteBusy, setInviteBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  // Request access state
  const [requestEmail, setRequestEmail] = useState('');
  const [requestSent, setRequestSent] = useState(false);

  const handleRedeem = (e: React.FormEvent) => {
    e.preventDefault();
    const clean = tokenInput.trim().replace(/^<+|>+$/g, '');
    if (!clean) return;
    window.location.href = `/register?token=${encodeURIComponent(clean)}`;
  };

  const handleGenerateInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    setInviteError('');
    setInviteSuccess('');
    setGeneratedLink('');
    setInviteBusy(true);

    try {
      const res = await fetch('/api/invitations', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: inviteEmail.trim(), role: inviteRole }),
      });
      const data = await res.json();
      if (!res.ok) {
        throw new Error(data.detail || 'Failed to generate invitation');
      }
      setGeneratedLink(data.registration_url);
      setInviteSuccess(`Private invitation generated (valid for ${data.expires_in_hours || 48} hours).`);
    } catch (err) {
      setInviteError(
        err instanceof Error
          ? err.message.includes('401') || err.message.includes('Sign in')
            ? 'You must be signed in as a Master Account / Owner to generate invitations. Sign in to your workspace first.'
            : err.message
          : 'Failed to generate invitation'
      );
    } finally {
      setInviteBusy(false);
    }
  };

  const handleCopyLink = () => {
    if (!generatedLink) return;
    navigator.clipboard.writeText(generatedLink);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  const handleRequestAccess = (e: React.FormEvent) => {
    e.preventDefault();
    if (!requestEmail.trim()) return;
    setRequestSent(true);
  };

  return (
    <div className="bg-[#05070B] text-white">
      {/* VengeanceUI Pricing Section */}
      <PricingSection
        badge="Access & Plans"
        title="Predictable pricing. Accountable execution."
        description="Every tier runs with deterministic discipline, explicit risk caps, and transparent audit logging."
        plans={defaultPlans}
        currency="$"
        annualDiscountLabel="Save 20%"
        footnote="Invite-only private workspaces · Paper simulation requires zero broker credentials"
        className="bg-[#05070B] dark:bg-[#05070B] text-white"
      />

      {/* Invitation & Master Account Management Section */}
      <section id="invitation" className="max-w-5xl mx-auto px-4 sm:px-6 py-16 md:py-24 border-t border-white/10">
        <div className="text-center max-w-2xl mx-auto mb-12">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full border border-white/10 bg-white/[0.03] text-xs font-mono text-zinc-400 mb-4">
            <Shield className="w-3.5 h-3.5 text-emerald-400" />
            <span>INVITE-ONLY PROTOCOL</span>
          </div>
          <h2 className="text-3xl sm:text-4xl font-bold tracking-tight text-white">
            Workspace Invitations &amp; Onboarding
          </h2>
          <p className="mt-3 text-sm sm:text-base text-zinc-400">
            Obsidian Equity operates on an invite-only model. Redeem an existing token below, or generate invitations if you are the Master Workspace Owner.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-8 items-start">
          {/* Card 1: Redeem Invitation Token */}
          <div className="rounded-2xl border border-white/10 bg-white/[0.02] p-6 sm:p-8 backdrop-blur-sm relative overflow-hidden">
            <div className="flex items-center gap-3 mb-4">
              <div className="w-10 h-10 rounded-xl bg-blue-500/10 border border-blue-500/20 flex items-center justify-center text-blue-400">
                <Key className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-lg font-semibold text-white">Have an Invitation Token?</h3>
                <p className="text-xs text-zinc-400">Paste your private invitation token to create your account.</p>
              </div>
            </div>

            <form onSubmit={handleRedeem} className="space-y-4 mt-6">
              <div>
                <label className="block text-xs font-mono uppercase text-zinc-400 mb-2">
                  Invitation Token or URL
                </label>
                <input
                  type="text"
                  value={tokenInput}
                  onChange={(e) => setTokenInput(e.target.value)}
                  placeholder="e.g. 9VqoSKgbCBAOraibDLbxXgpZcSOOJR..."
                  className="w-full px-4 py-3 rounded-lg border border-white/15 bg-black/50 text-white font-mono text-sm placeholder:text-zinc-600 focus:outline-none focus:border-blue-400"
                  required
                />
                <p className="mt-1 text-[11px] text-zinc-500 font-mono">
                  Bracket characters &lt; &gt; are automatically stripped.
                </p>
              </div>

              <button
                type="submit"
                className="w-full inline-flex items-center justify-center gap-2 px-5 py-3 rounded-lg bg-blue-600 hover:bg-blue-500 text-white font-medium text-sm transition-colors cursor-pointer"
              >
                <span>Redeem Token &amp; Register</span>
                <ArrowRight className="w-4 h-4" />
              </button>
            </form>

            <div className="mt-6 pt-6 border-t border-white/5 flex items-center justify-between text-xs text-zinc-400">
              <span>Already registered?</span>
              <Link href="/login" className="text-blue-400 hover:text-blue-300 font-medium">
                Sign in to workspace →
              </Link>
            </div>
          </div>

          {/* Card 2: Master Account Invitation Tool */}
          <div className="rounded-2xl border border-white/10 bg-white/[0.02] p-6 sm:p-8 backdrop-blur-sm relative overflow-hidden">
            <div className="flex items-center gap-3 mb-4">
              <div className="w-10 h-10 rounded-xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-emerald-400">
                <UserPlus className="w-5 h-5" />
              </div>
              <div>
                <h3 className="text-lg font-semibold text-white">Master Account Invitation Tool</h3>
                <p className="text-xs text-zinc-400">Workspace owners can issue private team invitations.</p>
              </div>
            </div>

            <form onSubmit={handleGenerateInvite} className="space-y-4 mt-6">
              <div>
                <label className="block text-xs font-mono uppercase text-zinc-400 mb-2">
                  Member Email Address
                </label>
                <input
                  type="email"
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  placeholder="colleague@domain.com"
                  className="w-full px-4 py-3 rounded-lg border border-white/15 bg-black/50 text-white text-sm placeholder:text-zinc-600 focus:outline-none focus:border-emerald-400"
                  required
                />
              </div>

              <div>
                <label className="block text-xs font-mono uppercase text-zinc-400 mb-2">
                  Role Assignment
                </label>
                <select
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value as any)}
                  className="w-full px-4 py-3 rounded-lg border border-white/15 bg-black/50 text-white text-sm focus:outline-none focus:border-emerald-400"
                >
                  <option value="operator">Operator (Run strategies &amp; manage orders)</option>
                  <option value="analyst">Analyst (Read-only dashboards &amp; reports)</option>
                  <option value="administrator">Administrator (Manage members &amp; settings)</option>
                </select>
              </div>

              <button
                type="submit"
                disabled={inviteBusy}
                className="w-full inline-flex items-center justify-center gap-2 px-5 py-3 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:opacity-50 text-white font-medium text-sm transition-colors cursor-pointer"
              >
                <span>{inviteBusy ? 'Generating token…' : 'Generate Private Invite Link'}</span>
                <UserPlus className="w-4 h-4" />
              </button>
            </form>

            {inviteSuccess && (
              <div className="mt-4 p-3 rounded-lg bg-emerald-950/40 border border-emerald-500/30 text-emerald-300 text-xs">
                <p className="font-semibold mb-2">{inviteSuccess}</p>
                {generatedLink && (
                  <div className="flex items-center gap-2 bg-black/60 p-2 rounded border border-white/10 font-mono text-[11px] overflow-x-auto">
                    <span className="truncate flex-1">{generatedLink}</span>
                    <button
                      type="button"
                      onClick={handleCopyLink}
                      className="p-1.5 hover:bg-white/10 rounded shrink-0 text-white flex items-center gap-1"
                    >
                      {copied ? <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                      <span>{copied ? 'Copied' : 'Copy'}</span>
                    </button>
                  </div>
                )}
              </div>
            )}

            {inviteError && (
              <div className="mt-4 p-3 rounded-lg bg-red-950/40 border border-red-500/30 text-red-300 text-xs space-y-2">
                <p>{inviteError}</p>
                <div className="pt-2 border-t border-red-500/20 text-zinc-400 text-[11px] font-mono">
                  CLI Alternative (Railway Web Console):
                  <div className="bg-black/60 p-2 mt-1 rounded text-zinc-300">
                    python -m app.cli invite-owner --email {inviteEmail || 'your-email@gmail.com'}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Card 3: Request Access / Waitlist banner */}
        <div className="mt-12 p-6 sm:p-8 rounded-2xl border border-white/10 bg-gradient-to-r from-zinc-900/80 via-black to-zinc-900/80 text-center max-w-2xl mx-auto">
          <Mail className="w-8 h-8 mx-auto text-zinc-400 mb-3" />
          <h3 className="text-xl font-semibold text-white">Don&apos;t have an invite yet?</h3>
          <p className="text-sm text-zinc-400 mt-1 max-w-md mx-auto">
            Submit your email to request an evaluation invite from the workspace administrator.
          </p>

          {requestSent ? (
            <div className="mt-4 p-3 rounded-lg bg-emerald-950/40 border border-emerald-500/30 text-emerald-300 text-sm flex items-center justify-center gap-2">
              <CheckCircle2 className="w-4 h-4" />
              <span>Request received! We will send an invite token to your inbox.</span>
            </div>
          ) : (
            <form onSubmit={handleRequestAccess} className="mt-6 flex flex-col sm:flex-row gap-2 max-w-md mx-auto">
              <input
                type="email"
                value={requestEmail}
                onChange={(e) => setRequestEmail(e.target.value)}
                placeholder="trader@domain.com"
                className="flex-1 px-4 py-2.5 rounded-lg border border-white/15 bg-black/60 text-white text-sm placeholder:text-zinc-600 focus:outline-none focus:border-zinc-400"
                required
              />
              <button
                type="submit"
                className="px-5 py-2.5 rounded-lg bg-white text-black font-semibold text-sm hover:bg-zinc-200 transition-colors cursor-pointer shrink-0"
              >
                Request Access
              </button>
            </form>
          )}
        </div>
      </section>
    </div>
  );
}

export default PricingView;
