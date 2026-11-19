"use client";
import { useEffect, useRef, useState } from 'react';
const labels = ['OBSIDIAN EQUITY', 'INITIALISING', 'OE / 001', 'DEFINED BY INTENT'];
const alphabet = 'QWERTZUIOPASDFGHJKLYXCVBNM';
export default function StairsPreloader({ onComplete, forceShow = false }: { onComplete?: () => void; forceShow?: boolean }) {
  const [active, setActive] = useState(true);
  const [run, setRun] = useState(0);
  const container = useRef<HTMLDivElement>(null);
  const callback = useRef(onComplete);
  callback.current = onComplete;
  useEffect(() => {
    const replay = () => { setActive(true); setRun(n => n + 1); };
    window.addEventListener('matrix_replay_intro', replay);
    return () => window.removeEventListener('matrix_replay_intro', replay);
  }, []);
  useEffect(() => {
    let cancelled = false, finished = false, frame = 0;
    let watchdog: ReturnType<typeof setTimeout>;
    const root = document.querySelector<HTMLElement>('.matrix-site');
    root?.classList.remove('oe-intro-ready');
    const covered = [...(root?.children ?? [])].filter((node): node is HTMLElement => node instanceof HTMLElement && !node.classList.contains('oe-intro') && node.tagName !== 'NOSCRIPT');
    const inertStates = covered.map(node => node.inert);
    covered.forEach(node => { node.inert = true; });
    const restore = () => covered.forEach((node, i) => { node.inert = inertStates[i]; });
    const finish = () => {
      if (cancelled || finished) return;
      finished = true;
      cancelAnimationFrame(frame);
      clearTimeout(watchdog);
      root?.classList.add('oe-intro-ready');
      restore();
      setActive(false);
      try { sessionStorage.setItem('matrix_intro_seen', '1'); } catch { /* Optional storage. */ }
      window.dispatchEvent(new Event('matrix:intro-complete'));
      callback.current?.();
    };
    const key = (event: KeyboardEvent) => { if (event.key === 'Escape') finish(); };
    const skip = () => finish();
    window.addEventListener('keydown', key);
    const element = container.current;
    element?.addEventListener('click', skip);
    const params = new URLSearchParams(location.search);
    let seen = false;
    try { seen = sessionStorage.getItem('matrix_intro_seen') === '1'; } catch { /* Optional storage. */ }
    const quick = (seen || Boolean(location.hash)) && !forceShow && run === 0 && params.get('intro') !== '1' && params.get('replay') !== '1';
    const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
    watchdog = setTimeout(finish, 5500);
    const start = () => {
      if (cancelled || finished) return;
      if (reduced) { finish(); return; }
      element?.classList.add('oe-intro-fonts-ready');
      const text = element?.querySelectorAll<HTMLElement>('[data-intro-text]');
      const mark = element?.querySelector<HTMLElement>('.oe-intro-logo');
      const began = performance.now();
      let previousTick = -1;
      const tick = (now: number) => {
        if (cancelled || finished) return;
        const elapsed = now - began;
        if (quick) {
          if (mark) mark.style.opacity = elapsed > 200 ? '0' : '1';
          if (elapsed > 350) { finish(); return; }
        } else {
          const slot = Math.floor(elapsed / 65);
          if (slot !== previousTick) {
            previousTick = slot;
            text?.forEach((node, i) => {
              const progress = Math.min(1, Math.max(0, (elapsed - (i === 1 ? 0 : (i + 1) * 108)) / 640));
              const exit = Math.min(1, Math.max(0, (elapsed - 2320) / 560));
              node.textContent = [...labels[i]].map((letter, index) => {
                if (exit > index / labels[i].length) return '\u00a0';
                if (letter === ' ') return ' ';
                return index / labels[i].length < progress ? letter : alphabet[(slot * 7 + index * 11 + i) % alphabet.length];
              }).join('');
            });
          }
          if (mark) mark.style.opacity = elapsed > 2720 ? '0' : elapsed > 100 ? '1' : '0';
          if (elapsed >= 2950) { finish(); return; }
        }
        frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
    };
    const fontTimeout = setTimeout(() => startOnce(), 1200);
    let started = false;
    const startOnce = () => { if (started) return; started = true; clearTimeout(fontTimeout); start(); };
    // The required font is requested explicitly, rather than waiting for unrelated page fonts.
    void Promise.all([document.fonts.load('12px MatrixLabel'), document.fonts.load('16px MatrixDisplay')]).then(startOnce, startOnce);
    return () => { restore(); cancelled = true; cancelAnimationFrame(frame); clearTimeout(watchdog); clearTimeout(fontTimeout); window.removeEventListener('keydown', key); element?.removeEventListener('click', skip); root?.classList.add('oe-intro-ready'); };
  }, [forceShow, run]);
  return <><noscript><style>{'.oe-intro{display:none!important}.matrix-site .mx-hero-copy,.matrix-site .mx-hero-bottom{opacity:1!important;transform:none!important}'}</style></noscript>{active && <div ref={container} className="oe-intro" aria-label="Obsidian Equity introduction"><div className="oe-intro-grid" aria-hidden="true"><span data-intro-text="" /><span className="oe-intro-status" data-intro-text="" /><span className="oe-intro-logo oe-mark" /><span data-intro-text="" /><span data-intro-text="" /></div><button type="button" className="oe-intro-skip">Skip introduction ↗</button></div>}</>;
}
