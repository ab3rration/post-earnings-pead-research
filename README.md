# Autonomous Post-Earnings PEAD Research (`nanobot-ai`)

Zero-cost autonomous research pipeline using `HKUDS/nanobot` (`nanobot-ai`), SEC EDGAR `8-K` Item 2.02 `acceptanceDateTime`, and `yfinance`, running twice-hourly in 45-minute multi-cycle batches on GitHub Actions (`16,46 * * * *`).

## Domain
- Post-earnings `T+1` / `T+2` to `T+20` continuation & mean-reversion anomalies strictly *after* Item 2.02 release
- Enforces `D2 Open` entry whenever `D1` price/volume action conditions the trade
