'use client';

import React, { useState, useEffect } from 'react';
import { motion } from 'framer-motion';

export type TermItem = {
  id: string;
  title: string;
  content: React.ReactNode;
};

export const matrixTerms: TermItem[] = [
  {
    id: 'acceptance-of-terms',
    title: 'Acceptance of Terms',
    content: (
      <>
        <p>
          By accessing, browsing, registering for, or using the Obsidian Equity platform (&quot;Platform&quot;, &quot;Service&quot;, &quot;we&quot;, &quot;us&quot;, or &quot;our&quot;), you acknowledge that you have read, understood, and agree to be legally bound by these Terms and Conditions. If you do not agree to all provisions of these terms, do not access or use the platform.
        </p>
        <p>
          Obsidian Equity is an invite-only algorithmic trading technology workspace. Membership invitations and workspace access are strictly non-transferable and are issued under the exclusive authority of the workspace owner.
        </p>
      </>
    ),
  },
  {
    id: 'nature-of-platform',
    title: 'Nature of the Platform & Regulatory Status',
    content: (
      <>
        <p>
          Obsidian Equity operates solely as a technological software interface, rule evaluation engine, and strategy simulation environment.
        </p>
        <ul className="list-disc pl-5 space-y-2 text-zinc-400">
          <li>
            <strong>Not a Financial Advisor:</strong> Obsidian Equity is not a registered Stock Broker, Investment Adviser (RIA), Portfolio Manager (PMS), or Research Analyst (RA) with the Securities and Exchange Board of India (SEBI).
          </li>
          <li>
            <strong>No Trade Advice or Signals:</strong> The platform does not generate trading recommendations, stock picks, or automated speculative predictions. All strategy definitions, rule logic, entry conditions, position sizing, and risk caps are created and controlled exclusively by you.
          </li>
          <li>
            <strong>Technology Provider:</strong> All live execution requests are routed directly to your personal connected brokerage account via sanctioned APIs. Obsidian Equity does not custody client funds or securities.
          </li>
        </ul>
      </>
    ),
  },
  {
    id: 'workspace-security',
    title: 'Workspace Ownership & Account Security',
    content: (
      <>
        <p>
          Each workspace is an isolated multi-tenant environment. You are strictly responsible for maintaining the confidentiality of your workspace credentials, two-factor authentication (TOTP/MFA) secrets, and session tokens.
        </p>
        <ul className="list-disc pl-5 space-y-2 text-zinc-400">
          <li>
            You must choose an account password of at least 12 characters. Passwords are cryptographically hashed using Argon2id.
          </li>
          <li>
            Any strategy executions, automated order submissions, or modifications originating from your authenticated session or API tokens are deemed authorized by you.
          </li>
          <li>
            You agree to notify your workspace administrator immediately upon becoming aware of any unauthorized access, compromised credentials, or security incidents.
          </li>
        </ul>
      </>
    ),
  },
  {
    id: 'broker-integration',
    title: 'Broker Integration & Zerodha Kite Connect',
    content: (
      <>
        <p>
          To enable live market quotes and automated execution, Obsidian Equity interfaces with Zerodha Broking Limited via the official Kite Connect V3 API and WebSocket protocols.
        </p>
        <ul className="list-disc pl-5 space-y-2 text-zinc-400">
          <li>
            <strong>Credentials & Encryption:</strong> Your Kite API key, client ID, and encrypted API secret are stored securely using AES-256-GCM authenticated encryption. Raw passwords or PINs are never requested or stored.
          </li>
          <li>
            <strong>Mandatory Daily Login:</strong> In accordance with exchange and broker compliance directives, Kite Connect session tokens expire each morning at 06:00 AM IST. You must re-authorize your Kite session daily before running automated live trading sessions.
          </li>
          <li>
            <strong>Broker Downtime:</strong> Obsidian Equity is not liable for trade delays, order failures, missed executions, or quote drops caused by Zerodha server outages, Kite API throttling, or maintenance windows.
          </li>
        </ul>
      </>
    ),
  },
  {
    id: 'algorithmic-execution',
    title: 'Algorithmic Execution & Order Routing',
    content: (
      <>
        <p>
          The Obsidian Equity execution engine is completely deterministic. It executes exclusively the conditional logic and rules programmed into your active sessions.
        </p>
        <ul className="list-disc pl-5 space-y-2 text-zinc-400">
          <li>
            <strong>Order Transmission:</strong> When an entry or exit condition is satisfied, orders are transmitted via secure HTTPS to the broker&apos;s order gateway.
          </li>
          <li>
            <strong>Exchange Processing:</strong> Order matching, queue priority, fills, and partial fills are governed entirely by the rules of the respective exchanges (NSE, BSE, MCX). Obsidian Equity cannot control queue placement or fill speed.
          </li>
          <li>
            <strong>Slippage & Latency:</strong> In fast-moving or volatile market conditions, market orders may fill at prices significantly different from the trigger price. You acknowledge and accept all execution slippage risks.
          </li>
        </ul>
      </>
    ),
  },
  {
    id: 'risk-management',
    title: 'Risk Boundaries, Stops & Loss Limits',
    content: (
      <>
        <p>
          Obsidian Equity incorporates strict server-side risk boundaries to enforce discipline, including Maximum Daily Loss, Maximum Quantity Caps, Max Position Values, and Emergency Kill Switches.
        </p>
        <p>
          <strong>No Guarantee of Stop Price:</strong> While the engine triggers automated protective exits upon breach of configured thresholds, an automated stop-loss order does not guarantee fill price. Market liquidity gaps, circuit limits, and trading halts may prevent an order from filling at or near your intended stop level.
        </p>
        <p>
          The Emergency Stop control halts further automated entries and sends cancel requests for uncompleted orders. It does not automatically guarantee that all open positions are instantaneously squared off.
        </p>
      </>
    ),
  },
  {
    id: 'simulation-disclaimer',
    title: 'Paper Simulation vs. Live Execution',
    content: (
      <>
        <p>
          Obsidian Equity provides a comprehensive Paper Simulation mode allowing strategy refinement on real or synthetic tick data without financial risk.
        </p>
        <ul className="list-disc pl-5 space-y-2 text-zinc-400">
          <li>
            Simulated results are hypothetical. They do not represent actual trading and cannot account for real market impact, execution queue delays, broker order rejection codes, or psychological pressure.
          </li>
          <li>
            Past paper performance or backtesting simulations do not guarantee or predict future live financial returns.
          </li>
        </ul>
      </>
    ),
  },
  {
    id: 'disclaimer-of-warranties',
    title: 'Disclaimer of Warranties',
    content: (
      <>
        <p>
          THE PLATFORM, ENGINE, API CONNECTIONS, AND SERVICES ARE PROVIDED ON AN &quot;AS IS&quot; AND &quot;AS AVAILABLE&quot; BASIS WITHOUT WARRANTIES OF ANY KIND, WHETHER EXPRESS, IMPLIED, STATUTORY, OR OTHERWISE.
        </p>
        <p>
          OBSIDIAN EQUITY EXPRESSLY DISCLAIMS ALL WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE, TITLE, AND NON-INFRINGEMENT. WE DO NOT WARRANT THAT THE SERVICE WILL BE UNINTERRUPTED, TIMELY, SECURE, ACCURATE, OR ERROR-FREE, OR THAT MARKET DATA FEEDS WILL BE FREE FROM LATENCY OR DROPS.
        </p>
      </>
    ),
  },
  {
    id: 'limitation-of-liability',
    title: 'Limitation of Liability',
    content: (
      <>
        <p>
          TO THE MAXIMUM EXTENT PERMITTED BY APPLICABLE LAW, IN NO EVENT SHALL OBSIDIAN EQUITY, ITS DIRECTORS, OPERATORS, ENGINEERS, OR AFFILIATES BE LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, CONSEQUENTIAL, SPECIAL, OR PUNITIVE DAMAGES, INCLUDING BUT NOT LIMITED TO TRADING LOSSES, CAPITAL LOSS, MISSED PROFITS, LOSS OF DATA, OR LOSS OF BUSINESS OPPORTUNITY ARISING OUT OF OR IN CONNECTION WITH YOUR USE OR INABILITY TO USE THE PLATFORM.
        </p>
        <p>
          Trading in equities, futures, options, commodities, and derivatives involves substantial risk of loss and is not suitable for all investors. You assume full and exclusive responsibility for all trades and decisions executed through your account.
        </p>
      </>
    ),
  },
  {
    id: 'termination',
    title: 'Termination & Access Revocation',
    content: (
      <>
        <p>
          We reserve the right to suspend, terminate, or restrict your workspace access, with or without notice, in the event of any suspected unauthorized use, credential sharing, security breach, malicious tampering, or violation of these Terms.
        </p>
        <p>
          Workspace owners may terminate subordinate team invitations or delete strategy session data at any time through their private workspace management console.
        </p>
      </>
    ),
  },
  {
    id: 'governing-law',
    title: 'Governing Law & Jurisdiction',
    content: (
      <>
        <p>
          These Terms and Conditions shall be governed by, construed, and enforced in accordance with the laws of the Republic of India, without regard to its conflict of law principles.
        </p>
        <p>
          Any disputes, claims, or controversies arising out of or relating to these Terms or the Platform shall be subject to the exclusive jurisdiction of the competent courts of India.
        </p>
      </>
    ),
  },
  {
    id: 'contact-information',
    title: 'Contact Information',
    content: (
      <>
        <p>
          If you have questions, feedback, or legal inquiries regarding these Terms and Conditions or the operating boundaries of Obsidian Equity, please contact your workspace administrator or reach out directly to:
        </p>
        <div className="p-4 rounded-lg border border-white/10 bg-white/[0.02] space-y-1 font-mono text-xs text-zinc-300">
          <p>Obsidian Equity Legal & Compliance</p>
          <p>Email: marketinternational.info@gmail.com</p>
          <p>Support: Private Workspace Owner Helpdesk</p>
        </div>
      </>
    ),
  },
];

export default function Skiper60({
  title = 'Terms & Conditions',
  terms = matrixTerms,
}: {
  title?: string;
  terms?: TermItem[];
}) {
  const [activeId, setActiveId] = useState<string>(terms[0]?.id || '');

  useEffect(() => {
    const handleScroll = () => {
      const scrollPosition = window.scrollY + 160;
      for (let i = terms.length - 1; i >= 0; i--) {
        const el = document.getElementById(terms[i].id);
        if (el && el.offsetTop <= scrollPosition) {
          setActiveId(terms[i].id);
          break;
        }
      }
    };

    window.addEventListener('scroll', handleScroll, { passive: true });
    return () => window.removeEventListener('scroll', handleScroll);
  }, [terms]);

  const handleLinkClick = (e: React.MouseEvent<HTMLAnchorElement>, id: string) => {
    e.preventDefault();
    setActiveId(id);
    const element = document.getElementById(id);
    if (element) {
      const yOffset = -100;
      const y = element.getBoundingClientRect().top + window.pageYOffset + yOffset;
      window.scrollTo({ top: y, behavior: 'smooth' });
    }
  };

  return (
    <div className="w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-12 py-10 md:py-16 text-white">
      {/* Page Title */}
      <div className="mb-8 md:mb-12 border-b border-white/10 pb-8">
        <div className="flex items-center gap-2 mb-3">
          <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
          <span className="text-xs font-mono tracking-[0.2em] text-zinc-400 uppercase">
            Obsidian Equity · Legal Agreement
          </span>
        </div>
        <h1 className="text-3xl sm:text-4xl md:text-5xl font-bold tracking-tight text-white">
          {title}
        </h1>
        <p className="mt-3 text-sm font-mono text-zinc-500">
          Effective Date: November 2026 · Version 1.0 (Indian Market Derivatives &amp; Kite Connect Protocol)
        </p>
      </div>

      <div className="relative mb-[40vh] flex flex-col md:flex-row gap-8 lg:gap-16">
        {/* Sticky Left Sidebar Navigation */}
        <nav
          aria-label="Table of contents"
          className="md:sticky md:top-28 hidden md:block h-fit w-full max-w-[280px] space-y-4 border-l border-white/10 shrink-0"
        >
          <ul className="space-y-3.5 list-none m-0 p-0">
            {terms.map((term) => {
              const isActive = activeId === term.id;
              return (
                <li key={term.id} className="relative cursor-pointer pl-4">
                  <a
                    href={`#${term.id}`}
                    onClick={(e) => handleLinkClick(e, term.id)}
                    className="block focus:outline-none focus:ring-1 focus:ring-white/20 rounded py-0.5"
                  >
                    {isActive && (
                      <motion.span
                        layoutId="skiper60-active-indicator"
                        className="bg-white absolute -left-[1.5px] top-1/2 inline-block h-5 w-[2px] -translate-y-1/2 rounded-2xl shadow-[0_0_10px_rgba(255,255,255,0.9)]"
                        transition={{ type: 'spring', stiffness: 420, damping: 32 }}
                      />
                    )}
                    <p
                      className={`text-sm leading-snug transition-opacity duration-200 ${
                        isActive
                          ? 'text-white opacity-100 font-semibold'
                          : 'text-zinc-400 opacity-50 hover:opacity-85 font-normal'
                      }`}
                    >
                      {term.title}
                    </p>
                  </a>
                </li>
              );
            })}
          </ul>
        </nav>

        {/* Content Column */}
        <div className="flex flex-1 flex-col gap-10 md:gap-14">
          {terms.map((term, index) => (
            <article
              id={term.id}
              key={term.id}
              className="space-y-4 scroll-mt-28 border-b border-white/5 pb-10 last:border-b-0"
            >
              <div className="flex items-center gap-3">
                <span className="text-xs font-mono text-zinc-600 font-semibold">
                  {String(index + 1).padStart(2, '0')}
                </span>
                <h2 className="text-xl sm:text-2xl lg:text-3xl font-semibold text-white tracking-tight m-0">
                  {term.title}
                </h2>
              </div>
              <div className="text-zinc-400 text-sm sm:text-base leading-relaxed space-y-3">
                {term.content}
              </div>
            </article>
          ))}
        </div>
      </div>
    </div>
  );
}
