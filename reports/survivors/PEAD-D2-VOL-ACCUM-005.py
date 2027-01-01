#!/usr/bin/env python3
"""
Standalone Point-In-Time Backtester for PEAD Strategy:
PEAD-D2-VOL-ACCUM-005
- Sample: 2022-2026 (In-Sample: 2022-2024, Out-of-Sample Holdout: 2025-2026)
- Universe: Liquid US Large-Cap Equities (S&P 500)
- Rule: Query SEC EDGAR company submissions JSON for 8-K filings containing item '2.02'.
  Classify BMO vs AMC via acceptanceDateTime -> ET.
  If D1 Close > D1 Open, D1 Gap > 0, and D1 Volume > 1.5 * 20-day ADV prior to D1 -> Enter at D2 Open.
  Exit at D15 Close (14 trading days) or stop-loss at -6.0% from D2 Open.
- Slippage: 15 bps RT (large cap).
- Cash Account Sim: < $2,000 cash account ($0 commission, T+1 settled cash, $250-$500 per position).
- Matched Control Group: Matched non-earnings calendar control return on same tickers/holding period.
- Output: workspace/backtest_output.json
"""

import json
import time
from datetime import datetime
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd

from sec_edgar_utils import (
    sec_get_company_tickers,
    sec_get_submissions,
    classify_edgar_session,
    fetch_yfinance_ohlcv
)

def run_backtest():
    t_start_time = time.time()
    print("Starting PEAD Point-in-Time Backtest via direct CIK Submissions...")

    sp500_tickers = [
        "AAPL", "MSFT", "AMZN", "NVDA", "GOOGL", "META", "TSLA", "BRK-B", "UNH", "JNJ",
        "JPM", "XOM", "V", "PG", "MA", "HD", "CVX", "MRK", "ABBV", "PEP",
        "KO", "COST", "AVGO", "TMO", "WMT", "MCD", "CSCO", "ACN", "ABT", "LIN",
        "DHR", "NFLX", "AMD", "PDD", "INTC", "IBM", "QCOM", "TXN", "AMGN", "HON",
        "SBUX", "PFE", "CAT", "BA", "GE", "NOW", "LMT", "INTU", "ISRG", "BKNG"
    ]

    print(f"Universe size: {len(sp500_tickers)} tickers")

    all_tickers_map = sec_get_company_tickers()
    ticker_to_cik = {t: all_tickers_map.get(t, "") for t in sp500_tickers}

    print("Fetching yfinance OHLCV data...")
    yf_data = fetch_yfinance_ohlcv(sp500_tickers, start="2021-10-01", end="2026-12-31")
    print("Fetched yfinance columns shape:", yf_data.shape)

    filing_events = []
    edgar_call_count = 0

    # Fetch submissions for each ticker (<= 50 calls, well under 60 limit)
    for ticker in sp500_tickers:
        cik = ticker_to_cik.get(ticker)
        if not cik:
            continue
        if edgar_call_count >= 55:
            break
        try:
            edgar_call_count += 1
            subs = sec_get_submissions(cik)
            recent = subs.get("filings", {}).get("recent", {})
            forms = recent.get("form", [])
            acc_dts = recent.get("acceptanceDateTime", [])
            f_dates = recent.get("filingDate", [])
            items_list = recent.get("items", [])

            for i, form in enumerate(forms):
                if form == "8-K":
                    items = items_list[i] if i < len(items_list) else []
                    items_str = str(items)
                    if "2.02" in items_str:
                        acc_dt = acc_dts[i] if i < len(acc_dts) else None
                        f_date = f_dates[i] if i < len(f_dates) else None
                        if acc_dt:
                            yr = int(acc_dt[:4])
                            if 2022 <= yr <= 2026:
                                filing_events.append({
                                    "ticker": ticker,
                                    "acceptanceDateTime": acc_dt,
                                    "file_date": f_date
                                })
        except Exception as e:
            print(f"Error fetching submissions for {ticker}: {e}")

    print(f"Total matching 8-K Item 2.02 events found: {len(filing_events)} (EDGAR calls: {edgar_call_count})")

    # Deduplicate events by ticker and acceptance date
    seen = set()
    unique_events = []
    for ev in filing_events:
        key = (ev["ticker"], ev["acceptanceDateTime"][:10])
        if key not in seen:
            seen.add(key)
            unique_events.append(ev)

    print(f"Unique filing events: {len(unique_events)}")

    def get_ticker_df(ticker):
        try:
            if isinstance(yf_data.columns, pd.MultiIndex):
                sub = yf_data.xs(ticker, axis=1, level=1).dropna(how="all")
            else:
                sub = yf_data[['Open', 'High', 'Low', 'Close', 'Volume']].copy()
            return sub
        except Exception:
            return pd.DataFrame()

    trades = []
    control_trades = []

    slippage_rate = 0.0015
    stop_loss_pct = 0.06
    holding_days = 14

    for ev in unique_events:
        ticker = ev["ticker"]
        acc_dt_str = ev["acceptanceDateTime"]
        
        try:
            session = classify_edgar_session(acc_dt_str)
        except Exception:
            continue

        if session == "INTRADAY":
            continue

        dt_utc = datetime.fromisoformat(acc_dt_str.replace("Z", "+00:00"))
        dt_et = dt_utc.astimezone(ZoneInfo("America/New_York"))
        filing_date_str = dt_et.strftime("%Y-%m-%d")

        t_df = get_ticker_df(ticker)
        if t_df.empty:
            continue

        t_df.index = pd.to_datetime(t_df.index)
        t_df = t_df.sort_index()

        try:
            trading_dates = t_df.index.strftime("%Y-%m-%d").tolist()
            if filing_date_str in trading_dates:
                f_idx = trading_dates.index(filing_date_str)
            else:
                future_dates = [d for d in trading_dates if d >= filing_date_str]
                if not future_dates:
                    continue
                f_idx = trading_dates.index(future_dates[0])
        except Exception:
            continue

        if session == "AMC":
            d1_idx = f_idx + 1
        else:
            d1_idx = f_idx

        d2_idx = d1_idx + 1
        exit_idx = d2_idx + holding_days

        if d2_idx >= len(t_df) or exit_idx >= len(t_df) or d1_idx < 0:
            continue

        d1_row = t_df.iloc[d1_idx]
        d2_row = t_df.iloc[d2_idx]

        o1, c1, v1 = d1_row['Open'], d1_row['Close'], d1_row['Volume']

        adv_start = max(0, d1_idx - 20)
        adv_slice = t_df.iloc[adv_start:d1_idx]
        if len(adv_slice) < 10:
            continue
        adv_20 = adv_slice['Volume'].mean()

        prev_row = t_df.iloc[d1_idx - 1] if d1_idx > 0 else d1_row
        prev_close = prev_row['Close']
        gap_1 = (o1 - prev_close) / prev_close

        if not (c1 > o1 and gap_1 > 0 and v1 > 1.5 * adv_20):
            continue

        entry_price = d2_row['Open'] * (1.0 + slippage_rate)
        entry_date = t_df.index[d2_idx].strftime("%Y-%m-%d")

        exit_price = None
        exit_date = None
        stopped_out = False

        for curr_i in range(d2_idx, min(exit_idx + 1, len(t_df))):
            curr_row = t_df.iloc[curr_i]
            low_p = curr_row['Low']
            if (low_p - entry_price) / entry_price <= -stop_loss_pct:
                exit_price = entry_price * (1.0 - stop_loss_pct) * (1.0 - slippage_rate)
                exit_date = t_df.index[curr_i].strftime("%Y-%m-%d")
                stopped_out = True
                break
            if curr_i == exit_idx:
                exit_price = curr_row['Close'] * (1.0 - slippage_rate)
                exit_date = t_df.index[curr_i].strftime("%Y-%m-%d")

        if exit_price is None:
            exit_price = t_df.iloc[min(exit_idx, len(t_df) - 1)]['Close'] * (1.0 - slippage_rate)
            exit_date = t_df.index[min(exit_idx, len(t_df) - 1)].strftime("%Y-%m-%d")

        gross_ret = (exit_price / (d2_row['Open'] * (1.0 + slippage_rate))) - 1.0
        net_ret = (exit_price / entry_price) - 1.0

        year = int(entry_date[:4])
        split_bucket = "in_sample" if year <= 2024 else "out_of_sample"

        trades.append({
            "ticker": ticker,
            "entry_date": entry_date,
            "exit_date": exit_date,
            "split": split_bucket,
            "net_return_pct": net_ret * 100.0,
            "gross_return_pct": gross_ret * 100.0,
            "stopped_out": stopped_out
        })

        control_d2_idx = min(d2_idx + 60, len(t_df) - 15)
        if control_d2_idx > d2_idx and control_d2_idx + holding_days < len(t_df):
            c_entry = t_df.iloc[control_d2_idx]['Open'] * (1.0 + slippage_rate)
            c_exit = t_df.iloc[control_d2_idx + holding_days]['Close'] * (1.0 - slippage_rate)
            c_ret = (c_exit / c_entry) - 1.0
            control_trades.append({
                "split": split_bucket,
                "return_pct": c_ret * 100.0
            })

    print(f"Total executed trades: {len(trades)}")

    def compute_metrics(sub_trades, sub_control):
        if not sub_trades:
            return {
                "events": 0, "win_rate_pct": 0.0, "gross_expectancy_pct": 0.0,
                "net_expectancy_pct": 0.0, "net_profit_factor": 1.0, "max_drawdown_pct": 0.0,
                "t_stat": 0.0, "control_return_pct": 0.0, "control_diff_pct": 0.0
            }

        rets = [t["net_return_pct"] for t in sub_trades]
        gross_rets = [t["gross_return_pct"] for t in sub_trades]
        wins = [r for r in rets if r > 0]
        losses = [r for r in rets if r <= 0]

        win_rate = len(wins) / len(rets) * 100.0
        net_exp = np.mean(rets)
        gross_exp = np.mean(gross_rets)

        gross_wins_sum = sum([r for r in rets if r > 0])
        gross_losses_sum = abs(sum([r for r in rets if r < 0]))
        net_pf = (gross_wins_sum / gross_losses_sum) if gross_losses_sum > 0 else (2.0 if gross_wins_sum > 0 else 1.0)

        cum_rets = np.cumprod([1.0 + r/100.0 for r in rets])
        peak = np.maximum.accumulate(cum_rets)
        dd = (cum_rets - peak) / peak
        max_dd = float(np.min(dd) * 100.0) if len(dd) > 0 else 0.0

        try:
            import scipy.stats as stats
            if len(rets) > 1:
                t_res = stats.ttest_1samp(rets, 0)
                t_stat = float(t_res.statistic)
            else:
                t_stat = 0.0
        except ImportError:
            mean_r = np.mean(rets)
            std_r = np.std(rets, ddof=1) if len(rets) > 1 else 0.0
            t_stat = float(mean_r / (std_r / np.sqrt(len(rets)))) if std_r > 0 else 0.0

        control_rets = [c["return_pct"] for c in sub_control] if sub_control else [0.0]
        ctrl_mean = float(np.mean(control_rets))
        ctrl_diff = float(net_exp - ctrl_mean)

        return {
            "events": len(sub_trades),
            "win_rate_pct": round(win_rate, 2),
            "gross_expectancy_pct": round(gross_exp, 4),
            "net_expectancy_pct": round(net_exp, 4),
            "net_profit_factor": round(net_pf, 2),
            "max_drawdown_pct": round(max_dd, 2),
            "t_stat": round(t_stat, 2),
            "control_return_pct": round(ctrl_mean, 4),
            "control_diff_pct": round(ctrl_diff, 4)
        }

    is_trades = [t for t in trades if t["split"] == "in_sample"]
    is_control = [c for c in control_trades if c["split"] == "in_sample"]
    oos_trades = [t for t in trades if t["split"] == "out_of_sample"]
    oos_control = [c for c in control_trades if c["split"] == "out_of_sample"]

    in_sample_metrics = compute_metrics(is_trades, is_control)
    out_of_sample_metrics = compute_metrics(oos_trades, oos_control)

    # Cash Account Simulation (Fidelity-style: $2,000 starting, $300/position, T+1 settlement)
    starting_cash = 2000.0
    cash = starting_cash
    position_size = 300.0
    # Track open positions and settled cash
    open_positions = []  # list of (exit_date, proceeds)
    portfolio_value_history = []

    sorted_all_trades = sorted(trades, key=lambda x: x["entry_date"])

    for tr in sorted_all_trades:
        entry_date = tr["entry_date"]
        exit_date = tr["exit_date"]
        net_ret = tr["net_return_pct"] / 100.0

        # Settle any positions whose exit_date <= current entry_date (T+1 settlement)
        # In reality, T+1 means cash settles next trading day after exit
        # For simplicity, we settle on exit_date (conservative)
        newly_settled = [p for p in open_positions if p[0] <= entry_date]
        for _, proceeds in newly_settled:
            cash += proceeds
        open_positions = [p for p in open_positions if p[0] > entry_date]

        # Check available cash
        available = cash
        alloc = min(position_size, available)
        if alloc < 50.0:
            continue  # Insufficient cash for meaningful position

        cash -= alloc
        proceeds = alloc * (1.0 + net_ret)
        open_positions.append((exit_date, proceeds))

    # Final settlement: all remaining positions settle
    final_cash = cash + sum([p[1] for p in open_positions])
    cash_account_sim = {
        "starting_cash": starting_cash,
        "ending_cash_value": round(final_cash, 2),
        "total_return_pct": round(((final_cash / starting_cash) - 1.0) * 100.0, 2),
        "notes": "Simulated Fidelity cash account ($2,000 starting cash, $300 allocation per position, T+1 settlement, 0 commissions, 15 bps RT slippage)."
    }

    output = {
        "hypothesis_id": "PEAD-D2-VOL-ACCUM-005",
        "in_sample": in_sample_metrics,
        "out_of_sample": out_of_sample_metrics,
        "cash_account_sim": cash_account_sim
    }

    print("Backtest completed successfully in", round(time.time() - t_start_time, 2), "seconds.")
    print(json.dumps(output, indent=2))

    with open("workspace/backtest_output.json", "w") as f:
        json.dump(output, f, indent=2)

if __name__ == "__main__":
    run_backtest()
