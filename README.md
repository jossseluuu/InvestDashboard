# InvestDashboard

A personal investment portfolio dashboard built with **Flask** + **React**. Track your holdings, monitor real-time prices, visualize performance over time, and stay on top of market news — all in one place.

> Built as a personal project and portfolio showcase.

---

## Screenshots

> Dashboard · Portfolio · News page · Dark mode

*(Add screenshots to `/docs/screenshots/` and update these paths)*

---

## Features

- **Portfolio tracking** — add assets by units or total amount invested, with purchase date and notes
- **Real-time prices** — live data via yFinance (no API key required for prices)
- **Multi-currency** — switch between USD, EUR, GBP, JPY, CHF, CAD, AUD with live exchange rates (SerpAPI + yFinance fallback)
- **Portfolio evolution chart** — daily total value and P&L over time
- **Price history chart** — per-ticker or all holdings overlay with purchase date marker
- **Allocation donut** — portfolio weight breakdown
- **Fundamentals** — market cap, P/E, EPS, beta, 52-week range, dividend yield, company description
- **Analyst ratings** — price targets, upside %, buy/sell/hold consensus trend
- **Earnings calendar** — next earnings date + EPS history with surprise %
- **Dividend history** — last 20 dividend payments per ticker
- **Market news** — general market news feed + per-ticker company news (Finnhub)
- **CSV import / export** — bulk-manage your portfolio
- **Dark mode** — persisted preference, respects `prefers-color-scheme`
- **Telegram alerts** — weekly portfolio summary via bot (optional)
- **Deployment-ready** — Railway (backend) + Vercel (frontend) guide included

---

## Tech Stack

| Layer | Technology |
|-------|------------|
| Backend | Python 3.11, Flask 3, Flask-CORS |
| Database | SQLite (WAL mode, zero-config) |
| Scheduler | APScheduler |
| Market data | yFinance 0.2.54 |
| Currency rates | SerpAPI Google Finance + yFinance fallback |
| News | Finnhub API |
| Frontend | React 18, Vite 5 |
| Charts | Chart.js 4 + react-chartjs-2 |
| Routing | React Router v6 |
| HTTP client | Axios |
| Styling | Pure CSS custom properties (no framework) |

---

## Project Structure

```
InvestDashboard/
├── backend/
│   ├── app.py                  # Flask factory, blueprint registration, CORS
│   ├── config.py               # Environment variable loader
│   ├── database.py             # SQLite init + zero-data-loss migrations
│   ├── scheduler.py            # APScheduler (weekly Telegram summary)
│   ├── requirements.txt
│   ├── .env.example            # Copy to .env and fill in your keys
│   ├── models/
│   │   └── asset.py            # CRUD for portfolio assets
│   ├── routes/
│   │   ├── portfolio.py        # GET/POST/PUT/DELETE /api/portfolio
│   │   ├── prices.py           # GET /api/prices, /api/prices/history/<ticker>
│   │   ├── performance.py      # GET /api/performance, /api/performance/history
│   │   └── market.py           # GET /api/market/* (fundamentals, news, currency…)
│   └── services/
│       ├── market_service.py       # yFinance price + history
│       ├── portfolio_service.py    # P&L, portfolio history calculations
│       ├── alpha_vantage_service.py # Fundamentals via yFinance
│       ├── extras_service.py       # Dividends, earnings, analyst recs
│       ├── finnhub_service.py      # News (company + general market)
│       ├── currency_service.py     # Live FX rates (SerpAPI + yFinance)
│       └── telegram_service.py     # Weekly summary bot
├── frontend/
│   ├── index.html
│   ├── vite.config.js
│   ├── package.json
│   └── src/
│       ├── main.jsx
│       ├── App.jsx                 # Routes, CurrencyContext, dark mode
│       ├── api/client.js           # Axios instance
│       ├── hooks/
│       │   ├── useCurrencyRates.js
│       │   ├── useDarkMode.js
│       │   ├── usePerformance.js
│       │   └── usePortfolio.js
│       ├── pages/
│       │   ├── Dashboard.jsx
│       │   ├── Portfolio.jsx
│       │   └── News.jsx
│       ├── components/
│       │   ├── layout/             # Sidebar, Header
│       │   └── dashboard/          # MetricCard, charts, panels, cards
│       └── styles/
│           ├── global.css
│           └── components.css
├── DEPLOY.md                   # Railway + Vercel deployment guide
├── .gitignore
└── README.md
```

---

## Getting Started

### Prerequisites

- Python 3.11+
- Node.js 18+
- A free [Finnhub](https://finnhub.io) API key (for news)
- A free [SerpAPI](https://serpapi.com) key (for live currency rates — optional, falls back to yFinance)

### 1. Clone

```bash
git clone https://github.com/YOUR_USERNAME/InvestDashboard.git
cd InvestDashboard
```

### 2. Backend

```bash
cd backend

# Create virtual environment
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # macOS / Linux

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env and fill in your keys (FINNHUB_KEY, SERPAPI_KEY, etc.)

# Run
python app.py
# → http://127.0.0.1:5000
```

### 3. Frontend

```bash
cd frontend
npm install
npm run dev
# → http://localhost:5173
```

Open [http://localhost:5173](http://localhost:5173) — the frontend proxies `/api` to the Flask backend automatically via Vite.

---

## Environment Variables

Copy `backend/.env.example` to `backend/.env` and fill in:

| Variable | Required | Description |
|----------|----------|-------------|
| `SECRET_KEY` | Yes | Flask session secret (use a long random string in production) |
| `DATABASE_PATH` | No | Path to SQLite file (default: `investdashboard.db`) |
| `FINNHUB_KEY` | Yes | Finnhub API key — free tier: 60 req/min |
| `SERPAPI_KEY` | No | SerpAPI key for Google Finance FX rates — falls back to yFinance |
| `TELEGRAM_BOT_TOKEN` | No | Telegram bot token for weekly summary |
| `TELEGRAM_CHAT_ID` | No | Your Telegram chat ID |
| `SCHEDULER_TIMEZONE` | No | IANA timezone for scheduler (default: `Europe/Madrid`) |
| `CORS_ORIGINS` | No | Comma-separated allowed origins (default: `http://localhost:5173`) |

**Never commit `.env` to version control.** It is already in `.gitignore`.

---

## API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/portfolio` | List all assets |
| POST | `/api/portfolio` | Add an asset |
| PUT | `/api/portfolio/<id>` | Update an asset |
| DELETE | `/api/portfolio/<id>` | Remove an asset |
| GET | `/api/performance` | Portfolio P&L metrics |
| GET | `/api/performance/history` | Daily portfolio value time series |
| GET | `/api/prices/history/<ticker>` | OHLCV history + purchase point |
| GET | `/api/market/fundamentals/<ticker>` | Key fundamentals |
| GET | `/api/market/recommendations/<ticker>` | Analyst price targets + trend |
| GET | `/api/market/earnings/<ticker>` | Earnings calendar + EPS history |
| GET | `/api/market/dividends/<ticker>` | Dividend payment history |
| GET | `/api/market/news/<ticker>` | Company news (Finnhub) |
| GET | `/api/market/news/general` | General market news (Finnhub) |
| GET | `/api/market/currency?base=USD` | Live FX rates |
| GET | `/api/market/overview` | Major indices snapshot |

---

## Deployment

See [DEPLOY.md](DEPLOY.md) for the full Railway (backend) + Vercel (frontend) guide.

Quick checklist:
- [ ] `SECRET_KEY` is a long random string
- [ ] `.env` is **not** committed
- [ ] `CORS_ORIGINS` matches your Vercel URL
- [ ] SQLite volume mounted on Railway

---

## License

MIT — free to use, modify, and distribute.

---

## Author

Built by **Jose** · [GitHub](https://github.com/YOUR_USERNAME)
