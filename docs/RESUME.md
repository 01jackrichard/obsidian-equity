# Resume here — 2026-11-11
Workspace C:/Work/Webtrade. Read README, ENGINEERING_REPORT, KNOWN_LIMITATIONS, TESTING.

Local runtime:
- Frontend: http://localhost:3000 (Next.js standalone production server)
- API: http://127.0.0.1:8000 (FastAPI daemon)
- Worker: Independent Python paper worker (.venv/Scripts/python.exe -m app.worker)
- Database: Local SQLite hermes.db
- Environment: HERMES_ENV_FILE=C:/Work/Webtrade/.env.local; PYTHONPATH=C:/Work/Webtrade/services/api
- Live flags remain strictly false; only 1 worker process is running.

Completed Features & Enhancements (2026-11-11):
1. **MCX Commodity Scanners**:
   - Built dedicated Commodity Scanner Desk (`/dashboard/markets?market=commodities`) backed by `/api/scanners/commodities` and `/api/scanners/commodities/toggle`.
   - Independent Scan ON / OFF toggle switches for Crude Oil (100 BBL), Natural Gas (1250 mmBtu), Gold (1kg), and Silver (30kg).
   - Real-time technical signal evaluation: computes Bullish / Bearish Supertrend trend flips, dynamic trailing support/resistance levels, signal strength, and timestamp.
   - Live status indicator: transitions between `STANDBY` and `SCANNING` with active pulsing dot animation.
   - Direct `Scan Now` manual scan trigger for instantaneous multi-commodity technical re-evaluation.
   - Direct Chartink.com MCX chart links (`crudeoil.html`, `naturalgas.html`, `gold.html`, `silver.html`) and Strategy Lab shortcuts.
   - User isolation: scanner states persist to `Record(kind='commodity_scanners')` and are strictly scoped by `user_id`.

2. **Expanded Timeframes & Clear Unit Reference**:
   - Added `1m` and `3m` granular timeframes across `research_models.py` (`TIMEFRAMES`, `Blueprint.timeframe`), `research.py` step calculations (60s and 180s), and the frontend.
   - Categorized timeframes into 4 labeled groups:
     - *Minutes (`m`)*: `1m` (1 min), `3m` (3 min), `5m` (5 min), `15m` (15 min), `30m` (30 min)
     - *Hours (`h`)*: `1h` (1 hour), `2h` (2 hours), `3h` (3 hours), `4h` (4 hours)
     - *Days / Weeks (`d` / `w`)*: `1d` (1 day), `1w` (1 week)
     - *Months (`mo`)*: `1mo` (1 month), `3mo` (3 months)
   - Added an explicit reference card: `"m = minutes (e.g. 1m = 1 minute, 3m = 3 minutes) · h = hours · d = days · w = weeks · mo = calendar months (e.g. 1mo = 1 month)"`.
   - Added interactive selection feedback highlighting active duration and purpose (e.g., fast scalp, intraday momentum, structural trend, or macro cycle).

3. **Chartink.com Stock Directory & Screener Hub**:
   - Integrated Chartink.com into the Equity Market Desk (`/dashboard/markets?market=equity`).
   - Top 10 Liquid Indian Equities directory (`RELIANCE`, `TCS`, `HDFCBANK`, `ICICIBANK`, `INFY`, `TATAMOTORS`, `SBIN`, `BHARTIARTL`, `ITC`, `LT`), each featuring direct `Chartink.com Chart ↗` links and `Configure Lab ↗` shortcuts.
   - Interactive Chartink Quick Launcher: input any custom NSE stock symbol to launch its interactive chart on Chartink.com in a new tab.
   - Pre-Configured Technical Screener Hub: direct links to professional Chartink screeners:
     - *Supertrend Bullish Cross* (15-minute cross above Supertrend 10, 3)
     - *High-Volume 15m Breakout* (15m volume > 2x 20 SMA with breakout)
     - *Multi-Timeframe SMA Bullish* (20, 50, 200 SMA bullish alignment)
     - *52-Week High Momentum Surge* (52-week breakout with institutional volume)

4. **Universal "Square Off All Positions" Header Action**:
   - Persistent emergency exit button placed in the workspace top header bar (`.dashboard-header`) across all pages.
   - Confirmation modal displaying protective action scope, paper execution boundary, and residual quantity reconciliation guarantee.
   - Dispatches emergency exits via `/api/positions/square-off-all` (aliased to `/api/fundamental/exit-all`), blocking new entries and requesting reconciliation to 0 residual quantity.

5. **Overall Website UI/UX Refinement & Matrix Market Rebranding**:
   - Renamed user-facing website identity to **Matrix Market** (`MATRIX MARKET` navigation, `M` logo emblem, document metadata, content pages, MFA issuer, password-reset email subject, and FastAPI title) while preserving database (`hermes.db`), environment (`HERMES_ENV_FILE`), and cookies cleanly.
   - Polished OLED dark theme inspired by `titangatequity.com`: `#030303` background, `#080809` surface, `#25252b` subtle borders, high-contrast readable typography (`#f8fafc`, `#94a3b8`), crisp status badges, and refined blue accents (`#3b82f6`, `#60a5fa`).
   - Overview page includes an interactive `MCX Commodity Scanners` quick status strip.
   - Flawless responsiveness: verified on mobile (390x844) with zero horizontal overflow (`window.scrollX === 0`), collapsible navigation drawer, and single-column card stacking.

6. **Testing & Validation**:
   - Backend pytest suite expanded to **115 passing tests** (added `test_scanners.py` covering defaults, toggles, scan-now, user isolation, and positions square-off alias).
   - Frontend Next.js 16 standalone production build succeeded with zero TypeScript errors.
   - Browser subagent visual QA passed all 6 test suites at both desktop and mobile viewports.
   - Ephemeral QA users disabled and sessions revoked in `hermes.db`.

Remaining limitations:
- Paper simulation only: live trading and real broker order placement remain deliberately disabled.
- Single synthetic contract: paper worker trades `SYNTHETIC-OPTION`; live exchange market feed integration and options chain UI require authorized licensed provider.
- Docker/PostgreSQL concurrent execution: unverified on this host; currently running on local SQLite single-worker setup.

## Recent Update — Equity Nifty 50 Chartink-Style Screener (2026-11-11)
- Added official 50-constituent NSE Nifty 50 Equity screener (`services/api/app/nifty50.py` and `/api/scanners/equity/nifty50*` routes in `services/api/app/scanners.py`) backed by real public Yahoo Finance (`.NS`) daily OHLCV quotes with 45-second caching and honest offline fallback (`—`, zero fabricated prices when disconnected).
- Added Chartink-style table UI (`apps/web/components/nifty50-screener.tsx`) in `apps/web/components/market-desk.tsx` (`Markets → Equity`) featuring sortable `Sr.`, `Stock Name` & `Symbol` (direct Chartink chart links), `Close`, color-tinted `%_change`, Indian-formatted `Volume`, optional `Supertrend (10,3)` & `Sector` columns, `Customize columns`, `Copy`, `CSV`, `Excel`, `Search stocks`, `Settings`, pagination (`Page #`, `Per Page`, `Previous/Next`), and bottom **All at Once** controls (`Show All 50 at Once` + `Scan & Select All 50 at Once`).
- Expanded `apps/web/lib/markets.ts` (`nifty50Stocks`) and `services/api/tests/test_scanners.py`; verified 118/118 backend tests passing, clean Next.js `tsc --noEmit` + `next build --webpack`, and live desktop/mobile browser verification on `http://localhost:3000/dashboard/markets?market=equity`.
- Expanded `Markets → Equity` with the **All F&O (218 Stocks)** Chartink-style screener (`https://chartink.com/screener/all-f-o-1`) alongside **Nifty 50 (50 Stocks)** via universe tabs inside [nifty50-screener.tsx](apps/web/components/nifty50-screener.tsx), backed by all 218 official NSE F&O underlying securities & lot sizes ([fo_universe.py](services/api/app/fo_universe.py), [fo-stocks.ts](apps/web/lib/fo-stocks.ts)) and parameterized `/api/scanners/equity/{universe}` routes ([scanners.py](services/api/app/scanners.py), [nifty50.py](services/api/app/nifty50.py)).
- Verified `119/119` backend tests passing, clean Next.js TypeScript + webpack build, and live desktop/mobile browser verification for both 50-stock and 218-stock views including windowed pagination, `Show All 218 at Once`, `Scan & Select All 218 at Once`, and optional `F&O Lot Size` column.
