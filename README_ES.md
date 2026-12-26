> ⚠️ Documentación de la **v1**. Para la v2 (patrimonio total, fiscalidad, Docker, Iniciar.bat/Cerrar.bat) consulta [README.md](README.md).

# InvestDashboard

Dashboard personal de inversiones con datos de mercado en tiempo real, análisis de rendimiento y resúmenes semanales automáticos por Telegram.

---

## Características

- **Datos de mercado en tiempo real** via yFinance (acciones, ETFs, criptomonedas)
- **Métricas de portfolio**: valor total, capital invertido, P&L absoluto y porcentual
- **Desglose por activo**: precio actual, peso en cartera, cambio diario, P&L desde fecha de compra
- **Gráfico de precio histórico** con punto de compra marcado y período ajustable (1mo → 2y)
- **Gráfico de evolución del portfolio** con curva de valor total y P&L día a día
- **Gráfico de distribución (donut)** con agrupación automática de "Otros" para más de 7 activos
- **Ficha de fundamentales** por activo: 52w high/low, market cap, P/E, EPS, beta, dividendo
- **Feed de noticias** por ticker via Finnhub (últimas 7 noticias)
- **Resumen semanal por Telegram** cada lunes a las 09:00
- UI minimalista sin frameworks CSS, solo CSS custom properties

---

## Stack tecnológico

| Capa | Tecnología |
|------|-----------|
| Backend | Python 3.11, Flask 3, yFinance, APScheduler, SQLite |
| Frontend | React 18, Vite, Chart.js, Axios |
| Noticias | Finnhub API (gratuita) |
| Notificaciones | Telegram Bot API |
| Despliegue | Railway (backend) / Vercel (frontend) |

---

## Estructura del proyecto

```
InvestDashboard/
├── backend/
│   ├── app.py                        # Entry point Flask
│   ├── config.py                     # Variables de entorno
│   ├── database.py                   # Conexión SQLite + migraciones
│   ├── scheduler.py                  # Cron semanal APScheduler
│   ├── requirements.txt
│   ├── .env.example                  # Plantilla de variables de entorno
│   ├── models/
│   │   └── asset.py                  # CRUD de activos
│   ├── services/
│   │   ├── market_service.py         # Precios e histórico (yFinance)
│   │   ├── portfolio_service.py      # Cálculo de métricas y P&L
│   │   ├── alpha_vantage_service.py  # Fundamentales (yFinance)
│   │   ├── finnhub_service.py        # Noticias (Finnhub)
│   │   └── telegram_service.py       # Resumen semanal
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
        │   ├── global.css            # Variables CSS y reset
        │   └── components.css        # Cards, tablas, botones, badges
        ├── api/
        │   └── client.js             # Instancia Axios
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

## Instalación

### Requisitos previos
- Python 3.11 o superior
- Node.js 18 o superior

### Backend

```bash
cd backend

# Crear entorno virtual
python -m venv .venv

# Activar (Windows)
.venv\Scripts\activate
# Activar (macOS/Linux)
source .venv/bin/activate

# Instalar dependencias
pip install -r requirements.txt

# Configurar variables de entorno
cp .env.example .env
# Edita .env con tus valores

# Arrancar el servidor
python app.py
```

El backend arranca en `http://localhost:5000`.

### Frontend

```bash
cd frontend
npm install
npm run dev
```

El frontend arranca en `http://localhost:5173`.

---

## Variables de entorno

Copia `backend/.env.example` a `backend/.env` y rellena los valores:

| Variable | Descripción | Obligatoria |
|----------|-------------|-------------|
| `SECRET_KEY` | Clave secreta Flask | Sí |
| `DATABASE_PATH` | Ruta del archivo SQLite | No (default: `investdashboard.db`) |
| `TELEGRAM_BOT_TOKEN` | Token del bot de Telegram | Solo para Telegram |
| `TELEGRAM_CHAT_ID` | ID del chat de Telegram | Solo para Telegram |
| `FINNHUB_KEY` | API key de Finnhub | Solo para noticias |
| `ALPHA_VANTAGE_KEY` | API key de Alpha Vantage | Opcional |
| `SCHEDULER_TIMEZONE` | Zona horaria del cron (IANA) | No (default: `Europe/Madrid`) |
| `CORS_ORIGINS` | Orígenes frontend permitidos | No (default: `http://localhost:5173`) |

### Obtener credenciales de Telegram

1. Abre [@BotFather](https://t.me/botfather) y crea un bot → copia el token
2. Envía un mensaje a tu bot, luego visita:
   `https://api.telegram.org/bot<TOKEN>/getUpdates`
3. Copia el `chat.id` de la respuesta

### Obtener API key de Finnhub

1. Regístrate en [finnhub.io/register](https://finnhub.io/register)
2. La key aparece inmediatamente en tu dashboard

---

## API REST

### Portfolio

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `GET` | `/api/portfolio` | Lista todos los activos con precios actuales |
| `POST` | `/api/portfolio` | Añade un activo nuevo |
| `PUT` | `/api/portfolio/:id` | Actualiza cantidad / coste medio |
| `DELETE` | `/api/portfolio/:id` | Elimina un activo |

**Ejemplo de body para POST:**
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
  "notes": "Compra inicial"
}
```

> `input_mode` puede ser `"units"` (unidades) o `"amount"` (importe total). Si usas `"amount"`, envía `amount_invested` en lugar de `quantity`.

### Precios

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `GET` | `/api/prices?tickers=AAPL,BTC-USD` | Precios actuales en lote |
| `GET` | `/api/prices/history/:ticker?period=6mo` | Histórico OHLCV con punto de compra |

Períodos válidos: `1mo`, `3mo`, `6mo`, `1y`, `2y`, `5y`

### Rendimiento

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `GET` | `/api/performance` | Métricas globales del portfolio |
| `GET` | `/api/performance/history` | Serie temporal diaria desde la primera compra |

### Mercado

| Método | Endpoint | Descripción |
|--------|----------|-------------|
| `GET` | `/api/market/fundamentals/:ticker` | Fundamentales (52w, market cap, P/E...) |
| `GET` | `/api/market/news/:ticker?days=7` | Noticias recientes del ticker |
| `GET` | `/api/market/overview` | Índices principales (S&P 500, Nasdaq, BTC...) |

**Formato de respuesta estándar:**
```json
{ "ok": true, "data": { ... }, "error": null }
```

---

## Activos soportados

| Tipo | Ejemplos | Sufijo |
|------|----------|--------|
| Acción | `AAPL`, `MSFT`, `ASML.AS` | Ninguno |
| ETF | `VTI`, `VWCE.DE` | Ninguno |
| Cripto | `BTC-USD`, `ETH-USD` | `-USD` |

---

## Schema de la base de datos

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

## Resumen semanal por Telegram

El bot envía automáticamente cada lunes a las 09:00 (zona horaria configurada en `SCHEDULER_TIMEZONE`):

```
📊 InvestDashboard — Resumen semanal

💼 Portfolio total
   Invertido:    10.250,00 €
   Valor actual: 11.340,50 €
   P&L total:   +1.090,50 € (+10,64%)

📈 Activos
   🟢 AAPL       +3,42%     (+142,30 €)
   🟢 BTC-USD    +8,10%     (+640,00 €)
   🔴 MSFT       -1,20%     (-87,60 €)

📅 Próximo resumen: lunes 26 de mayo
```

---

## Licencia

MIT
