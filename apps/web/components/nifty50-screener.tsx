'use client';
import { useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import {
  ArrowDown,
  ArrowUp,
  ArrowUpDown,
  ArrowUpRight,
  Check,
  ChevronDown,
  Columns3,
  Copy,
  Download,
  ExternalLink,
  FileSpreadsheet,
  Layers3,
  Maximize2,
  Minimize2,
  Plus,
  Radio,
  RefreshCw,
  Search,
  Settings,
  Sparkles,
  X,
} from 'lucide-react';
import { api } from '@/lib/api';
import {
  allFoStocks,
  nifty500Stocks,
  nifty50Stocks,
  type EquityUniverse,
  type Nifty50ScreenerResponse,
  type Nifty50StockRow,
} from '@/lib/markets';
import { Button } from './ui/button';

type SortKey = 'sr' | 'name' | 'symbol' | 'close' | 'pct_change' | 'volume' | 'lot_size' | 'signal' | 'sector';
type SortDir = 'asc' | 'desc';

type VisibleCols = {
  sr: boolean;
  name: boolean;
  symbol: boolean;
  close: boolean;
  pct_change: boolean;
  volume: boolean;
  lot_size: boolean;
  signal: boolean;
  sector: boolean;
};

const DEFAULT_COLS: VisibleCols = {
  sr: true,
  name: true,
  symbol: true,
  close: true,
  pct_change: true,
  volume: true,
  lot_size: false,
  signal: false,
  sector: false,
};

const UNIVERSE_META: Record<
  EquityUniverse,
  {
    label: string;
    shortBadge: string;
    count: number;
    chartinkUrl: string;
    fileSlug: string;
    seed: readonly {
      sr: number;
      symbol: string;
      name: string;
      sector: string;
      lot_size?: number;
      chartink_url: string;
    }[];
  }
> = {
  nifty50: {
    label: 'Nifty 50',
    shortBadge: 'NIFTY 50 · 50 STOCKS',
    count: nifty50Stocks.length,
    chartinkUrl: 'https://chartink.com/screener/nifty-50-stocks',
    fileSlug: 'nifty-50-stocks',
    seed: nifty50Stocks,
  },
  all_fo: {
    label: 'All F&O',
    shortBadge: 'ALL F&O · 218 STOCKS',
    count: allFoStocks.length,
    chartinkUrl: 'https://chartink.com/screener/all-f-o-1',
    fileSlug: 'all-fo-218-stocks',
    seed: allFoStocks,
  },
  nifty500: {
    label: 'Nifty 500',
    shortBadge: `NIFTY 500 · ${nifty500Stocks.length} STOCKS`,
    count: nifty500Stocks.length,
    chartinkUrl: 'https://chartink.com/screener/nifty-500-stocks',
    fileSlug: 'nifty-500-stocks',
    seed: nifty500Stocks.map((s, i) => ({
      sr: i + 1,
      ...s,
      chartink_url: `https://chartink.com/stocks/${s.symbol.toLowerCase()}.html`,
    })),
  },
};

function buildInitialRows(universe: EquityUniverse): Nifty50StockRow[] {
  return UNIVERSE_META[universe].seed.map(s => ({
    ...s,
    lot_size: s.lot_size ?? null,
    close: null,
    prev_close: null,
    pct_change: null,
    volume: null,
    signal: 'UNAVAILABLE',
    supertrend_value: null,
    above_sma20: null,
    feed_ok: false,
    tracked: false,
  }));
}

function fmtInNumber(val: number | null | undefined, maxDecimals = 2): string {
  if (val === null || val === undefined || Number.isNaN(val)) return '—';
  return val.toLocaleString('en-IN', { maximumFractionDigits: maxDecimals });
}

function fmtPct(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return '—';
  const sign = val > 0 ? '+' : '';
  return `${sign}${Number(val.toFixed(2))}%`;
}

function sanitizeExportCell(val: string | number | null | undefined): string {
  const s = val === null || val === undefined ? '' : String(val);
  return /^[=+\-@\t\r]/.test(s) ? `'${s}` : s;
}

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function buildPageList(current: number, total: number): (number | 'ellipsis')[] {
  if (total <= 7) {
    return Array.from({ length: total }, (_, idx) => idx + 1);
  }
  const pages: (number | 'ellipsis')[] = [1];
  const left = Math.max(2, current - 1);
  const right = Math.min(total - 1, current + 1);
  if (left > 2) pages.push('ellipsis');
  for (let p = left; p <= right; p += 1) pages.push(p);
  if (right < total - 1) pages.push('ellipsis');
  pages.push(total);
  return pages;
}

export default function Nifty50Screener({
  publicView = false,
  onSelectSymbol,
  selectedSymbol,
  initialUniverse = 'nifty50',
}: {
  publicView?: boolean;
  onSelectSymbol?: (symbol: string, lotSize?: number | null) => void;
  selectedSymbol?: string;
  initialUniverse?: EquityUniverse;
}) {
  const [universe, setUniverse] = useState<EquityUniverse>(initialUniverse);
  const [rows, setRows] = useState<Nifty50StockRow[]>(() => buildInitialRows(initialUniverse));
  const [feedStatus, setFeedStatus] = useState<'LIVE' | 'PARTIAL' | 'OFFLINE' | 'PUBLIC'>(
    publicView ? 'PUBLIC' : 'OFFLINE'
  );
  const [fetchedAt, setFetchedAt] = useState<string | null>(null);
  const [loading, setLoading] = useState(!publicView);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [rowBusy, setRowBusy] = useState<Record<string, boolean>>({});
  const [statusMessage, setStatusMessage] = useState('');
  const [scanSummary, setScanSummary] = useState<Nifty50ScreenerResponse['summary'] | null>(null);
  const [scanAllActive, setScanAllActive] = useState(false);

  const [search, setSearch] = useState('');
  const [sortKey, setSortKey] = useState<SortKey>('pct_change');
  const [sortDir, setSortDir] = useState<SortDir>('desc');
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState<number>(20); // 0 means Show All at Once
  const [pageInput, setPageInput] = useState('1');

  const [visibleCols, setVisibleCols] = useState<VisibleCols>(DEFAULT_COLS);
  const [showColMenu, setShowColMenu] = useState(false);
  const [showSettingsMenu, setShowSettingsMenu] = useState(false);
  const [compactRows, setCompactRows] = useState(false);
  const [quickFilter, setQuickFilter] = useState<'all' | 'tracked' | 'gainers' | 'bullish'>('all');
  const [copiedBanner, setCopiedBanner] = useState('');

  // Read optional ?screener=all_fo | nifty50 on mount
  useEffect(() => {
    const param = new URLSearchParams(location.search).get('screener');
    if (param === 'all_fo' || param === 'nifty50' || param === 'nifty500') {
      setUniverse(param);
      setRows(buildInitialRows(param));
    }
  }, []);

  async function loadScreener(targetUniverse: EquityUniverse, forceRefresh = false, isCancelled?: () => boolean) {
    if (publicView) {
      setRows(buildInitialRows(targetUniverse));
      setFeedStatus('PUBLIC');
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const data = await api<Nifty50ScreenerResponse>(
        `/scanners/equity/${targetUniverse}${forceRefresh ? '?refresh=true' : ''}`
      );
      if (isCancelled?.()) return;
      setRows(data.stocks);
      setFeedStatus(data.feed_status);
      setFetchedAt(data.fetched_at);
      setScanAllActive(data.scan_all_active);
      if (data.feed_status === 'OFFLINE') {
        setSortKey('sr');
        setSortDir('asc');
      }
    } catch {
      if (isCancelled?.()) return;
      setFeedStatus('OFFLINE');
    } finally {
      if (!isCancelled?.()) setLoading(false);
    }
  }

  useEffect(() => {
    let cancelled = false;
    setRows(buildInitialRows(universe));
    setStatusMessage('');
    setScanSummary(null);
    setPage(1);
    setSearch('');
    setQuickFilter('all');
    if (publicView) {
      setSortKey('sr');
      setSortDir('asc');
      setFeedStatus('PUBLIC');
      setLoading(false);
    } else {
      void loadScreener(universe, false, () => cancelled);
    }
    return () => {
      cancelled = true;
    };
  }, [universe, publicView]);

  function selectUniverse(next: EquityUniverse) {
    if (next === universe) return;
    setUniverse(next);
    setShowColMenu(false);
    setShowSettingsMenu(false);
    const params = new URLSearchParams(location.search);
    params.set('market', 'equity');
    params.set('screener', next);
    history.replaceState(null, '', `${location.pathname}?${params.toString()}`);
  }

  const filteredAndSorted = useMemo(() => {
    const q = search.trim().toLowerCase();
    const filtered = rows.filter(r => {
      if (q && !(r.name.toLowerCase().includes(q) || r.symbol.toLowerCase().includes(q) || r.sector.toLowerCase().includes(q))) {
        return false;
      }
      if (quickFilter === 'tracked' && !r.tracked) return false;
      if (quickFilter === 'gainers' && (r.pct_change === null || r.pct_change <= 0)) return false;
      if (quickFilter === 'bullish' && r.signal !== 'BULLISH') return false;
      return true;
    });

    const sorted = [...filtered].sort((a, b) => {
      const mult = sortDir === 'asc' ? 1 : -1;
      const getVal = (item: Nifty50StockRow): string | number | null => item[sortKey] ?? null;
      const va = getVal(a);
      const vb = getVal(b);
      if (va === null && vb === null) return a.sr - b.sr;
      if (va === null) return 1;
      if (vb === null) return -1;
      if (typeof va === 'number' && typeof vb === 'number') {
        return (va - vb) * mult;
      }
      return String(va).localeCompare(String(vb)) * mult;
    });

    return sorted;
  }, [rows, search, quickFilter, sortKey, sortDir]);

  const effectivePerPage = perPage === 0 ? Math.max(1, filteredAndSorted.length) : perPage;
  const totalPages = Math.max(1, Math.ceil(filteredAndSorted.length / effectivePerPage));
  const safePage = Math.min(page, totalPages);
  const startIndex = perPage === 0 ? 0 : (safePage - 1) * effectivePerPage;
  const displayedRows =
    perPage === 0
      ? filteredAndSorted
      : filteredAndSorted.slice(startIndex, startIndex + effectivePerPage);

  useEffect(() => {
    setPageInput(String(safePage));
  }, [safePage]);

  function handleSort(col: SortKey) {
    if (sortKey === col) {
      setSortDir(d => (d === 'desc' ? 'asc' : 'desc'));
    } else {
      setSortKey(col);
      setSortDir(col === 'name' || col === 'symbol' || col === 'sr' || col === 'sector' ? 'asc' : 'desc');
    }
    setPage(1);
  }

  function renderSortIcon(col: SortKey) {
    if (sortKey !== col) return <ArrowUpDown size={12} className="ci-sort-icon muted" />;
    return sortDir === 'asc' ? (
      <ArrowUp size={12} className="ci-sort-icon active" />
    ) : (
      <ArrowDown size={12} className="ci-sort-icon active" />
    );
  }

  async function toggleTrack(row: Nifty50StockRow) {
    if (publicView) {
      location.href = '/login';
      return;
    }
    setRowBusy(prev => ({ ...prev, [row.symbol]: true }));
    try {
      const res = await api<{ symbol: string; tracked: boolean; scan_all_active: boolean }>(
        `/scanners/equity/${universe}/toggle`,
        {
          method: 'POST',
          body: JSON.stringify({ symbol: row.symbol, tracked: !row.tracked }),
        }
      );
      setRows(prev =>
        prev.map(item => (item.symbol === row.symbol ? { ...item, tracked: res.tracked } : item))
      );
      setScanAllActive(res.scan_all_active);
    } catch (e) {
      setStatusMessage(e instanceof Error ? e.message : 'Unable to update stock tracking.');
    } finally {
      setRowBusy(prev => ({ ...prev, [row.symbol]: false }));
    }
  }

  async function handleAllAtOnce(action: 'scan_all' | 'clear_all') {
    if (publicView) {
      location.href = '/login';
      return;
    }
    setBulkBusy(true);
    setStatusMessage('');
    try {
      const res = await api<Nifty50ScreenerResponse>(`/scanners/equity/${universe}/all-at-once`, {
        method: 'POST',
        body: JSON.stringify({ action, refresh: action === 'scan_all' }),
      });
      setRows(res.stocks);
      setFeedStatus(res.feed_status);
      setFetchedAt(res.fetched_at);
      setScanAllActive(res.scan_all_active);
      setScanSummary(res.summary || null);
      if (res.message) setStatusMessage(res.message);
      if (action === 'scan_all') {
        setVisibleCols(prev => ({ ...prev, signal: true }));
        setPerPage(0);
        setPage(1);
      } else {
        setScanSummary(null);
      }
    } catch (e) {
      setStatusMessage(e instanceof Error ? e.message : 'Bulk action failed.');
    } finally {
      setBulkBusy(false);
    }
  }

  function exportHeaders() {
    const cols: { key: keyof VisibleCols; label: string }[] = [];
    if (visibleCols.sr) cols.push({ key: 'sr', label: 'Sr.' });
    if (visibleCols.name) cols.push({ key: 'name', label: 'Stock Name' });
    if (visibleCols.symbol) cols.push({ key: 'symbol', label: 'Symbol' });
    if (visibleCols.close) cols.push({ key: 'close', label: 'Close' });
    if (visibleCols.pct_change) cols.push({ key: 'pct_change', label: '%_change' });
    if (visibleCols.volume) cols.push({ key: 'volume', label: 'Volume' });
    if (visibleCols.lot_size) cols.push({ key: 'lot_size', label: 'Lot Size' });
    if (visibleCols.signal) cols.push({ key: 'signal', label: 'Supertrend (10,3)' });
    if (visibleCols.sector) cols.push({ key: 'sector', label: 'Sector' });
    return cols;
  }

  async function handleCopy() {
    const cols = exportHeaders();
    const lines = [cols.map(c => c.label).join('\t')];
    filteredAndSorted.forEach((r, idx) => {
      const vals = cols.map(c => {
        if (c.key === 'sr') return String(idx + 1);
        if (c.key === 'close') return fmtInNumber(r.close);
        if (c.key === 'pct_change') return fmtPct(r.pct_change);
        if (c.key === 'volume') return fmtInNumber(r.volume, 0);
        if (c.key === 'lot_size') return fmtInNumber(r.lot_size, 0);
        return String(r[c.key] ?? '');
      });
      lines.push(vals.join('\t'));
    });
    try {
      await navigator.clipboard.writeText(lines.join('\n'));
      setCopiedBanner(`Copied ${filteredAndSorted.length} stocks`);
      setTimeout(() => setCopiedBanner(''), 2400);
    } catch {
      setCopiedBanner('Clipboard blocked by browser');
      setTimeout(() => setCopiedBanner(''), 2400);
    }
  }

  function handleDownloadCsv() {
    const cols = exportHeaders();
    const escapeCsv = (s: string) => `"${s.replace(/"/g, '""')}"`;
    const csvRows = [cols.map(c => escapeCsv(c.label)).join(',')];
    filteredAndSorted.forEach((r, idx) => {
      const vals = cols.map(c => {
        if (c.key === 'sr') return String(idx + 1);
        if (c.key === 'close') return r.close === null ? '' : String(r.close);
        if (c.key === 'pct_change') return r.pct_change === null ? '' : `${r.pct_change}%`;
        if (c.key === 'volume') return r.volume === null ? '' : String(r.volume);
        if (c.key === 'lot_size') return r.lot_size === null || r.lot_size === undefined ? '' : String(r.lot_size);
        return escapeCsv(sanitizeExportCell(r[c.key]));
      });
      csvRows.push(vals.join(','));
    });
    const blob = new Blob(['\ufeff' + csvRows.join('\r\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${UNIVERSE_META[universe].fileSlug}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  function handleDownloadExcel() {
    const cols = exportHeaders();
    const thead = `<tr>${cols.map(c => `<th>${escapeHtml(c.label)}</th>`).join('')}</tr>`;
    const tbody = filteredAndSorted
      .map((r, idx) => {
        const tds = cols.map(c => {
          let raw = '';
          if (c.key === 'sr') raw = String(idx + 1);
          else if (c.key === 'close') raw = r.close === null ? '' : String(r.close);
          else if (c.key === 'pct_change') raw = r.pct_change === null ? '' : `${r.pct_change}%`;
          else if (c.key === 'volume') raw = r.volume === null ? '' : String(r.volume);
          else if (c.key === 'lot_size') raw = r.lot_size === null || r.lot_size === undefined ? '' : String(r.lot_size);
          else raw = sanitizeExportCell(r[c.key]);
          return `<td>${escapeHtml(raw)}</td>`;
        });
        return `<tr>${tds.join('')}</tr>`;
      })
      .join('');
    const html = `<html><head><meta charset="utf-8" /></head><body><table border="1">${thead}${tbody}</table></body></html>`;
    const blob = new Blob([html], { type: 'application/vnd.ms-excel;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${UNIVERSE_META[universe].fileSlug}.xls`;
    a.click();
    URL.revokeObjectURL(url);
  }

  const meta = UNIVERSE_META[universe];
  const topMover = useMemo(() => {
    const tracked = rows.filter(r => r.tracked);
    const pool = tracked.length ? tracked : rows;
    return pool.find(r => r.signal === 'BULLISH') || pool[0] || rows[0];
  }, [rows]);

  const trackedCount = rows.filter(r => r.tracked).length;

  function openBulkAutoTrade(symbolsToTrade: string[]) {
    if (publicView) {
      location.href = '/login';
      return;
    }
    const clean = Array.from(new Set(symbolsToTrade.map(s => s.trim().toUpperCase()).filter(Boolean)));
    if (!clean.length) return;
    try {
      sessionStorage.setItem('mm_bulk_symbols', JSON.stringify(clean));
    } catch {
      // ignore storage errors
    }
    const qs = new URLSearchParams({ market: 'equity', bulk: '1' });
    if (clean.length <= 20) {
      qs.set('symbols', clean.join(','));
    } else {
      qs.set('symbol', clean[0]);
    }
    location.href = `/dashboard/trade?${qs.toString()}`;
  }
  const shownFrom = filteredAndSorted.length === 0 ? 0 : startIndex + 1;
  const shownTo = Math.min(startIndex + displayedRows.length, filteredAndSorted.length);
  const pageButtons = useMemo(() => buildPageList(safePage, totalPages), [safePage, totalPages]);

  return (
    <section className="chartink-panel" aria-label={`${meta.label} Equity Screener`}>
      {/* Universe switcher inside Equity */}
      <div className="ci-universe-bar" role="tablist" aria-label="Equity screener lists">
        <button
          type="button"
          role="tab"
          aria-selected={universe === 'nifty50'}
          className={`ci-universe-tab ${universe === 'nifty50' ? 'active' : ''}`}
          onClick={() => selectUniverse('nifty50')}
        >
          <span>Nifty 50</span>
          <span className="ci-universe-count">50 stocks</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={universe === 'all_fo'}
          className={`ci-universe-tab ${universe === 'all_fo' ? 'active' : ''}`}
          onClick={() => selectUniverse('all_fo')}
        >
          <span>All F&amp;O</span>
          <span className="ci-universe-count">218 stocks</span>
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={universe === 'nifty500'}
          className={`ci-universe-tab ${universe === 'nifty500' ? 'active' : ''}`}
          onClick={() => selectUniverse('nifty500')}
        >
          <span>Nifty 500</span>
          <span className="ci-universe-count">{nifty500Stocks.length} stocks</span>
        </button>
      </div>

      {/* Header matching Chartink STOCKS title + Matrix live feed bar */}
      <div className="ci-header-bar">
        <div className="ci-title-wrap">
          <h3>STOCKS</h3>
          <span className="ci-index-pill">{meta.shortBadge}</span>
          {feedStatus === 'LIVE' && (
            <span className="ci-feed-pill live">
              <Radio size={12} />
              Live NSE Feed
              {fetchedAt ? ` · ${new Date(fetchedAt).toLocaleTimeString('en-IN', { hour12: false })}` : ''}
            </span>
          )}
          {feedStatus === 'PARTIAL' && (
            <span className="ci-feed-pill warn">
              Partial NSE Feed ({rows.filter(r => r.feed_ok).length}/{rows.length} live)
            </span>
          )}
          {feedStatus === 'OFFLINE' && (
            <span className="ci-feed-pill offline">
              {loading ? 'Loading live NSE feed…' : 'Feed offline — quotes unavailable'}
            </span>
          )}
          {feedStatus === 'PUBLIC' && (
            <span className="ci-feed-pill offline">Sign in for live NSE quotes</span>
          )}
        </div>

        <div className="ci-header-links">
          {!publicView && (
            <button
              type="button"
              className="ci-refresh-btn-refined"
              onClick={() => loadScreener(universe, true)}
              disabled={loading}
              title="Refresh live NSE quotes"
              aria-label="Refresh live NSE quotes"
            >
              <RefreshCw size={14} className={loading ? 'spin' : ''} />
            </button>
          )}
          <a
            href={meta.chartinkUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="ci-ext-link"
          >
            Chartink {meta.label} <ExternalLink size={12} />
          </a>
        </div>
      </div>

      {/* Exact Chartink top toolbar */}
      <div className="ci-toolbar">
        <div className="ci-toolbar-left">
          <div className="ci-popover-anchor">
            <button
              type="button"
              className="ci-btn-blue"
              onClick={() => {
                setShowColMenu(v => !v);
                setShowSettingsMenu(false);
              }}
            >
              <Columns3 size={13} />
              <span>Customize columns</span>
              <ChevronDown size={12} />
            </button>
            {showColMenu && (
              <div className="ci-popover" role="menu">
                <div className="ci-popover-title">Visible Columns</div>
                {(
                  [
                    ['sr', 'Sr.'],
                    ['name', 'Stock Name'],
                    ['symbol', 'Symbol'],
                    ['close', 'Close'],
                    ['pct_change', '%_change'],
                    ['volume', 'Volume'],
                    ['lot_size', 'F&O Lot Size'],
                    ['signal', 'Supertrend (10,3)'],
                    ['sector', 'Sector'],
                  ] as [keyof VisibleCols, string][]
                ).map(([key, label]) => (
                  <label key={key} className="ci-check-item">
                    <input
                      type="checkbox"
                      checked={visibleCols[key]}
                      onChange={e =>
                        setVisibleCols(prev => ({ ...prev, [key]: e.target.checked }))
                      }
                    />
                    <span>{label}</span>
                  </label>
                ))}
                <button
                  type="button"
                  className="ci-popover-reset"
                  onClick={() => setVisibleCols(DEFAULT_COLS)}
                >
                  Reset defaults
                </button>
              </div>
            )}
          </div>

          <button type="button" className="ci-btn-blue" onClick={handleCopy}>
            <Copy size={13} /> Copy
          </button>
          <button type="button" className="ci-btn-blue" onClick={handleDownloadCsv}>
            <Download size={13} /> CSV
          </button>
          <button type="button" className="ci-btn-blue" onClick={handleDownloadExcel}>
            <FileSpreadsheet size={13} /> Excel
          </button>

          {copiedBanner && <span className="ci-toast">{copiedBanner}</span>}
        </div>

        <div className="ci-toolbar-right">
          <div className="ci-search-box" role="search">
            <input
              type="text"
              placeholder="Search stocks"
              aria-label="Search stocks"
              value={search}
              onChange={e => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
            {search ? (
              <button
                type="button"
                className="ci-clear-search"
                onClick={() => {
                  setSearch('');
                  setPage(1);
                }}
                aria-label="Clear search"
              >
                <X size={13} />
              </button>
            ) : (
              <Search size={14} className="ci-search-icon" />
            )}
          </div>

          <div className="ci-popover-anchor">
            <button
              type="button"
              className="ci-btn-settings"
              onClick={() => {
                setShowSettingsMenu(v => !v);
                setShowColMenu(false);
              }}
            >
              <Settings size={13} />
              <span>Settings</span>
              <ChevronDown size={12} />
            </button>
            {showSettingsMenu && (
              <div className="ci-popover right" role="menu">
                <div className="ci-popover-title">Screener Options</div>
                <label className="ci-check-item">
                  <input
                    type="checkbox"
                    checked={compactRows}
                    onChange={e => setCompactRows(e.target.checked)}
                  />
                  <span>Compact table density</span>
                </label>
                <label className="ci-check-item">
                  <input
                    type="checkbox"
                    checked={visibleCols.lot_size}
                    onChange={e =>
                      setVisibleCols(prev => ({ ...prev, lot_size: e.target.checked }))
                    }
                  />
                  <span>Show F&amp;O Lot Size</span>
                </label>
                <div className="ci-popover-subtitle">Quick Filter</div>
                {(
                  [
                    ['all', `All ${meta.label} (${rows.length})`],
                    ['tracked', `Watchlist Tracked (${trackedCount})`],
                    ['gainers', 'Gainers Only (% > 0)'],
                    ['bullish', 'Supertrend Bullish Only'],
                  ] as [typeof quickFilter, string][]
                ).map(([val, label]) => (
                  <button
                    key={val}
                    type="button"
                    className={`ci-menu-item ${quickFilter === val ? 'active' : ''}`}
                    onClick={() => {
                      setQuickFilter(val);
                      setPage(1);
                      setShowSettingsMenu(false);
                    }}
                  >
                    {label}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Live Scan Feedback Strip */}
      {(statusMessage || scanSummary) && (
        <div className="ci-scan-feedback">
          <span>{statusMessage}</span>
          {scanSummary && (
            <div className="ci-scan-badges">
              <span className="pos">Gainers: {scanSummary.gainers}</span>
              <span className="neg">Losers: {scanSummary.losers}</span>
              <span className="st-bull">Supertrend Bullish: {scanSummary.bullish}</span>
              <span className="st-bear">Bearish: {scanSummary.bearish}</span>
            </div>
          )}
        </div>
      )}

      {/* Exact Chartink Table */}
      <div className={`ci-table-wrap ${compactRows ? 'compact' : ''}`}>
        <table className="ci-table">
          <thead>
            <tr>
              {visibleCols.sr && (
                <th className="col-sr" onClick={() => handleSort('sr')}>
                  <span>Sr.</span>
                  {renderSortIcon('sr')}
                </th>
              )}
              {visibleCols.name && (
                <th className="col-name" onClick={() => handleSort('name')}>
                  <span>Stock Name</span>
                  {renderSortIcon('name')}
                </th>
              )}
              {visibleCols.symbol && (
                <th className="col-symbol" onClick={() => handleSort('symbol')}>
                  <span>Symbol</span>
                  {renderSortIcon('symbol')}
                </th>
              )}
              {visibleCols.close && (
                <th className="col-num" onClick={() => handleSort('close')}>
                  <span>Close</span>
                  {renderSortIcon('close')}
                </th>
              )}
              {visibleCols.pct_change && (
                <th className="col-num" onClick={() => handleSort('pct_change')}>
                  <span>%_change</span>
                  {renderSortIcon('pct_change')}
                </th>
              )}
              {visibleCols.volume && (
                <th className="col-num" onClick={() => handleSort('volume')}>
                  <span>Volume</span>
                  {renderSortIcon('volume')}
                </th>
              )}
              {visibleCols.lot_size && (
                <th className="col-num" onClick={() => handleSort('lot_size')}>
                  <span>Lot Size</span>
                  {renderSortIcon('lot_size')}
                </th>
              )}
              {visibleCols.signal && (
                <th className="col-sig" onClick={() => handleSort('signal')}>
                  <span>Supertrend (10,3)</span>
                  {renderSortIcon('signal')}
                </th>
              )}
              {visibleCols.sector && (
                <th className="col-sector" onClick={() => handleSort('sector')}>
                  <span>Sector</span>
                  {renderSortIcon('sector')}
                </th>
              )}
              <th className="col-plus" title="Track in watchlist & Strategy Lab shortcut">
                <button
                  type="button"
                  className="ci-header-plus"
                  onClick={() => handleAllAtOnce(scanAllActive ? 'clear_all' : 'scan_all')}
                  disabled={bulkBusy}
                  aria-label="Toggle all stocks"
                  title={
                    scanAllActive
                      ? 'Clear all tracked stocks'
                      : `Track & scan all ${rows.length} stocks`
                  }
                >
                  {scanAllActive ? <Check size={14} /> : <Plus size={14} />}
                </button>
              </th>
            </tr>
          </thead>

          <tbody>
            {displayedRows.map((stock, i) => {
              const displaySr = startIndex + i + 1;
              const pctClass =
                stock.pct_change === null
                  ? 'neutral'
                  : stock.pct_change > 0
                    ? 'positive'
                    : stock.pct_change < 0
                      ? 'negative'
                      : 'neutral';

              return (
                <tr
                  key={stock.symbol}
                  className={`${stock.tracked ? 'is-tracked' : ''} ${selectedSymbol === stock.symbol ? 'is-selected-chart' : ''}`.trim()}
                >
                  {visibleCols.sr && <td className="col-sr">{displaySr}</td>}
                  {visibleCols.name && (
                    <td className="col-name">
                      {onSelectSymbol ? (
                        <button
                          type="button"
                          className="ci-select-btn"
                          onClick={() => onSelectSymbol(stock.symbol, stock.lot_size)}
                          title={`Load live candlestick chart for ${stock.symbol}`}
                        >
                          {stock.name}
                        </button>
                      ) : (
                        <a
                          href={stock.chartink_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          title={`Open ${stock.name} on Chartink.com`}
                        >
                          {stock.name}
                        </a>
                      )}
                    </td>
                  )}
                  {visibleCols.symbol && (
                    <td className="col-symbol">
                      {onSelectSymbol ? (
                        <button
                          type="button"
                          className="ci-select-btn"
                          onClick={() => onSelectSymbol(stock.symbol, stock.lot_size)}
                          title={`Load live candlestick chart for ${stock.symbol}`}
                        >
                          {stock.symbol}
                        </button>
                      ) : (
                        <a
                          href={stock.chartink_url}
                          target="_blank"
                          rel="noopener noreferrer"
                          title={`Open ${stock.symbol} chart on Chartink.com`}
                        >
                          {stock.symbol}
                        </a>
                      )}
                    </td>
                  )}
                  {visibleCols.close && (
                    <td className="col-num">{fmtInNumber(stock.close)}</td>
                  )}
                  {visibleCols.pct_change && (
                    <td className={`col-num col-pct ${pctClass}`}>
                      {fmtPct(stock.pct_change)}
                    </td>
                  )}
                  {visibleCols.volume && (
                    <td className="col-num">{fmtInNumber(stock.volume, 0)}</td>
                  )}
                  {visibleCols.lot_size && (
                    <td className="col-num">{fmtInNumber(stock.lot_size, 0)}</td>
                  )}
                  {visibleCols.signal && (
                    <td className="col-sig">
                      <span className={`ci-st-badge ${stock.signal.toLowerCase()}`}>
                        {stock.signal === 'UNAVAILABLE' ? 'OFFLINE' : stock.signal}
                        {stock.supertrend_value !== null ? ` · ${fmtInNumber(stock.supertrend_value)}` : ''}
                      </span>
                    </td>
                  )}
                  {visibleCols.sector && (
                    <td className="col-sector">{stock.sector}</td>
                  )}
                  <td className="col-plus">
                    <div className="ci-row-actions">
                      <button
                        type="button"
                        className={`ci-row-plus ${stock.tracked ? 'tracked' : ''}`}
                        onClick={() => toggleTrack(stock)}
                        disabled={Boolean(rowBusy[stock.symbol])}
                        title={stock.tracked ? `Tracked (${stock.symbol})` : `Track ${stock.symbol} in scanner`}
                        aria-label={`Toggle track ${stock.symbol}`}
                      >
                        {stock.tracked ? <Check size={13} /> : <Plus size={13} />}
                      </button>
                      <Link
                        href={`/dashboard/trade?market=equity&symbol=${encodeURIComponent(stock.symbol)}`}
                        className="ci-row-lab"
                        title={`Automate ${stock.symbol} in Auto-Trade Builder`}
                        aria-label={`Open ${stock.symbol} in Auto-Trade Builder`}
                      >
                        <ArrowUpRight size={13} />
                      </Link>
                    </div>
                  </td>
                </tr>
              );
            })}

            {displayedRows.length === 0 && (
              <tr>
                <td colSpan={10} className="ci-empty-row">
                  No {meta.label} stocks match the active filter.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {/* Exact Chartink Bottom Bar + Smart Windowed Pagination */}
      <div className="ci-footer">
        <div className="ci-footer-left">
          <div className="ci-page-jump">
            <span className="ci-jump-label">Page</span>
            <input
              type="number"
              className="ci-page-input"
              aria-label="Page number"
              min={1}
              max={totalPages}
              value={pageInput}
              disabled={perPage === 0}
              onChange={e => {
                setPageInput(e.target.value);
                const parsed = parseInt(e.target.value, 10);
                if (!Number.isNaN(parsed) && parsed >= 1 && parsed <= totalPages) {
                  setPage(parsed);
                }
              }}
            />
            <span className="ci-jump-of">of {Math.max(1, totalPages)}</span>
          </div>
          <span className="ci-stock-range">
            <strong>{filteredAndSorted.length}</strong> stocks ({shownFrom} to {shownTo})
          </span>
        </div>

        <div className="ci-footer-mid">
          <div className="ci-per-page">
            <span className="ci-per-page-label">Per Page</span>
            <select
              className="ci-per-page-select"
              aria-label="Stocks per page"
              value={String(perPage)}
              onChange={e => {
                setPerPage(Number(e.target.value));
                setPage(1);
              }}
            >
              <option value="10">10</option>
              <option value="20">20</option>
              <option value="50">50</option>
              <option value="100">100</option>
              <option value="0">All</option>
            </select>
          </div>
        </div>

        <div className="ci-pagination">
          <button
            type="button"
            className="ci-page-btn"
            disabled={perPage === 0 || safePage <= 1}
            onClick={() => setPage(p => Math.max(1, p - 1))}
          >
            « Previous
          </button>
          {perPage > 0 &&
            pageButtons.map((pItem, idx) =>
              pItem === 'ellipsis' ? (
                <span key={`e-${idx}`} className="ci-page-ellipsis">
                  …
                </span>
              ) : (
                <button
                  key={pItem}
                  type="button"
                  className={`ci-page-btn num ${pItem === safePage ? 'active' : ''}`}
                  onClick={() => setPage(pItem)}
                >
                  {pItem}
                </button>
              )
            )}
          <button
            type="button"
            className="ci-page-btn"
            disabled={perPage === 0 || safePage >= totalPages}
            onClick={() => setPage(p => Math.min(totalPages, p + 1))}
          >
            Next »
          </button>
        </div>
      </div>

      {/* Dedicated Bottom Action Bar: "All of It at Once" */}
      <div className="ci-all-at-once-bar">
        <div className="ci-all-copy">
          <strong>All {filteredAndSorted.length} {meta.label} Stocks at Once</strong>
          <span>
            {perPage === 0
              ? `Showing all ${filteredAndSorted.length} constituents on one page without paging.`
              : `Currently viewing ${displayedRows.length} per page — expand or bulk-scan all ${rows.length} at once.`}
          </span>
        </div>

        <div className="ci-all-actions">
          <button
            type="button"
            className="ci-btn-show-all-refined"
            onClick={() => {
              if (perPage === 0) {
                setPerPage(20);
                setPage(1);
              } else {
                setPerPage(0);
                setPage(1);
              }
            }}
            title={perPage === 0 ? 'Switch to Paginated View (20 / Page)' : `Show all ${filteredAndSorted.length} stocks at once`}
          >
            {perPage === 0 ? (
              <>
                <Minimize2 size={14} />
                <span>Paginate (20 / Page)</span>
              </>
            ) : (
              <>
                <Maximize2 size={14} />
                <span>Show All {filteredAndSorted.length} at Once</span>
              </>
            )}
          </button>

          {trackedCount > 0 && !publicView && (
            <>
              <button
                type="button"
                className="ci-action-btn clear"
                disabled={bulkBusy}
                onClick={() => handleAllAtOnce('clear_all')}
              >
                Clear ({trackedCount})
              </button>
              <button
                type="button"
                className="ci-action-btn primary"
                disabled={bulkBusy}
                onClick={() => openBulkAutoTrade(rows.filter(r => r.tracked).map(r => r.symbol))}
              >
                <span>Auto-Trade Selected ({trackedCount})</span>
                <ArrowUpRight size={14} />
              </button>
            </>
          )}

          {!publicView && filteredAndSorted.length > 0 && (
            <button
              type="button"
              className="ci-action-btn secondary"
              disabled={bulkBusy}
              onClick={() => openBulkAutoTrade(filteredAndSorted.map(r => r.symbol))}
            >
              <span>Auto-Trade All ({filteredAndSorted.length})</span>
              <ArrowUpRight size={14} />
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
