---
description: Scan crypto futures market for volatile trading opportunities
---
# Market Scan Workflow
// turbo-all

1. Scan for high-volatility coins on Binance Futures:
```bash
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/market_scanner.py --exchange binance --min-volume 5000000 --min-change 3 --top 15
```

2. (Optional) Scan specific watchlist only:
```bash
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/market_scanner.py --exchange binance --watchlist BARD MANTRA SIGN SUI OM
```

3. (Optional) Include ATR for deeper volatility data:
```bash
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/market_scanner.py --exchange binance --with-atr --top 10
```

After scan, use `/analyze-coin` for deep-dive or `/generate-signal` for actionable signal.
