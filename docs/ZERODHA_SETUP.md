# Zerodha setup — disabled execution
Reviewed 2026-11-09: official Kite API introduction, user/authentication, orders, exceptions, agent setup; developer portal; Zerodha API pricing/static-IP/sandbox guidance.

Register your own app and callback to https://YOUR_HOST/api/broker/callback. Set server-only KITE_API_KEY, KITE_API_SECRET, KITE_EXPECTED_USER, KITE_OWNER_USER_ID and a Fernet ENCRYPTION_KEY. The owner mapping deliberately rejects other members. Login happens on Zerodha; callback is tied to a one-time state token and an authenticated Hermes session. Exchange request token once, verify returned profile, encrypt token. Next-day 06:00 Asia/Kolkata expiry is recorded; earlier invalidation is possible. No refresh assumption. Revoke via broker then remove local token.

No credentials were supplied and the flow has not been verified against a real account. Position/order/funds/holdings reads exist; WebSocket ingestion, postback verification, instrument-master ingestion/storage, rate policy and full live reconciliation are not complete. All live mutation methods reject even if called directly. All deployment gates must remain false.

Connect is listed at ₹500/month with real-time WebSocket and historical data; Personal excludes those paid data services. No official sandbox. Sources: https://zerodha.com/products/api/ and https://support.zerodha.com/category/trading-and-markets/general-kite/kite-api/articles/kite-connect-api-faqs . Reverify before purchasing/integration.
