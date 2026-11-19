'use client';

import Link from 'next/link';
import { RadialGlowButton } from '@/components/ui/radial-glow-button';
import { SpotlightNavbar, type NavItem } from '@/components/ui/spotlight-navbar';

export function Brand(){
  return (
    <Link className="brand" href="/">
      <span className="oe-mark" aria-hidden="true" />
      <span>Obsidian <b>Equity</b></span>
    </Link>
  );
}

export function PublicNav(){
  const navItems: NavItem[] = [
    { label: "About", href: "/about" },
    { label: "Markets", href: "/markets" },
    { label: "News & updates", href: "/news" },
    { label: "Pricing", href: "/pricing" },
    { label: "NSE ↗", href: "https://www.nseindia.com/", target: "_blank", rel: "noopener noreferrer" },
  ];

  return (
    <header className="public-nav">
      <Brand/>
      <SpotlightNavbar items={navItems} className="public-nav-spotlight" />
      <RadialGlowButton href="/login" className="text-sm">
        Access terminal <span>↗</span>
      </RadialGlowButton>
    </header>
  );
}

export function Footer(){
  return (
    <footer>
      <Brand/>
      <p>Precision. Discipline. Automated Execution.</p>
      <div>
        {['about','markets','news','features','automated-trading','risk-management','how-it-works','technology','security','faq','contact','terms','privacy','risk-disclosure'].map(p=>(
          <Link key={p} href={'/'+p}>{p.replaceAll('-',' ')}</Link>
        ))}
      </div>
      <small>Real market data · Hybrid Paper Testing &amp; Zerodha Kite execution. Derivatives involve substantial risk.</small>
    </footer>
  );
}
