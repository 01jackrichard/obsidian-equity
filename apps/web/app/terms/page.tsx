import Link from 'next/link';
import ObsidianBrand from '@/components/obsidian-brand';
import { RadialGlowButton } from '@/components/ui/radial-glow-button';
import Skiper60 from '@/components/skiper60';
import '../titangate.css';
import './terms.css';

export const metadata = {
  title: 'Terms & Conditions — Obsidian Equity',
  description: 'Operating boundaries, deterministic execution rules, risk caps, and Zerodha Kite Connect integration terms.',
};

export default function TermsPage() {
  return <div className="oe-terms-page">
    <header className="oe-terms-header"><ObsidianBrand /><nav aria-label="Terms navigation"><Link href="/#manifesto">Back to website ↗</Link><RadialGlowButton href="/login">Access Terminal ↗</RadialGlowButton></nav></header>
    <main><Skiper60 /></main>
    <footer className="oe-terms-footer"><ObsidianBrand /><span>© {new Date().getFullYear()} OBSIDIAN EQUITY</span><span className="oe-maker">MADE BY <span>JACK RICHARD</span></span></footer>
  </div>;
}
