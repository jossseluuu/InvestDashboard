> ⚠️ Documentación de la **v1**. Para la v2 (patrimonio total, fiscalidad, Docker, Iniciar.bat/Cerrar.bat) consulta [README.md](README.md).

# Deployment Guide — Railway (backend) + Vercel (frontend)

## Overview

| Service | Platform | URL pattern |
|---------|----------|-------------|
| Backend (Flask) | Railway | `https://investdashboard-api.up.railway.app` |
| Frontend (React) | Vercel | `https://investdashboard.vercel.app` |

---

## 1. Deploy the Backend on Railway

### Prerequisites
- Account at [railway.app](https://railway.app)
- Railway CLI: `npm install -g @railway/cli`

### Steps

**1.1 — Create a `Procfile` in the `backend/` folder:**
```
web: gunicorn app:application --bind 0.0.0.0:$PORT --workers 2
```

**1.2 — Update `app.py` to expose the WSGI object:**

The factory already assigns `application = create_app()` under `if __name__ == "__main__"`.
For gunicorn, add this line at module level (outside the if block):

```python
application = create_app()
```

**1.3 — Login and deploy:**
```bash
railway login
cd backend
railway init          # select "Create new project"
railway up
```

**1.4 — Set environment variables in Railway dashboard:**

Go to your project → Variables → add each key from `.env.example`:

```
SECRET_KEY=your-production-secret
DATABASE_PATH=/data/investdashboard.db
TELEGRAM_BOT_TOKEN=...
TELEGRAM_CHAT_ID=...
FINNHUB_KEY=...
SCHEDULER_TIMEZONE=Europe/Madrid
CORS_ORIGINS=https://investdashboard.vercel.app
```

**1.5 — Add a persistent volume (for SQLite):**

In Railway dashboard → your service → Volumes → add volume mounted at `/data`.

> **Note:** If you later migrate to PostgreSQL, install `psycopg2-binary` and update `database.py` to use `DATABASE_URL` from Railway's environment.

---

## 2. Deploy the Frontend on Vercel

### Prerequisites
- Account at [vercel.com](https://vercel.com)
- Vercel CLI: `npm install -g vercel`

### Steps

**2.1 — Update `vite.config.js` for production** (the proxy only works in dev):

Create `frontend/.env.production`:
```
VITE_API_BASE_URL=https://investdashboard-api.up.railway.app/api
```

Update `frontend/src/api/client.js` to use the env variable:
```js
const client = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? "/api",
  ...
});
```

**2.2 — Deploy:**
```bash
cd frontend
vercel          # follow prompts: link to project, set framework to Vite
```

**2.3 — Set environment variable in Vercel dashboard:**
- Project → Settings → Environment Variables
- Add: `VITE_API_BASE_URL` = `https://investdashboard-api.up.railway.app/api`

**2.4 — Redeploy after setting the variable:**
```bash
vercel --prod
```

---

## 3. CORS Configuration

Make sure the backend `CORS_ORIGINS` environment variable on Railway contains your Vercel URL:

```
CORS_ORIGINS=https://investdashboard.vercel.app
```

If you use a custom domain on Vercel, add it too (comma-separated):
```
CORS_ORIGINS=https://investdashboard.vercel.app,https://yourdomain.com
```

---

## 4. Custom Domain (optional)

### Vercel
- Project → Settings → Domains → Add domain → follow DNS instructions

### Railway
- Project → Settings → Networking → Custom Domain

---

## 5. Checklist before going live

- [ ] `SECRET_KEY` is a long random string (not the dev default)
- [ ] `.env` is in `.gitignore` and not committed
- [ ] `CORS_ORIGINS` matches the exact Vercel URL
- [ ] SQLite volume is mounted on Railway
- [ ] Telegram bot sends a test summary manually
- [ ] Frontend loads without console errors
- [ ] `/api/portfolio` responds correctly from the production URL
- [ ] `/api/performance` returns correct P&L with real assets

---

## 6. Keeping costs at zero

| Resource | Free tier limit |
|----------|----------------|
| Railway | $5 credit/month (enough for a small Flask app) |
| Vercel | Unlimited for personal projects |
| Finnhub | 60 req/min |
| yFinance | No limit (unofficial API) |

Railway's free tier is enough for this app running 24/7 at low traffic.
If you hit the limit, consider deploying the backend on a free VPS (Oracle Cloud Free Tier gives a permanent free VM).
