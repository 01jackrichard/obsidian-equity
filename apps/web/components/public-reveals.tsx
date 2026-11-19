'use client';
import { useEffect } from 'react';
export default function PublicReveals() {
  useEffect(() => {
    const root = document.querySelector<HTMLElement>('.matrix-site');
    if (!root) return;
    let frame = 0;
    let request = 0;
    const cancel = () => { request++; cancelAnimationFrame(frame); frame = 0; };
    const onKey = (event: KeyboardEvent) => {
      if (['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', ' ', 'Escape', 'Tab'].includes(event.key)) cancel();
    };
    const onClick = async (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      if (!(event.target instanceof Element)) return;
      const link = event.target.closest<HTMLAnchorElement>('.mx-anchor-nav a[href^="#"]');
      if (!link) return;
      const target = document.getElementById(link.hash.slice(1));
      if (!target) return;
      event.preventDefault();
      cancel();
      const currentRequest = request;
      await Promise.race([document.fonts.ready, new Promise(resolve => setTimeout(resolve, 300))]);
      if (currentRequest !== request) return;
      const start = window.scrollY;
      const margin = parseFloat(getComputedStyle(target).scrollMarginTop) || 0;
      const end = Math.max(0, Math.min(target.getBoundingClientRect().top + start - margin, document.documentElement.scrollHeight - window.innerHeight));
      const distance = end - start;
      const duration = Math.min(2400, Math.max(1500, Math.abs(distance) * 0.32));
      const began = performance.now();
      if (location.hash !== link.hash) history.pushState(history.state, '', link.hash);
      const finish = () => {
        const previous = target.getAttribute('tabindex');
        target.setAttribute('tabindex', '-1');
        target.focus({ preventScroll: true });
        if (previous === null) target.removeAttribute('tabindex');
        else target.setAttribute('tabindex', previous);
      };
      if (matchMedia('(prefers-reduced-motion: reduce)').matches) {
        window.scrollTo({ top: end, behavior: 'instant' });
        finish();
        return;
      }
      const tick = (now: number) => {
        const progress = Math.min(1, (now - began) / duration);
        const eased = progress < 0.5 ? 4 * progress ** 3 : 1 - (-2 * progress + 2) ** 3 / 2;
        window.scrollTo({ top: start + distance * eased, behavior: 'instant' });
        if (progress < 1) frame = requestAnimationFrame(tick);
        else { frame = 0; finish(); }
      };
      frame = requestAnimationFrame(tick);
    };
    root.addEventListener('click', onClick);
    window.addEventListener('wheel', cancel, { passive: true });
    window.addEventListener('touchstart', cancel, { passive: true });
    window.addEventListener('keydown', onKey);
    window.addEventListener('popstate', cancel);
    window.addEventListener('resize', cancel);
    return () => {
      cancel();
      root.removeEventListener('click', onClick);
      window.removeEventListener('wheel', cancel);
      window.removeEventListener('touchstart', cancel);
      window.removeEventListener('keydown', onKey);
      window.removeEventListener('popstate', cancel);
      window.removeEventListener('resize', cancel);
    };
  }, []);
  useEffect(() => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const elements = document.querySelectorAll<HTMLElement>('.matrix-site .mx-display, .matrix-site .mx-steps article, .matrix-site .mx-manifesto h2, .matrix-site .mx-footer-invite h2');
    const observer = new IntersectionObserver(entries => {
      entries.forEach(entry => { if (entry.isIntersecting) { entry.target.classList.add('mx-revealed'); observer.unobserve(entry.target); } });
    }, { threshold: 0.08 });
    elements.forEach(element => {
      if (element.getBoundingClientRect().top > innerHeight) { element.classList.add('mx-reveal'); observer.observe(element); }
    });
    return () => { observer.disconnect(); elements.forEach(element => element.classList.remove('mx-reveal', 'mx-revealed')); };
  }, []);
  return null;
}
