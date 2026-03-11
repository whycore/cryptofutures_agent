---
description: Deep-dive technical & fundamental analysis on a specific crypto coin
---
# Analyze Coin Workflow

**DO NOT AUTO-RUN ALL COMMANDS**. Ask the user which mode they want, or infer from their prompt (e.g., "analyze quick", "full analysis").

## Mode 1: Quick (2 API Calls - 📉 Token Saver)
Use this for rapid screening.
1. Fetch ticker data:
```bash
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/ccxt_interface.py --action ticker --symbol [SYMBOL]/USDT
```
2. Single timeframe analysis (15m):
```bash
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/breakout_detector.py --symbol [SYMBOL]/USDT --timeframe 15m
```

## Mode 2: Standard (4 API Calls - ⚖️ Balanced)
Use this for regular analysis. Run Mode 1 commands PLUS:
3. Check funding rate:
```bash
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/ccxt_interface.py --action funding --symbol [SYMBOL]/USDT
```
4. Multi-timeframe analysis (5m/15m/30m/1h/4h):
```bash
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/breakout_detector.py --symbol [SYMBOL]/USDT --multi-tf
```

## Mode 3: Full (7+ API Calls - 🔬 Deep Dive)
Use this before confirming an entry. Run Mode 1 & 2 commands PLUS:
5. Check Long/Short ratio:
```bash
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/ccxt_interface.py --action lsratio --symbol [SYMBOL]/USDT
```
6. Check Open Interest:
```bash
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/ccxt_interface.py --action oi --symbol [SYMBOL]/USDT
```
7. Check orderbook depth:
```bash
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/ccxt_interface.py --action orderbook --symbol [SYMBOL]/USDT --depth 20
```

After analysis, use `/generate-signal` if the user wants an actionable entry plan.
