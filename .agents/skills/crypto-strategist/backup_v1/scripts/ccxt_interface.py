#!/usr/bin/env python3
"""
CCXT Interface — Market Data Fetcher
Fetches OHLCV, ticker, orderbook, and top movers from crypto exchanges.
Supports: Binance, Bybit, OKX (public endpoints, no API key needed for read-only)
"""

import argparse
import json
import sys
import requests
from datetime import datetime, timezone

try:
    import ccxt
except ImportError:
    print("❌ CCXT not installed. Run: pip install ccxt")
    sys.exit(1)

# ── Exchange Factory ──────────────────────────────────────────────────────────

SUPPORTED_EXCHANGES = {
    "binance": ccxt.binance,
    "bybit": ccxt.bybit,
    "okx": ccxt.okx,
}


def get_exchange(name: str = "binance", futures: bool = True):
    """Create exchange instance with rate limiting enabled."""
    if name not in SUPPORTED_EXCHANGES:
        raise ValueError(f"Exchange '{name}' not supported. Use: {list(SUPPORTED_EXCHANGES.keys())}")

    exchange = SUPPORTED_EXCHANGES[name]({
        "enableRateLimit": True,
        "options": {"defaultType": "swap" if futures else "spot"},
    })
    return exchange


# ── Data Fetchers ─────────────────────────────────────────────────────────────

def fetch_ohlcv(symbol: str, timeframe: str = "15m", limit: int = 100, exchange_name: str = "binance"):
    """
    Fetch OHLCV candle data.

    Args:
        symbol: Trading pair (e.g., 'BTC/USDT')
        timeframe: Candle timeframe ('1m', '5m', '15m', '30m', '1h', '4h', '1d')
        limit: Number of candles to fetch (max 500)
        exchange_name: Exchange to fetch from

    Returns:
        List of [timestamp, open, high, low, close, volume] arrays
    """
    exchange = get_exchange(exchange_name)
    exchange.load_markets()

    # Normalize symbol for futures
    futures_symbol = symbol
    if exchange_name == "binance" and not symbol.endswith(":USDT"):
        futures_symbol = f"{symbol}:USDT"

    ohlcv = exchange.fetch_ohlcv(futures_symbol, timeframe, limit=limit)

    # Format output
    result = []
    for candle in ohlcv:
        result.append({
            "timestamp": datetime.fromtimestamp(candle[0] / 1000, tz=timezone.utc).isoformat(),
            "open": candle[1],
            "high": candle[2],
            "low": candle[3],
            "close": candle[4],
            "volume": candle[5],
        })

    return result


def fetch_ticker(symbol: str, exchange_name: str = "binance"):
    """
    Fetch real-time ticker data.

    Returns:
        Dict with last price, 24h change, volume, bid/ask, etc.
    """
    exchange = get_exchange(exchange_name)
    exchange.load_markets()

    futures_symbol = symbol
    if exchange_name == "binance" and not symbol.endswith(":USDT"):
        futures_symbol = f"{symbol}:USDT"

    ticker = exchange.fetch_ticker(futures_symbol)

    return {
        "symbol": symbol,
        "last": ticker.get("last"),
        "bid": ticker.get("bid"),
        "ask": ticker.get("ask"),
        "high_24h": ticker.get("high"),
        "low_24h": ticker.get("low"),
        "volume_24h": ticker.get("baseVolume"),
        "quote_volume_24h": ticker.get("quoteVolume"),
        "change_24h_pct": ticker.get("percentage"),
        "vwap": ticker.get("vwap"),
        "timestamp": ticker.get("datetime"),
    }


def fetch_orderbook(symbol: str, depth: int = 20, exchange_name: str = "binance"):
    """
    Fetch order book depth.

    Returns:
        Dict with bids, asks, spread, and imbalance ratio
    """
    exchange = get_exchange(exchange_name)
    exchange.load_markets()

    futures_symbol = symbol
    if exchange_name == "binance" and not symbol.endswith(":USDT"):
        futures_symbol = f"{symbol}:USDT"

    orderbook = exchange.fetch_order_book(futures_symbol, limit=depth)

    bids = orderbook.get("bids", [])
    asks = orderbook.get("asks", [])

    total_bid_volume = sum(b[1] for b in bids) if bids else 0
    total_ask_volume = sum(a[1] for a in asks) if asks else 0

    best_bid = bids[0][0] if bids else 0
    best_ask = asks[0][0] if asks else 0
    spread = best_ask - best_bid if best_bid and best_ask else 0
    spread_pct = (spread / best_bid * 100) if best_bid else 0

    imbalance = (total_bid_volume / (total_bid_volume + total_ask_volume) * 100) if (total_bid_volume + total_ask_volume) > 0 else 50

    return {
        "symbol": symbol,
        "best_bid": best_bid,
        "best_ask": best_ask,
        "spread": round(spread, 8),
        "spread_pct": round(spread_pct, 4),
        "total_bid_volume": round(total_bid_volume, 4),
        "total_ask_volume": round(total_ask_volume, 4),
        "bid_ask_imbalance": round(imbalance, 2),
        "bias": "BUY PRESSURE" if imbalance > 55 else ("SELL PRESSURE" if imbalance < 45 else "NEUTRAL"),
        "top_bids": bids[:5],
        "top_asks": asks[:5],
    }


def scan_top_movers(exchange_name: str = "binance", limit: int = 20, min_volume: float = 5_000_000):
    """
    Scan for top gaining/losing futures pairs.

    Args:
        exchange_name: Exchange to scan
        limit: Number of results per category
        min_volume: Minimum 24h quote volume filter (USD)

    Returns:
        Dict with top_gainers and top_losers lists
    """
    exchange = get_exchange(exchange_name)
    exchange.load_markets()

    tickers = exchange.fetch_tickers()

    # Filter USDT perpetual futures with sufficient volume
    filtered = []
    for sym, ticker in tickers.items():
        if "/USDT" not in sym:
            continue
        quote_vol = ticker.get("quoteVolume") or 0
        pct_change = ticker.get("percentage")
        if quote_vol >= min_volume and pct_change is not None:
            filtered.append({
                "symbol": sym.replace(":USDT", ""),
                "price": ticker.get("last"),
                "change_24h_pct": round(pct_change, 2),
                "volume_24h_usd": round(quote_vol, 0),
                "high_24h": ticker.get("high"),
                "low_24h": ticker.get("low"),
            })

    # Sort by change
    gainers = sorted(filtered, key=lambda x: x["change_24h_pct"], reverse=True)[:limit]
    losers = sorted(filtered, key=lambda x: x["change_24h_pct"])[:limit]

    return {
        "exchange": exchange_name,
        "scan_time": datetime.now(timezone.utc).isoformat(),
        "total_pairs_scanned": len(filtered),
        "min_volume_filter": min_volume,
        "top_gainers": gainers,
        "top_losers": losers,
    }


def fetch_funding_rate(symbol: str, exchange_name: str = "binance"):
    """
    Fetch current funding rate for a futures pair.

    Returns:
        Dict with funding rate and next funding time
    """
    exchange = get_exchange(exchange_name)
    exchange.load_markets()

    futures_symbol = symbol
    if exchange_name == "binance" and not symbol.endswith(":USDT"):
        futures_symbol = f"{symbol}:USDT"

    try:
        funding = exchange.fetch_funding_rate(futures_symbol)
        rate = funding.get("fundingRate") or 0
        rate_pct = round(rate * 100, 4)

        if abs(rate_pct) > 0.1:
            warning = f"⚠️ EXTREME FUNDING ({rate_pct}%) — Contrarian bias"
        else:
            warning = None

        return {
            "symbol": symbol,
            "funding_rate": rate,
            "funding_rate_pct": rate_pct,
            "next_funding_time": funding.get("fundingDatetime"),
            "mark_price": funding.get("markPrice"),
            "index_price": funding.get("indexPrice"),
            "bias": "SHORTS PAY (Bullish sentiment)" if rate > 0 else "LONGS PAY (Bearish sentiment)",
            "warning": warning,
        }
    except Exception as e:
        return {"symbol": symbol, "error": str(e)}


def fetch_open_interest(symbol: str, exchange_name: str = "binance"):
    """
    Fetch Open Interest data.
    OI rising + price rising = strong trend (new money entering)
    OI rising + price falling = short buildup (bearish)
    OI falling + price rising = short squeeze
    OI falling + price falling = long liquidation
    """
    exchange = get_exchange(exchange_name)
    exchange.load_markets()

    futures_symbol = symbol
    if exchange_name == "binance" and not symbol.endswith(":USDT"):
        futures_symbol = f"{symbol}:USDT"

    try:
        oi = exchange.fetch_open_interest(futures_symbol)
        oi_value = oi.get("openInterestAmount") or oi.get("openInterest") or 0
        oi_value_usd = oi.get("openInterestValue") or 0

        return {
            "symbol": symbol,
            "open_interest": oi_value,
            "open_interest_usd": oi_value_usd,
            "timestamp": oi.get("datetime"),
            "note": "Cross-reference with price direction: OI↑+Price↑=Strong Trend, OI↑+Price↓=Short Buildup"
        }
    except Exception as e:
        return {"symbol": symbol, "error": str(e)}


def fetch_long_short_ratio(symbol: str, period: str = "5m"):
    """
    Fetch Long/Short account ratio from Binance Futures.
    Uses Binance public API directly (not in ccxt).

    Args:
        symbol: e.g. 'BTC/USDT'
        period: '5m', '15m', '30m', '1h', '2h', '4h', '6h', '12h', '1d'
    """
    try:
        pair = symbol.replace("/", "").upper()
        url = f"https://fapi.binance.com/futures/data/globalLongShortAccountRatio"
        params = {"symbol": pair, "period": period, "limit": 5}
        resp = requests.get(url, params=params, timeout=10)
        data = resp.json()

        if not data or isinstance(data, dict):
            return {"symbol": symbol, "error": "No data available"}

        latest = data[0]
        ratio = float(latest.get("longShortRatio", 1))
        long_pct = float(latest.get("longAccount", 0.5)) * 100
        short_pct = float(latest.get("shortAccount", 0.5)) * 100

        if ratio > 1.5:
            crowd = "🟢 CROWD LONG — Majority bullish"
            contrarian = "⚠️ Contrarian: Consider short if at resistance"
        elif ratio < 0.67:
            crowd = "🔴 CROWD SHORT — Majority bearish"
            contrarian = "⚠️ Contrarian: Consider long if at support"
        else:
            crowd = "🟡 BALANCED — No extreme positioning"
            contrarian = None

        return {
            "symbol": symbol,
            "period": period,
            "long_short_ratio": round(ratio, 4),
            "long_pct": round(long_pct, 2),
            "short_pct": round(short_pct, 2),
            "crowd_bias": crowd,
            "contrarian_note": contrarian,
            "timestamp": latest.get("timestamp"),
        }
    except Exception as e:
        return {"symbol": symbol, "error": str(e)}


# ── CLI Interface ─────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="CCXT Market Data Interface")
    parser.add_argument("--action", choices=["ohlcv", "ticker", "orderbook", "scan", "funding", "oi", "lsratio", "test"],
                        required=True, help="Action to perform")
    parser.add_argument("--symbol", default="BTC/USDT", help="Trading pair (default: BTC/USDT)")
    parser.add_argument("--timeframe", default="15m", help="OHLCV timeframe (default: 15m)")
    parser.add_argument("--limit", type=int, default=100, help="Number of results (default: 100)")
    parser.add_argument("--exchange", default="binance", help="Exchange (default: binance)")
    parser.add_argument("--min-volume", type=float, default=5_000_000, help="Min 24h volume for scan (default: 5M)")
    parser.add_argument("--depth", type=int, default=20, help="Orderbook depth (default: 20)")
    parser.add_argument("--period", default="5m", help="L/S ratio period (default: 5m)")

    args = parser.parse_args()

    try:
        if args.action == "test":
            print("🔍 Testing CCXT connection...")
            exchange = get_exchange(args.exchange)
            exchange.load_markets()
            pairs = [s for s in exchange.symbols if "/USDT" in s]
            print(f"✅ Connected to {args.exchange}")
            print(f"📊 {len(pairs)} USDT pairs available")
            print(f"🔹 Sample pairs: {pairs[:5]}")
            return

        elif args.action == "ohlcv":
            result = fetch_ohlcv(args.symbol, args.timeframe, args.limit, args.exchange)
        elif args.action == "ticker":
            result = fetch_ticker(args.symbol, args.exchange)
        elif args.action == "orderbook":
            result = fetch_orderbook(args.symbol, args.depth, args.exchange)
        elif args.action == "scan":
            result = scan_top_movers(args.exchange, args.limit, args.min_volume)
        elif args.action == "funding":
            result = fetch_funding_rate(args.symbol, args.exchange)
        elif args.action == "oi":
            result = fetch_open_interest(args.symbol, args.exchange)
        elif args.action == "lsratio":
            result = fetch_long_short_ratio(args.symbol, args.period)

        print(json.dumps(result, indent=2, default=str))

    except Exception as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
