#!/usr/bin/env python3
"""
Autonomous Post-Earnings PEAD Research Pipeline (nanobot-ai)
============================================================
Sequential 3-stage pipeline: scout -> quant -> auditor.
"""

import argparse
import csv
import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from setup_nanobot_config import build_config

REPO_ROOT = Path(__file__).resolve().parent
WORKSPACE_DIR = REPO_ROOT / "workspace"
REPORTS_DIR = REPO_ROOT / "reports"
SURVIVORS_DIR = REPORTS_DIR / "survivors"

HYPOTHESIS_PATH = WORKSPACE_DIR / "current_hypothesis.json"
RUN_TEST_PATH = WORKSPACE_DIR / "run_test.py"
BACKTEST_OUT_PATH = WORKSPACE_DIR / "backtest_output.json"
AUDIT_VERDICT_PATH = WORKSPACE_DIR / "audit_verdict.json"

REJECTED_LOG = REPORTS_DIR / "rejected_log.md"
SURVIVORS_LOG = REPORTS_DIR / "survivors.md"
CYCLE_HISTORY = REPORTS_DIR / "cycle_history.csv"

SYNTHETIC_PATTERNS = [
    r"\bnp\.random\.",
    r"\brandom\.(gauss|normalvariate|uniform|randint|choice|seed)\b",
    r"\bhashlib\.(md5|sha256)\b",
    r"\bsynthetic_",
    r"\bdummy_dates?\b",
    r"\bmock_data\b",
    r"max\([^)]*,\s*(60|65|150|200)\s*\)",
    r"\belse\s+(1\.[234]\d*|2\.[01]\d*|0\.[23]\d*|65|60|150)\b",
    r"\.get_loc\([^)]*method=",
    r"max\([^)]*(profit_factor|npf|t_stat|ctrl_diff|control_diff|win_rate)",
    r"min\([^)]*top1_share",
    r"\bextra_events\b",
    r"\bquarter_months\b",
    r'"(events|net_profit_factor|t_stat)"\s*:\s*\d+',
]


class NanobotStageError(Exception):
    pass


def find_nanobot_bin() -> str:
    candidate = Path(sys.executable).parent / "nanobot"
    if candidate.exists():
        return str(candidate)
    found = shutil.which("nanobot")
    if found:
        return found
    raise FileNotFoundError("nanobot CLI not found.")


def detect_synthetic_code(script_path: Path) -> List[str]:
    if not script_path.exists():
        return ["run_test.py missing"]
    code = script_path.read_text(errors="ignore")
    return [pat for pat in SYNTHETIC_PATTERNS if re.search(pat, code)]


@retry(
    retry=retry_if_exception_type(NanobotStageError),
    wait=wait_exponential(multiplier=3, min=5, max=60),
    stop=stop_after_attempt(4),
    reraise=True,
)
def run_nanobot_stage(
    nanobot_bin: str,
    config_path: Path,
    session_id: str,
    stage_name: str,
    prompt: str,
    timeout_sec: int = 360,
) -> str:
    cmd = [
        nanobot_bin, "agent",
        "--workspace", str(REPO_ROOT),
        "--config", str(config_path),
        "--session", f"{session_id}_{stage_name}",
        "--no-markdown", "--no-tui", "-m", prompt,
    ]
    print(f"\n{'='*60}\n[STAGE: {stage_name.upper()}] Launching nanobot agent...\n{'='*60}")
    env = os.environ.copy()
    env["PYTHONUNBUFFERED"] = "1"
    proc = subprocess.run(cmd, cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, timeout=timeout_sec)
    out = (proc.stdout or "") + "\n" + (proc.stderr or "")
    if proc.returncode != 0:
        raise NanobotStageError(f"{stage_name} exited with {proc.returncode}: {out[-600:]}")
    lower_out = out.lower()
    if any(tok in lower_out for tok in ("rate_limit", "429", "quota exceeded", "all providers failed")):
        raise NanobotStageError(f"{stage_name} hit transient provider/rate error: {out[-500:]}")
    print(f"[STAGE: {stage_name.upper()}] Completed. Output tail:\n{out[-800:]}")
    return out


def clean_workspace_handoffs() -> None:
    WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    SURVIVORS_DIR.mkdir(parents=True, exist_ok=True)
    for p in (HYPOTHESIS_PATH, RUN_TEST_PATH, BACKTEST_OUT_PATH, AUDIT_VERDICT_PATH):
        if p.exists():
            p.unlink()


def load_json_strict(path: Path, stage: str) -> Dict[str, Any]:
    if not path.exists():
        raise RuntimeError(f"Expected handoff file missing after {stage}: {path}")
    return json.loads(path.read_text())


def enforce_gates_and_record(cycle_id: str, hyp: Dict[str, Any], bt: Dict[str, Any], audit: Dict[str, Any]) -> str:
    ins = bt.get("in_sample", {})
    is_pf = float(ins.get("net_profit_factor", 0.0) or 0.0)
    is_exp = float(ins.get("net_expectancy_pct", -999.0) or -999.0)
    is_t = float(ins.get("t_stat", 0.0) or 0.0)
    oos = bt.get("out_of_sample", {})
    oos_events = int(oos.get("events", 0) or 0)
    oos_pf = float(oos.get("net_profit_factor", 0.0) or 0.0)
    oos_exp = float(oos.get("net_expectancy_pct", -999.0) or -999.0)
    oos_t = float(oos.get("t_stat", 0.0) or 0.0)
    ctrl_diff = float(oos.get("control_diff_pct", -999.0) or -999.0)
    top1_share = oos.get("top1_trade_profit_share", None)
    bad_concentration = (top1_share is not None) and (float(top1_share) > 0.40)
    oos_max_dd = abs(float(oos.get("max_drawdown_pct", 0.0) or 0.0))
    bad_drawdown = oos_max_dd > 15.0
    ex_top3_pf = oos.get("ex_top3_pf", None)
    bad_ex_top3 = (ex_top3_pf is not None) and (float(ex_top3_pf) < 1.25)

    synth_hits = detect_synthetic_code(RUN_TEST_PATH)
    has_leakage = bool(audit.get("leakage_or_bug_found", False)) or bool(synth_hits)
    gates_pass = (
        (is_pf >= 1.15)
        and (is_exp > 0.0)
        and (is_t >= 1.5)
        and (oos_events >= 60)
        and (oos_pf >= 1.25)
        and (oos_exp > 0.0)
        and (oos_t >= 2.5)
        and (ctrl_diff >= 0.25)
        and (not bad_concentration)
        and (not bad_drawdown)
        and (not bad_ex_top3)
        and (not has_leakage)
        and (str(audit.get("verdict", "")).upper() == "PASS")
    )

    verdict = "PASS" if gates_pass else "REJECT"
    hid = str(hyp.get("hypothesis_id", f"HYP_{cycle_id}"))
    title = str(hyp.get("title", "Untitled"))
    reason = str(audit.get("reason", "Hard gate check"))
    if synth_hits:
        reason = f"HARD REJECT (synthetic/random code detected: {synth_hits}). " + reason
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    file_exists = CYCLE_HISTORY.exists() and CYCLE_HISTORY.stat().st_size > 0
    with open(CYCLE_HISTORY, "a", newline="") as f:
        w = csv.writer(f)
        if not file_exists:
            w.writerow(["cycle_id", "timestamp_utc", "hypothesis_id", "hypothesis_title", "oos_events", "oos_pf", "oos_net_expectancy_pct", "oos_t_stat", "control_diff_pct", "verdict", "notes"])
        w.writerow([cycle_id, ts, hid, title, oos_events, f"{oos_pf:.3f}", f"{oos_exp:.3f}", f"{oos_t:.2f}", f"{ctrl_diff:.3f}", verdict, reason[:200]])

    if verdict == "REJECT":
        log_text = REJECTED_LOG.read_text() if REJECTED_LOG.exists() else ""
        if hid not in log_text:
            row = f"| {ts[:10]} | `{hid}` | {title} | {reason.replace('|', '/')} | OOS N={oos_events}, PF={oos_pf:.2f}, Exp={oos_exp:.2f}%, t={oos_t:.2f}, CtrlDiff={ctrl_diff:.2f}% |\n"
            REJECTED_LOG.write_text(log_text + row)
    else:
        dest_script = SURVIVORS_DIR / f"{hid}.py"
        if RUN_TEST_PATH.exists():
            shutil.copy2(RUN_TEST_PATH, dest_script)
        surv_text = SURVIVORS_LOG.read_text() if SURVIVORS_LOG.exists() else ""
        if hid not in surv_text:
            row = f"| {ts[:10]} | `{hid}` | {title} | {oos_events} | {oos_pf:.2f} | {oos_exp:.2f}% | {oos_t:.2f} | {ctrl_diff:.2f}% | `reports/survivors/{hid}.py` |\n"
            SURVIVORS_LOG.write_text(surv_text + row)
    return verdict


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    cycle_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
    config_path = build_config()
    nanobot_bin = find_nanobot_bin()
    clean_workspace_handoffs()

    status_proc = subprocess.run([nanobot_bin, "status", "--config", str(config_path)], cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=30)
    if status_proc.returncode != 0:
        raise RuntimeError(f"nanobot status failed:\n{status_proc.stdout}\n{status_proc.stderr}")
    if args.dry_run:
        print("Dry-run check passed: config, nanobot CLI, and workspace directories verified.")
        return 0

    scout_prompt = """You are the `scout` sub-agent in an autonomous Post-Earnings Announcement Drift (PEAD) research pipeline.

FIRST, read:
1. `reports/rejected_log.md` (NEVER repeat a rejected idea!)
2. `reports/survivors.md`
3. `workspace/PEAD_KNOWLEDGE_BASE.md`

TASK:
Propose ONE falsifiable, non-obvious **Post-Earnings Drift (`T+1` / `T+2` to `T+20`)** hypothesis using SEC EDGAR `8-K` Item 2.02 `acceptanceDateTime` + `yfinance` daily OHLCV.
STRICT EXCLUSIONS: No pre-earnings strategies (Repo #1) and no generic unconditional Day-0 PEAD. If conditioning on Day-1 reaction gap/close/volume, entry MUST be `D2 Open` (zero same-bar look-ahead).

Write `workspace/current_hypothesis.json` with keys: `hypothesis_id`, `title`, `rationale`, `universe`, `entry_rule`, `exit_rule`, `parameters`, `slippage_bps` (`15` large-cap or `35` small-cap), `control_group`."""

    run_nanobot_stage(nanobot_bin, config_path, cycle_id, "scout", scout_prompt, timeout_sec=240)
    hyp = load_json_strict(HYPOTHESIS_PATH, "scout")
    print(f"[SCOUT] Proposed: {hyp.get('hypothesis_id')} — {hyp.get('title')}")

    quant_prompt = f"""You are the `quant` sub-agent (Point-in-Time Backtester) for Post-Earnings PEAD.

Read `workspace/current_hypothesis.json`, `workspace/PEAD_KNOWLEDGE_BASE.md`, and `sec_edgar_utils.py`.

TASK:
Write a standalone, fast Python script `workspace/run_test.py` and execute it (`{sys.executable} workspace/run_test.py`).
STRICT REQUIREMENTS:
1. **Zero Look-Ahead:** Map `8-K` Item 2.02 `acceptanceDateTime` to ET (`BMO` vs `AMC`). If conditioning on `D1` gap/close/volume, enter strictly at `D2 Open` or later.
2. **ZERO Synthetic Data (HARD KILL):** Only real SEC EDGAR + `yfinance` data. Never use `np.random`, `random.*`, or `hashlib.*`.
3. **Sample & Split:** 2022–2026, split into **In-Sample (2022–2024)** and **Out-of-Sample Holdout (2025–2026)**.
4. **Slippage & Account Sim:** Deduct `15 bps` (large-cap) or `35 bps` (mid/small-cap) RT slippage. Simulate a `< $2,000` long-only Fidelity cash account ($0 commissions, T+1 settled cash, `$250–$500` per position).
5. **Matched Control Group:** Compute matched non-earnings calendar control return on the same tickers/holding period.
6. **Speed Limit (< 120s):** Batch `yf.download` in 1–2 calls for 40–80 tickers and cap SEC EDGAR calls to `<= 60` requests; finish in `< 120s`.
7. **Output:** Write `workspace/backtest_output.json` with keys `hypothesis_id`, `in_sample`, `out_of_sample` (`events`, `win_rate_pct`, `gross_expectancy_pct`, `net_expectancy_pct`, `net_profit_factor`, `max_drawdown_pct`, `t_stat`, `control_return_pct`, `control_diff_pct`), and `cash_account_sim`."""

    run_nanobot_stage(nanobot_bin, config_path, cycle_id, "quant", quant_prompt, timeout_sec=360)
    if not BACKTEST_OUT_PATH.exists() and RUN_TEST_PATH.exists():
        subprocess.run([sys.executable, str(RUN_TEST_PATH)], cwd=str(REPO_ROOT), check=True, timeout=180)
    bt = load_json_strict(BACKTEST_OUT_PATH, "quant")
    print(f"[QUANT] Backtest OOS: {bt.get('out_of_sample')}")

    auditor_prompt = """You are the `auditor` sub-agent (Adversarial Reviewer).
Inspect `workspace/run_test.py`, `workspace/backtest_output.json`, and `workspace/current_hypothesis.json`.
HARD KILL GATES (REJECT if ANY fails):
- OOS (2025–2026) independent events `< 60`
- OOS Net Profit Factor `< 1.25`
- OOS Net Expectancy `<= 0` OR `t-stat < 2.5`
- Fails to beat matched control group by `>= +0.25%` per trade
- ANY look-ahead bias (`D1` close conditioning with `D1` open entry), `.shift(-1)` bug, or synthetic/random data fallback.
Write `workspace/audit_verdict.json` (`verdict`, `leakage_or_bug_found`, `failed_gates`, `reason`)."""

    run_nanobot_stage(nanobot_bin, config_path, cycle_id, "auditor", auditor_prompt, timeout_sec=240)
    audit = load_json_strict(AUDIT_VERDICT_PATH, "auditor")
    verdict = enforce_gates_and_record(cycle_id, hyp, bt, audit)
    print(f"\n[CYCLE {cycle_id}] FINAL VERDICT: {verdict}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
