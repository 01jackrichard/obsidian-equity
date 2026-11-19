import ObsidianBrand from '@/components/obsidian-brand';
import Link from 'next/link';
import './titangate.css';
import PublicReveals from '@/components/public-reveals';
import StairsPreloader from '@/components/stairs-preloader';
import PublicAtmosphere from '@/components/public-atmosphere';
import { RadialGlowButton } from '@/components/ui/radial-glow-button';

const questions = [
  ['What is Obsidian Equity?', 'Obsidian Equity brings market research, strategy configuration, paper testing, and trading controls into one workspace. Set your rules, review your activity, and keep your trading process organised.'],
  ['How do I access the terminal?', 'Select Access Terminal and sign in with your email and password. New accounts require a valid invitation. If you already have an account, use the password recovery link on the sign-in page when needed.'],
  ['Can I test a strategy before trading live?', 'Yes. Use Paper Testing to explore a strategy without placing real broker orders. Simulated results are a way to review your rules; they do not guarantee future live results.'],
  ['Which markets can I explore?', 'The workspace includes equity research, Nifty and Bank Nifty, commodities, and currency sections. Available instruments, data, and execution depend on the market and your connected services.'],
  ['What are the Fundamental controls?', 'Fundamental is where you configure session-level settings such as trading hours, daily profit targets, loss limits, and square-off preferences. Review these settings alongside your individual strategy rules.'],
  ['Does signing in place an order?', 'No. Signing in opens your workspace. Review the selected trading mode, broker connection, strategy, and risk settings before enabling live execution. Trading involves risk, and losses are possible.'],
];
const steps = [
  ['Explore', 'Find your market. Review the instruments and conditions that matter to you.'],
  ['Define', 'Choose your strategy, timeframe, position size, and exit rules.'],
  ['Test', 'Observe your setup in Paper Testing and review its behaviour.'],
  ['Review', 'Follow orders, positions, and results from a single workspace.'],
];

export default function Home() {
  return (
    <div className="matrix-site">
      <StairsPreloader />
      <PublicReveals />
      <a className="mx-skip" href="#vision">Skip to content</a>
      <header className="mx-header">
        <ObsidianBrand />
        <div className="mx-header-access"><RadialGlowButton href="/login" className="text-sm">Access Terminal ↗</RadialGlowButton></div>
      </header>
      <main>
        <section className="mx-hero" aria-labelledby="hero-title">
          <PublicAtmosphere src="/media/hero-motion.mp4" priority className="mx-hero-film" />
          <div className="mx-hero-copy">
            <p className="mx-label">A CLOSED NETWORK</p>
            <h1 id="hero-title" className="mx-infrastructure-title">A PRIVATE TRADING<br />INFRASTRUCTURE</h1>
            <nav className="mx-anchor-nav" aria-label="Explore Obsidian Equity">
              <a href="#vision">Vision</a><span>/</span><a href="#markets">Opportunities</a><span>/</span><a href="#process">Pioneers</a><span>/</span><a href="#manifesto">Manifesto</a><span>/</span><Link href="/terms">Terms</Link>
            </nav>
          </div>
          <div className="mx-hero-bottom"><h2>Invitation Only.</h2><span>Unmatched access to the</span><span>world’s most coveted opportunities.</span></div>
        </section>

        <section id="vision" className="mx-vision mx-section">
          <p className="mx-label">01 / OUR VISION</p>
          <h2 className="mx-display">A clearer view.<br />A more deliberate<br /><span>way to trade.</span></h2>
          <div className="mx-vision-lower">
            <div className="mx-vision-film"><PublicAtmosphere src="/media/vision-motion.mp4" /></div>
            <div className="mx-copy"><p>Markets move constantly.<br />Your process should have a foundation.</p><p>Bring research, strategy, and execution into one focused workspace. Make your rules explicit. Test your approach. Keep a record of what follows.</p><Link href="/about" className="mx-text-link">The Obsidian approach <span>↗</span></Link></div>
          </div>
        </section>

        <section className="mx-protection mx-section">
          <div className="mx-protection-copy"><p className="mx-label">DEFINED BOUNDARIES</p><h2 className="mx-display">Clarity in every<br /><span>decision.</span></h2><p className="mx-body">From individual stop-loss settings to session-level controls, put your trading rules where you can see them.</p><div className="mx-rule"><span>01</span><p>Strategy rules.<small>Timeframe, position size, targets, and exits.</small></p></div><div className="mx-rule"><span>02</span><p>Session controls.<small>Trading hours, daily limits, and square-off preferences.</small></p></div><div className="mx-rule"><span>03</span><p>A complete view.<small>Orders, open positions, and profit or loss.</small></p></div></div>
          <div className="mx-protection-film"><PublicAtmosphere src="/media/protection-motion.mp4" /></div>
        </section>

        <section id="markets" className="mx-markets mx-section">
          <p className="mx-label">02 / THE MARKETS</p>
          <h2 className="mx-display">Different markets.<br /><span>One workspace.</span></h2>
          <p className="mx-body">A place for the instruments you follow.<br />A consistent process for every setup.</p>
          <div className="mx-market-list">{['Equity', 'Nifty', 'Bank Nifty', 'Commodities', 'Currency'].map((name, i) => <Link href="/markets" key={name}><span className="mx-label">0{i + 1}</span><span>{name}</span><span aria-hidden="true">↗</span></Link>)}</div>
        </section>

        <section id="process" className="mx-process mx-section">
          <p className="mx-label">03 / THE PROCESS</p><h2 className="mx-display">From a view.<br /><span>To a defined approach.</span></h2>
          <div className="mx-steps">{steps.map(([title, copy], i) => <article key={title}><span className="mx-label">0{i + 1}</span><h3>{title}</h3><p>{copy}</p></article>)}</div>
        </section>

        <section id="faq" className="mx-faq mx-section" aria-labelledby="faq-title">
          <div><p className="mx-label">A FEW THINGS TO KNOW</p><h2 id="faq-title">Before you<br /><span>step inside.</span></h2></div>
          <div className="mx-questions">{questions.map(([q, a], i) => <details key={q} name="matrix-faq"><summary><span className="mx-label">0{i + 1}</span><span>{q}</span><span className="mx-faq-icon" aria-hidden="true" /></summary><div className="mx-answer"><p>{a}</p></div></details>)}</div>
        </section>
        <section id="manifesto" className="oe-conviction" aria-label="The Obsidian approach">
          <span className="oe-mark" aria-hidden="true" />
          <div className="oe-conviction-copy">
            <p>Inside Obsidian, <strong>discipline</strong> is deliberate, <strong>clarity</strong> is constant, and every decision begins with <strong>intention.</strong></p>
            <p>This is more than a trading workspace. It is a private infrastructure built around your process, your boundaries, and <strong>your next move.</strong></p>
          </div>
        </section>

        <div className="mx-footer-invite oe-closing-invite"><p className="mx-label">OBSIDIAN EQUITY</p><h2>Your next move.<br /><span>With intention.</span></h2><RadialGlowButton href="/login">Access Terminal ↗</RadialGlowButton></div>
        <div className="oe-monument" aria-hidden="true"><span>OE</span></div>

        <section className="oe-privilege" aria-labelledby="privilege-title">
          <h2 id="privilege-title">A Privilege.</h2>
          <h2 className="oe-privilege-muted">Beyond Reach.</h2>
          <div className="oe-privilege-copy"><p>Obsidian Equity is a private trading workspace. Access is by invitation, built around a considered approach to the markets.</p><p>A place for those who move with intention.</p></div>
          <div className="oe-privilege-brand"><ObsidianBrand /></div>
          <Link className="oe-privilege-link" href="/login">ACCESS TERMINAL <span aria-hidden="true">↗</span></Link>
          <div className="oe-privilege-legal"><span>© {new Date().getFullYear()} OBSIDIAN EQUITY</span><span>ALL RIGHTS RESERVED</span><span className="oe-maker">MADE BY <span>JACK RICHARD</span></span></div>
        </section>

      </main>

    </div>
  );
}
