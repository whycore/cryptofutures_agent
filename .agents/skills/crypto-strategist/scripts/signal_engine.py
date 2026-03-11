#!/usr/bin/env python3
"""
Signal Engine v3 — Dual-Mode Weighted Trade Signal Generator
Modes:
  conservative  — Standard confluence: MTF alignment + volume + momentum (default)
  contrarian    — Counter-crowd: Extreme funding + L/S ratio + RSI divergence as bonus
  auto          — Runs both, shows the mode that produces a valid signal (or both if both valid)
"""

import argparse, json, sys, os
from datetime import datetime, timezone

try:
    import ccxt, numpy as np, pandas as pd
    from ta.momentum import RSIIndicator
    from ta.volatility import BollingerBands, AverageTrueRange
    from ta.trend import MACD, EMAIndicator
except ImportError:
    print("❌ Run: pip install ccxt numpy pandas ta"); sys.exit(1)

sys.path.insert(0, os.path.dirname(__file__))
from breakout_detector import full_analysis, multi_tf_analysis
from ccxt_interface import fetch_funding_rate, fetch_open_interest, fetch_long_short_ratio, fetch_btc_dominance, fetch_ticker, fetch_top_sectors


# ── Conservative Weights (Standard Confluence) ────────────────────────────────

CONS_WEIGHTS = {
    "mtf_alignment":  3.0,   # MTF is the north star for conservative
    "rsi_divergence": 2.5,   # LEADING: strongest reversal signal
    "macd_cross":     2.0,   # LEADING: momentum shift
    "breakout":       2.0,   # Confirmed breakout with volume
    "volume_spike":   1.5,   # LEADING: no volume = no conviction
    "bb_squeeze":     1.5,   # Upcoming explosive move
    "rsi_zone":       1.0,   # Price must be in tradeable zone
    "vwap_align":     1.0,   # Intraday compass
    "stoch_rsi":      1.0,   # Crossover confirmation
    "candle_pattern": 1.0,   # Trigger candle
    "adx_trending":   1.0,   # Market must be trending
    "ls_ratio_edge":  0.5,   # Minor edge boost
    "oi_align":       0.5,
    "funding_align":  0.5,
    "macro_align":    1.5,   # NEW: BTC Macro context weight
    "fundamental":    1.0,
}

CONS_PENALTIES = {
    "rsi_extreme":       -3.0,
    "mtf_conflict":      -3.0,
    "adx_choppy":        -2.0,
    "low_volume":        -1.5,
    "vwap_overextended": -1.0,
    "extreme_funding":   -1.0,
    "macro_conflict":    -3.5,  # NEW: Severe penalty for trading against strong BTC current
}


# ── Contrarian Weights (Counter-Crowd) ───────────────────────────────────────

CONT_WEIGHTS = {
    "ls_ratio_edge":  2.5,   # CORE: Extreme crowd = prime contrarian target
    "extreme_funding":2.0,   # CORE: Someone paying keeps paying until blowup
    "rsi_divergence": 2.5,   # LEADING: Best reversal signal
    "vwap_mean_rev":  2.0,   # Overextended = mean reversion expected
    "macd_cross":     1.5,   # Still useful for timing
    "bb_squeeze":     1.5,   # Imminent breakout
    "rsi_extreme_opp":1.5,   # RSI extreme = best area for reversal
    "stoch_rsi":      1.0,   # Cross confirmation
    "candle_pattern": 1.5,   # Wick traps, engulfing at extremes = very relevant
    "mtf_agreement":  1.5,   # MTF loosened — 2/5 still acceptable
    "oi_divergence":  1.5,   # OI vs price divergence tells true story
    "adx_trending":   0.5,   # Less important for contrarian
    "fundamental":    1.0,
}

CONT_PENALTIES = {
    "mtf_hard_conflict": -1.5,  # Contrarian: only harsh penalty at 0-1/5 alignment
    "adx_choppy":        -1.0,  # Slightly less punishing
    "no_contrarian_edge": -2.0, # No crowd imbalance = not a contrarian play
}


# ── Conservative Scoring ──────────────────────────────────────────────────────

def calculate_conservative_confidence(analysis, mtf_data=None, futures_data=None, fundamental=None, macro_data=None):
    """Standard confluence scoring. Requires MTF alignment + technical confluence."""
    score = 0.0
    max_score = 0.0
    reasons = []

    ind = analysis.get("indicators", {})
    struct = analysis.get("structure", {})
    rsi = ind.get("rsi", {})
    stoch = ind.get("stoch_rsi", {})
    div = ind.get("rsi_divergence", {})
    macd = ind.get("macd", {})
    bb = ind.get("bollinger", {})
    vwap = ind.get("vwap", {})
    adx = ind.get("adx", {})
    candles = ind.get("candle_patterns", {})
    bo = struct.get("breakout", {})

    # 1. MTF Alignment (weight: 3.0) — the backbone
    max_score += CONS_WEIGHTS["mtf_alignment"]
    if mtf_data:
        bull_tfs = mtf_data.get("mtf_score", {}).get("bullish_tfs", 0)
        bear_tfs = mtf_data.get("mtf_score", {}).get("bearish_tfs", 0)
        aligned = max(bull_tfs, bear_tfs)
        if aligned >= 4:
            score += CONS_WEIGHTS["mtf_alignment"]
            reasons.append(f"✅ MTF {aligned}/5 aligned — strong confluence")
        elif aligned >= 3:
            score += CONS_WEIGHTS["mtf_alignment"] * 0.6
            reasons.append(f"🟡 MTF {aligned}/5 aligned — moderate")
        elif aligned == 2:
            score += CONS_PENALTIES["mtf_conflict"] * 0.7    # Softer at exactly 2/5
            reasons.append(f"🔴 MTF weak ({aligned}/5) — enter with caution")
        else:
            score += CONS_PENALTIES["mtf_conflict"]
            reasons.append(f"🔴 MTF conflict ({aligned}/5) — skip")

    # 2. RSI Zone (weight: 1.0)
    max_score += CONS_WEIGHTS["rsi_zone"]
    rsi_val = rsi.get("value", 50)
    if 30 < rsi_val < 70:
        score += CONS_WEIGHTS["rsi_zone"]
        reasons.append(f"✅ RSI {rsi_val} — healthy zone")
    elif rsi_val > 80 or rsi_val < 20:
        score += CONS_PENALTIES["rsi_extreme"]
        reasons.append(f"⛔ RSI EXTREME: {rsi_val} — conservative skip")
    else:
        score += CONS_WEIGHTS["rsi_zone"] * 0.5
        reasons.append(f"⚠️ RSI {rsi_val} caution zone (70-80 or 20-30)")

    # 3. RSI Divergence (weight: 2.5)
    max_score += CONS_WEIGHTS["rsi_divergence"]
    if div.get("type"):
        score += CONS_WEIGHTS["rsi_divergence"]
        reasons.append(f"✅ {div['divergence']} ({div.get('strength','MODERATE')})")

    # 4. MACD Cross (weight: 2.0)
    max_score += CONS_WEIGHTS["macd_cross"]
    macd_cross = macd.get("cross", "NONE")
    if macd_cross in ["BULLISH_CROSS", "BEARISH_CROSS"]:
        score += CONS_WEIGHTS["macd_cross"]
        reasons.append(f"✅ MACD {macd_cross}")
    else:
        # Partial: MACD momentum direction
        mom = macd.get("momentum", "")
        if "Accelerating" in mom:
            score += CONS_WEIGHTS["macd_cross"] * 0.4
            reasons.append(f"🟡 MACD {mom}")

    # 5. BB Squeeze (weight: 1.5)
    max_score += CONS_WEIGHTS["bb_squeeze"]
    if bb.get("squeeze"):
        score += CONS_WEIGHTS["bb_squeeze"]
        reasons.append("✅ BB Squeeze — breakout setup")

    # 6. Volume (weight: 1.5 spike / -1.5 fade)
    max_score += CONS_WEIGHTS["volume_spike"]
    vol_ratio = bo.get("vol_ratio", 1.0)
    if isinstance(vol_ratio, str): vol_ratio = float(vol_ratio) if vol_ratio != "False" else 1.0
    if vol_ratio >= 1.5:
        score += CONS_WEIGHTS["volume_spike"]
        reasons.append(f"✅ Volume spike {vol_ratio}x avg — strong conviction")
    elif vol_ratio >= 0.9:
        reasons.append(f"ℹ️ Volume normal {vol_ratio}x avg")
    elif vol_ratio < 0.7:
        score += CONS_PENALTIES["low_volume"]
        reasons.append(f"📉 Volume fade {vol_ratio}x avg — momentum dying")

    # 7. Confirmed Breakout (weight: 2.0)
    max_score += CONS_WEIGHTS["breakout"]
    if bo.get("direction") in ["LONG", "SHORT"]:
        score += CONS_WEIGHTS["breakout"]
        reasons.append(f"✅ {bo['status']}")

    # 8. VWAP alignment / overextension
    max_score += CONS_WEIGHTS["vwap_align"]
    vwap_diff = abs(float(vwap.get("diff_pct", 0) or 0))
    if vwap_diff > 10.0:
        score += CONS_PENALTIES["vwap_overextended"]
        reasons.append(f"⚠️ VWAP Overextended {vwap.get('diff_pct',0):.1f}% — mean reversion risk")
    else:
        score += CONS_WEIGHTS["vwap_align"]
        reasons.append(f"✅ VWAP {vwap.get('bias','?')} ({vwap.get('diff_pct',0):.1f}%)")

    # 9. StochRSI cross (weight: 1.0)
    max_score += CONS_WEIGHTS["stoch_rsi"]
    if stoch.get("cross") in ["BULLISH_CROSS", "BEARISH_CROSS"]:
        score += CONS_WEIGHTS["stoch_rsi"]
        reasons.append(f"✅ StochRSI {stoch['cross']}")

    # 10. ADX regime (weight: 1.0)
    max_score += CONS_WEIGHTS["adx_trending"]
    adx_val = adx.get("adx", 0)
    if adx_val > 25:
        score += CONS_WEIGHTS["adx_trending"]
        reasons.append(f"✅ ADX {adx_val} — {adx.get('regime','TRENDING')}")
    elif adx_val < 15:
        score += CONS_PENALTIES["adx_choppy"]
        reasons.append(f"⛔ ADX {adx_val} — choppy, no trend")
    else:
        reasons.append(f"ℹ️ ADX {adx_val} — weak trend (20-25)")

    # 11. Candle pattern (weight: 1.0)
    max_score += CONS_WEIGHTS["candle_pattern"]
    if candles.get("signal") in ["BULLISH", "BEARISH"]:
        pnames = [p["name"] for p in candles.get("patterns", [])]
        score += CONS_WEIGHTS["candle_pattern"]
        reasons.append(f"✅ Candle: {', '.join(pnames)}")

    # 12. Futures data (OI, funding, L/S)
    max_score += CONS_WEIGHTS["oi_align"] + CONS_WEIGHTS["funding_align"] + CONS_WEIGHTS["ls_ratio_edge"]
    
    # Track manipulation for override
    is_inorganic_pump = False
    
    if futures_data:
        if futures_data.get("oi"):
            oi = futures_data["oi"]
            oi_val    = oi.get("open_interest", 0)
            # Multi-window: use 15m for entry timing, 1h for trend confirmation
            oi_d15    = oi.get("delta_15m") or oi.get("oi_delta_pct", 0)
            oi_d1h    = oi.get("delta_1h") or oi_d15
            accel     = oi.get("acceleration")  # ACCELERATING / DECELERATING / STEADY
            oi_alert  = oi.get("alert")          # extreme OI movement flag

            bo_dir = bo.get("direction", "NONE")
            if oi_val > 0:
                if bo_dir == "LONG" and oi_d15 > 1.0:
                    multiplier = 1.5 if accel == "ACCELERATING" else 1.0
                    score += CONS_WEIGHTS["oi_align"] * multiplier
                    accel_tag = " 🔥 ACCELERATING" if accel == "ACCELERATING" else ""
                    reasons.append(f"📊 OI Rising 15m:{oi_d15:+.1f}% / 1h:{oi_d1h:+.1f}% + Breakout UP = Long Buildup{accel_tag}")
                elif bo_dir == "SHORT" and oi_d15 > 1.0:
                    multiplier = 1.5 if accel == "ACCELERATING" else 1.0
                    score += CONS_WEIGHTS["oi_align"] * multiplier
                    accel_tag = " 🔥 ACCELERATING" if accel == "ACCELERATING" else ""
                    reasons.append(f"📊 OI Rising 15m:{oi_d15:+.1f}% / 1h:{oi_d1h:+.1f}% + Breakout DOWN = Short Buildup{accel_tag}")
                elif bo_dir == "LONG" and oi_d15 < -1.0:
                    reasons.append(f"📊 OI Falling 15m:{oi_d15:+.1f}% + Breakout UP = Short Covering / Squeeze")
                elif bo_dir == "SHORT" and oi_d15 < -1.0:
                    reasons.append(f"📊 OI Falling 15m:{oi_d15:+.1f}% + Breakout DOWN = Long Liquidation (Bleeding)")
                elif accel == "DECELERATING":
                    reasons.append(f"📊 OI Decelerating (15m:{oi_d15:+.1f}%, 1h:{oi_d1h:+.1f}%) — conviction fading")
                else:
                    reasons.append(f"📊 OI Steady (15m:{oi_d15:+.1f}%, 1h:{oi_d1h:+.1f}%)")
            # Surface extreme OI alert directly
            if oi_alert:
                reasons.append(oi_alert)
        if futures_data.get("funding"):
            fr = futures_data["funding"].get("funding_rate_pct", 0)
            
            # IMPROVEMENT: Detect Inorganic Pump
            # If funding is extremely negative (< -0.1%) AND breakout volume is very high (>3x avg)
            vol_ratio = bo.get("vol_ratio", 1.0)
            if isinstance(vol_ratio, str): vol_ratio = float(vol_ratio) if vol_ratio != "False" else 1.0
            
            if fr < -0.1 and vol_ratio >= 3.0:
                is_inorganic_pump = True
                # Severe penalty for LONG on an artificial pump
                score += CONS_PENALTIES["extreme_funding"] * 3
                reasons.insert(0, f"🚨 DANGER: INORGANIC PUMP DETECTED (Funding {fr}%, Vol {vol_ratio}x) — No Conservative LONGs allowed!")
            elif abs(fr) > 0.1:
                score += CONS_PENALTIES["extreme_funding"]
                reasons.append(f"⚠️ Extreme funding: {fr}% — crowded trade")
            else:
                score += CONS_WEIGHTS["funding_align"]
                reasons.append(f"✅ Funding normal: {fr}%")
                
        if futures_data.get("ls_ratio"):
            try:
                ls_val = float(futures_data["ls_ratio"].get("long_short_ratio", 1.0))
                if ls_val > 1.5 or ls_val < 0.7:
                    score += CONS_WEIGHTS["ls_ratio_edge"]
                    reasons.append(f"✅ L/S Edge: {ls_val} (contrarian lean)")
                else:
                    reasons.append(f"➖ Balanced L/S: {ls_val}")
            except Exception:
                pass

    # 13. BTC Macro Context Check (The AWACS Radar)
    max_score += CONS_WEIGHTS["macro_align"]
    if macro_data and macro_data.get("valid"):
        btc_pump = macro_data["btc_pct"] > 1.5
        btc_dump = macro_data["btc_pct"] < -1.5
        # Since we use an external API that updates periodically, we proxy the DOM "pump" by looking at BTC vs Total Market Cap
        # Usually, if BTC is up 3% and Total MCap is only up 1%, BTC dominance is pumping.
        # But we also have raw dominance. In a real-trend we need change over time, but for snapshot we define macro state:
        
        # State: BTC Pumping + High Dominance
        if btc_pump and macro_data["btc_d"] > 55.0:
            score += CONS_PENALTIES["macro_conflict"]
            analysis["_macro_block_long"] = True  # Block ALL LONGs on altcoins
            reasons.insert(0, f"☢️ MACRO BLEEDING RISK: BTC memompa tajam ({macro_data['btc_pct']}%) menyedot likuiditas Altcoin. LONG SANGAT BERBAHAYA.")
        # State: BTC Flat/Down + High Dominance -> Capital rotating back to fiat/stables
        elif btc_dump:
            score += CONS_PENALTIES["macro_conflict"] * 0.5
            reasons.append(f"⚠️ MACRO DUMP: BTC terseret turun ({macro_data['btc_pct']}%), Altcoin berdarah lebih cepat. Hindari LONG.")
        else:
            score += CONS_WEIGHTS["macro_align"]
            reasons.append(f"✅ MACRO AMAN: Pergeseran modal mendukung rotasi Altcoin (BTC: {macro_data['btc_pct']}%, Dom: {macro_data['btc_d']}%)")

    # 14. Fundamental
    max_score += CONS_WEIGHTS["fundamental"]
    if fundamental and fundamental.get("catalyst") and fundamental["catalyst"] != "N/A":
        score += CONS_WEIGHTS["fundamental"]
        reasons.append(f"✅ Catalyst: {fundamental['catalyst']}")

    # Output flag for direction override
    analysis["_is_inorganic_pump"] = is_inorganic_pump

    normalized = max(1, min(10, round(score / max(max_score, 1) * 10)))
    return normalized, score, reasons


# ── Contrarian Scoring ────────────────────────────────────────────────────────

def calculate_contrarian_confidence(analysis, mtf_data=None, futures_data=None, fundamental=None, macro_data=None):
    """
    Contrarian scoring. The edge comes from crowd imbalance.
    Extreme funding + extreme L/S ratio + RSI extreme = prime fade opportunity.
    """
    score = 0.0
    max_score = 0.0
    reasons = []

    ind = analysis.get("indicators", {})
    struct = analysis.get("structure", {})
    rsi = ind.get("rsi", {})
    stoch = ind.get("stoch_rsi", {})
    div = ind.get("rsi_divergence", {})
    macd = ind.get("macd", {})
    bb = ind.get("bollinger", {})
    vwap = ind.get("vwap", {})
    adx = ind.get("adx", {})
    candles = ind.get("candle_patterns", {})
    bo = struct.get("breakout", {})
    manip = analysis.get("manipulation", {})

    # Track if we have any contrarian edge
    crowd_edge_count = 0

    # 1. L/S Ratio Edge (weight: 2.5) — CORE contrarian signal
    max_score += CONT_WEIGHTS["ls_ratio_edge"]
    if futures_data and futures_data.get("ls_ratio"):
        try:
            ls_val = float(futures_data["ls_ratio"].get("long_short_ratio", 1.0))
            long_pct = futures_data["ls_ratio"].get("long_pct", 50)
            short_pct = futures_data["ls_ratio"].get("short_pct", 50)
            if ls_val < 0.6:     # >62% retail short → prime LONG crowd fade
                score += CONT_WEIGHTS["ls_ratio_edge"]
                reasons.append(f"🎯 Crowd Short ({short_pct:.0f}% short) — contrarian LONG setup")
                crowd_edge_count += 1
            elif ls_val < 0.75:
                score += CONT_WEIGHTS["ls_ratio_edge"] * 0.6
                reasons.append(f"🟡 L/S mildly bearish ({short_pct:.0f}% short) — lean LONG")
                crowd_edge_count += 1
            elif ls_val > 1.8:   # >64% retail long → prime SHORT crowd fade
                score += CONT_WEIGHTS["ls_ratio_edge"]
                reasons.append(f"🎯 Crowd Long ({long_pct:.0f}% long) — contrarian SHORT setup")
                crowd_edge_count += 1
            elif ls_val > 1.5:
                score += CONT_WEIGHTS["ls_ratio_edge"] * 0.6
                reasons.append(f"🟡 L/S mildly bullish ({long_pct:.0f}% long) — lean SHORT")
                crowd_edge_count += 1
            else:
                score += CONT_PENALTIES["no_contrarian_edge"] * 0.5
                reasons.append(f"⚠️ L/S balanced ({ls_val}) — no contrarian edge here")
        except Exception:
            pass

    # 2. Funding Rate (weight: 2.0) — CORE: extreme = crowd paying premium
    max_score += CONT_WEIGHTS["extreme_funding"]
    if futures_data and futures_data.get("funding"):
        fr = futures_data["funding"].get("funding_rate_pct", 0)
        if fr < -0.08:            # Shorts paying heavily → contrarian LONG
            score += CONT_WEIGHTS["extreme_funding"]
            reasons.append(f"🎯 Funding {fr}% — SHORTS bleeding, prime LONG fade")
            crowd_edge_count += 1
        elif fr < -0.04:
            score += CONT_WEIGHTS["extreme_funding"] * 0.6
            reasons.append(f"🟡 Funding {fr}% — shorts paying, mild LONG lean")
            crowd_edge_count += 1
        elif fr > 0.08:           # Longs paying heavily → contrarian SHORT
            score += CONT_WEIGHTS["extreme_funding"]
            reasons.append(f"🎯 Funding {fr}% — LONGS bleeding, prime SHORT fade")
            crowd_edge_count += 1
        elif fr > 0.04:
            score += CONT_WEIGHTS["extreme_funding"] * 0.6
            reasons.append(f"🟡 Funding {fr}% — longs paying, mild SHORT lean")
            crowd_edge_count += 1
        else:
            reasons.append(f"➖ Funding {fr}% — neutral, no contrarian boost")

    # 3. RSI Divergence (weight: 2.5) — strongest reversal signal
    max_score += CONT_WEIGHTS["rsi_divergence"]
    if div.get("type"):
        score += CONT_WEIGHTS["rsi_divergence"]
        reasons.append(f"✅ RSI Divergence: {div['divergence']} ({div.get('strength','MODERATE')})")
        crowd_edge_count += 1

    # 4. VWAP Overextension as contrarian edge (weight: 2.0)
    max_score += CONT_WEIGHTS["vwap_mean_rev"]
    vwap_diff = float(vwap.get("diff_pct", 0) or 0)
    abs_vwap = abs(vwap_diff)
    if abs_vwap > 15:
        score += CONT_WEIGHTS["vwap_mean_rev"]
        reasons.append(f"🎯 VWAP Dev {vwap_diff:.1f}% — extreme, mean reversion highly likely")
        crowd_edge_count += 1
    elif abs_vwap > 10:
        score += CONT_WEIGHTS["vwap_mean_rev"] * 0.6
        reasons.append(f"🟡 VWAP Dev {vwap_diff:.1f}% — overextended, watch for reversal")
        crowd_edge_count += 1
    else:
        reasons.append(f"➖ VWAP Dev {vwap_diff:.1f}% — not overextended enough for contrarian play")

    # 5. RSI Extreme Zone (weight: 1.5) — extreme = reversal area
    max_score += CONT_WEIGHTS["rsi_extreme_opp"]
    rsi_val = rsi.get("value", 50)
    if rsi_val > 75:
        score += CONT_WEIGHTS["rsi_extreme_opp"]
        reasons.append(f"🎯 RSI {rsi_val} OVERBOUGHT — contrarian SHORT opportunity")
        crowd_edge_count += 1
    elif rsi_val < 25:
        score += CONT_WEIGHTS["rsi_extreme_opp"]
        reasons.append(f"🎯 RSI {rsi_val} OVERSOLD — contrarian LONG opportunity")
        crowd_edge_count += 1
    elif rsi_val > 65 or rsi_val < 35:
        score += CONT_WEIGHTS["rsi_extreme_opp"] * 0.4
        reasons.append(f"🟡 RSI {rsi_val} — entering caution zone")
    else:
        reasons.append(f"➖ RSI {rsi_val} — neutral zone, no contrarian edge")

    # 6. Candle patterns at extremes (weight: 1.5) — traps and wicks
    max_score += CONT_WEIGHTS["candle_pattern"]
    wick_traps = manip.get("wick_traps", {})
    if wick_traps.get("detected"):
        score += CONT_WEIGHTS["candle_pattern"]
        reasons.append(f"🏴‍☠️ Wick Trap Detected — classic MM sweep, entry after candle close")
        crowd_edge_count += 1
    elif candles.get("signal") in ["BULLISH", "BEARISH"]:
        pnames = [p["name"] for p in candles.get("patterns", [])]
        score += CONT_WEIGHTS["candle_pattern"] * 0.7
        reasons.append(f"✅ Candle: {', '.join(pnames)}")

    # 7. MACD cross (weight: 1.5) — still useful for timing
    max_score += CONT_WEIGHTS["macd_cross"]
    macd_cross = macd.get("cross", "NONE")
    if macd_cross in ["BULLISH_CROSS", "BEARISH_CROSS"]:
        score += CONT_WEIGHTS["macd_cross"]
        reasons.append(f"✅ MACD {macd_cross} — timing confirmation")
    else:
        mom = macd.get("momentum", "")
        if "Decelerating" in mom:
            score += CONT_WEIGHTS["macd_cross"] * 0.4
            reasons.append(f"🟡 MACD {mom} — momentum fading (supports reversal)")

    # 8. StochRSI (weight: 1.0)
    max_score += CONT_WEIGHTS["stoch_rsi"]
    if stoch.get("cross") in ["BULLISH_CROSS", "BEARISH_CROSS"]:
        score += CONT_WEIGHTS["stoch_rsi"]
        reasons.append(f"✅ StochRSI {stoch['cross']}")

    # 9. BB Squeeze (weight: 1.5)
    max_score += CONT_WEIGHTS["bb_squeeze"]
    if bb.get("squeeze"):
        score += CONT_WEIGHTS["bb_squeeze"]
        reasons.append("✅ BB Squeeze — explosive move incoming (contrarian entry before burst)")

    # 10. MTF (weight: 1.5) — looser threshold for contrarian
    max_score += CONT_WEIGHTS["mtf_agreement"]
    if mtf_data:
        bull_tfs = mtf_data.get("mtf_score", {}).get("bullish_tfs", 0)
        bear_tfs = mtf_data.get("mtf_score", {}).get("bearish_tfs", 0)
        
        # Are we fighting a strong trend?
        target_dir = determine_direction_contrarian(analysis, futures_data, mtf_data)
        fighting_strong_trend = (target_dir == "SHORT" and bull_tfs >= 4) or (target_dir == "LONG" and bear_tfs >= 4)
        
        
        div_type = div.get("type")
        vwap_diff = float(vwap.get("diff_pct", 0) or 0)
        exhaustion_present = (target_dir == "SHORT" and (div_type == "BEARISH" or rsi_val > 82 or vwap_diff > 10)) or \
                             (target_dir == "LONG" and (div_type == "BULLISH" or rsi_val < 18 or vwap_diff < -10))

        aligned = bear_tfs if target_dir == "SHORT" else bull_tfs
        
        if aligned >= 3:
            score += CONT_WEIGHTS["mtf_agreement"]
            reasons.append(f"✅ MTF {aligned}/5 — aligned with trend")
        elif not fighting_strong_trend:
            score += CONT_WEIGHTS["mtf_agreement"] * 0.3
            reasons.append(f"🟡 MTF {aligned}/5 — mixed alignment")
        else: # Fighting strong trend
            if exhaustion_present:
                score -= 0.5 # Soft penalty instead of kill
                reasons.append(f"⚠️ Fading strong MTF (4/5) — Validated by EXHAUSTION (Sniper Entry)")
                crowd_edge_count += 2
            else:
                score += CONT_PENALTIES["mtf_hard_conflict"]
                reasons.append(f"🔴 MTF (4/5) — fighting strong trend without exhaustion is high-risk")

    # 11. OI divergence (weight: 1.5) — multi-window OI vs price direction for squeeze detection
    max_score += CONT_WEIGHTS["oi_divergence"]
    if futures_data and futures_data.get("oi"):
        oi = futures_data["oi"]
        oi_val   = oi.get("open_interest", 0)
        oi_d15   = oi.get("delta_15m") or oi.get("oi_delta_pct", 0)
        oi_d1h   = oi.get("delta_1h") or oi_d15
        accel    = oi.get("acceleration")
        oi_alert = oi.get("alert")

        bo_dir = bo.get("direction", "NONE")
        if oi_val > 0:
            if bo_dir == "SHORT" and oi_d15 > 1.0:
                # OI building while price drops = shorts piling in → prime squeeze target
                multiplier = 1.5 if accel == "ACCELERATING" else 1.0
                score += CONT_WEIGHTS["oi_divergence"] * multiplier
                accel_tag = " 🔥 OI ACCELERATING" if accel == "ACCELERATING" else ""
                reasons.append(f"🎯 OI Rising 15m:{oi_d15:+.1f}% / 1h:{oi_d1h:+.1f}% + Price DOWN = Short Buildup!{accel_tag} Squeeze opportunity (LONG).")
                crowd_edge_count += 1
            elif bo_dir == "LONG" and oi_d15 > 1.0:
                # OI building while price rises = longs piling in → overextended, prime fade
                multiplier = 1.5 if accel == "ACCELERATING" else 1.0
                score += CONT_WEIGHTS["oi_divergence"] * multiplier
                accel_tag = " 🔥 OI ACCELERATING" if accel == "ACCELERATING" else ""
                reasons.append(f"🎯 OI Rising 15m:{oi_d15:+.1f}% / 1h:{oi_d1h:+.1f}% + Price UP = Long Buildup!{accel_tag} Over-leveraged, fade opportunity (SHORT).")
                crowd_edge_count += 1
            elif oi_d15 < -1.0:
                score -= CONT_PENALTIES["oi_divergence_fail"] if "oi_divergence_fail" in CONT_PENALTIES else 0
                reasons.append(f"⚠️ OI Falling 15m:{oi_d15:+.1f}% = Liquidation phase. Contrarian entry extremely risky.")
            elif accel == "DECELERATING":
                reasons.append(f"➖ OI Decelerating (15m:{oi_d15:+.1f}%, 1h:{oi_d1h:+.1f}%) — squeeze conviction fading")
            else:
                reasons.append(f"➖ OI Steady (15m:{oi_d15:+.1f}%, 1h:{oi_d1h:+.1f}%)")
            score += CONT_WEIGHTS["oi_divergence"] * 0.5
            reasons.append(f"📊 OI: {oi_val:.0f} contracts")
            if oi_alert:
                reasons.append(oi_alert)
                crowd_edge_count += 1  # Extreme OI move = crowd edge confirmed

    # 12. ADX (weight: 0.5) — checking for bleed-out
    max_score += CONT_WEIGHTS["adx_trending"]
    adx_val = adx.get("adx", 0)
    vol_ratio = bo.get("vol_ratio", 1.0)
    if isinstance(vol_ratio, str): vol_ratio = float(vol_ratio) if vol_ratio != "False" else 1.0
    
    if adx_val < 20 and vol_ratio < 1.0:
        score += CONT_PENALTIES["adx_choppy"] * 1.5
        warning_msg = "⚠️ KASUS DEGO DETECTED: Squeeze tanpa volume = pendarahan lambat. Trade ini PANGGUNG BUNUH DIRI."
        try:
            log_path = os.path.join(os.path.dirname(__file__), "..", "failed_trades_log.json")
            if os.path.exists(log_path):
                with open(log_path, "r") as f:
                    logs = json.load(f)
                    dego_log = next((l for l in logs if "DEGO" in l.get("symbol", "")), None)
                    if dego_log and "warning_template" in dego_log:
                        warning_msg = dego_log["warning_template"]
        except Exception as e:
            pass
            
        reasons.insert(0, f"{warning_msg} (ADX {adx_val:.1f}, Vol {vol_ratio}x)")
    elif adx_val < 15:
        score += CONT_PENALTIES["adx_choppy"]
        reasons.append(f"⚠️ ADX {adx_val} — choppy, unreliable for any trade")
    else:
        score += CONT_WEIGHTS["adx_trending"] * 0.5
        reasons.append(f"ℹ️ ADX {adx_val} — {adx.get('regime','?')}")

    # 13. Macro BTC Correlation
    if macro_data and macro_data.get("valid"):
        btc_pump = macro_data["btc_pct"] > 1.5
        if btc_pump and macro_data["btc_d"] > 55.0:
            crowd_edge_count = 0  # Force skip: never try to squeeze against a BTC liquidity vacuum
            reasons.insert(0, f"🛑 MACRO BLOCK: BTC Pump [{macro_data['btc_pct']}%] menyedot likuiditas. Squeeze pada Altcoin pasti GAGAL. Lewati Contrarian Long.")

    # 14. Penalty: No crowd edge = not a contrarian play
    if crowd_edge_count == 0:
        score += CONT_PENALTIES["no_contrarian_edge"]
        reasons.append("❌ No contrarian edge detected — this is not a crowd-fade setup")

    # 14. Fundamental
    max_score += CONT_WEIGHTS["fundamental"]
    if fundamental and fundamental.get("catalyst") and fundamental["catalyst"] != "N/A":
        score += CONT_WEIGHTS["fundamental"]
        reasons.append(f"✅ Catalyst: {fundamental['catalyst']}")

    normalized = max(1, min(10, round(score / max(max_score, 1) * 10)))
    return normalized, score, reasons, crowd_edge_count


# ── Direction Logic ───────────────────────────────────────────────────────────

def determine_direction_conservative(analysis, mtf_data=None, macro_data=None):
    """Conservative: Strong MTF preference. Requires 3/5 TF alignment or clear single-TF edge."""
    # IMPROVEMENT: Block LONGs on Artificial Pumps or Macro Bleeds
    is_inorganic_pump = analysis.get("_is_inorganic_pump", False)
    macro_block_long = analysis.get("_macro_block_long", False)
    
    def _is_long_blocked():
        return is_inorganic_pump or macro_block_long
    
    if mtf_data:
        bull_tfs = mtf_data.get("mtf_score", {}).get("bullish_tfs", 0)
        bear_tfs = mtf_data.get("mtf_score", {}).get("bearish_tfs", 0)
        # Strong MTF alignment = clear direction
        if bull_tfs >= 4: return "SKIP" if _is_long_blocked() else "LONG"
        if bear_tfs >= 4: return "SHORT"
        if bull_tfs >= 3 and bull_tfs > bear_tfs: return "SKIP" if _is_long_blocked() else "LONG"
        if bear_tfs >= 3 and bear_tfs > bull_tfs: return "SHORT"

    # Fallback: single TF scoring
    bull_sc = analysis.get("bull_score", 0)
    bear_sc = analysis.get("bear_score", 0)
    diff = abs(bull_sc - bear_sc)
    if diff >= 2:
        if bull_sc > bear_sc: return "SKIP" if _is_long_blocked() else "LONG"
        if bear_sc > bull_sc: return "SHORT"

    return "SKIP"


def determine_direction_contrarian(analysis, futures_data=None, mtf_data=None):
    """
    Contrarian: Direction is OPPOSITE of crowd position.
    Priority: funding rate → L/S ratio → RSI extreme → VWAP overextension.
    Do NOT fight a confirmed strong 4+ TF trend.
    """
    # Check for extreme exhaustion (allows fading a strong trend)
    div_type = analysis.get("indicators", {}).get("rsi_divergence", {}).get("type")
    rsi_val = analysis.get("indicators", {}).get("rsi", {}).get("value", 50)
    vwap_diff = analysis.get("indicators", {}).get("vwap", {}).get("diff_pct", 0)
    
    exhaust_short = div_type == "BEARISH" or rsi_val > 82 or vwap_diff > 10
    exhaust_long = div_type == "BULLISH" or rsi_val < 18 or vwap_diff < -10

    # Hard block: do not fight a confirmed 4+ TF alignment UNLESS exhausted
    if mtf_data:
        bull_tfs = mtf_data.get("mtf_score", {}).get("bullish_tfs", 0)
        bear_tfs = mtf_data.get("mtf_score", {}).get("bearish_tfs", 0)
        if bull_tfs >= 4 and not exhaust_short:
            return "SKIP"
        if bear_tfs >= 4 and not exhaust_long:
            return "SKIP"

    direction_scores = {"LONG": 0.0, "SHORT": 0.0}

    if futures_data:
        # Funding rate signal
        if futures_data.get("funding"):
            fr = futures_data["funding"].get("funding_rate_pct", 0)
            if fr < -0.05:     # Shorts paying → go LONG
                direction_scores["LONG"] += 2.0
            elif fr > 0.05:    # Longs paying → go SHORT
                direction_scores["SHORT"] += 2.0

        # L/S ratio signal
        if futures_data.get("ls_ratio"):
            try:
                ls_val = float(futures_data["ls_ratio"].get("long_short_ratio", 1.0))
                if ls_val < 0.7:   # Majority short → go LONG (fade the crowd)
                    direction_scores["LONG"] += 2.5
                elif ls_val > 1.5:  # Majority long → go SHORT (fade the crowd)
                    direction_scores["SHORT"] += 2.5
            except Exception:
                pass

    # RSI extreme direction
    rsi_val = analysis.get("indicators", {}).get("rsi", {}).get("value", 50)
    if rsi_val > 75:       # Overbought → SHORT
        direction_scores["SHORT"] += 1.5
    elif rsi_val < 25:     # Oversold → LONG
        direction_scores["LONG"] += 1.5

    # VWAP overextension direction
    vwap = analysis.get("indicators", {}).get("vwap", {})
    vwap_diff = float(vwap.get("diff_pct", 0) or 0)
    if vwap_diff > 10:     # Price way above VWAP → mean revert SHORT
        direction_scores["SHORT"] += 1.0
    elif vwap_diff < -10:  # Price way below VWAP → mean revert LONG
        direction_scores["LONG"] += 1.0

    # RSI divergence (strongest reversal)
    div = analysis.get("indicators", {}).get("rsi_divergence", {})
    if div.get("type") == "BULLISH":
        direction_scores["LONG"] += 2.0
    elif div.get("type") == "BEARISH":
        direction_scores["SHORT"] += 2.0

    # Make a decision
    long_score = direction_scores["LONG"]
    short_score = direction_scores["SHORT"]
    diff = abs(long_score - short_score)

    if diff < 1.5:
        return "SKIP"   # Signals too mixed even for contrarian

    if long_score > short_score:
        return "LONG"
    return "SHORT"


# ── Level Calculator ──────────────────────────────────────────────────────────

def calculate_levels(price, direction, atr_data):
    """Calculate entry, SL, and TP levels based on ATR."""
    atr = atr_data.get("atr", 0)
    if not atr: atr = price * 0.01

    if direction == "LONG":
        entry = price
        sl = round(price - atr * 1.5, 6)
        tp1, tp2, tp3 = round(price*1.03,6), round(price*1.05,6), round(price*1.08,6)
        sl_pct = round((entry-sl)/entry*100, 2)
    elif direction == "SHORT":
        entry = price
        sl = round(price + atr * 1.5, 6)
        tp1, tp2, tp3 = round(price*0.97,6), round(price*0.95,6), round(price*0.92,6)
        sl_pct = round((sl-entry)/entry*100, 2)
    else:
        return None

    risk = abs(entry - sl)
    reward = abs(tp2 - entry)
    rr = round(reward / risk, 2) if risk > 0 else 0

    return {
        "entry": entry, "stop_loss": sl, "sl_pct": sl_pct,
        "tp1": tp1, "tp1_action": "Close 50% (+3%)",
        "tp2": tp2, "tp2_action": "Close 30% (+5%)",
        "tp3": tp3, "tp3_action": "Close 20% (+8%)",
        "risk_reward": f"1:{rr}", "leverage": "10x Isolated"
    }


# ── Signal Builder ────────────────────────────────────────────────────────────

def _build_signal(symbol, timeframe, direction, confidence, raw_score, reasons,
                  analysis, mtf_data, futures_data, fundamental, mode):
    """Build the full signal dict given direction and scoring."""
    price = analysis.get("price", {}).get("close", 0)
    atr_data = analysis.get("indicators", {}).get("atr", {})
    levels = calculate_levels(price, direction, atr_data)
    if not levels:
        return {"signal": "SKIP", "message": "Cannot calculate levels"}

    if confidence >= 8:   action = "🚀 Execute full size (10x)"
    elif confidence >= 6: action = "✅ Execute 50% size (10x)"
    elif confidence >= 4: action = "⚡ Execute 25% size — high risk"
    else:                 action = "👀 Watch only"

    ind = analysis.get("indicators", {})
    fund = fundamental or {}
    macro = analysis.get("macro", {})
    mode_label = {"conservative": "📊 CONSERVATIVE", "contrarian": "🎲 CONTRARIAN"}.get(mode, "")

    warnings = analysis.get("warnings", [])
    
    # Mathematical sanity check for 5% target
    try:
        rr_val = float(levels["risk_reward"].split(":")[1])
        if rr_val > 8.0:
            warnings.append(f"⚠️ MATEMATIKA BERBAHAYA: SL sangat ketat ({levels['sl_pct']}%) karena ATR rendah. Risiko tersapu wick sebelum mencapai TP 5% sangat tinggi (R:R {levels['risk_reward']}).")
    except:
        pass

    return {
        "signal": direction,
        "mode": mode,
        "mode_label": mode_label,
        "symbol": symbol,
        "timeframe": timeframe,
        "confidence": confidence,
        "raw_score": round(raw_score, 2),
        "action": action,
        "macro_safety": macro.get("verdict", "VERIFIED"),
        "levels": levels,
        "quick_decision": {
            "verdict": f"{'🟢' if direction=='LONG' else '🔴'} {direction} {symbol}",
            "mode": mode_label,
            "confidence": f"{confidence}/10",
            "action": action,
            "entry": levels["entry"],
            "sl": levels["stop_loss"],
            "tp": levels["tp2"]  # Updated default quick TP display to the main 5% target
        },
        "technical": {
            "rsi": ind.get("rsi", {}),
            "stoch_rsi": ind.get("stoch_rsi", {}),
            "rsi_divergence": ind.get("rsi_divergence", {}),
            "macd": ind.get("macd", {}),
            "bollinger": ind.get("bollinger", {}),
            "vwap": ind.get("vwap", {}),
            "adx": ind.get("adx", {}),
            "candle_patterns": ind.get("candle_patterns", {}),
            "breakout": analysis.get("structure", {}).get("breakout", {}),
            "overall_bias": analysis.get("overall_bias")
        },
        "mtf": {
            "verdict": mtf_data.get("mtf_verdict") if mtf_data else "N/A",
            "biases": mtf_data.get("tf_biases") if mtf_data else {},
            "score": mtf_data.get("mtf_score") if mtf_data else {}
        },
        "futures": {
            "funding": futures_data.get("funding", {}),
            "open_interest": futures_data.get("oi", {}),
            "long_short_ratio": futures_data.get("ls_ratio", {})
        },
        "fundamental": {
            "catalyst": fund.get("catalyst", "TIDAK ADA DATA FUNDAMENTAL TERVERIFIKASI — MURNI ANOMALI TEKNIKAL"),
            "token_unlock": fund.get("unlock", "N/A"),
            "narrative": fund.get("narrative", "UNKNOWN/TECHNICAL ONLY"),
            "hot_sectors": fund.get("hot_sectors", "N/A")
        },
        "confidence_breakdown": reasons,
        "warnings": warnings,
        "invalidation": f"Signal invalid if {'drops below' if direction=='LONG' else 'rises above'} {levels['stop_loss']}",
        "generated_at": datetime.now(timezone.utc).isoformat()
    }


def generate_signal(symbol, timeframe="15m", exch="binance", fundamental=None,
                    use_mtf=True, mode="conservative"):
    """Generate complete weighted trade signal. mode: conservative | contrarian | auto"""

    if fundamental is None:
        fundamental = {}
        
    try:
        sectors_data = fetch_top_sectors()
        if "top_sectors" in sectors_data:
            sectors = [s["name"] for s in sectors_data["top_sectors"]]
            fundamental["hot_sectors"] = ", ".join(sectors)
    except Exception as e:
        print(f"⚠️ Failed to fetch narrative sectors: {e}", file=sys.stderr)

    # 1. Macro Analysis (AWACS Radar Check)
    macro_data = {"valid": False}
    if symbol != "BTC/USDT":
        try:
            btc_ticker = fetch_ticker("BTC/USDT", exch)
            dom_data = fetch_btc_dominance()
            
            if "error" not in btc_ticker and "error" not in dom_data:
                macro_data = {
                    "valid": True,
                    "btc_pct": btc_ticker.get("change_24h_pct", 0),
                    "btc_d": dom_data.get("btc_dominance_pct", 50.0),
                    "verdict": ""
                }
                
                if macro_data["btc_pct"] > 1.5 and macro_data["btc_d"] > 55.0:
                    macro_data["verdict"] = "🚨 BTC PUMPING LIKUIDITAS (ALTCOIN BERDARAH)"
                elif macro_data["btc_pct"] < -1.5:
                    macro_data["verdict"] = "☠️ BTC DUMP (KEHANCURAN PASAR)"
                else:
                    macro_data["verdict"] = "✅ ZONA AMAN ROTASI"
        except Exception as e:
            print(f"⚠️ BTC Macro check failed: {e}", file=sys.stderr)

    # 2. Technical analysis
    analysis = full_analysis(symbol, timeframe, exch)
    if "error" in analysis: return analysis
    analysis["macro"] = macro_data

    # 3. Multi-TF analysis
    mtf_data = None
    if use_mtf:
        try:
            mtf_data = multi_tf_analysis(symbol, exch)
        except Exception as e:
            print(f"⚠️ MTF failed: {e}", file=sys.stderr)

    # 3. Futures data
    futures_data = {}
    try: futures_data["funding"] = fetch_funding_rate(symbol, exch)
    except: pass
    try: futures_data["oi"] = fetch_open_interest(symbol, exch)
    except: pass
    try: futures_data["ls_ratio"] = fetch_long_short_ratio(symbol)
    except: pass

    if mode == "auto":
        # Run both and return the one(s) that produce valid signals
        results = {}

        # Conservative
        c_dir = determine_direction_conservative(analysis, mtf_data, macro_data)
        c_conf, c_raw, c_reasons = calculate_conservative_confidence(analysis, mtf_data, futures_data, fundamental, macro_data)
        if c_dir != "SKIP" and c_conf >= 4:
            results["conservative"] = _build_signal(
                symbol, timeframe, c_dir, c_conf, c_raw, c_reasons,
                analysis, mtf_data, futures_data, fundamental, "conservative")
        else:
            results["conservative"] = {
                "signal": "SKIP", "mode": "conservative", "symbol": symbol,
                "confidence": c_conf, "raw_score": round(c_raw, 2), "reasons": c_reasons,
                "direction": c_dir
            }

        # Contrarian
        ct_dir = determine_direction_contrarian(analysis, futures_data, mtf_data)
        ct_conf, ct_raw, ct_reasons, crowd_count = calculate_contrarian_confidence(
            analysis, mtf_data, futures_data, fundamental, macro_data)
        if ct_dir != "SKIP" and ct_conf >= 4 and crowd_count >= 1:
            results["contrarian"] = _build_signal(
                symbol, timeframe, ct_dir, ct_conf, ct_raw, ct_reasons,
                analysis, mtf_data, futures_data, fundamental, "contrarian")
        else:
            results["contrarian"] = {
                "signal": "SKIP", "mode": "contrarian", "symbol": symbol,
                "confidence": ct_conf, "raw_score": round(ct_raw, 2), "reasons": ct_reasons,
                "direction": ct_dir
            }

        return {"mode": "auto", "symbol": symbol, "results": results}

    elif mode == "contrarian":
        direction = determine_direction_contrarian(analysis, futures_data, mtf_data)
        confidence, raw_score, reasons, crowd_count = calculate_contrarian_confidence(
            analysis, mtf_data, futures_data, fundamental, macro_data)

        if direction == "SKIP" or confidence < 4 or crowd_count < 1:
            return {
                "signal": "SKIP", "mode": "contrarian", "symbol": symbol,
                "confidence": confidence, "raw_score": round(raw_score, 2),
                "reasons": reasons,
                "message": "❌ No contrarian edge — SKIP" if crowd_count < 1 else "❌ Low confidence contrarian"
            }
        return _build_signal(symbol, timeframe, direction, confidence, raw_score, reasons,
                             analysis, mtf_data, futures_data, fundamental, "contrarian")

    else:  # conservative (default)
        direction = determine_direction_conservative(analysis, mtf_data, macro_data)
        confidence, raw_score, reasons = calculate_conservative_confidence(
            analysis, mtf_data, futures_data, fundamental, macro_data)

        if direction == "SKIP" or confidence < 4:
            return {
                "signal": "SKIP", "mode": "conservative", "symbol": symbol,
                "confidence": confidence, "raw_score": round(raw_score, 2),
                "reasons": reasons,
                "message": "❌ No clear conservative edge — SKIP"
            }
        return _build_signal(symbol, timeframe, direction, confidence, raw_score, reasons,
                             analysis, mtf_data, futures_data, fundamental, "conservative")


# ── Formatter ─────────────────────────────────────────────────────────────────

def format_signal_text(sig):
    """Format signal as readable text (Resume-First format). Handles auto/single modes."""

    # Handle auto mode (two sub-results)
    if sig.get("mode") == "auto":
        lines = [f"╔══════ {sig['symbol']} — AUTO MODE (Conservative + Contrarian) ══════╗\n"]
        for mode_key in ["conservative", "contrarian"]:
            sub = sig["results"].get(mode_key, {})
            label = "📊 CONSERVATIVE" if mode_key == "conservative" else "🎲 CONTRARIAN"
            if sub.get("signal") == "SKIP":
                lines.append(
                    f"{label}: ❌ SKIP "
                    f"(conf {sub.get('confidence',0)}/10 | dir: {sub.get('direction','?')}) "
                    f"raw={sub.get('raw_score',0)}\n"
                )
            else:
                qd = sub.get("quick_decision", {})
                d = sub.get("levels", {})
                lines.append(
                    f"{'─'*60}\n"
                    f"{label}: ⚡ {qd.get('verdict','')} — {qd.get('confidence','')} — {qd.get('action','')}\n"
                    f"  🎯 Entry: {qd.get('entry','')} | SL: {qd.get('sl','')} | TP3: {qd.get('tp','')}\n"
                    f"  SL: -{d.get('sl_pct','')}% | R:R: {d.get('risk_reward','')}\n"
                    f"{'─'*60}\n"
                )
                # Key reasons
                reasons = sub.get("confidence_breakdown", [])
                lines.append("  Signals:\n")
                for r in reasons[:6]:
                    lines.append(f"    {r}\n")
                lines.append(f"  Invalidation: {sub.get('invalidation','')}\n")
        lines.append("╚" + "═"*60 + "╝\n")
        return "".join(lines)

    # Single mode (conservative or contrarian)
    if sig.get("signal") == "SKIP":
        mode_label = "📊 CONSERVATIVE" if sig.get("mode") == "conservative" else "🎲 CONTRARIAN"
        return (f"┌─────────────────────────────────────────┐\n"
                f"│ ❌ SKIP [{mode_label}]: {sig['symbol']:<20}│\n"
                f"│ Confidence: {sig.get('confidence',0)}/10 (raw: {sig.get('raw_score',0)})     │\n"
                f"└─────────────────────────────────────────┘\n"
                f"Signals:\n" + "\n".join(f"  {r}" for r in sig.get("reasons",[])))

    qd = sig.get("quick_decision", {})
    d = sig.get("levels", {})
    t = sig.get("technical", {})
    m = sig.get("mtf", {})
    f_ = sig.get("futures", {})
    mode_label = sig.get("mode_label", "")

    mtf_biases = m.get("biases", {})
    mtf_str = " | ".join(f"{tf}:{b}" for tf, b in mtf_biases.items()) if mtf_biases else "N/A"

    funding_pct = f_.get("funding", {}).get("funding_rate_pct", "N/A")
    ls_ratio = f_.get("long_short_ratio", {}).get("long_short_ratio", "N/A")

    vol_warn = next((w for w in sig.get("warnings", []) if "Volume" in w), "")
    vwap_warn = next((w for w in sig.get("warnings", []) if "VWAP" in w or "Overextended" in w), "")

    red_flags = ""
    rf_items = []
    if vol_warn: rf_items.append(f"   • {vol_warn}")
    if vwap_warn: rf_items.append(f"   • {vwap_warn}")
    rsi_zone = t.get('rsi', {}).get('zone', '')
    if "OVERBOUGHT" in rsi_zone: rf_items.append(f"   • 📉 RSI Overbought ({t.get('rsi',{}).get('value','?')})")
    if "OVERSOLD" in rsi_zone: rf_items.append(f"   • 📈 RSI Oversold ({t.get('rsi',{}).get('value','?')})")
    if rf_items:
        red_flags = "\n⚠️ RED FLAGS:\n" + "\n".join(rf_items) + "\n"

    candle_sig = t.get('candle_patterns', {}).get('signal', 'NONE')
    candle_patterns = [p['name'] for p in t.get('candle_patterns', {}).get('patterns', [])]
    candle_str = f"{candle_sig} ({', '.join(candle_patterns)})" if candle_patterns else candle_sig

    macd_cross = t.get('macd', {}).get('cross', '')
    macd_mom = t.get('macd', {}).get('momentum', '')
    mom_str = f"{macd_cross} | {macd_mom}" if macd_cross and macd_cross != "NONE" else macd_mom

    long_pct = f_.get("long_short_ratio", {}).get("long_pct", "?")
    short_pct = f_.get("long_short_ratio", {}).get("short_pct", "?")
    crowd_str = f"{long_pct}% Long / {short_pct}% Short" if long_pct != "?" else f"L/S: {ls_ratio}"

    return (
        f"══════ {sig['symbol']} — {mode_label} SIGNAL ══════\n"
        f"⚡ VERDICT: {qd.get('verdict','')}\n"
        f"📊 Confidence: {qd.get('confidence','')} | [{qd.get('action','')}]\n"
        f"🎯 Entry: {qd.get('entry','')} | SL: {qd.get('sl','')}\n\n"
        f"🌍 MACRO STATUS: {sig.get('macro_safety','N/A')}\n"
        f"📈 MTF Trend: {m.get('verdict','N/A')} (ADX: {t.get('adx',{}).get('adx','?')})\n"
        f"👥 Crowd: {crowd_str}\n"
        f"💰 Funding: {funding_pct}%\n"
        f"🔥 Momentum: {mom_str}\n"
        f"🌐 Hot Sectors: {sig.get('fundamental', {}).get('hot_sectors', 'N/A')}\n"
        f"{red_flags}"
        f"══════════════════════════════════\n\n"
        f"── DETAIL TEKNIKAL ──\n"
        f"RSI: {t.get('rsi',{}).get('value','?')} [{rsi_zone}] | Div: {t.get('rsi_divergence',{}).get('divergence','NONE')}\n"
        f"StochRSI: K={t.get('stoch_rsi',{}).get('k','?')} | Cross: {t.get('stoch_rsi',{}).get('cross','NONE')}\n"
        f"MACD: {macd_cross or 'No cross'} | BB: {'SQUEEZE 🎯' if t.get('bollinger',{}).get('squeeze') else 'Normal'}\n"
        f"VWAP: {t.get('vwap',{}).get('price_vs_vwap','?')} ({t.get('vwap',{}).get('diff_pct','?'):.2f}%)\n"
        f"Candle: {candle_str}\n"
        f"MTF Align: {mtf_str}\n\n"
        f"── ACTION PLAN ──\n"
        f"• Entry: {d.get('entry')}\n"
        f"• SL: {d.get('stop_loss')} (-{d.get('sl_pct')}%) | R:R: {d.get('risk_reward')}\n"
        f"• TP1: {d.get('tp1')} (+3%) → Close 50%\n"
        f"• TP2: {d.get('tp2')} (+5%) → Close 30%\n"
        f"• TP3: {d.get('tp3')} (+8%) → Runners\n"
        f"🔄 Invalidation: {sig.get('invalidation','')}\n\n"
        f"💡 Scoring Breakdown:\n" + "\n".join(f"  {r}" for r in sig.get("confidence_breakdown", []))
    )


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    p = argparse.ArgumentParser(description="Signal Engine v3 — Dual Mode")
    p.add_argument("--symbol", default="BTC/USDT")
    p.add_argument("--timeframe", default="15m")
    p.add_argument("--exchange", default="binance")
    p.add_argument("--mode", default="auto",
                   choices=["conservative", "contrarian", "auto"],
                   help="Scoring mode: conservative (standard), contrarian (crowd-fade), auto (both)")
    p.add_argument("--catalyst", default=None)
    p.add_argument("--unlock", default=None)
    p.add_argument("--narrative", default=None)
    p.add_argument("--no-mtf", action="store_true", help="Skip multi-TF (faster)")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()

    fund = {}
    if a.catalyst: fund["catalyst"] = a.catalyst
    if a.unlock: fund["unlock"] = a.unlock
    if a.narrative: fund["narrative"] = a.narrative

    try:
        sig = generate_signal(a.symbol, a.timeframe, a.exchange, fund or None,
                              not a.no_mtf, a.mode)
        if a.json:
            print(json.dumps(sig, indent=2, default=str))
        else:
            print(format_signal_text(sig))
    except Exception as e:
        print(f"❌ {e}", file=sys.stderr); sys.exit(1)

if __name__ == "__main__": main()
