#!/usr/bin/env python3
"""
Breakout Detector v2 — Enhanced Technical Structure Analysis
Detects breakouts/breakdowns with advanced indicators for scalping.
Includes: RSI, StochRSI, RSI Divergence, MACD, BB, VWAP, EMA, ADX,
          Candle Patterns, S/R Detection, Multi-Timeframe Analysis.
"""

import argparse, json, sys, time
from datetime import datetime, timezone

try:
    import ccxt, numpy as np, pandas as pd
    from ta.momentum import RSIIndicator, StochRSIIndicator
    from ta.volatility import BollingerBands, AverageTrueRange
    from ta.trend import MACD, EMAIndicator, ADXIndicator
except ImportError:
    print("❌ Run: pip install ccxt numpy pandas ta"); sys.exit(1)


def get_exchange(name="binance"):
    exs = {"binance": ccxt.binance, "bybit": ccxt.bybit, "okx": ccxt.okx}
    return exs[name]({"enableRateLimit": True, "options": {"defaultType": "swap"}})


def fetch_data(symbol, tf="15m", limit=200, exch="binance"):
    ex = get_exchange(exch); ex.load_markets()
    fs = f"{symbol}:USDT" if exch == "binance" and ":USDT" not in symbol else symbol
    ohlcv = ex.fetch_ohlcv(fs, tf, limit=limit)
    df = pd.DataFrame(ohlcv, columns=["timestamp","open","high","low","close","volume"])
    df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    df.set_index("timestamp", inplace=True)
    return df


# ── Indicators ────────────────────────────────────────────────────────────────

def calc_rsi(df, period=14):
    rsi = RSIIndicator(df["close"], window=period)
    v = round(rsi.rsi().iloc[-1], 2)
    if v > 80: return {"value":v,"zone":"EXTREME_OB","warning":"⛔ RSI>80 NO LONG","bias":"BEARISH"}
    if v > 70: return {"value":v,"zone":"OVERBOUGHT","warning":"⚠️ Caution longs","bias":"BEARISH"}
    if v > 50: return {"value":v,"zone":"BULLISH","warning":None,"bias":"BULLISH"}
    if v > 30: return {"value":v,"zone":"BEARISH","warning":None,"bias":"BEARISH"}
    if v > 20: return {"value":v,"zone":"OVERSOLD","warning":"⚠️ Caution shorts","bias":"BULLISH"}
    return {"value":v,"zone":"EXTREME_OS","warning":"⛔ RSI<20 NO SHORT","bias":"BULLISH"}


def calc_stoch_rsi(df, window=14, smooth1=3, smooth2=3):
    """Stochastic RSI — more sensitive than regular RSI for scalping."""
    try:
        stoch = StochRSIIndicator(df["close"], window=window, smooth1=smooth1, smooth2=smooth2)
        k = round(stoch.stochrsi_k().iloc[-1] * 100, 2)
        d = round(stoch.stochrsi_d().iloc[-1] * 100, 2)
        prev_k = round(stoch.stochrsi_k().iloc[-2] * 100, 2)
        prev_d = round(stoch.stochrsi_d().iloc[-2] * 100, 2)
    except Exception:
        return {"k": 50, "d": 50, "cross": "NONE", "zone": "NEUTRAL"}

    # Cross detection
    cross = "NONE"
    if prev_k < prev_d and k > d: cross = "BULLISH_CROSS"
    elif prev_k > prev_d and k < d: cross = "BEARISH_CROSS"

    if k > 80: zone = "OVERBOUGHT"
    elif k < 20: zone = "OVERSOLD"
    else: zone = "NEUTRAL"

    return {"k": k, "d": d, "cross": cross, "zone": zone}


def calc_rsi_divergence(df, period=14, lookback=30):
    """Detect RSI divergence — most powerful reversal signal."""
    rsi = RSIIndicator(df["close"], window=period).rsi()
    close = df["close"]

    # Get recent peaks and troughs (last N candles)
    c = close.tail(lookback).values
    r = rsi.tail(lookback).values

    if len(c) < 10 or len(r) < 10:
        return {"divergence": "NONE", "type": None}

    # Find local peaks (for bearish divergence)
    price_peaks = []
    rsi_peaks = []
    for i in range(2, len(c) - 2):
        if c[i] > c[i-1] and c[i] > c[i-2] and c[i] > c[i+1] and c[i] > c[i+2]:
            price_peaks.append((i, c[i]))
            rsi_peaks.append((i, r[i]))

    # Find local troughs (for bullish divergence)
    price_troughs = []
    rsi_troughs = []
    for i in range(2, len(c) - 2):
        if c[i] < c[i-1] and c[i] < c[i-2] and c[i] < c[i+1] and c[i] < c[i+2]:
            price_troughs.append((i, c[i]))
            rsi_troughs.append((i, r[i]))

    result = {"divergence": "NONE", "type": None, "strength": "WEAK"}

    # Bullish divergence: price lower low, RSI higher low
    if len(price_troughs) >= 2 and len(rsi_troughs) >= 2:
        p1, p2 = price_troughs[-2][1], price_troughs[-1][1]
        r1, r2 = rsi_troughs[-2][1], rsi_troughs[-1][1]
        if p2 < p1 and r2 > r1:
            strength = "STRONG" if abs(p2 - p1) / p1 > 0.02 else "MODERATE"
            result = {"divergence": "🟢 BULLISH DIVERGENCE", "type": "BULLISH",
                      "strength": strength, "detail": f"Price lower low but RSI higher low"}

    # Bearish divergence: price higher high, RSI lower high
    if len(price_peaks) >= 2 and len(rsi_peaks) >= 2:
        p1, p2 = price_peaks[-2][1], price_peaks[-1][1]
        r1, r2 = rsi_peaks[-2][1], rsi_peaks[-1][1]
        if p2 > p1 and r2 < r1:
            strength = "STRONG" if abs(p2 - p1) / p1 > 0.02 else "MODERATE"
            result = {"divergence": "🔴 BEARISH DIVERGENCE", "type": "BEARISH",
                      "strength": strength, "detail": f"Price higher high but RSI lower high"}

    return result


def calc_bollinger(df, period=20, std=2):
    bb = BollingerBands(df["close"], window=period, window_dev=std)
    upper, mid, lower = bb.bollinger_hband().iloc[-1], bb.bollinger_mavg().iloc[-1], bb.bollinger_lband().iloc[-1]
    width = bb.bollinger_wband().iloc[-1]
    avg_bw = bb.bollinger_wband().rolling(20).mean().iloc[-1]
    squeeze = bool(width < avg_bw * 0.75)
    close = df["close"].iloc[-1]
    pos = "UPPER" if close > mid else "LOWER"
    return {"upper":round(upper,6),"middle":round(mid,6),"lower":round(lower,6),
            "squeeze":squeeze,"position":pos,"width":round(width,6)}


def calc_macd(df):
    m = MACD(df["close"], window_fast=12, window_slow=26, window_sign=9)
    ml, sl, hist = m.macd().iloc[-1], m.macd_signal().iloc[-1], m.macd_diff().iloc[-1]
    pm, ps = m.macd().iloc[-2], m.macd_signal().iloc[-2]
    prev_hist = m.macd_diff().iloc[-2]
    cross = "BULLISH_CROSS" if pm < ps and ml > sl else ("BEARISH_CROSS" if pm > ps and ml < sl else "NONE")

    if hist > 0 and hist > prev_hist: momentum = "🟢 Bullish Accelerating"
    elif hist > 0: momentum = "🟡 Bullish Decelerating"
    elif hist < 0 and hist < prev_hist: momentum = "🔴 Bearish Accelerating"
    elif hist < 0: momentum = "🟡 Bearish Decelerating"
    else: momentum = "Neutral"

    return {"macd":round(ml,6),"signal":round(sl,6),"histogram":round(hist,6),
            "cross":cross,"above_zero":str(ml>0),"momentum":momentum}


def calc_vwap(df):
    """Volume Weighted Average Price (Daily Resetted) — key intraday level for scalping."""
    df_daily = df.copy()
    df_daily['date'] = df_daily.index.date
    df_daily['typical'] = (df_daily["high"] + df_daily["low"] + df_daily["close"]) / 3
    df_daily['tp_vol'] = df_daily['typical'] * df_daily["volume"]
    
    cum_tp_vol = df_daily.groupby('date')['tp_vol'].cumsum()
    cum_vol = df_daily.groupby('date')['volume'].cumsum()
    
    vwap = cum_tp_vol / cum_vol
    vwap_val = round(vwap.iloc[-1], 6)
    close = df["close"].iloc[-1]
    diff_pct = round((close - vwap_val) / vwap_val * 100, 3)
    return {
        "vwap": vwap_val,
        "price_vs_vwap": "ABOVE" if close > vwap_val else "BELOW",
        "diff_pct": diff_pct,
        "bias": "BULLISH" if close > vwap_val else "BEARISH"
    }


def calc_ema(df):
    close = df["close"].iloc[-1]
    emas = {}
    for p in [9,21,50,100,200]:
        if len(df)>=p: emas[f"ema_{p}"] = round(EMAIndicator(df["close"],window=p).ema_indicator().iloc[-1],6)
    e50, e200 = emas.get("ema_50"), emas.get("ema_200")
    trend = "BULLISH" if e50 and e200 and e50>e200 else "BEARISH"

    # EMA stack order check
    e9, e21 = emas.get("ema_9"), emas.get("ema_21")
    if e9 and e21 and e50:
        if e9 > e21 > e50: stack = "🟢 PERFECT BULL STACK"
        elif e9 < e21 < e50: stack = "🔴 PERFECT BEAR STACK"
        else: stack = "🟡 MIXED"
    else:
        stack = "N/A"

    return {**emas, "price":round(close,6), "trend":trend, "stack":stack}


def calc_adx(df, period=14):
    """ADX — Market regime detection (trending vs ranging)."""
    try:
        adx = ADXIndicator(df["high"], df["low"], df["close"], window=period)
        val = round(adx.adx().iloc[-1], 2)
        plus_di = round(adx.adx_pos().iloc[-1], 2)
        minus_di = round(adx.adx_neg().iloc[-1], 2)
    except Exception:
        return {"adx": 0, "regime": "UNKNOWN", "di_plus": 0, "di_minus": 0}

    if val > 40: regime = "STRONG_TREND"
    elif val > 25: regime = "TRENDING"
    elif val > 20: regime = "WEAK_TREND"
    else: regime = "RANGING"

    direction = "BULLISH" if plus_di > minus_di else "BEARISH"

    return {"adx": val, "regime": regime, "direction": direction,
            "di_plus": plus_di, "di_minus": minus_di}


def calc_atr(df, period=14):
    atr = AverageTrueRange(df["high"],df["low"],df["close"],window=period)
    v = atr.average_true_range().iloc[-1]; c = df["close"].iloc[-1]
    return {"atr":round(v,6),"atr_pct":round(v/c*100,3),
            "sl_long":round(c-v*1.5,6),"sl_short":round(c+v*1.5,6)}


def calc_candle_patterns(df):
    """Detect key candle patterns on the last few candles."""
    patterns = []
    if len(df) < 3:
        return {"patterns": [], "signal": "NONE"}

    o, h, l, c = df["open"].iloc[-1], df["high"].iloc[-1], df["low"].iloc[-1], df["close"].iloc[-1]
    po, ph, pl, pc = df["open"].iloc[-2], df["high"].iloc[-2], df["low"].iloc[-2], df["close"].iloc[-2]
    body = abs(c - o)
    prev_body = abs(pc - po)
    upper_wick = h - max(o, c)
    lower_wick = min(o, c) - l
    candle_range = h - l if h - l > 0 else 0.0001

    # Doji: very small body
    if body / candle_range < 0.1 and candle_range > 0:
        patterns.append({"name": "DOJI", "bias": "NEUTRAL", "emoji": "🟡"})

    # Hammer (bullish): small body at top, long lower wick
    if lower_wick > body * 2 and upper_wick < body * 0.5 and c > o:
        patterns.append({"name": "HAMMER", "bias": "BULLISH", "emoji": "🟢"})

    # Inverted Hammer / Shooting Star
    if upper_wick > body * 2 and lower_wick < body * 0.5 and c < o:
        patterns.append({"name": "SHOOTING_STAR", "bias": "BEARISH", "emoji": "🔴"})

    # Pin Bar (bullish): long lower wick > 60% of range
    if lower_wick / candle_range > 0.6:
        patterns.append({"name": "BULL_PIN_BAR", "bias": "BULLISH", "emoji": "🟢"})
    elif upper_wick / candle_range > 0.6:
        patterns.append({"name": "BEAR_PIN_BAR", "bias": "BEARISH", "emoji": "🔴"})

    # Bullish Engulfing: previous candle BEARISH (pc < po), current BULLISH (c > o)
    if pc < po and c > o and c > ph and o < pl and body > prev_body:
        patterns.append({"name": "BULL_ENGULFING", "bias": "BULLISH", "emoji": "🟢"})

    # Bearish Engulfing: previous candle BULLISH (pc > po), current BEARISH (c < o)
    if pc > po and c < o and c < pl and o > ph and body > prev_body:
        patterns.append({"name": "BEAR_ENGULFING", "bias": "BEARISH", "emoji": "🔴"})

    if not patterns:
        return {"patterns": [], "signal": "NONE"}

    # Determine overall signal
    bull = sum(1 for p in patterns if p["bias"] == "BULLISH")
    bear = sum(1 for p in patterns if p["bias"] == "BEARISH")
    signal = "BULLISH" if bull > bear else ("BEARISH" if bear > bull else "NEUTRAL")

    return {"patterns": patterns, "signal": signal}


# ── Structure Detection ───────────────────────────────────────────────────────

def detect_sr(df, lookback=50):
    h, l = df["high"].tail(lookback).values, df["low"].tail(lookback).values
    c = df["close"].iloc[-1]
    res, sup = [], []
    for i in range(2, len(h)-2):
        if h[i]>h[i-1] and h[i]>h[i-2] and h[i]>h[i+1] and h[i]>h[i+2]: res.append(round(h[i],6))
        if l[i]<l[i-1] and l[i]<l[i-2] and l[i]<l[i+1] and l[i]<l[i+2]: sup.append(round(l[i],6))
    res = sorted(set(r for r in res if r>c))[:3]
    sup = sorted(set(s for s in sup if s<c), reverse=True)[:3]
    return {"price":round(c,6),"resistance":res,"support":sup}


def detect_breakout(df, lookback=20):
    c, vol = df["close"].iloc[-1], df["volume"].iloc[-1]
    avg_vol = df["volume"].tail(lookback).mean()
    hi, lo = df["high"].tail(lookback).max(), df["low"].tail(lookback).min()
    spike = vol > avg_vol*1.5
    if c>hi and spike: st="🟢 BREAKOUT"; d="LONG"
    elif c<lo and spike: st="🔴 BREAKDOWN"; d="SHORT"
    elif c>hi: st="🟡 WEAK BREAKOUT"; d="WATCH"
    elif c<lo: st="🟡 WEAK BREAKDOWN"; d="WATCH"
    else: st="⏸️ CONSOLIDATION"; d="WAIT"
    return {"status":st,"direction":d,"range_high":round(hi,6),"range_low":round(lo,6),
            "vol_spike":str(spike),"vol_ratio":round(vol/avg_vol,2) if avg_vol>0 else 0}


def detect_wick_trap(df, sr_data, lookback=5):
    """
    Detect liquidity sweep / wick trap by market makers.
    A wick trap occurs when price pierces S/R but CLOSES back inside,
    indicating MM swept stops and will reverse.
    """
    traps = []
    close = df["close"].iloc[-1]
    supports = sr_data.get("support", [])
    resistances = sr_data.get("resistance", [])

    for i in range(-lookback, 0):
        if abs(i) > len(df):
            continue
        o = df["open"].iloc[i]
        h = df["high"].iloc[i]
        l = df["low"].iloc[i]
        c = df["close"].iloc[i]
        body = abs(c - o)
        candle_range = h - l if h - l > 0 else 0.0001
        lower_wick = min(o, c) - l
        upper_wick = h - max(o, c)

        # Bullish wick trap: wick pierces support but closes above
        for sup in supports:
            if l < sup and c > sup and lower_wick / candle_range > 0.5:
                traps.append({
                    "type": "🟢 BULLISH WICK TRAP",
                    "detail": f"Wick swept support {sup} but closed above — MM swept longs, expect reversal UP",
                    "level_swept": sup,
                    "wick_low": round(l, 6),
                    "candle_idx": i,
                    "action": "LONG after confirmation"
                })

        # Bearish wick trap: wick pierces resistance but closes below
        for res in resistances:
            if h > res and c < res and upper_wick / candle_range > 0.5:
                traps.append({
                    "type": "🔴 BEARISH WICK TRAP",
                    "detail": f"Wick swept resistance {res} but closed below — MM swept shorts, expect reversal DOWN",
                    "level_swept": res,
                    "wick_high": round(h, 6),
                    "candle_idx": i,
                    "action": "SHORT after confirmation"
                })

    # Check for V-recovery (sudden dump then instant recovery)
    if len(df) >= 3:
        c2, c1, c0 = df["close"].iloc[-3], df["close"].iloc[-2], df["close"].iloc[-1]
        l1 = df["low"].iloc[-2]
        if c1 < c2 * 0.97 and c0 > c2 * 0.99:  # Dropped 3%+ then recovered
            traps.append({
                "type": "🟢 V-RECOVERY DETECTED",
                "detail": "Sharp drop followed by full recovery — classic stop hunt pattern",
                "action": "LONG if volume confirms"
            })
        elif c1 > c2 * 1.03 and c0 < c2 * 1.01:  # Pumped 3%+ then dumped back
            traps.append({
                "type": "🔴 INVERSE V (PUMP & DUMP)",
                "detail": "Sharp pump followed by full reversal — classic distribution",
                "action": "SHORT or AVOID"
            })

    has_trap = len(traps) > 0
    return {
        "detected": has_trap,
        "traps": traps,
        "warning": "🏴‍☠️ LIQUIDITY SWEEP DETECTED — Entry AFTER sweep, not before!" if has_trap else None
    }


def detect_hunt_targets(df, sr_data, atr_data, lookback=100):
    """
    Detect levels where bandar is likely to hunt liquidity.
    Based on: round numbers, previous swing lows/highs, obvious SL clusters.
    NOT based on arbitrary % from current price — that's useless.
    """
    close = df["close"].iloc[-1]
    atr = atr_data.get("atr", close * 0.01)
    supports = sr_data.get("support", [])
    resistances = sr_data.get("resistance", [])

    targets = []

    # 1. Round number levels (psikologi pasar)
    # Determine magnitude for round numbers
    if close > 10000:
        rounds = [round(close / 1000) * 1000 + i * 1000 for i in range(-3, 4)]
        sub_rounds = [round(close / 500) * 500 + i * 500 for i in range(-3, 4)]
    elif close > 1000:
        rounds = [round(close / 100) * 100 + i * 100 for i in range(-3, 4)]
        sub_rounds = [round(close / 50) * 50 + i * 50 for i in range(-3, 4)]
    elif close > 100:
        rounds = [round(close / 10) * 10 + i * 10 for i in range(-3, 4)]
        sub_rounds = [round(close / 5) * 5 + i * 5 for i in range(-3, 4)]
    elif close > 10:
        rounds = [round(close) + i for i in range(-3, 4)]
        sub_rounds = [round(close * 2) / 2 + i * 0.5 for i in range(-5, 6)]
    elif close > 1:
        rounds = [round(close, 1) + i * 0.1 for i in range(-5, 6)]
        sub_rounds = [round(close, 2) + i * 0.05 for i in range(-5, 6)]
    else:
        rounds = [round(close, 3) + i * 0.001 for i in range(-5, 6)]
        sub_rounds = []

    # Filter round numbers near current price (within 5%)
    nearby_rounds = []
    for r in set(rounds + sub_rounds):
        dist_pct = abs(r - close) / close * 100
        if 0.5 < dist_pct < 5.0:  # Not too close, not too far
            side = "BELOW" if r < close else "ABOVE"
            nearby_rounds.append({
                "level": round(r, 6),
                "side": side,
                "dist_pct": round(dist_pct, 2),
                "risk": "🎯 HIGH" if dist_pct < 2.5 else "⚠️ MEDIUM"
            })

    # 2. Just below support / just above resistance (obvious SL clusters)
    sl_clusters = []
    for sup in supports:
        sl_zone = round(sup - atr * 0.3, 6)  # Just below support
        dist = round(abs(close - sl_zone) / close * 100, 2)
        sl_clusters.append({
            "level": sl_zone,
            "type": "🔴 LONG SL CLUSTER",
            "detail": f"Retail SL below support {round(sup,4)} — bandar sweeps here",
            "dist_from_price_pct": dist
        })

    for res in resistances:
        sl_zone = round(res + atr * 0.3, 6)  # Just above resistance
        dist = round(abs(close - sl_zone) / close * 100, 2)
        sl_clusters.append({
            "level": sl_zone,
            "type": "🟢 SHORT SL CLUSTER",
            "detail": f"Retail SL above resistance {round(res,4)} — bandar sweeps here",
            "dist_from_price_pct": dist
        })

    # 3. Previous swing extremes (wick lows/highs = known hunt levels)
    swing_extremes = []
    highs = df["high"].tail(lookback).values
    lows = df["low"].tail(lookback).values

    # Equal lows (double/triple bottom = magnet for stop hunt)
    for i in range(len(lows) - 1):
        for j in range(i + 1, min(i + 20, len(lows))):
            if abs(lows[i] - lows[j]) / close < 0.002:  # Within 0.2%
                level = round(min(lows[i], lows[j]), 6)
                if level < close:
                    swing_extremes.append({
                        "level": level,
                        "type": "⚠️ EQUAL LOWS",
                        "detail": "Equal lows = obvious support → bandar will sweep below"
                    })
                break  # Only first match

    # Smart SL recommendation (away from obvious levels)
    smart_sl_long = round(close - atr * 1.5, 6)
    smart_sl_short = round(close + atr * 1.5, 6)

    # Check if smart SL is too close to a round number — if so, push it further
    for r in nearby_rounds:
        if r["side"] == "BELOW" and abs(smart_sl_long - r["level"]) / close < 0.005:
            smart_sl_long = round(r["level"] - atr * 0.5, 6)  # Push below the round
        if r["side"] == "ABOVE" and abs(smart_sl_short - r["level"]) / close < 0.005:
            smart_sl_short = round(r["level"] + atr * 0.5, 6)  # Push above the round

    return {
        "round_number_levels": sorted(nearby_rounds, key=lambda x: x["dist_pct"])[:6],
        "sl_cluster_zones": sl_clusters,
        "swing_extremes": swing_extremes[:3],
        "smart_sl": {
            "long": smart_sl_long,
            "short": smart_sl_short,
            "method": "ATR×1.5, adjusted away from round numbers and obvious levels"
        },
        "warning": "⚠️ Jangan pasang SL di round number atau tepat di bawah support — itu target bandar"
    }


# ── Full Analysis ─────────────────────────────────────────────────────────────

def single_tf_bias(rsi, macd, ema, vwap, stoch_rsi=None, adx=None):
    """
    Determine bias for a single timeframe with weighted indicators.
    Leading indicators (MACD cross) carry more weight than lagging (EMA trend).
    Requires a score difference of >= 2.5 to call directional bias.
    """
    bull = 0.0

    # ── LEADING INDICATORS (2x weight) ──────────────────────────────────────
    macd_cross = macd.get("cross", "NONE")
    if macd_cross == "BULLISH_CROSS":
        bull += 2.0
    elif macd_cross == "BEARISH_CROSS":
        bull -= 2.0
    elif macd.get("above_zero") == "True":
        bull += 0.5   # MACD above zero but no recent cross — weak bullish
    else:
        bull -= 0.5   # MACD below zero — weak bearish

    # MACD momentum direction (histogram slope)
    momentum = macd.get("momentum", "")
    if "Bullish Accelerating" in momentum:
        bull += 0.5
    elif "Bearish Accelerating" in momentum:
        bull -= 0.5

    # StochRSI cross (leading, optional)
    if stoch_rsi:
        srsi_cross = stoch_rsi.get("cross", "NONE")
        if srsi_cross == "BULLISH_CROSS":
            bull += 1.0
        elif srsi_cross == "BEARISH_CROSS":
            bull -= 1.0

    # ── MOMENTUM CONTEXT (1x weight) ────────────────────────────────────────
    rsi_val = rsi.get("value", 50)
    if rsi_val > 55:
        bull += 1.0
    elif rsi_val < 45:
        bull -= 1.0
    # RSI between 45-55 is neutral, no score

    # ── LAGGING INDICATORS (1x weight) ──────────────────────────────────────
    if "BULLISH" in ema.get("trend", ""):
        bull += 1.0
    elif "BEARISH" in ema.get("trend", ""):
        bull -= 1.0

    if vwap.get("bias") == "BULLISH":
        bull += 1.0
    elif vwap.get("bias") == "BEARISH":
        bull -= 1.0

    # ── ADX context: in strong trends, amplify the score slightly ───────────
    if adx:
        adx_val = adx.get("adx", 0)
        adx_dir = adx.get("direction", "")
        if adx_val > 25:
            if adx_dir == "BULLISH":
                bull += 0.5
            elif adx_dir == "BEARISH":
                bull -= 0.5

    # ── Scoring threshold ────────────────────────────────────────────────────
    if bull >= 2.5:
        return "🟢"
    if bull <= -2.5:
        return "🔴"
    return "🟡"


def full_analysis(symbol, tf="15m", exch="binance", df_inject=None):
    """Run complete technical analysis on a symbol.
    
    Args:
        df_inject: Optional pre-loaded DataFrame to use instead of fetching from API.
                   Used by the backtester to replay historical windows without API calls.
    """
    print(f"📊 Analyzing {symbol} on {tf}...", file=sys.stderr)
    if df_inject is not None:
        df = df_inject
    else:
        df = fetch_data(symbol, tf, 200, exch)
    if len(df)<50: return {"error":"Insufficient data"}


    rsi = calc_rsi(df)
    stoch_rsi = calc_stoch_rsi(df)
    divergence = calc_rsi_divergence(df)
    bb = calc_bollinger(df)
    macd = calc_macd(df)
    vwap = calc_vwap(df)
    emas = calc_ema(df)
    adx = calc_adx(df)
    atr = calc_atr(df)
    candles = calc_candle_patterns(df)
    sr = detect_sr(df)
    bo = detect_breakout(df)
    wick_trap = detect_wick_trap(df, sr)
    hunt_targets = detect_hunt_targets(df, sr, atr)

    # ── OBJECTIVE Bias Scoring ────────────────────────────────────────
    # Rule: Leading indicators (MACD cross, volume, momentum) OVERRIDE
    #       lagging indicators (EMA trend, BB position)
    bull_score = 0
    bear_score = 0

    # --- Leading indicators (react to NOW) ---

    # MACD cross (weight 2) — LEADING, most important momentum signal
    if macd["cross"] == "BULLISH_CROSS": bull_score += 2
    elif macd["cross"] == "BEARISH_CROSS": bear_score += 2

    # MACD histogram direction (weight 1.5) — momentum accelerating/decelerating
    hist = macd.get("histogram", 0)
    prev_hist = hist  # approximate
    if "Bullish Accelerating" in macd.get("momentum", ""): bull_score += 1.5
    elif "Bearish Accelerating" in macd.get("momentum", ""): bear_score += 1.5
    elif "Bullish Decelerating" in macd.get("momentum", ""): bear_score += 0.5  # momentum fading = bearish hint
    elif "Bearish Decelerating" in macd.get("momentum", ""): bull_score += 0.5

    # Volume trend (weight 1.5) — no volume = no conviction
    vol_ratio = bo.get("vol_ratio", 1.0)
    if isinstance(vol_ratio, str): vol_ratio = float(vol_ratio) if vol_ratio != "False" else 1.0
    if vol_ratio >= 1.5: pass  # Volume spike — breakout direction gets bonus later
    elif vol_ratio < 0.7:
        # Low volume = momentum DYING, penalize the dominant trend
        bear_score += 1.5  # Fading volume is bearish (buyers exhausted)

    # RSI zone (weight 1) — value relative to 50
    if rsi["value"] > 50: bull_score += 1
    else: bear_score += 1

    # Divergence (weight 2.5) — STRONGEST reversal signal
    if divergence["type"] == "BULLISH": bull_score += 2.5
    elif divergence["type"] == "BEARISH": bear_score += 2.5

    # Breakout with volume (weight 2)
    if bo["direction"] == "LONG" and bo.get("vol_spike") == "True": bull_score += 2
    elif bo["direction"] == "SHORT" and bo.get("vol_spike") == "True": bear_score += 2
    elif bo["direction"] == "LONG": bull_score += 0.5  # Weak breakout
    elif bo["direction"] == "SHORT": bear_score += 0.5

    # StochRSI cross (weight 1)
    if stoch_rsi.get("cross") == "BULLISH_CROSS": bull_score += 1
    elif stoch_rsi.get("cross") == "BEARISH_CROSS": bear_score += 1

    # --- Lagging indicators (confirm trend, lower weight) ---

    # EMA trend (weight 0.5) — REDUCED, this is lagging
    if "BULLISH" in emas.get("trend", ""): bull_score += 0.5
    else: bear_score += 0.5

    # VWAP position (weight 1, BUT penalize overextension)
    vwap_diff = abs(vwap.get("diff_pct", 0))
    if vwap_diff > 10:
        # Overextended = mean reversion likely, penalize trend direction
        if vwap["bias"] == "BULLISH": bear_score += 1  # Too far above VWAP = bearish pressure
        else: bull_score += 1  # Too far below VWAP = bullish pressure
    else:
        if vwap["bias"] == "BULLISH": bull_score += 1
        else: bear_score += 1

    # BB position (weight 0.5) — REDUCED, lagging
    if bb["position"] == "UPPER": bull_score += 0.5
    else: bear_score += 0.5

    # ADX direction (weight 0.5) — REDUCED
    if adx["direction"] == "BULLISH": bull_score += 0.5
    else: bear_score += 0.5

    # --- Calculate final bias ---
    total = bull_score + bear_score
    bull_pct = round(bull_score / total * 100, 1) if total > 0 else 50

    # Tighter threshold — need clear edge to call direction
    diff = abs(bull_score - bear_score)
    if diff < 2:
        bias = f"🟡 NEUTRAL ({bull_pct}% bull / {100-bull_pct}% bear)"
    elif bull_score > bear_score:
        bias = f"🟢 BULLISH ({bull_pct}% bull)"
    else:
        bias = f"🔴 BEARISH ({100-bull_pct}% bear)"

    # --- Warnings ---
    warns = [w for w in [rsi.get("warning")] if w]
    if bb["squeeze"]: warns.append("🎯 BB Squeeze — breakout imminent")
    if divergence["type"]: warns.append(f"📊 {divergence['divergence']}")
    if adx["regime"] == "RANGING": warns.append("⚠️ ADX < 20 — Choppy market, be careful")
    if wick_trap["detected"]: warns.append(wick_trap["warning"])
    if vol_ratio < 0.7: warns.append(f"📉 Volume rendah ({vol_ratio}x avg) — momentum melemah")
    if vwap_diff > 10: warns.append(f"⚠️ Overextended {vwap_diff:.1f}% dari VWAP — risiko mean reversion")
    if macd["cross"] == "BEARISH_CROSS": warns.append("📉 MACD bearish cross — momentum berbalik")
    if macd["cross"] == "BULLISH_CROSS": warns.append("📈 MACD bullish cross — momentum bangkit")

    return {
        "symbol":symbol,"timeframe":tf,"exchange":exch,
        "time":datetime.now(timezone.utc).isoformat(),
        "overall_bias":bias,"bull_score":round(bull_score,1),"bear_score":round(bear_score,1),
        "indicators":{
            "rsi":rsi,"stoch_rsi":stoch_rsi,"rsi_divergence":divergence,
            "bollinger":bb,"macd":macd,"vwap":vwap,
            "ema":emas,"adx":adx,"atr":atr,"candle_patterns":candles
        },
        "structure":{"sr_levels":sr,"breakout":bo},
        "manipulation":{"wick_traps":wick_trap,"hunt_targets":hunt_targets},
        "warnings":warns or ["✅ No warnings"],
        "price":{"close":round(df["close"].iloc[-1],6),"high":round(df["high"].iloc[-1],6),
                 "low":round(df["low"].iloc[-1],6),"volume":round(df["volume"].iloc[-1],2)}
    }


def multi_tf_analysis(symbol, exch="binance"):
    """Run analysis on 5m, 15m, 30m, 1h, 4h and aggregate MTF alignment."""
    print(f"🔀 Multi-TF Analysis: {symbol}...", file=sys.stderr)
    timeframes = ["5m", "15m", "30m", "1h", "4h"]
    results = {}
    tf_biases = {}

    for i, tf in enumerate(timeframes):
        if i > 0: time.sleep(0.3)  # Rate limit protection
        try:
            r = full_analysis(symbol, tf, exch)
            results[tf] = r
            # Determine TF bias
            if "🟢" in r.get("overall_bias", ""):
                tf_biases[tf] = "🟢"
            elif "🔴" in r.get("overall_bias", ""):
                tf_biases[tf] = "🔴"
            else:
                tf_biases[tf] = "🟡"
        except Exception as e:
            results[tf] = {"error": str(e)}
            tf_biases[tf] = "🟡"

    # MTF alignment score
    bull_tfs = sum(1 for v in tf_biases.values() if v == "🟢")
    bear_tfs = sum(1 for v in tf_biases.values() if v == "🔴")

    if bull_tfs >= 4: mtf_verdict = "🟢 STRONG BULLISH ALIGNMENT"
    elif bull_tfs >= 3: mtf_verdict = "🟢 BULLISH ALIGNMENT"
    elif bear_tfs >= 4: mtf_verdict = "🔴 STRONG BEARISH ALIGNMENT"
    elif bear_tfs >= 3: mtf_verdict = "🔴 BEARISH ALIGNMENT"
    else: mtf_verdict = "🟡 MIXED — NO CLEAR ALIGNMENT"

    return {
        "symbol": symbol,
        "mtf_verdict": mtf_verdict,
        "mtf_score": {"bullish_tfs": bull_tfs, "bearish_tfs": bear_tfs, "neutral_tfs": 5-bull_tfs-bear_tfs},
        "tf_biases": tf_biases,
        "detailed_results": results,
        "analysis_time": datetime.now(timezone.utc).isoformat()
    }


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    p = argparse.ArgumentParser(description="Breakout Detector v2")
    p.add_argument("--symbol", default="BTC/USDT")
    p.add_argument("--timeframe", default="15m")
    p.add_argument("--exchange", default="binance")
    p.add_argument("--multi-tf", action="store_true", help="Run multi-timeframe analysis")
    p.add_argument("--test", action="store_true")
    a = p.parse_args()
    try:
        if a.multi_tf:
            r = multi_tf_analysis(a.symbol, a.exchange)
        else:
            r = full_analysis(a.symbol, a.timeframe, a.exchange)
        print(json.dumps(r, indent=2, default=str))
    except Exception as e:
        print(f"❌ {e}", file=sys.stderr); sys.exit(1)

if __name__ == "__main__": main()
