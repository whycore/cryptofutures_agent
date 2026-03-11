#!/usr/bin/env python3
"""
Market Scanner — Volatility & Opportunity Finder
Scans futures markets for high-volatility coins with trading potential.
Uses CCXT for data fetching and applies multiple filters.
"""

import argparse
import json
import sys
from datetime import datetime, timezone

try:
    import ccxt
    import numpy as np
    from ccxt_interface import fetch_top_sectors
except ImportError:
    print("❌ Missing dependencies. Run: pip install ccxt numpy")
    sys.exit(1)


def get_exchange(name: str = "binance"):
    """Create futures exchange instance."""
    exchanges = {
        "binance": ccxt.binance,
        "bybit": ccxt.bybit,
        "okx": ccxt.okx,
    }
    if name not in exchanges:
        raise ValueError(f"Unsupported exchange: {name}")

    return exchanges[name]({
        "enableRateLimit": True,
        "options": {"defaultType": "swap"},
    })


def calculate_atr(ohlcv, period: int = 14):
    """Calculate Average True Range from OHLCV data."""
    if len(ohlcv) < period + 1:
        return 0

    true_ranges = []
    for i in range(1, len(ohlcv)):
        high = ohlcv[i][2]
        low = ohlcv[i][3]
        prev_close = ohlcv[i - 1][4]
        tr = max(high - low, abs(high - prev_close), abs(low - prev_close))
        true_ranges.append(tr)

    if not true_ranges:
        return 0

    # Simple ATR (SMA of TR)
    atr = np.mean(true_ranges[-period:])
    return atr


def calculate_volatility_score(ticker, ohlcv=None):
    """
    Calculate a volatility score (0-100) based on:
    - 24h price range relative to current price
    - Volume intensity
    - ATR if OHLCV data available
    """
    last = ticker.get("last") or 0
    high = ticker.get("high") or 0
    low = ticker.get("low") or 0

    if last <= 0 or high <= 0 or low <= 0:
        return 0

    # Price range score (0-40)
    price_range_pct = ((high - low) / last) * 100
    range_score = min(price_range_pct * 4, 40)

    # Absolute change score (0-30)
    change_pct = abs(ticker.get("percentage") or 0)
    change_score = min(change_pct * 3, 30)

    # Volume score (0-30) - based on quote volume
    quote_vol = ticker.get("quoteVolume") or 0
    if quote_vol > 100_000_000:
        vol_score = 30
    elif quote_vol > 50_000_000:
        vol_score = 25
    elif quote_vol > 20_000_000:
        vol_score = 20
    elif quote_vol > 10_000_000:
        vol_score = 15
    elif quote_vol > 5_000_000:
        vol_score = 10
    else:
        vol_score = 5

    return round(range_score + change_score + vol_score, 1)


def scan_market(
    exchange_name: str = "binance",
    min_volume: float = 5_000_000,
    min_change: float = 2.0,
    watchlist: list = None,
    top_n: int = 20,
    fetch_ohlcv: bool = False,
):
    """
    Full market scan for volatile futures pairs.

    Args:
        exchange_name: Exchange to scan
        min_volume: Minimum 24h quote volume (USD)
        min_change: Minimum absolute 24h % change
        watchlist: Optional list of symbols to focus on (e.g., ['BARD', 'MANTRA'])
        top_n: Number of top results to return
        fetch_ohlcv: Whether to also fetch OHLCV for ATR (slower but more data)

    Returns:
        Dict with scan results, ranked by volatility score
    """
    exchange = get_exchange(exchange_name)
    exchange.load_markets()

    print(f"🔍 Scanning {exchange_name} futures market...", file=sys.stderr)

    tickers = exchange.fetch_tickers()

    candidates = []

    for sym, ticker in tickers.items():
        # Filter: only USDT pairs
        if "/USDT" not in sym:
            continue

        # Filter: only active markets (ignore delisted/settled)
        try:
            market = exchange.market(sym)
            if not market.get("active", True):
                continue
        except Exception:
            pass

        # Clean symbol name
        base = sym.split("/")[0].replace(":USDT", "")

        # Watchlist filter
        if watchlist and base not in watchlist:
            continue

        # Volume filter
        quote_vol = ticker.get("quoteVolume") or 0
        if quote_vol < min_volume and not watchlist:
            continue

        # Change filter
        pct_change = ticker.get("percentage")
        if pct_change is None:
            continue
        if abs(pct_change) < min_change and not watchlist:
            continue

        # Calculate volatility score
        vol_score = calculate_volatility_score(ticker)

        # Fetch ATR if requested
        atr = None
        atr_pct = None
        if fetch_ohlcv:
            try:
                futures_sym = f"{sym}:USDT" if exchange_name == "binance" and ":USDT" not in sym else sym
                ohlcv_data = exchange.fetch_ohlcv(futures_sym, "15m", limit=50)
                atr = calculate_atr(ohlcv_data)
                if atr and ticker.get("last"):
                    atr_pct = round((atr / ticker["last"]) * 100, 3)
            except Exception:
                pass

        last_price = ticker.get("last") or 0
        high_24h = ticker.get("high") or 0
        low_24h = ticker.get("low") or 0

        # 5% Target Feasibility Check
        feasibility = "🔴 POOR"
        feasibility_reasons = []
        range_pct = round(((high_24h - low_24h) / last_price * 100), 2) if last_price > 0 else 0
        
        if atr_pct is not None:
            if atr_pct >= 1.5:
                feasibility = "🟢 EXCELLENT"
                feasibility_reasons.append(f"High 15m ATR ({atr_pct}%)")
            elif atr_pct >= 0.5:
                feasibility = "🟡 FAIR"
                feasibility_reasons.append(f"Moderate 15m ATR ({atr_pct}%)")
            else:
                feasibility_reasons.append(f"Low 15m ATR ({atr_pct}%)")
        
        if range_pct >= 15:
            if feasibility == "🔴 POOR": feasibility = "🟡 FAIR"
            elif feasibility == "🟡 FAIR": feasibility = "🟢 EXCELLENT"
            feasibility_reasons.append(f"Wide 24h range ({range_pct}%)")
        elif range_pct < 5:
            feasibility = "🔴 POOR"
            feasibility_reasons.append(f"Tight 24h range ({range_pct}%), 5% target unrealistic today")
            
        candidate = {
            "symbol": f"{base}/USDT",
            "price": last_price,
            "change_24h_pct": round(pct_change, 2),
            "volume_24h_usd": round(quote_vol, 0),
            "high_24h": high_24h,
            "low_24h": low_24h,
            "range_pct": range_pct,
            "volatility_score": vol_score,
            "direction": "🟢 BULLISH" if pct_change > 0 else "🔴 BEARISH",
            "scalp_potential": "🎯 HIGH" if abs(pct_change) >= 5 else ("⚡ MEDIUM" if abs(pct_change) >= 3 else "🔵 LOW"),
            "target_5pct_feasibility": feasibility,
            "feasibility_reasons": ", ".join(feasibility_reasons) if feasibility_reasons else "N/A"
        }

        if atr is not None:
            candidate["atr_15m"] = round(atr, 6)
            candidate["atr_pct"] = atr_pct

        candidates.append(candidate)

    # Sort by volatility score
    candidates.sort(key=lambda x: x["volatility_score"], reverse=True)
    top_results = candidates[:top_n]

    # Separate into bullish/bearish
    bullish = [c for c in top_results if c["change_24h_pct"] > 0]
    bearish = [c for c in top_results if c["change_24h_pct"] < 0]

    return {
        "scan_metadata": {
            "exchange": exchange_name,
            "scan_time": datetime.now(timezone.utc).isoformat(),
            "total_pairs_scanned": len(tickers),
            "pairs_passing_filter": len(candidates),
            "filters": {
                "min_volume_usd": min_volume,
                "min_change_pct": min_change,
                "watchlist": watchlist,
            },
        },
        "top_opportunities": top_results,
        "bullish_movers": bullish[:10],
        "bearish_movers": bearish[:10],
        "summary": {
            "total_bullish": len([c for c in candidates if c["change_24h_pct"] > 0]),
            "total_bearish": len([c for c in candidates if c["change_24h_pct"] < 0]),
            "avg_change": round(np.mean([c["change_24h_pct"] for c in candidates]), 2) if candidates else 0,
            "market_bias": "BULLISH" if len([c for c in candidates if c["change_24h_pct"] > 0]) > len(candidates) / 2 else "BEARISH",
        },
        "hot_sectors_narrative": fetch_top_sectors().get("top_sectors", [])
    }


# ── CLI Interface ─────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Crypto Market Scanner")
    parser.add_argument("--exchange", default="binance", help="Exchange to scan (default: binance)")
    parser.add_argument("--min-volume", type=float, default=5_000_000, help="Min 24h volume USD (default: 5M)")
    parser.add_argument("--min-change", type=float, default=2.0, help="Min absolute 24h change %% (default: 2)")
    parser.add_argument("--watchlist", nargs="*", help="Focus on specific coins (e.g., BARD MANTRA SIGN)")
    parser.add_argument("--top", type=int, default=20, help="Top N results (default: 20)")
    parser.add_argument("--with-atr", action="store_true", help="Include ATR calculation (slower)")
    parser.add_argument("--test", action="store_true", help="Run test scan")

    args = parser.parse_args()

    try:
        if args.test:
            print("🔍 Running test scan (top 5, min volume 50M)...")
            result = scan_market(args.exchange, min_volume=50_000_000, min_change=1.0, top_n=5, fetch_ohlcv=True)
            print(json.dumps(result, indent=2, default=str))
            print(f"\n✅ Test scan complete — {result['scan_metadata']['pairs_passing_filter']} pairs found")
            return

        result = scan_market(
            exchange_name=args.exchange,
            min_volume=args.min_volume,
            min_change=args.min_change,
            watchlist=args.watchlist,
            top_n=args.top,
            fetch_ohlcv=True,  # ALWAYS fetch OHLCV to calculate ATR for 5% feasibility
        )

        print(json.dumps(result, indent=2, default=str))

    except Exception as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
