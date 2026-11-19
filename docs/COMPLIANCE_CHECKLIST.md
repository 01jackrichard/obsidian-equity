# Compliance review — NOT APPROVED
All statuses remain pending; only internal synthetic simulation is implemented.

- Broker configuration pending: no real credentials or verified account flow.
- Static-IP verification pending: Zerodha documents API order-placement static IP requirements effective 1 April 2026. A shared non-family group cannot assume eligibility.
- Exchange/provider approval pending: determine exact owner-developed vs third-party-provider arrangement; investigate NSE empanelment before external live use.
- Data licensing pending: no shared Kite feed. Any common display requires independently authorized data-provider terms.
- Legal, retention and security review pending; terms/privacy are clearly marked drafts.

Deployment gates LIVE_TRADING_ENABLED, LIVE_FO_ENABLED and EXTERNAL_USER_LIVE_TRADING_ENABLED default false. Any true value causes application startup to fail. Live adapter mutations also unconditionally reject. Normal administrators have no override. Enabling live requires new reviewed code, full risk/execution tests and separately documented approval, not a switch.

Official sources checked 2026-11-09:
- https://kite.trade/docs/connect/v3/
- https://kite.trade/docs/connect/v3/agent-setup/ (raw prompt.md fetch unsupported by browser tool)
- https://developers.kite.trade/
- https://zerodha.com/products/api/
- https://support.zerodha.com/category/trading-and-markets/general-kite/kite-api/articles/static-ip
- https://support.zerodha.com/category/trading-and-markets/general-kite/kite-api/articles/api-sandbox
- https://www.sebi.gov.in/legal/circulars/sep-2025/extension-of-timeline-for-implementation-of-sebi-circular-dated-february-04-2025-on-safer-participation-of-retail-investors-in-algorithmic-trading-_96979.html (SEBI/HO/MIRSD/MIRSD-PoD/P/CIR/2025/132)
- https://www.nseindia.com/static/trade/platform-services-non-neat-decision-support-tools-algorithm-trading
- https://www.nseindia.com/static/trade/empanelled-algo-providers-exchange

Reviewing these pages is not a legal determination or a complete review of every operational circular. A qualified reviewer and the broker must confirm the exact arrangement. No copy trading, pooled funds, credential sharing or cross-account replication is implemented.
