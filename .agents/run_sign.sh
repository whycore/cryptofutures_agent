#!/bin/bash
echo "=== Ticker ==="
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/ccxt_interface.py --action ticker --symbol SIGN/USDT
echo "=== 15m Breakout ==="
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/breakout_detector.py --symbol SIGN/USDT --timeframe 15m
echo "=== Funding ==="
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/ccxt_interface.py --action funding --symbol SIGN/USDT
echo "=== Multi-TF ==="
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/breakout_detector.py --symbol SIGN/USDT --multi-tf
echo "=== L/S Ratio ==="
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/ccxt_interface.py --action lsratio --symbol SIGN/USDT
echo "=== Open Interest ==="
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/ccxt_interface.py --action oi --symbol SIGN/USDT
echo "=== Orderbook ==="
.venv/bin/python3 .agents/skills/crypto-strategist/scripts/ccxt_interface.py --action orderbook --symbol SIGN/USDT --depth 20
