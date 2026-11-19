'use client';
import { useEffect, useRef } from 'react';

/** Decorative source footage, played at its native speed. Below-fold clips load on approach. */
export default function PublicAtmosphere({ src, priority = false, className = '' }: { src: string; priority?: boolean; className?: string }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    const preference = matchMedia('(prefers-reduced-motion: reduce)');
    let inView = priority;
    let introFinished = true;
    if (priority && src.includes('hero-motion')) {
      const params = new URLSearchParams(location.search);
      try { introFinished = sessionStorage.getItem('matrix_intro_seen') === '1' && params.get('intro') !== '1' && params.get('replay') !== '1'; } catch { introFinished = false; }
    }
    const ensureSource = () => {
      if (inView && !preference.matches && !video.getAttribute('src')) { video.src = src; video.load(); }
    };
    const play = () => {
      ensureSource();
      if (introFinished && inView && !document.hidden && !preference.matches) void video.play().catch(() => {});
      else video.pause();
    };
    const onIntro = () => { introFinished = true; play(); };
    const onReplay = () => { if (src.includes('hero-motion')) { introFinished = false; video.pause(); video.currentTime = 0; } };
    window.addEventListener('matrix_replay_intro', onReplay);
    window.addEventListener('matrix:intro-complete', onIntro);
    const fallback = window.setTimeout(onIntro, 5600);
    const observer = new IntersectionObserver(([entry]) => {
      inView = entry.isIntersecting;
      play();
    }, { rootMargin: '160px' });
    observer.observe(video);
    document.addEventListener('visibilitychange', play);
    preference.addEventListener('change', play);
    play();
    return () => { video.pause(); window.removeEventListener('matrix_replay_intro', onReplay); clearTimeout(fallback); window.removeEventListener('matrix:intro-complete', onIntro); observer.disconnect(); document.removeEventListener('visibilitychange', play); preference.removeEventListener('change', play); };
  }, [src, priority]);
  return <div className={`mx-atmosphere ${className}`}><video ref={videoRef} src={priority ? src : undefined} poster={src.replace('.mp4', '.jpg')} muted loop playsInline preload={priority ? 'auto' : 'none'} aria-hidden="true" /></div>;
}
