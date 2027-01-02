# POST-EARNINGS ANNOUNCEMENT DRIFT (PEAD) KNOWLEDGE BASE

All autonomous agents (`scout`, `quant`, `auditor`) MUST follow these domain rules and anti-leakage guardrails.

---

## 1. TARGET RESEARCH DOMAIN (POST-EARNINGS DRIFT)

Explore **only** post-earnings drift (`T+1` to `T+20`) **strictly AFTER** `8-K` Item 2.02 prints (using SEC EDGAR `acceptanceDateTime` -> `America/New_York` ET + `yfinance` OHLCV):
1. **Gap-and-Hold / Muted-Reaction Continuation (`D2 Open -> D5/D15/D20`):** When a stock beats/gaps or shows strong Day-1 accumulation without fading (`Close_1 > Open_1`), test strictly `D2 Open` entry (zero same-bar Day-1 look-ahead!).
2. **Post-Print Volatility Compression or Volume Decay Drift:** Post-earnings stabilization setups after initial `D1` digestion.
3. **Earnings-Season Congestion / Delayed Reaction:** `8-K` Item 2.02 releases occurring during peak-congestion days or late-Friday/holiday-eve sessions.
4. **Post-Earnings Overreaction Mean-Reversion (`D2 Open -> D5/D10`):** Oversold post-earnings drops with clean balance-sheet / volume exhaustion signals.

---

## 2. EXPLICIT EXCLUSIONS & WORKSPACE LESSONS (DO NOT REPEAT)

- **Pre-earnings strategies:** Excluded (Repo #1 `pre-earnings-research` domain).
- **Generic unconditional Day-0 PEAD:** Already falsified in workspace (`PEAD Phase 1: -0.25%`, `Phase 2B: -1.83%`).
- **Intraday Repricing Speed (`PEAD-Intraday 1.1`):** `41.4%` of the Day-0 move is priced at `09:30 ET`, `64.7%` at `10:00 ET`, and `83.9%` at `12:00 ET`. Retail cannot win fast intraday repricing.
- **No Synthetic / MD5 Fallbacks (`PEAD Phase 2C/5` catch):** Never synthesize fundamentals or `BMO`/`AMC` tags.

---

## 3. CRITICAL ANTI-LEAKAGE & EXECUTION RULES

1. **Exact `8-K` Item 2.02 Session Timing (`acceptanceDateTime` -> ET):**
   - `>= 16:00 ET` (`AMC`) -> Reaction day is `D1 = T+1`. Earliest unconditional entry is `D1 Open`; if conditioning on `D1` gap/close/volume, earliest honest entry is **`D2 Open`**!
   - `< 09:30 ET` (`BMO`) -> Reaction day is `D1 = T`. If conditioning on `D1` price action, earliest honest entry is **`D2 Open`**!
2. **ZERO Synthetic Data (HARD KILL):** NEVER use `np.random`, `random.*`, `hashlib.*`, or dummy dates.
3. **Slippage & Cash Account Realism:** `15 bps` RT for large/mega-cap (`ADV > $20M`), `35 bps` RT for mid/small-cap (`ADV $3M–$20M`). Simulate `< $2,000` long-only Fidelity cash account ($0 commissions, T+1 settled cash, `$250–$500` per position).
4. **Hard Out-of-Sample (2025–2026) Kill Gates:** `OOS Events >= 60`, `OOS Net PF >= 1.25`, `OOS Net Expectancy > 0`, `t-stat >= 2.0`, beats matched non-earnings calendar control by `>= +0.25%` per trade.

## Hostile Audit Lessons
- Large-cap S&P 500 post-earnings D2-to-D15 drift with 1.5x D1 volume (`PEAD-D2-VOL-ACCUM-005`) is statistically insignificant once clustered by earnings week (`OOS t_clust = 1.56`, `Ex-Top-3 t_clust = 1.14`) and locks up `$80–$2,000` cash slots — abandon 14-day S&P 500 PEAD holds and require calendar-week clustered `t >= 2.5` plus open-gap stop fills (`Open <= Stop_Price -> fill at Open`).
