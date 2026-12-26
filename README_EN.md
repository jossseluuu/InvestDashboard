> ⚠️ Documentación de la **v1**. Para la v2 (patrimonio total, fiscalidad, Docker, Iniciar.bat/Cerrar.bat) consulta [README.md](README.md).

# InvestDashboard

A personal investment portfolio dashboard with live market data, performance analytics, and automated weekly Telegram summaries.

---

## Features

- **Live market data** via yFinance (stocks, ETFs, cryptocurrencies)
- **Portfolio metrics**: total value, invested capital, absolute and percentage P&L
- **Per-asset breakdown**: current price, portfolio weight, daily change, P&L since purchase date
- **Historical price chart** with purchase date marker and adjustable period (1mo → 2y)
- **Portfolio evolution chart** showing total value and P&L curve day by day
- **Allocation donut chart** with automatic "Others" grouping for more than 7 assets
- **Fundamentals card** per asset: 52w high/low, market cap, P/E, EPS, beta, dividend yield
- **News feed** per ticker via Finnhub (latest 7 articles)
- **Weekly Telegram summary** every Monday at 09:00
- Minimal UI with no CSS frameworks — pure CSS custom properties

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python 3.11, Flask 3, yFinance, APScheduler, SQLite |
| Frontend | React 18, Vite, Chart.js, Axios |
| News | Finnhub API (free tier) |
| Notifications | Telegram Bot API |
| Deployment | Railway (backend) / Vercel (frontend) |

---

## Project Structure

```
InvestDashboard/
├── backend/
│   ├── app.py                        # Flask entry point
│   ├── config.py                     # Environment configuration
│   ├── database.py                   # SQLite connection + migrations
│   ├── scheduler.py                  # APScheduler weekly cron
│   ├── requirements.txt
│   ├── .env.example                  # Environment variable template
│   ├── models/
│   │   └── asset.py                  # Asset CRUD operations
│   ├── services/
│   │   ├── market_service.py         # Prices and history (yFinance)
│   │   ├── portfolio_service.py      # Performance metrics and P&L
│   │   ├── alpha_vantage_service.py  # Fundamentals (yFinance-based)
│   │   ├── finnhub_service.py        # News feed (Finnhub)
│   │   └── telegram_service.py       # Weekly summary sender
│   └── routes/
│       ├── portfolio.py              # /api/portfolio
│       ├── prices.py                 # /api/prices
│       ├── performance.py            # /api/performance
│       └── market.py                 # /api/market
└── frontend/
    ├── index.html
    ├── vite.config.js
    └── src/
        ├── main.jsx
        ├── App.jsx
        ├── styles/
        │   ├── global.css            # CSS variables and reset
        │   └── components.css        # Cards, tables, buttons, badges
        ├── api/
        │   └── client.js             # Axios instance
        ├── hooks/
        │   ├── usePortfolio.js
        │   └── usePerformance.js
        ├── components/
        │   ├── layout/
        │   │   ├── Sidebar.jsx
        │   │   └── Header.jsx
        │   ├── dashboard/
        │   │   ├── MetricCard.jsx
        │   │   ├── PortfolioTable.jsx
        │   │   ├── PerformanceChart.jsx
        │   │   ├── AllocationChart.jsx
        │   │   ├── PortfolioHistoryChart.jsx
        │   │   ├── FundamentalsCard.jsx
        │   │   └── NewsPanel.jsx
        │   └── portfolio/
        │       ├── AddAssetModal.jsx
        │       └── AssetRow.jsx
        └── pages/
            ├── Dashboard.jsx
            └── Portfolio.jsx
```

---

## Installation

### Prerequisites
- Python 3.11 or higher
- Node.js 18 or higher

### Backend

```bash
cd backend

# Create virtual environment
python -m venv .venv

# Activate (Windows)
.venv\Scripts\activate
# Activate (macOS/Linux)
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Configure environment variables
cp .env.example .env
# Edit .env with your values

# Start the server
python app.py
```

The backend starts at `http://localhost:5000`.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

The frontend starts at `http://localhost:5173`.

---

## Environment Variables

Copy `backend/.env.example` to `backend/.env` and fill in the values:

| Variable | Description | Required |
|----------|-------------|----------|
| `SECRET_KEY` | Flask secret key | Yes |
| `DATABASE_PATH` | SQLite file path | No (default: `investdashboard.db`) |
| `TELEGRAM_BOT_TOKEN` | Telegram bot token | Only for Telegram |
| `TELEGRAM_CHAT_ID` | Telegram chat ID | Only for Telegram |
| `FINNHUB_KEY` | Finnhub API key | Only for news feed |
| `ALPHA_VANTAGE_KEY` | Alpha Vantage API key | Optional |
| `SCHEDULER_TIMEZONE` | Cron timezone (IANA format) | No (default: `Europe/Madrid`) |
| `CORS_ORIGINS` | Allowed frontend origins | No (default: `http://localhost:5173`) |

### Getting Telegram credentials

1. Open [@BotFather](https://t.me/botfather) and create a bot → copy the token
2. Send a message to your bot, then visit:
   `https://api.telegram.org/bot<TOKEN>/getUpdates`
3. Copy the `chat.id` from the response

### Getting a Finnhub API key

1. Register at [finnhub.io/register](https://finnhub.io/register)
2. The key appears immediately in your dashboard

---

## REST API Reference

### Portfolio

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/portfolio` | List all assets with live prices |
| `POST` | `/api/portfolio` | Add a new asset |
| `PUT` | `/api/portfolio/:id` | Update quantity / average cost |
| `DELETE` | `/api/portfolio/:id` | Remove an asset |

**POST body example:**
```json
{
  "ticker": "AAPL",
  "name": "Apple Inc.",
  "input_mode": "units",
  "quantity": 10,
  "avg_cost": 175.50,
  "currency": "USD",
  "asset_type": "stock",
  "purchase_date": "2024-01-15",
  "notes": "Initial buy"
}
```

> `input_mode` can be `"units"` or `"amount"`. When using `"amount"`, send `amount_invested` instead of `quantity` — the backend calculates units automatically.

### Prices

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/prices?tickers=AAPL,BTC-USD` | Batch current prices |
| `GET` | `/api/prices/history/:ticker?period=6mo` | OHLCV history with purchase point |

Valid periods: `1mo`, `3mo`, `6mo`, `1y`, `2y`, `5y`

### Performance

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/performance` | Global portfolio metrics |
| `GET` | `/api/performance/history` | Daily time series from first purchase |

### Market

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/market/fundamentals/:ticker` | Fundamentals (52w, market cap, P/E...) |
| `GET` | `/api/market/news/:ticker?days=7` | Recent ticker news |
| `GET` | `/api/market/overview` | Major indices (S&P 500, Nasdaq, BTC...) |

**Standard response envelope:**
```json
{ "ok": true, "data": { ... }, "error": null }
```

---

## Supported Asset Types

| Type | Examples | Suffix |
|------|----------|--------|
| Stock | `AAPL`, `MSFT`, `ASML.AS` | None |
| ETF | `VTI`, `VWCE.DE` | None |
| Crypto | `BTC-USD`, `ETH-USD` | `-USD` |

---

## Database Schema

```sql
CREATE TABLE assets (
    id              INTEGER  PRIMARY KEY AUTOINCREMENT,
    ticker          TEXT     NOT NULL UNIQUE,
    name            TEXT     NOT NULL,
    quantity        REAL     NOT NULL CHECK(quantity > 0),
    avg_cost        REAL     NOT NULL CHECK(avg_cost > 0),
    currency        TEXT     NOT NULL DEFAULT 'USD',
    asset_type      TEXT     NOT NULL DEFAULT 'stock'
                             CHECK(asset_type IN ('stock', 'etf', 'crypto')),
    input_mode      TEXT     NOT NULL DEFAULT 'units'
                             CHECK(input_mode IN ('units', 'amount')),
    amount_invested REAL     NOT NULL DEFAULT 0,
    purchase_date   DATE,
    notes           TEXT,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

---

## Weekly Telegram Summary

The bot sends automatically every Monday at 09:00 (configured via `SCHEDULER_TIMEZONE`):

```
📊 InvestDashboard — Weekly Summary

💼 Portfolio total
   Invested:     $10,250.00
   Current value: $11,340.50
   Total P&L:   +$1,090.50 (+10.64%)

📈 Assets
   🟢 AAPL       +3.42%     (+$142.30)
   🟢 BTC-USD    +8.10%     (+$640.00)
   🔴 MSFT       -1.20%     (-$87.60)

📅 Next summary: Monday May 26
```

---

## Design System

The UI follows a strict minimal design with no external CSS frameworks.

### Color palette
```css
--color-bg:           #FAFAFA   /* base background */
--color-surface:      #FFFFFF   /* cards and panels */
--color-border:       #E5E5E5   /* subtle borders */
--color-text-primary: #111111   /* main text */
--color-text-muted:   #6B6B6B   /* secondary text */
--color-accent:       #2563EB   /* blue — actions, links */
--color-success:      #16A34A   /* green — gains, positive */
--color-danger:       #DC2626   /* red — losses, negative */
--color-neutral:      #9CA3AF   /* gray — no change */
```

### Typography
- Font: **Inter** (Google Fonts)
- Weights: 400 regular, 500 medium, 600 semibold
- Sizes: 12px captions → 28px large metrics

---

## License

MIT
