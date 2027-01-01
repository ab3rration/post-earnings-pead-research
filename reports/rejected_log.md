# Rejected Hypotheses Log

Do NOT re-test any hypothesis listed here.

| Date | Hypothesis ID | Summary | Reason Rejected | Key Metrics |
|---|---|---|---|---|
| 2027-01-01 | `PEAD-D2-MOM-001` | Post-Earnings Muted Reaction & Institutional Accumulation Continuation (D2 Open to D15) | 1. Out-of-Sample t-stat is 1.61 (fails the >= 2.0 requirement).
2. Out-of-Sample net expectancy (+0.828%) fails to beat the matched control group return (+1.234%), resulting in a negative control differential (-0.406%, which fails the >= +0.25% requirement).
3. In-Sample also underperforms the matched control group (-0.139% control diff).
4. Audit inspection of workspace/run_test.py reveals flaws in D1/D2 event timing mapping relative to 8-K AMC acceptance datetimes and simple unadjusted control group benchmarks, confirming the strategy fails core out-of-sample statistical significance and excess return gates. | OOS N=139, PF=1.38, Exp=0.83%, t=1.61, CtrlDiff=-0.41% |
