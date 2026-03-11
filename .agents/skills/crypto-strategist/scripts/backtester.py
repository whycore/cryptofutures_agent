#!/usr/bin/env python3
"""
Backtester v1 — Signal Engine Historical Validation
====================================================
Replays historical OHLCV candles through the full analysis + signal engine
to measure actual win rate per condition (confidence, ADX, BB squeeze, etc.).

Usage:
  # Backtest BTC/USDT 15m on last 500 candles
  .venv/bin/python3 scripts/backtester.py --symbol BTC/USDT --timeframe 15m --candles 500

  # Backtest with custom TP/SL multiplier
  .venv/bin/python3 scripts/backtester.py --symbol ETH/USDT --forward 20 --json

  # Backtest multiple symbols
  .venv/bin/python3 scripts/backtester.py --symbol BTC/USDT ETH/USDT AIN/USDT

Output:
  - Win rate per confidence tier
  - Win rate per ADX regime
  - Win rate per entry condition (BB squeeze, MACD cross, volume spike)
  - Overall P&L curve simulation
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd

# Import our own engines
_DIR = os.path.dirname(__file__)
sys.path.insert(0, _DIR)

try:
    import ccxt
    from breakout_detector import (
        fetch_data, full_analysis, calc_rsi, calc_adx, calc_bollinger, calc_macd,
        detect_breakout, calc_atr
    )
    from signal_engine import (
        calculate_conservative_confidence, determine_direction_conservative,
        calculate_levels
    )
    from ccxt_interface import fetch_historical_oi, fetch_historical_funding
except ImportError as e:
    print(f"❌ Import error: {e}"); sys.exit(1)


# ── Constants ─────────────────────────────────────────────────────────────────

MIN_WINDOW    = 50    # Minimum candles needed for indicator warmup
FORWARD_MAX   = 48    # Max candles to look forward for TP/SL hit


# ── Core: Historical Slicer ───────────────────────────────────────────────────

def slice_window(df_full: pd.DataFrame, end_idx: int, window: int = 200) -> pd.DataFrame:
    """
    Extract a historical window ending at end_idx.
    """
    start = max(0, end_idx - window + 1)
    return df_full.iloc[start : end_idx + 1].copy()


def get_futures_snapshot(candle_ts_ms: int,
                          oi_by_ts: dict,
                          funding_by_ts: dict,
                          oi_history: list) -> dict:
    """
    Lookup OI + funding rate snapshot at a given candle timestamp.
    Uses nearest available timestamp.
    """
    OI_WINDOW_MS = 15 * 60 * 1000  # 15 minutes tolerance

    # ── OI lookup ─────────────────────────────────────────────
    oi_snap = None
    for delta in range(0, OI_WINDOW_MS, 60_000):  # search 1-min steps
        oi_snap = oi_by_ts.get(candle_ts_ms - delta) or oi_by_ts.get(candle_ts_ms + delta)
        if oi_snap: break

    oi_delta_15m = None
    if oi_snap and oi_history:
        ts_15m_ago = candle_ts_ms - (3 * 5 * 60 * 1000)
        old_snap = oi_by_ts.get(ts_15m_ago)
        if old_snap and old_snap["oi"] > 0:
            oi_delta_15m = round((oi_snap["oi"] - old_snap["oi"]) / old_snap["oi"] * 100, 2)

    # ── Funding lookup ─────────────────────────────────────────
    funding_snap = None
    for key in sorted(funding_by_ts.keys(), reverse=True):
        if key <= candle_ts_ms:
            funding_snap = funding_by_ts[key]
            break

    oi_data = {}
    if oi_snap:
        oi_data = {
            "open_interest":     oi_snap["oi"],
            "open_interest_usd": oi_snap["oi_usd"],
            "oi_delta_pct":      oi_delta_15m or 0.0,
            "delta_15m":         oi_delta_15m,
            "delta_1h":          None,
            "acceleration":      None,
        }

    funding_data = {}
    if funding_snap:
        rate = funding_snap["rate"]
        rate_pct = funding_snap["rate_pct"]
        funding_data = {
            "funding_rate":     rate,
            "funding_rate_pct": rate_pct,
            "bias": "SHORTS PAY (Bullish)" if rate > 0 else "LONGS PAY (Bearish)",
            "warning": f"⚠️ EXTREME FUNDING ({rate_pct}%)" if abs(rate_pct) > 0.1 else None,
        }

    return {
        "oi":      oi_data      if oi_data      else None,
        "funding": funding_data if funding_data else None,
    }

# ── Core: Trade Simulator ─────────────────────────────────────────────────────

def simulate_trade(
    df_full: pd.DataFrame,
    entry_idx: int,
    direction: str,
    entry_price: float,
    sl_price: float,
    tp1_price: float,
    tp2_price: float,
    forward_candles: int = 20,
) -> dict:
    """
    Given an entry at entry_idx, scan the next forward_candles candles
    to determine if TP1, TP2, or SL was hit first.

    Returns a trade result dict with outcome and details.
    """
    if direction not in ("LONG", "SHORT"):
        return {"outcome": "INVALID", "reason": "Not a tradable direction"}

    future = df_full.iloc[entry_idx + 1 : entry_idx + 1 + forward_candles]

    if len(future) == 0:
        return {"outcome": "TIMEOUT", "reason": "No future candles available"}

    sl_hit_at = None
    tp1_hit_at = None
    tp2_hit_at = None

    for i, (ts, row) in enumerate(future.iterrows()):
        h, l = row["high"], row["low"]

        if direction == "LONG":
            if l <= sl_price and sl_hit_at is None:
                sl_hit_at = i
            if h >= tp1_price and tp1_hit_at is None:
                tp1_hit_at = i
            if h >= tp2_price and tp2_hit_at is None:
                tp2_hit_at = i
        else:  # SHORT
            if h >= sl_price and sl_hit_at is None:
                sl_hit_at = i
            if l <= tp1_price and tp1_hit_at is None:
                tp1_hit_at = i
            if l <= tp2_price and tp2_hit_at is None:
                tp2_hit_at = i

    # Determine outcome: whichever hit first
    events = {}
    if sl_hit_at  is not None: events["SL"]  = sl_hit_at
    if tp1_hit_at is not None: events["TP1"] = tp1_hit_at
    if tp2_hit_at is not None: events["TP2"] = tp2_hit_at

    if not events:
        return {"outcome": "TIMEOUT", "candles_checked": len(future)}

    first_event = min(events, key=events.get)
    first_candle = events[first_event]

    if first_event == "SL":
        sl_pct = abs(entry_price - sl_price) / entry_price * 100
        return {
            "outcome": "LOSS",
            "exit_at_candle": first_candle,
            "exit_type": "SL",
            "pnl_pct": -sl_pct,
        }
    elif first_event == "TP1":
        # TP1 hit: check if TP2 also hit later
        tp1_pct = abs(tp1_price - entry_price) / entry_price * 100
        if tp2_hit_at is not None and tp2_hit_at <= (first_candle + forward_candles // 2):
            tp2_pct = abs(tp2_price - entry_price) / entry_price * 100
            # Partial close: 50% at TP1, 30% at TP2
            blended = (0.5 * tp1_pct) + (0.3 * tp2_pct)
            return {"outcome": "WIN", "exit_type": "TP2", "exit_at_candle": tp2_hit_at,
                    "pnl_pct": blended}
        return {"outcome": "WIN", "exit_type": "TP1", "exit_at_candle": first_candle,
                "pnl_pct": tp1_pct * 0.5}  # 50% closed at TP1
    else:  # TP2
        tp2_pct = abs(tp2_price - entry_price) / entry_price * 100
        return {"outcome": "WIN", "exit_type": "TP2", "exit_at_candle": first_candle,
                "pnl_pct": tp2_pct}


# ── Core: Metrics Aggregator ──────────────────────────────────────────────────

def compute_stats(trades: list) -> dict:
    """Compute aggregate statistics from a list of completed trades."""
    if not trades:
        return {"total": 0, "wins": 0, "losses": 0, "win_rate": 0}

    wins   = [t for t in trades if t["outcome"] == "WIN"]
    losses = [t for t in trades if t["outcome"] == "LOSS"]
    total  = len(wins) + len(losses)

    avg_win  = sum(t["pnl_pct"] for t in wins)  / len(wins)  if wins  else 0
    avg_loss = sum(t["pnl_pct"] for t in losses) / len(losses) if losses else 0

    rr = abs(avg_win / avg_loss) if avg_loss != 0 else 0
    win_rate = len(wins) / total * 100 if total > 0 else 0

    # Expected value per trade
    ev = (win_rate / 100 * avg_win) + ((1 - win_rate / 100) * avg_loss)

    return {
        "total": total,
        "wins":  len(wins),
        "losses": len(losses),
        "timeouts": len(list(t for t in trades if t["outcome"] == "TIMEOUT")),
        "win_rate_pct": round(win_rate, 1),
        "avg_win_pct":  round(avg_win, 2),
        "avg_loss_pct": round(avg_loss, 2),
        "risk_reward":  round(rr, 2),
        "expected_value_pct": round(ev, 2),
    }


def segment_by(trades: list, key: str) -> dict:
    """Group trades by a metadata key and compute stats per group."""
    groups = {}
    for t in trades:
        val = t.get(key, "UNKNOWN")
        groups.setdefault(val, []).append(t)
    return {k: compute_stats(v) for k, v in sorted(groups.items())}


# ── Main Backtest Loop ────────────────────────────────────────────────────────

def run_backtest(
    symbol: str,
    timeframe: str = "15m",
    exchange: str = "binance",
    total_candles: int = 500,
    forward_candles: int = 20,
    min_confidence: int = 4,
    step: int = 3,          # analyze every N-th candle to reduce redundancy
    verbose: bool = False,
) -> dict:
    """
    Main backtest loop.

    1. Fetch total_candles of OHLCV history (one API call)
    2. Slide a 200-candle window across the data (every `step` candles)
    3. Run full_analysis() + conservative confidence score on each window
    4. If signal >= min_confidence: simulate the trade on future candles
    5. Aggregate stats
    """
    print(f"\n🔬 BACKTESTING: {symbol} | {timeframe} | {total_candles} candles | "
          f"forward={forward_candles}", file=sys.stderr)

    # ── Step 1: Fetch all historical data ─────────────────────────────────────
    df_full = fetch_data(symbol, timeframe, total_candles, exchange)
    if len(df_full) < MIN_WINDOW + forward_candles:
        return {"error": f"Not enough data: {len(df_full)} candles"}
    print(f"✅ Fetched {len(df_full)} candles for {symbol}", file=sys.stderr)

    print("📡 Fetching historical OI & Funding data...", file=sys.stderr)
    try:
        oi_history = fetch_historical_oi(symbol, period=timeframe, limit=total_candles)
        funding_history = fetch_historical_funding(symbol, limit=400)
    except Exception as e:
        print(f"⚠️ Failed to fetch futures history: {e}. Falling back to blank futures.")
        oi_history, funding_history = [], []

    oi_by_ts      = {d["timestamp_ms"]: d for d in oi_history}
    funding_by_ts = {d["timestamp_ms"]: d for d in funding_history}

    trades = []
    skipped = 0
    errors  = 0

    # ── Step 2: Slide window ──────────────────────────────────────────────────
    scan_range = range(MIN_WINDOW, len(df_full) - forward_candles - 1, step)
    n_windows = len(scan_range)

    for i, end_idx in enumerate(scan_range):
        if verbose and i % 20 == 0:
            print(f"   [{i}/{n_windows}] Processing candle {end_idx}...", file=sys.stderr)

        df_window = slice_window(df_full, end_idx, window=200)

        # ── Step 3: Run analysis on the window ────────────────────────────────
        try:
            analysis = full_analysis(symbol, timeframe, exchange, df_inject=df_window)
            if "error" in analysis:
                errors += 1
                continue
        except Exception as e:
            errors += 1
            if verbose: print(f"   ⚠️ Analysis error at idx {end_idx}: {e}", file=sys.stderr)
            continue

        # ── Step 4: Inject historical futures environment ─────────────────────
        candle_ts_ms = int(df_full.index[end_idx].timestamp() * 1000)
        futures_snapshot = get_futures_snapshot(candle_ts_ms, oi_by_ts, funding_by_ts, oi_history)

        # ── Step 5: Score the signal ──────────────────────────────────────────
        try:
            direction = determine_direction_conservative(analysis)
            confidence, raw_score, reasons = calculate_conservative_confidence(
                analysis, None, futures_snapshot, None, None
            )
        except Exception as e:
            errors += 1
            continue

        if direction == "SKIP" or confidence < min_confidence:
            skipped += 1
            continue

        # ── Extract metadata for segmentation ────────────────────────────────
        ind  = analysis.get("indicators", {})
        adx  = ind.get("adx", {})
        bb   = ind.get("bollinger", {})
        bo   = analysis.get("structure", {}).get("breakout", {})
        macd = ind.get("macd", {})

        adx_regime      = adx.get("regime", "UNKNOWN")
        bb_squeeze      = bb.get("squeeze", False)
        macd_cross      = macd.get("cross", "NONE")
        vol_ratio       = float(bo.get("vol_ratio", 1.0) if bo.get("vol_ratio") != "False" else 1.0)
        conf_tier       = f"conf_{(confidence // 2) * 2}-{(confidence // 2) * 2 + 1}"  # e.g. conf_6-7
        entry_price     = df_full["close"].iloc[end_idx]

        # ── Step 5: Calculate levels ──────────────────────────────────────────
        atr_data = ind.get("atr", {})
        levels   = calculate_levels(entry_price, direction, atr_data)
        if not levels:
            skipped += 1
            continue

        # ── Step 6: Simulate forward ──────────────────────────────────────────
        result = simulate_trade(
            df_full     = df_full,
            entry_idx   = end_idx,
            direction   = direction,
            entry_price = entry_price,
            sl_price    = levels["stop_loss"],
            tp1_price   = levels["tp1"],
            tp2_price   = levels["tp2"],
            forward_candles = forward_candles,
        )

        # Attach metadata for segmentation
        result.update({
            "candle_idx":  end_idx,
            "symbol":      symbol,
            "timeframe":   timeframe,
            "direction":   direction,
            "confidence":  confidence,
            "conf_tier":   conf_tier,
            "adx_regime":  adx_regime,
            "adx_val":     adx.get("adx", 0),
            "bb_squeeze":  bb_squeeze,
            "macd_cross":  macd_cross,
            "vol_ratio":   vol_ratio,
            "vol_spike":   vol_ratio >= 1.5,
            "entry_price": entry_price,
            "sl_price":    levels["stop_loss"],
            "tp1_price":   levels["tp1"],
            "tp2_price":   levels["tp2"],
            "timestamp":   str(df_full.index[end_idx]),
        })
        trades.append(result)

    # ── Step 7: Aggregate results ──────────────────────────────────────────────
    print(f"\n✅ Backtest complete: {len(trades)} trades simulated ({skipped} skipped, "
          f"{errors} errors)", file=sys.stderr)

    completed = [t for t in trades if t["outcome"] in ("WIN", "LOSS")]

    return {
        "symbol":          symbol,
        "timeframe":       timeframe,
        "total_candles":   len(df_full),
        "windows_scanned": n_windows,
        "trades_taken":    len(trades),
        "trades_completed": len(completed),
        "skipped":         skipped,
        "errors":          errors,

        # ── Overall stats ──
        "overall": compute_stats(completed),

        # ── Segmented stats ──
        "by_confidence": segment_by(completed, "conf_tier"),
        "by_adx_regime": segment_by(completed, "adx_regime"),
        "by_direction":  segment_by(completed, "direction"),

        # ── Condition-based stats ──
        "with_bb_squeeze":    compute_stats([t for t in completed if t["bb_squeeze"]]),
        "without_bb_squeeze": compute_stats([t for t in completed if not t["bb_squeeze"]]),
        "with_vol_spike":     compute_stats([t for t in completed if t["vol_spike"]]),
        "macd_cross_entries": compute_stats([t for t in completed if t["macd_cross"] != "NONE"]),

        # ── Raw trades (for deep analysis if needed) ──
        "trades": trades,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


# ── Pretty Printer ────────────────────────────────────────────────────────────

def print_report(result: dict):
    """Print a human-readable backtest report."""
    if "error" in result:
        print(f"❌ {result['error']}")
        return

    o = result["overall"]
    sep = "─" * 58

    print(f"\n{'═'*58}")
    print(f"  📊 BACKTEST REPORT: {result['symbol']} | {result['timeframe']}")
    print(f"{'═'*58}")
    print(f"  Candles scanned : {result['total_candles']}")
    print(f"  Windows tested  : {result['windows_scanned']}")
    print(f"  Trades taken    : {result['trades_taken']}")
    print(f"  Completed       : {result['trades_completed']}")
    print(f"\n  {'─'*54}")
    print(f"  📈 OVERALL PERFORMANCE")
    print(f"  {'─'*54}")
    print(f"  Win Rate     : {o.get('win_rate_pct', 0):.1f}%  ({o.get('wins',0)}W / {o.get('losses',0)}L)")
    print(f"  Avg Win      : +{o.get('avg_win_pct', 0):.2f}%")
    print(f"  Avg Loss     : {o.get('avg_loss_pct', 0):.2f}%")
    print(f"  R:R          : 1:{o.get('risk_reward', 0):.2f}")
    print(f"  Expected Val : {o.get('expected_value_pct', 0):+.2f}% per trade")

    def _section(title: str, stats_dict: dict):
        print(f"\n  {'─'*54}")
        print(f"  {title}")
        print(f"  {'─'*54}")
        for label, s in stats_dict.items():
            if s["total"] < 3: continue
            ev_icon = "✅" if s.get("expected_value_pct", 0) > 0 else "❌"
            print(f"  {ev_icon} {label:<26} WR:{s['win_rate_pct']:>5.1f}% "
                  f"| EV:{s.get('expected_value_pct',0):>+6.2f}% | n={s['total']}")

    _section("BY CONFIDENCE SCORE", result.get("by_confidence", {}))
    _section("BY ADX REGIME",       result.get("by_adx_regime", {}))
    _section("BY DIRECTION",        result.get("by_direction",  {}))

    print(f"\n  {'─'*54}")
    print(f"  📋 CONDITION COMPARISON")
    print(f"  {'─'*54}")
    for label, key in [
        ("BB Squeeze entries",    "with_bb_squeeze"),
        ("No BB Squeeze",         "without_bb_squeeze"),
        ("Volume Spike entries",  "with_vol_spike"),
        ("MACD Cross entries",    "macd_cross_entries"),
    ]:
        s = result.get(key, {})
        if s.get("total", 0) < 3: continue
        ev_icon = "✅" if s.get("expected_value_pct", 0) > 0 else "❌"
        print(f"  {ev_icon} {label:<28} WR:{s['win_rate_pct']:>5.1f}% "
              f"| EV:{s.get('expected_value_pct',0):>+6.2f}% | n={s['total']}")

    print(f"\n{'═'*58}\n")


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    p = argparse.ArgumentParser(description="Backtester v1 — Signal System Historical Validation")
    p.add_argument("--symbol",     nargs="+", default=["BTC/USDT"],
                   help="Symbol(s) to backtest (default: BTC/USDT)")
    p.add_argument("--timeframe",  default="15m",
                   help="Candle timeframe (default: 15m)")
    p.add_argument("--exchange",   default="binance")
    p.add_argument("--candles",    type=int, default=500,
                   help="Total historical candles to fetch (default: 500)")
    p.add_argument("--forward",    type=int, default=20,
                   help="Candles to look forward per trade (default: 20 = 5h on 15m)")
    p.add_argument("--min-conf",   type=int, default=4,
                   help="Min confidence score to take a signal (default: 4)")
    p.add_argument("--step",       type=int, default=3,
                   help="Analyze every N-th candle (default: 3)")
    p.add_argument("--json",       action="store_true",
                   help="Output raw JSON instead of formatted report")
    p.add_argument("--verbose",    action="store_true")
    p.add_argument("--save",       metavar="FILE",
                   help="Save JSON results to file")
    a = p.parse_args()

    all_results = {}
    for sym in a.symbol:
        result = run_backtest(
            symbol          = sym,
            timeframe       = a.timeframe,
            exchange        = a.exchange,
            total_candles   = a.candles,
            forward_candles = a.forward,
            min_confidence  = a.min_conf,
            step            = a.step,
            verbose         = a.verbose,
        )
        all_results[sym] = result
        if not a.json:
            print_report(result)

    if a.json or a.save:
        output = json.dumps(all_results if len(a.symbol) > 1 else result,
                            indent=2, default=str)
        if a.json:
            print(output)
        if a.save:
            with open(a.save, "w") as f:
                f.write(output)
            print(f"\n💾 Results saved to: {a.save}", file=sys.stderr)


if __name__ == "__main__":
    main()
