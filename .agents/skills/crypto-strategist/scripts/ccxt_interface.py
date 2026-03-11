#!/usr/bin/env python3
"""
CCXT Interface — Market Data Fetcher
Fetches OHLCV, ticker, orderbook, and top movers from crypto exchanges.
Supports: Binance, Bybit, OKX (public endpoints, no API key needed for read-only)
"""

import argparse
import json
import os
import sys
import time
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
        "rateLimit": 250,  # add breathing room
        "options": {"defaultType": "swap" if futures else "spot"},
    })
    return exchange

def fetch_with_retry(fetch_func, max_retries=3, backoff_factor=1.5):
    """Generic retry wrapper for CCXT API calls."""
    for attempt in range(max_retries):
        try:
            return fetch_func()
        except ccxt.RateLimitExceeded as e:
            wait_time = backoff_factor ** attempt
            print(f"⚠️ Rate limit exceeded. Retrying in {wait_time:.1f}s... ({attempt + 1}/{max_retries})", file=sys.stderr)
            time.sleep(wait_time)
        except ccxt.RequestTimeout as e:
            wait_time = backoff_factor ** attempt
            print(f"⏳ Request timeout. Retrying in {wait_time:.1f}s... ({attempt + 1}/{max_retries})", file=sys.stderr)
            time.sleep(wait_time)
        except ccxt.NetworkError as e:
            wait_time = backoff_factor ** attempt
            print(f"🔌 Network error. Retrying in {wait_time:.1f}s... ({attempt + 1}/{max_retries})", file=sys.stderr)
            time.sleep(wait_time)
        except Exception as e:
            # For non-network errors, print and raise immediately
            print(f"❌ API Error: {e}", file=sys.stderr)
            raise e
    
    print(f"❌ Failed after {max_retries} retries.", file=sys.stderr)
    raise ccxt.NetworkError(f"Failed to fetch data after {max_retries} attempts")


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

    ohlcv = fetch_with_retry(lambda: exchange.fetch_ohlcv(futures_symbol, timeframe, limit=limit))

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

    ticker = fetch_with_retry(lambda: exchange.fetch_ticker(futures_symbol))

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

    orderbook = fetch_with_retry(lambda: exchange.fetch_order_book(futures_symbol, limit=depth))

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

    tickers = fetch_with_retry(lambda: exchange.fetch_tickers())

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
        funding = fetch_with_retry(lambda: exchange.fetch_funding_rate(futures_symbol))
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


def fetch_open_interest(symbol: str, exchange_name: str = "binance", period: str = "5m"):
    """
    Fetch Open Interest with Multi-Window Delta Analysis.

    Fetches 13 periods of 5m OI data and computes:
      - delta_5m  : last 1 period  → immediate pressure
      - delta_15m : last 3 periods → entry-timing window
      - delta_1h  : last 12 periods → trend confirmation

    OI Narrative Matrix:
      OI ↑ + Price ↑ = Long Buildup      (Bullish confirmed)
      OI ↑ + Price ↓ = Short Buildup     (Bearish confirmed)
      OI ↓ + Price ↑ = Short Squeeze     (Reversal signal)
      OI ↓ + Price ↓ = Long Liquidation  (Danger zone)

    Acceleration: delta_5m > delta_1h → momentum building NOW.
    """
    cache_dir = os.path.join(os.path.dirname(__file__), ".oi_cache")
    os.makedirs(cache_dir, exist_ok=True)

    pair = symbol.replace("/", "").upper()
    if not pair.endswith("USDT"):
        pair += "USDT"

    cache_file = os.path.join(cache_dir, f"{pair}_oi.json")
    FETCH_PERIOD = "5m"   # always fetch at 5m granularity for max resolution
    FETCH_LIMIT  = 13     # 13×5m = 65 min → covers 5m, 15m, and ~1h windows

    try:
        url = "https://fapi.binance.com/futures/data/openInterestHist"
        params = {"symbol": pair, "period": FETCH_PERIOD, "limit": FETCH_LIMIT}
        resp = requests.get(url, params=params, timeout=5)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        return {"symbol": symbol, "error": str(e)}

    if not data or len(data) < 2:
        return {"symbol": symbol, "error": "Insufficient OI history"}

    # ── Persist raw snapshots to local cache ──────────────────────────────────
    try:
        # Merge with existing cache to build longer history over time
        existing = []
        if os.path.exists(cache_file):
            with open(cache_file, "r") as f:
                existing = json.load(f)

        # Add new entries (deduplicate by timestamp)
        existing_ts = {e["timestamp"] for e in existing}
        for entry in data:
            if entry["timestamp"] not in existing_ts:
                existing.append(entry)

        # Keep last 72 entries (72×5m = 6h of history)
        existing = sorted(existing, key=lambda x: x["timestamp"])[-72:]
        with open(cache_file, "w") as f:
            json.dump(existing, f)
        history = existing
    except Exception:
        history = data  # fallback: use fetched data only

    def _delta(history, n_periods):
        """Return OI delta % over the last n_periods of 5m data."""
        if len(history) < n_periods + 1:
            return None
        old = float(history[-(n_periods + 1)]["sumOpenInterest"])
        new = float(history[-1]["sumOpenInterest"])
        return round(((new - old) / old) * 100, 2) if old > 0 else 0.0

    # Multi-window deltas
    delta_5m  = _delta(history, 1)   # last 5 minutes
    delta_15m = _delta(history, 3)   # last 15 minutes
    delta_1h  = _delta(history, 12)  # last ~60 minutes

    new_oi       = float(history[-1]["sumOpenInterest"])
    new_oi_value = float(history[-1]["sumOpenInterestValue"])

    # ── Acceleration detection ────────────────────────────────────────────────
    acceleration = None
    if delta_5m is not None and delta_1h is not None:
        if abs(delta_5m) > abs(delta_1h) * 1.5:
            acceleration = "ACCELERATING"   # short-term OI moving faster than 1h trend
        elif abs(delta_5m) < abs(delta_1h) * 0.4:
            acceleration = "DECELERATING"   # OI momentum fading
        else:
            acceleration = "STEADY"

    # ── Alert flag ────────────────────────────────────────────────────────────
    alert = None
    if delta_15m is not None and abs(delta_15m) >= 3.0:
        direction = "SURGING" if delta_15m > 0 else "COLLAPSING"
        alert = f"⚠️ OI {direction} ({delta_15m:+.1f}% in 15m) — high conviction move incoming"

    return {
        "symbol": symbol,
        "open_interest": new_oi,
        "open_interest_usd": new_oi_value,
        # Legacy key kept for backward compatibility with signal_engine
        "oi_delta_pct": delta_15m if delta_15m is not None else 0.0,
        # Multi-window deltas
        "delta_5m":  delta_5m,
        "delta_15m": delta_15m,
        "delta_1h":  delta_1h,
        "acceleration": acceleration,
        "alert": alert,
        "timestamp": history[-1]["timestamp"],
        "period": FETCH_PERIOD,
        "history_depth": len(history),
    }

# ── Historical Futures Data (For Backtesting) ───────────────────────────────

def fetch_historical_oi(symbol: str, period: str = "15m", limit: int = 500) -> list:
    """
    Fetch historical Open Interest. 
    Returns: list of dicts with 'timestamp_ms', 'oi', 'oi_usd'.
    """
    pair = symbol.replace("/", "").upper()
    if not pair.endswith("USDT"): pair += "USDT"
    
    url = "https://fapi.binance.com/futures/data/openInterestHist"
    params = {"symbol": pair, "period": period, "limit": limit}
    
    resp = requests.get(url, params=params, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    
    return [
        {
            "timestamp_ms": int(d["timestamp"]),
            "oi": float(d["sumOpenInterest"]),
            "oi_usd": float(d["sumOpenInterestValue"]),
        }
        for d in data
    ]

def fetch_historical_funding(symbol: str, limit: int = 1000) -> list:
    """
    Fetch historical funding rate. 
    Returns: list of dicts with 'timestamp_ms', 'rate', 'rate_pct', 'mark_price'.
    """
    pair = symbol.replace("/", "").upper()
    if not pair.endswith("USDT"): pair += "USDT"
    
    url = "https://fapi.binance.com/fapi/v1/fundingRate"
    params = {"symbol": pair, "limit": limit}
    
    resp = requests.get(url, params=params, timeout=10)
    resp.raise_for_status()
    data = resp.json()
    
    return [
        {
            "timestamp_ms": int(d["fundingTime"]),
            "rate": float(d["fundingRate"]),
            "rate_pct": round(float(d["fundingRate"]) * 100, 4),
            "mark_price": float(d.get("markPrice", 0)),
        }
        for d in data
    ]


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
        
        # Add manual retry for requests.get
        max_retries = 3
        backoff_factor = 1.5
        for attempt in range(max_retries):
            try:
                resp = requests.get(url, params=params, timeout=10)
                resp.raise_for_status()
                break
            except requests.exceptions.RequestException as e:
                if attempt == max_retries - 1:
                    raise e
                wait_time = backoff_factor ** attempt
                print(f"⚠️ LS Ratio fetch failed. Retrying in {wait_time:.1f}s... ({attempt + 1}/{max_retries})", file=sys.stderr)
                time.sleep(wait_time)
                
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


def fetch_btc_dominance():
    """
    Fetch BTC Dominance and Market Cap from CoinGecko API.
    Uses a 5-minute cache to prevent rate-limiting during multiple calls.
    """
    cache_file = os.path.join(os.path.dirname(__file__), "btc_dom_cache.json")
    
    # Check cache first (5 minutes expiration)
    try:
        if os.path.exists(cache_file):
            with open(cache_file, 'r') as f:
                cached_data = json.load(f)
                cache_time = datetime.fromisoformat(cached_data["timestamp"])
                if (datetime.now(timezone.utc) - cache_time).total_seconds() < 300:
                    return cached_data
    except Exception:
        pass

    try:
        url = "https://api.coingecko.com/api/v3/global"
        headers = {
            "accept": "application/json",
            "x-cg-demo-api-key": "CG-T4qy5Tsvc3yL8G9nhQeqcNM6"
        }
        
        # Add basic retry mechanism for external API
        max_retries = 3
        backoff_factor = 1.5
        for attempt in range(max_retries):
            try:
                resp = requests.get(url, headers=headers, timeout=10)
                resp.raise_for_status()
                break
            except requests.exceptions.RequestException as e:
                if attempt == max_retries - 1:
                    raise e
                wait_time = backoff_factor ** attempt
                print(f"⚠️ BTC Dominance fetch failed. Retrying in {wait_time:.1f}s... ({attempt + 1}/{max_retries})", file=sys.stderr)
                time.sleep(wait_time)
                
        data = resp.json()
        
        if "data" not in data or "market_cap_percentage" not in data["data"]:
            return {"error": "Invalid response format from CoinGecko"}
            
        btc_d = float(data["data"]["market_cap_percentage"].get("btc", 0))
        eth_d = float(data["data"]["market_cap_percentage"].get("eth", 0))
        
        
        result = {
            "btc_dominance_pct": round(btc_d, 2),
            "eth_dominance_pct": round(eth_d, 2),
            "total_market_cap": data["data"]["total_market_cap"].get("usd", 0),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        
        # Save cache
        try:
            with open(cache_file, 'w') as f:
                json.dump(result, f)
        except Exception:
            pass
            
        return result
    except Exception as e:
        return {"error": str(e)}


def fetch_top_sectors():
    """
    Fetch top narrative sectors from CoinGecko based on 24h market cap change.
    Uses a 1-hour cache to prevent rate limits.
    """
    cache_file = os.path.join(os.path.dirname(__file__), "sectors_cache.json")
    
    try:
        if os.path.exists(cache_file):
            with open(cache_file, 'r') as f:
                cached_data = json.load(f)
                cache_time = datetime.fromisoformat(cached_data["timestamp"])
                if (datetime.now(timezone.utc) - cache_time).total_seconds() < 3600:
                    return cached_data
    except Exception:
        pass

    try:
        url = "https://api.coingecko.com/api/v3/coins/categories"
        headers = {
            "accept": "application/json",
            "x-cg-demo-api-key": "CG-T4qy5Tsvc3yL8G9nhQeqcNM6"
        }
        
        max_retries = 3
        backoff_factor = 1.5
        for attempt in range(max_retries):
            try:
                resp = requests.get(url, headers=headers, timeout=10)
                resp.raise_for_status()
                break
            except requests.exceptions.RequestException as e:
                if attempt == max_retries - 1:
                    raise e
                time.sleep(backoff_factor ** attempt)
                
        data = resp.json()
        
        # Filter and sort by market cap change 24h
        valid_sectors = [s for s in data if s.get("market_cap_change_24h") is not None and s.get("volume_24h") is not None]
        # Only consider sectors with decent volume to avoid micro-cap noise
        valid_sectors = [s for s in valid_sectors if s["volume_24h"] > 50_000_000]
        
        sorted_sectors = sorted(valid_sectors, key=lambda x: x["market_cap_change_24h"], reverse=True)
        top_3 = sorted_sectors[:3]
        
        result = {
            "top_sectors": [
                {
                    "name": s["name"],
                    "market_cap_change_24h_pct": round(s["market_cap_change_24h"], 2),
                    "volume_24h_usd": s["volume_24h"],
                    "top_3_coins": s.get("top_3_coins", [])
                }
                for s in top_3
            ],
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
        
        try:
            with open(cache_file, 'w') as f:
                json.dump(result, f)
        except Exception:
            pass
            
        return result
    except Exception as e:
        return {"error": str(e)}

# ── CLI Interface ─────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="CCXT Market Data Interface")
    parser.add_argument("--action", choices=["ohlcv", "ticker", "orderbook", "scan", "funding", "oi", "lsratio", "btcdom", "sectors", "test"],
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
        elif args.action == "btcdom":
            result = fetch_btc_dominance()
        elif args.action == "sectors":
            result = fetch_top_sectors()

        print(json.dumps(result, indent=2, default=str))

    except Exception as e:
        print(f"❌ Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
