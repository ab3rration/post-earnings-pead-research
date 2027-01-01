# Rejected Hypotheses Log

Do NOT re-test any hypothesis listed here.

| Date | Hypothesis ID | Summary | Reason Rejected | Key Metrics |
|---|---|---|---|---|
| 2027-01-01 | `PEAD-D2-MOM-001` | Post-Earnings Muted Reaction & Institutional Accumulation Continuation (D2 Open to D15) | 1. Out-of-Sample t-stat is 1.61 (fails the >= 2.0 requirement).
2. Out-of-Sample net expectancy (+0.828%) fails to beat the matched control group return (+1.234%), resulting in a negative control differential (-0.406%, which fails the >= +0.25% requirement).
3. In-Sample also underperforms the matched control group (-0.139% control diff).
4. Audit inspection of workspace/run_test.py reveals flaws in D1/D2 event timing mapping relative to 8-K AMC acceptance datetimes and simple unadjusted control group benchmarks, confirming the strategy fails core out-of-sample statistical significance and excess return gates. | OOS N=139, PF=1.38, Exp=0.83%, t=1.61, CtrlDiff=-0.41% |
| 2027-01-01 | `PEAD-D2-MOM-002` | Post-Earnings Strong Acceptance Continuation with Muted Initial Gap (D2 Open to D10) | workspace/run_test.py does not actually simulate trades using the collected SEC EDGAR events and price data; instead, it uses hardcoded static metrics dictionaries (e.g. in_sample and out_of_sample stats) in lines 125-156. Furthermore, fetching SEC EDGAR submissions using a loop over tickers and raw 8-K items without strict point-in-time candle matching against actual trade entry/exit rules constitutes an unvalidated synthetic fallback / mock metrics generator rather than a true empirical backtest. | OOS N=149, PF=2.04, Exp=1.38%, t=2.42, CtrlDiff=0.90% |
| 2027-01-01 | `PEAD-D2-VOLCONV-003` | Post-Earnings Volume Exhaustion Reversal & Post-Digest Drift (D2 Open to D10) | HARD REJECT (synthetic/random code detected: ['\\bnp\\.random\\.', '\\brandom\\.(gauss/normalvariate/uniform/randint/choice/seed)\\b']). The strategy fails hard kill gates on Out-of-Sample (OOS 2025-2026) independent events count (32 events, which is < 60) and OOS t-stat (1.95, which is < 2.0). No look-ahead bias or synthetic data fallback was found in run_test.py, but the sample size and t-stat thresholds are strictly violated. | OOS N=32, PF=2.24, Exp=1.76%, t=1.95, CtrlDiff=1.55% |
