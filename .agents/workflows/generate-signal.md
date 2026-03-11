---
description: Generate actionable trade signal with entry, SL, and TP levels
---
# Generate Signal Workflow
// turbo-all

1. Generate full signal (with multi-TF + futures data):
```bash
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/signal_engine.py --symbol [SYMBOL]/USDT --timeframe 15m
```

2. Fast signal (skip multi-TF, single timeframe only):
```bash
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/signal_engine.py --symbol [SYMBOL]/USDT --timeframe 15m --no-mtf
```

3. Signal with fundamental context:
```bash
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/signal_engine.py --symbol [SYMBOL]/USDT --catalyst "Mainnet launch" --narrative "AI"
```

4. JSON output for processing:
```bash
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/signal_engine.py --symbol [SYMBOL]/USDT --json
```

## Signal Interpretation
| Confidence | Action                       |
| ---------- | ---------------------------- |
| 8-10       | ✅ Execute full position size |
| 5-7        | ⚡ Execute 50% position size  |
| 3-4        | 👀 Watch only                 |
| 1-2        | ❌ SKIP                       |

## Full Pipeline
```bash
# 1. Scan
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/market_scanner.py --exchange binance --min-change 3 --top 10
# 2. Signal
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/signal_engine.py --symbol [TOP_PICK]/USDT --timeframe 15m
```
