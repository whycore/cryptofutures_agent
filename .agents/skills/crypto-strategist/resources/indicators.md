# Technical Indicators — Quick Reference

## RSI (Relative Strength Index)

| Zone               | Value | Interpretation                | Action                     |
| ------------------ | ----- | ----------------------------- | -------------------------- |
| Extreme Overbought | > 80  | Reversal likely, exhaustion   | ⛔ No Long, watch for Short |
| Overbought         | 70-80 | Strong trend, cooling off     | ⚠️ Caution on new longs     |
| Bullish Neutral    | 50-70 | Healthy uptrend               | ✅ Long bias                |
| Bearish Neutral    | 30-50 | Healthy downtrend             | ✅ Short bias               |
| Oversold           | 20-30 | Bouncing zone                 | ⚠️ Caution on new shorts    |
| Extreme Oversold   | < 20  | Reversal likely, capitulation | ⛔ No Short, watch for Long |

### RSI Divergence
- **Bullish Divergence**: Price makes lower low, RSI makes higher low → Reversal UP
- **Bearish Divergence**: Price makes higher high, RSI makes lower high → Reversal DOWN
- **Hidden Bullish**: Price makes higher low, RSI makes lower low → Continuation UP
- **Hidden Bearish**: Price makes lower high, RSI makes higher high → Continuation DOWN

---

## Bollinger Bands (20, 2)

### Squeeze Detection
```
Bandwidth = (Upper - Lower) / Middle
Squeeze = Bandwidth < 20-period average of Bandwidth × 0.75
```

| State               | Meaning                           | Action                   |
| ------------------- | --------------------------------- | ------------------------ |
| **Tight Squeeze**   | Low volatility, breakout imminent | 🎯 Prepare for entry      |
| **Expansion**       | High volatility, trend in motion  | ✅ Ride the trend         |
| **Walk Upper Band** | Strong uptrend                    | ✅ Long bias, trail stop  |
| **Walk Lower Band** | Strong downtrend                  | ✅ Short bias, trail stop |
| **Mean Reversion**  | Price returns to middle band      | 🔄 Scalp opportunity      |

---

## MACD (12, 26, 9)

| Signal                                        | Meaning             | Strength                    |
| --------------------------------------------- | ------------------- | --------------------------- |
| **Bullish Cross** (MACD crosses above Signal) | Buy signal          | ⭐ Strong if below zero line |
| **Bearish Cross** (MACD crosses below Signal) | Sell signal         | ⭐ Strong if above zero line |
| **Histogram Growing**                         | Momentum increasing | Trend continuation          |
| **Histogram Shrinking**                       | Momentum fading     | Possible reversal           |
| **Zero Line Cross**                           | Trend change        | ⭐⭐ Strong confirmation      |

---

## Volume Profile

| Level   | Name             | Significance                                       |
| ------- | ---------------- | -------------------------------------------------- |
| **POC** | Point of Control | Highest traded volume level — acts as magnet       |
| **VAH** | Value Area High  | Upper boundary of 70% volume area — resistance     |
| **VAL** | Value Area Low   | Lower boundary of 70% volume area — support        |
| **HVN** | High Volume Node | Heavy interest zone — strong S/R                   |
| **LVN** | Low Volume Node  | Low interest zone — price moves fast through these |

---

## Chart Patterns

### Continuation Patterns
| Pattern                  | Bias    | Confirmation                               |
| ------------------------ | ------- | ------------------------------------------ |
| **Bull Flag**            | Bullish | Break above flag resistance with volume    |
| **Bear Flag**            | Bearish | Break below flag support with volume       |
| **Symmetrical Triangle** | Either  | Break either direction with volume         |
| **Ascending Triangle**   | Bullish | Break above flat resistance                |
| **Bull Pennant**         | Bullish | Break above with decreasing volume → spike |

### Reversal Patterns
| Pattern              | Bias    | Confirmation                           |
| -------------------- | ------- | -------------------------------------- |
| **Head & Shoulders** | Bearish | Break below neckline                   |
| **Inverse H&S**      | Bullish | Break above neckline                   |
| **Double Top**       | Bearish | Break below support between tops       |
| **Double Bottom**    | Bullish | Break above resistance between bottoms |
| **Rising Wedge**     | Bearish | Break below lower trendline            |
| **Falling Wedge**    | Bullish | Break above upper trendline            |

---

## EMA Key Levels (Crypto Standard)

| EMA         | Usage                                |
| ----------- | ------------------------------------ |
| **EMA 9**   | Ultra-short scalping                 |
| **EMA 21**  | Short-term trend                     |
| **EMA 50**  | Medium trend (key level for 15m/30m) |
| **EMA 100** | Swing trend                          |
| **EMA 200** | Major trend (bull/bear divide)       |

### EMA Cross Signals
- **Golden Cross**: EMA 50 crosses above EMA 200 → Bullish
- **Death Cross**: EMA 50 crosses below EMA 200 → Bearish
- **Scalp Cross**: EMA 9 crosses EMA 21 → Short-term momentum shift
