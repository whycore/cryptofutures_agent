# 🧠 Crypto-AI Strategist

![Master Skill v2](https://img.shields.io/badge/Version-v2.0-blue)
![Python](https://img.shields.io/badge/Python-3.11+-green)
![Exchange](https://img.shields.io/badge/Exchange-Binance%20Futures-yellow)

**Crypto-AI Strategist** adalah sistem *Elite Crypto Futures Trading Strategist* berbasis Python yang dirancang khusus untuk menganalisa pergerakan harga di Binance Futures (USDT-M Perpetual). Sistem ini menggabungkan integrasi data market *real-time* via CCXT dengan analisa teknikal *multi-timeframe*, serta *on-chain* data, untuk menemukan probabilitas pergerakan harga yang di sebut **"The 10/10 Rule"** (10% Target dari harga, 10x leverage = 100% ROI).

**Disclaimer Penting:**
> Sistem ini berfungsi sebagai *Research & Analysis Assistant* (Asisten Riset dan Analisa). Pengguna bertindak sebagai *Decision Maker* dan *Executor*. Sistem ini tidak melakukan auto-trade.

---

## 👤 Siapa "Komandan" (Target User)?

Sistem *Crypto-AI Strategist* ini didesain khusus untuk Anda (sebagai "Komandan"), yaitu:
- **Scalper & Intraday Trader Futures**: Anda yang mencari keuntungan harian atau volatilitas mendadak di pasar ber-leverage (khusus platform Binance Futures USDT-M).
- **Pengambil Keputusan Independen**: Anda tidak ingin *AI Blackbox* yang melalukan auto-trade (bot yang mengeksekusi uang Anda otomatis). Anda hanya butuh radar dan penasihat strategis (sniper spotter).
- **Disiplin terhadap Target & Cut-Loss**: Trader yang memahami bahwa probabilitas tidak selalu 100%, sehingga membutuhkan asisten yang objektif dan dingin (tanpa emosi) untuk menarik Anda dari kerugian via parameter proteksi seperti *Hard Stop Loss*.
- **Trader Semi-Fundamental**: Anda yang mengutamakan Technical Analysis tapi butuh sekilas data fundamental pendukung (seperti rilis token *unlock* atau narasi/tren makro yang diusung oleh koin).

---

## 🎯 Fitur Utama

1. **Market Scanner** (`market_scanner.py`): Scanner canggih untuk menganalisa peluang volatilitas, koin yang sedang breakout, dan penyedia sentimen secara cepat.
2. **Breakout & Tech-Analysis Engine** (`breakout_detector.py`): Penganalisa multi-timeframe (5m, 15m, 30m, 1h, 4h). Dilengkapi dengan RSI, StochRSI, MACD, Bollinger Bands, VWAP, EMA Stack, hingga ADX untuk deteksi tren yang kuat, likuidasi harga, maupun konfirmasi divergence.
3. **Signal Generator** (`signal_engine.py`): Menciptakan sinyal trading dengan sistem *Weighted Confidence Scoring* (Prioritas terhadap momentum indikator yang *Leading* mengungguli yang *Lagging*).
4. CCXT Interface (ccxt_interface.py): Sistem penarik data real-time orderbook, OHLCV, Funding Rate, Long/Short Ratio, Open Interest, yang digunakan oleh skrip lain.
5. Backtester (backtester.py): Menguji sinyal dan rule ke data historis.

---

## 📈 Indikator Utama Analisa Teknikal
Berikut adalah indikator dan sinyal teknikal yang digunakan oleh sistem `breakout_detector.py` dan `signal_engine.py` untuk membacakan arah *leading-vs-lagging* momentum:
- **RSI & StochRSI**: Deteksi pergerakan masuk zona (Oversold/Overbought). Sangat penting untuk melacak **RSI Divergence** sebagai sinyal pembalikan arah paling valid.
- **Bollinger Bands (BB)**: Pendeteksi tingkat *Volatility Squeeze* (Posisi Sideways) vs pelebaran pita.
- **MACD (Moving Average Convergence Divergence)**: Sebagai kompas tren pergeseran sinyal (*Cross Over / Under*).
- **EMA Stack (Exponential Moving Average)**: Formasi Moving Average dari rentang 9, 21, 50, 100, hingga 200 EMA (sebagai *historic lagging trend*).
- **VWAP (Volume Weighted Average Price)**: Khusus pergerakan intraday, membaca dominasi harga rata-rata berdasarkan total perpindahan volume (indikator perlindungan / magnet).
- **ADX (Average Directional Index)**: Digunakan murni sebagai indikator **Market Regime**:
  - `ADX > 20`: Market bergerak dalam tren jelas, algoritma diizinkan melakukan *breakout plays*.
  - `ADX < 20`: Market di kondisi rentan/Ranging/Sideways. Setup trading bisa diblok kecuali target konfirmasi *mean-reversion/scalp kecil*.
- **Candle Patterns**: Target penelusuran pola candle terpenting seperti *Engulfing*, *Doji*, *Hammer*, dan *Pin Bar*.

---

## 📋 Metrik & Spesifikasi Khusus Market Sentimen (Futures)
Karena sistem dirancang 100% untuk eksekusi di pasar *Binance Futures (USDT-M Perpetual)*, **Crypto-AI Strategist** mempertimbangkan kondisi fundamental dan pergerakan manipulasi *On-Chain* di balik layar:

1. **Volume Profile Analysis**: Validasi lonjakan volume (minimal `1.5x` spike) pada tiap *breakout candle*.
2. **Open Interest (OI)**: Mendeteksi apakah tekanan *trend* murni karena posisi yang baru terbangun (uang segar/baru masuk ke *market*) atau sebuah pancingan belaka (*liquidation trap*).
3. **Funding Rate**: Memonitor arah mayoritas pelaku pasar. Mendukung Setup Contrarian (*melawan arus pasar*) bila Rate positif ekstrim maupun sebaliknya, **dengan syarat adanya *Volume***.
4. **Long/Short Ratio**: Validasi *crowd positioning* pasar (Mencari jebakan di saat rasio terlalu berat (*L/S > 1.5 atau < 0.7*)).
5. **Liquidation Zones Detection (Smart Money Tracking)**: Peta pergerakan di mana target level psikologi *Stop Loss retail* berkumpul (Round Numbers dan formasi *Equal Low/High* yang menjadi sasaran empuk *Market Makers*).

---

## ⚙️ Persyaratan (Prerequisites)

1. Python 3.11 atau lebih baru
2. Library python (`ccxt`, `pandas`, `pandas_ta`, dll) yang bisa diinstall melalui virtual environment.
3. *Opsional:* API Key Binance (bisa dimasukkan sebagai variabel *environment*) jika Anda butuh *rate-limit* lebih lega untuk narik data historis dan orderbook privat. Sistem ini bisa berjalan murni secara *public API* (khusus market data).

## 🚀 Panduan Instalasi (Development Setup)

```bash
# Clone the repository
git clone https://github.com/username/trading-chart.git
cd trading-chart

# Setup Python Virtual Environment (Optional but recommended)
python3 -m venv .venv
source .venv/bin/activate

# Install requirements
# (Pastikan Anda telah memiliki requirements.txt - atau jika belum: `pip install ccxt pandas pandas_ta numpy requests`)
pip install -r requirements.txt
```

---

## 🎮 Tutorial Penggunaan

Kumpulan skrip utama berada di dalam folder `.agents/skills/crypto-strategist/scripts/`. Semua skrip bisa dijalankan dari direktori terluar.

### 1️⃣ Scan Peluang Market Terkini
Gunakan **Market Scanner** untuk mendapatkan informasi volatilitas aset dan *watchlist* 15 koin teratas berdasarkan syarat volume & perubahan persen.

```bash
# Men-scan koin dengan minimal 3% change dan volume besar di binance
python .agents/skills/crypto-strategist/scripts/market_scanner.py --exchange binance --min-change 3 --top 15
```

### 2️⃣ Analisis Teknial Penuh (Multi-Timeframe)
Jika Anda sudah memiliki target, misalnya **ETH/USDT**, jalankan pendeteksi Breakout untuk *scan* struktur RSI Divergence hingga *Bollinger Band Squeeze*.

```bash
# Full Multi-Timeframe (5m, 15m, 30m, 1h, 4h) analysis
python .agents/skills/crypto-strategist/scripts/breakout_detector.py --symbol ETH/USDT --multi-tf

# Analisis ringan satu Timeframe saja (Hemat API limit)
python .agents/skills/crypto-strategist/scripts/breakout_detector.py --symbol SOL/USDT --timeframe 15m
```

### 3️⃣ Permintaan Sinyal Trading (Signal Engine)
Puncak dari sistem ini adalah **Signal Engine**. Sistem ini akan membaca semua indikator dari data *scanner* dan *breakout detector* lalu menghasilkan "Rekomendasi Keputusan".

Skenarionya, Anda minta sinyal di *timeframe* `15m` untuk mencari peluang Long atau Short.

```bash
python .agents/skills/crypto-strategist/scripts/signal_engine.py --symbol SOL/USDT --timeframe 15m
```

**Output Sinyal akan berisikan:**
- **Confidence Score (1-10)**
- Arah Eksekusi (LONG / SHORT / SKIP)
- Zona Entry, Stop Loss (Hard Risk), dan Take Profit Tiers (1, 2, 3)

### 4️⃣ Melihat Data Spesifik Futures (CCXT)
Jika Anda hanya butuh data mentah `Ticker`, *Funding Rates*, atau `Orderbook`:

```bash
python .agents/skills/crypto-strategist/scripts/ccxt_interface.py --action ticker --symbol BTC/USDT
```

---

## 🪖 Aturan *The 10/10 Rule* (Trading DNA)
1. Target: **10%** pergerakan murni *price action* dikalikan 10x leverage = **100% Target ROI** per *trade*.
2. Posisi Entry harus tervalidasi (Minimal *3 Timeframe Align*, *Volume Spikes*, *Breakout Confirmation*, *ADX* di atas 20 untuk tren).
3. Risk Management: **Posisi Maksimal 2% Portofolio per-entry.**

Selamat berburu peluang cuan! **Selalu jadikan data sebagai *Seatbelt* & keputusan ada di jari Anda (Komandan).**
