'use client';

import React, { useState, useRef, useEffect, useCallback, KeyboardEvent } from 'react';
import { ChevronDown, Check } from 'lucide-react';
import type { MarketKind } from '@/lib/api';

export interface MarketSegmentOption {
  id: MarketKind;
  title: string;
  fullLabel: string;
  exchange: 'NSE' | 'NFO' | 'MCX' | 'CDS';
  pillClass: string;
  iconType: 'chart' | 'contract' | 'gold' | 'currency';
}

export const MARKET_SEGMENT_OPTIONS: MarketSegmentOption[] = [
  {
    id: 'equity',
    title: 'Equity',
    fullLabel: 'Equity (NSE)',
    exchange: 'NSE',
    pillClass: 'mm-pill-nse',
    iconType: 'chart',
  },
  {
    id: 'index-futures',
    title: 'Index Futures',
    fullLabel: 'Index Futures (NFO)',
    exchange: 'NFO',
    pillClass: 'mm-pill-nfo',
    iconType: 'contract',
  },
  {
    id: 'index-options',
    title: 'Index Options',
    fullLabel: 'Index Options (NFO)',
    exchange: 'NFO',
    pillClass: 'mm-pill-nfo',
    iconType: 'contract',
  },
  {
    id: 'commodities',
    title: 'Commodities',
    fullLabel: 'Commodities (MCX)',
    exchange: 'MCX',
    pillClass: 'mm-pill-mcx',
    iconType: 'gold',
  },
  {
    id: 'currency',
    title: 'Currency',
    fullLabel: 'Currency (CDS)',
    exchange: 'CDS',
    pillClass: 'mm-pill-cds',
    iconType: 'currency',
  },
];

function EquityChartIcon({ className = '' }: { className?: string }) {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="#05DF72"
      strokeWidth="2.2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <rect x="3" y="14" width="3.5" height="7" rx="1" fill="#05DF72" fillOpacity="0.25" />
      <rect x="9.5" y="10" width="3.5" height="11" rx="1" fill="#05DF72" fillOpacity="0.25" />
      <rect x="16" y="5" width="3.5" height="16" rx="1" fill="#05DF72" fillOpacity="0.25" />
      <path d="M4 11l6-5 5 4 6-7" />
      <polyline points="18 3 22 3 22 7" />
    </svg>
  );
}

function ContractIcon({ className = '' }: { className?: string }) {
  return (
    <svg
      width="19"
      height="19"
      viewBox="0 0 24 24"
      fill="none"
      stroke="#C084FC"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
      <polyline points="14 2 14 8 20 8" />
      <line x1="8" y1="13" x2="13" y2="13" />
      <line x1="8" y1="17" x2="11" y2="17" />
      <circle cx="17.5" cy="17.5" r="3.5" fill="#120c24" stroke="#C084FC" strokeWidth="1.6" />
      <path d="m16 17.5 1 1 2-2" stroke="#C084FC" strokeWidth="1.6" />
    </svg>
  );
}

function GoldBullionIcon({ className = '' }: { className?: string }) {
  return (
    <svg
      width="22"
      height="20"
      viewBox="0 0 26 22"
      fill="none"
      stroke="#FBBF24"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      {/* Top Gold Bar */}
      <polygon points="9,9 11,3 15,3 17,9" fill="#FBBF24" fillOpacity="0.2" />
      <polygon points="8,9 9,9 17,9 18,9 16,11 10,11" fill="#FBBF24" fillOpacity="0.35" />
      {/* Bottom Left Bar */}
      <polygon points="3,19 5,13 10,13 12,19" fill="#FBBF24" fillOpacity="0.2" />
      <polygon points="2,19 3,19 12,19 13,19 11.5,21 3.5,21" fill="#FBBF24" fillOpacity="0.35" />
      {/* Bottom Right Bar */}
      <polygon points="14,19 16,13 21,13 23,19" fill="#FBBF24" fillOpacity="0.2" />
      <polygon points="13,19 14,19 23,19 24,19 22.5,21 14.5,21" fill="#FBBF24" fillOpacity="0.35" />
    </svg>
  );
}

function CurrencyCoinIcon({ className = '' }: { className?: string }) {
  return (
    <svg
      width="22"
      height="22"
      viewBox="0 0 24 24"
      fill="none"
      stroke="#38BDF8"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      aria-hidden="true"
    >
      <circle cx="11" cy="11" r="8" fill="#38BDF8" fillOpacity="0.15" />
      <path d="M11 6v10" />
      <path d="M13 8.5a2 2 0 0 0-2-1.5c-1.1 0-2 .9-2 2s.9 2 2 2 2 .9 2 2-.9 2-2 2a2 2 0 0 1-2-1.5" />
      {/* 4-point sparkle star */}
      <path
        d="M20 15c0 2-1 3-3 3 2 0 3 1 3 3 0-2 1-3 3-3-2 0-3-1-3-3z"
        fill="#38BDF8"
        stroke="#38BDF8"
        strokeWidth="0.8"
      />
    </svg>
  );
}

function renderThematicIcon(type: MarketSegmentOption['iconType']) {
  switch (type) {
    case 'chart':
      return <EquityChartIcon />;
    case 'contract':
      return <ContractIcon />;
    case 'gold':
      return <GoldBullionIcon />;
    case 'currency':
      return <CurrencyCoinIcon />;
  }
}

interface MarketSegmentDropdownProps {
  value: MarketKind;
  onChange: (value: MarketKind) => void;
  label?: string;
  disabled?: boolean;
}

export default function MarketSegmentDropdown({
  value,
  onChange,
  label = 'Market Segment',
  disabled = false,
}: MarketSegmentDropdownProps) {
  const [isOpen, setIsOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  const selectedOption =
    MARKET_SEGMENT_OPTIONS.find((opt) => opt.id === value) || MARKET_SEGMENT_OPTIONS[0];

  // Close when clicked outside
  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    }
    if (isOpen) {
      document.addEventListener('mousedown', handleClickOutside);
    }
    return () => {
      document.removeEventListener('mousedown', handleClickOutside);
    };
  }, [isOpen]);

  // Keyboard navigation
  const handleKeyDown = useCallback(
    (e: KeyboardEvent<HTMLButtonElement | HTMLDivElement>) => {
      if (disabled) return;
      if (e.key === 'Escape') {
        setIsOpen(false);
      } else if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') {
        if (!isOpen) {
          e.preventDefault();
          setIsOpen(true);
        }
      }
    },
    [disabled, isOpen]
  );

  const handleSelect = (item: MarketSegmentOption) => {
    onChange(item.id);
    setIsOpen(false);
  };

  return (
    <div className="mm-market-dropdown-wrap" ref={containerRef}>
      {label && <span className="mm-market-dropdown-label">{label}</span>}

      {/* Trigger Button */}
      <button
        type="button"
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={isOpen}
        aria-label={`${label}: ${selectedOption.fullLabel}`}
        className={`mm-market-dropdown-trigger ${isOpen ? 'open' : ''}`}
        onClick={() => !disabled && setIsOpen(!isOpen)}
        onKeyDown={handleKeyDown}
      >
        <div className="mm-market-trigger-left">
          <span className="mm-market-trigger-title">{selectedOption.fullLabel}</span>
        </div>
        <div className="mm-market-trigger-right">
          <span className="mm-market-trigger-type">Market Type</span>
          <ChevronDown
            size={16}
            className={`mm-market-chevron ${isOpen ? 'open' : ''}`}
            aria-hidden="true"
          />
        </div>
      </button>

      {/* Floating Popover Menu */}
      {isOpen && (
        <div
          className="mm-market-dropdown-menu"
          role="listbox"
          aria-label={label}
        >
          {MARKET_SEGMENT_OPTIONS.map((item) => {
            const isSelected = item.id === value;
            return (
              <button
                key={item.id}
                type="button"
                role="option"
                aria-selected={isSelected}
                className={`mm-market-dropdown-item ${isSelected ? 'selected' : ''}`}
                onClick={() => handleSelect(item)}
              >
                <div className="mm-market-item-left">
                  {isSelected && (
                    <div className="mm-market-leading-icon" aria-hidden="true">
                      {renderThematicIcon(item.iconType)}
                    </div>
                  )}
                  <span className={`mm-badge-pill ${item.pillClass}`}>
                    {item.exchange}
                  </span>
                  <span className="mm-market-item-name">{item.title}</span>
                </div>

                <div className="mm-market-item-right">
                  {isSelected ? (
                    <div className="mm-market-selected-indicator" aria-hidden="true">
                      <span className="mm-market-vertical-divider" />
                      <Check size={18} className="mm-market-check-icon" />
                    </div>
                  ) : (
                    <div className="mm-market-thematic-icon" aria-hidden="true">
                      {renderThematicIcon(item.iconType)}
                    </div>
                  )}
                </div>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
