# InvestDashboard v2 · Patrimonio total

Panel personal de **todo tu dinero**: cuentas corrientes y remuneradas, depósitos, letras y bonos del Estado, acciones, ETF, fondos, planes de pensiones, cripto, inmuebles, préstamos concedidos y deudas. Incluye **registro y preparación fiscal española** (IRPF: FIFO, regla anti-aplicación, compensaciones, modelos 720/721, Patrimonio, checklist de documentación).

> Herramienta de apoyo. No es asesoramiento financiero ni fiscal: revisa siempre los cálculos con la AEAT o un profesional.

## Inicio rápido (Windows)

1. Instala **Python 3.11+** y **Node.js 20+**.
2. Doble clic en **`Iniciar.bat`**. La primera vez instala dependencias y genera `SECRET_KEY` y `ENCRYPTION_KEY` en `backend\.env` (solo si están vacías). Abre http://localhost:5173.
3. El primer usuario que se registra es el titular del hogar; los demás miembros se añaden desde **Ajustes**.
4. Para parar: **`Cerrar.bat`**.

**Guarda una copia de `ENCRYPTION_KEY` fuera del ordenador**: sin ella no se pueden leer IBAN, claves de API, secretos 2FA ni documentos.

Demo con datos ficticios: `backend\.venv\Scripts\python backend\scripts\seed_demo.py` (crea `backend\data\demo`; usuario `demo@ejemplo.test` / `Demo-ficticio-2025`; arranca con `DATA_DIR` apuntando ahí).

## Docker

```bash
cp .env.example .env        # rellena SECRET_KEY y ENCRYPTION_KEY
docker compose up -d --build                    # http://localhost:8080 (SQLite en volumen)
docker compose --profile postgres up -d --build # con PostgreSQL (define POSTGRES_PASSWORD y DATABASE_URL)
```

## Desarrollo

```bash
cd backend && .venv/Scripts/python -m pytest -q     # 51 tests
cd frontend && npm test && npm run build            # Vitest + build TypeScript
```
`TEST_DATABASE_URL=postgresql://…` ejecuta la suite del backend contra Postgres. CI: `.github/workflows/ci.yml`.

## Estado de las funciones

✅ probado · 🟡 implementado sin probar contra el servicio real · 🔑 necesita credenciales tuyas

| Área | Estado |
|---|---|
| Cuentas, activos (mercado, renta fija, préstamos, manuales), libro de movimientos, transferencias, hogar multiusuario, 2FA, cifrado | ✅ |
| Motor fiscal (FIFO, anti-aplicación, 720/721, Patrimonio, PDF/CSV), presupuestos, planificación, Monte Carlo, alertas | ✅ (tests) |
| Importación Norma 43 / CSV genérico, copia y restauración, migración desde v1 | ✅ |
| Presets de brokers (Degiro, IBKR, etc.) | 🟡 beta: comprueba la vista previa |
| PostgreSQL | 🟡 la migración 0001 se aplica en Postgres 16; la suite completa aún no se ha ejecutado contra Postgres |
| Bancos PSD2: Enable Banking / GoCardless | 🟡🔑 |
| Exchanges cripto (ccxt, claves solo lectura) | 🟡🔑 |
| Telegram / correo | 🟡🔑 |
| Asistente (Claude, opcional, solo lectura, consentimiento del titular) | 🟡🔑 |

### Asistente
Credenciales en local: `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`.
El modelo por defecto `claude-opus-5-6` requiere retención de datos de 30 días; con *zero data retention* usa `ASSISTANT_MODEL=claude-opus-5-5`. Tiene activado el *fallback* del servidor ante rechazos (`fallbacks: "default"`).

### Bancos
GoCardless Bank Account Data dejó de aceptar registros nuevos (según gocardless.com y docs.firefly-iii.org); si no tienes credenciales previas, usa **Enable Banking** (registra una aplicación y descarga su clave privada `.pem`, fuera del repo).
