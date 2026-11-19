"use client";

import React, { useEffect, useRef, useState } from "react";
import { animate } from "framer-motion";
import { usePathname, useRouter } from "next/navigation";
import { cn } from "@/lib/utils";

export interface NavItem {
  label: string;
  href: string;
  target?: string;
  rel?: string;
  onClick?: () => void;
}

export interface SpotlightNavbarProps {
  items?: NavItem[];
  className?: string;
  onItemClick?: (item: NavItem, index: number) => void;
  defaultActiveIndex?: number;
}

const DEFAULT_ITEMS: NavItem[] = [
  { label: "About", href: "/about" },
  { label: "Markets", href: "/markets" },
  { label: "News & updates", href: "/news" },
  { label: "Pricing", href: "/pricing" },
  { label: "NSE ↗", href: "https://www.nseindia.com/", target: "_blank", rel: "noopener noreferrer" },
];

export function SpotlightNavbar({
  items = DEFAULT_ITEMS,
  className,
  onItemClick,
  defaultActiveIndex = 0,
}: SpotlightNavbarProps) {
  const navRef = useRef<HTMLElement>(null);
  const pathname = usePathname();
  const router = useRouter();

  // Find initial active index matching current path if available
  const initialIndex = (() => {
    if (pathname) {
      const found = items.findIndex((it) => it.href === pathname);
      if (found !== -1) return found;
    }
    return defaultActiveIndex;
  })();

  const [activeIndex, setActiveIndex] = useState(initialIndex);
  const [hoverX, setHoverX] = useState<number | null>(null);
  const [isDark, setIsDark] = useState(false);

  // Sync active index when route changes
  useEffect(() => {
    if (pathname) {
      const found = items.findIndex((it) => it.href === pathname);
      if (found !== -1) {
        setActiveIndex(found);
      }
    }
  }, [pathname, items]);

  // Refs for the light positions so we can animate them imperatively
  const spotlightX = useRef(0);
  const ambienceX = useRef(0);

  useEffect(() => {
    const checkTheme = () => {
      setIsDark(document.documentElement.classList.contains("dark"));
    };
    checkTheme();
    const observer = new MutationObserver(checkTheme);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!navRef.current) return;
    const nav = navRef.current;

    const handleMouseMove = (e: MouseEvent) => {
      const rect = nav.getBoundingClientRect();
      const x = e.clientX - rect.left;
      setHoverX(x);
      spotlightX.current = x;
      nav.style.setProperty("--spotlight-x", `${x}px`);
    };

    const handleMouseLeave = () => {
      setHoverX(null);
      // When mouse leaves, spring the spotlight back to the active item
      const activeItem = nav.querySelector(`[data-index="${activeIndex}"]`);
      if (activeItem) {
        const navRect = nav.getBoundingClientRect();
        const itemRect = activeItem.getBoundingClientRect();
        const targetX = itemRect.left - navRect.left + itemRect.width / 2;

        animate(spotlightX.current, targetX, {
          type: "spring",
          stiffness: 200,
          damping: 20,
          onUpdate: (v) => {
            spotlightX.current = v;
            nav.style.setProperty("--spotlight-x", `${v}px`);
          },
        });
      }
    };

    nav.addEventListener("mousemove", handleMouseMove);
    nav.addEventListener("mouseleave", handleMouseLeave);

    return () => {
      nav.removeEventListener("mousemove", handleMouseMove);
      nav.removeEventListener("mouseleave", handleMouseLeave);
    };
  }, [activeIndex]);

  // Handle the Ambience (Active Item) Movement
  useEffect(() => {
    if (!navRef.current) return;
    const nav = navRef.current;
    const activeItem = nav.querySelector(`[data-index="${activeIndex}"]`);

    if (activeItem) {
      const navRect = nav.getBoundingClientRect();
      const itemRect = activeItem.getBoundingClientRect();
      const targetX = itemRect.left - navRect.left + itemRect.width / 2;

      animate(ambienceX.current, targetX, {
        type: "spring",
        stiffness: 200,
        damping: 20,
        onUpdate: (v) => {
          ambienceX.current = v;
          nav.style.setProperty("--ambience-x", `${v}px`);
        },
      });
    }
  }, [activeIndex]);

  const handleItemClick = (e: React.MouseEvent<HTMLAnchorElement>, item: NavItem, index: number) => {
    setActiveIndex(index);
    onItemClick?.(item, index);

    if (item.onClick) {
      e.preventDefault();
      item.onClick();
      return;
    }

    if (item.target === "_blank" || item.href.startsWith("http")) {
      // Let standard browser open new tab
      return;
    }

    if (item.href.startsWith("#")) {
      e.preventDefault();
      if (typeof window !== "undefined") {
        window.location.hash = item.href;
      }
      return;
    }

    if (item.href.startsWith("/")) {
      e.preventDefault();
      router.push(item.href);
    }
  };

  return (
    <div className={cn("relative flex items-center justify-center", className)}>
      <nav
        ref={navRef}
        className={cn(
          "spotlight-nav spotlight-nav-bg glass-border spotlight-nav-shadow",
          "relative h-11 rounded-full transition-all duration-300 overflow-hidden",
          "border border-[#cdcfc7] dark:border-neutral-800 bg-[#eeece6]/90 dark:bg-neutral-900/90 backdrop-blur-md shadow-sm"
        )}
        style={
          {
            "--spotlight-color": isDark ? "rgba(255,255,255,0.15)" : "rgba(38,43,41,0.12)",
            "--ambience-color": isDark ? "rgba(255,255,255,0.9)" : "rgba(38,43,41,0.85)",
          } as React.CSSProperties
        }
      >
        {/* Content */}
        <ul className="relative flex items-center h-full px-2 gap-0 z-[10] list-none m-0">
          {items.map((item, idx) => (
            <li key={idx} className="relative h-full flex items-center justify-center">
              <a
                href={item.href}
                target={item.target}
                rel={item.rel}
                data-index={idx}
                onClick={(e) => handleItemClick(e, item, idx)}
                className={cn(
                  "px-3.5 py-1.5 text-xs md:text-sm font-medium transition-colors duration-200 rounded-full select-none inline-flex items-center gap-1",
                  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neutral-400 dark:focus-visible:ring-white/30",
                  activeIndex === idx
                    ? "text-[#262b29] dark:text-white font-semibold"
                    : "text-[#647269] dark:text-neutral-400 hover:text-[#262b29] dark:hover:text-white"
                )}
              >
                {item.label}
              </a>
            </li>
          ))}
        </ul>

        {/* 1. Moving Spotlight (Follows Mouse) */}
        <div
          className="pointer-events-none absolute bottom-0 left-0 w-full h-full z-[1] transition-opacity duration-300"
          style={{
            opacity: hoverX !== null ? 1 : 0,
            background: `radial-gradient(120px circle at var(--spotlight-x, 50%) 100%, var(--spotlight-color, rgba(38,43,41,0.12)) 0%, transparent 60%)`,
          }}
        />

        {/* 2. Active State Ambience (Stays on Active) */}
        <div
          className="pointer-events-none absolute bottom-0 left-0 w-full h-[2px] z-[2]"
          style={{
            background: `radial-gradient(60px circle at var(--ambience-x, 50%) 0%, var(--ambience-color, rgba(38,43,41,0.85)) 0%, transparent 100%)`,
          }}
        />
      </nav>
    </div>
  );
}

export default SpotlightNavbar;
