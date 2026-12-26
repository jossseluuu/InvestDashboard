"""Financial assistant (K1) — opt-in, read-only.

Claude answers questions about the household's own data through a fixed set of READ-ONLY tools that run
here, scoped to the caller's household (and, for tax, to the caller as taxpayer). No tool writes anything.
Data leaves the server only when the household owner has explicitly enabled the assistant.

Manual tool-use loop on the Messages API (we host the loop; tools need our local database).
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from datetime import date, timedelta

from config import Config
from db import SessionLocal
from models import Household, User
from services import budget as bud
from services import insights
from services import performance as perf
from services import tax_service as ts
from services.valuation import Book, jsonable

log = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-opus-5-6"
MAX_TOOL_ROUNDS = 8
MAX_RESULT_CHARS = 40_000

SYSTEM = """Eres el asistente financiero de InvestDashboard, una aplicación personal que registra TODO el patrimonio \
de un hogar en España: cuentas, depósitos, bolsa, fondos, renta fija, inmuebles, cripto, pensiones y deudas.

Responde en el idioma del usuario (por defecto español), con cifras concretas sacadas de las herramientas. \
Usa las herramientas para obtener los datos; no inventes importes, precios ni posiciones. Si un dato no está \
registrado, dilo y sugiere cómo registrarlo en la aplicación.

Las herramientas son de solo lectura: no puedes crear, modificar ni borrar nada, ni ejecutar operaciones. \
Las cifras fiscales son estimaciones del motor de la aplicación (territorio común) y no sustituyen a Renta Web \
ni a un asesor; cuando hables de impuestos, indícalo brevemente una vez. No des recomendaciones personalizadas \
de compra o venta de valores concretos; puedes explicar datos, riesgos, costes, fiscalidad y escenarios. \
Sé conciso: párrafos cortos o listas, importes con dos decimales y la moneda."""


def _tool(name: str, description: str, properties: dict | None = None, required: list[str] | None = None) -> dict:
    return {"name": name, "description": description, "strict": True,
            "input_schema": {"type": "object", "properties": properties or {}, "required": required or [],
                             "additionalProperties": False}}


VIEW = {"type": "string", "enum": ["household", "me"],
        "description": "household = todo el hogar; me = solo la parte del usuario según su % de titularidad"}
YEAR = {"type": "integer", "description": "Ejercicio fiscal, p. ej. 2025"}

TOOLS = [
    _tool("get_net_worth_summary", "Patrimonio neto actual: activos, deudas, liquidez, plusvalías latentes y "
          "desgloses por clase de activo, entidad, divisa, país, liquidez y riesgo.", {"view": VIEW}, ["view"]),
    _tool("get_holdings", "Lista de posiciones abiertas con valor, coste, plusvalía latente, cuenta, divisa, "
          "TAE/vencimiento cuando aplica, y saldos de efectivo por cuenta.", {"view": VIEW}, ["view"]),
    _tool("get_performance", "Rentabilidad histórica del hogar: TWR por periodos (1M…MAX), por años y meses, TIR, "
          "volatilidad, máxima caída, Sharpe y rentabilidad real descontada la inflación."),
    _tool("get_income", "Ingresos pasivos (dividendos, intereses, cupones, alquileres…) por mes y por origen "
          "para un año.", {"year": YEAR}, ["year"]),
    _tool("get_cashflow", "Ingresos y gastos de las cuentas entre dos fechas (YYYY-MM-DD), por categoría, con "
          "tasa de ahorro.", {"start": {"type": "string"}, "end": {"type": "string"}}, ["start", "end"]),
    _tool("get_calendar", "Próximos eventos: vencimientos, cupones, cuotas de préstamos, dividendos esperados, "
          "aportaciones periódicas y plazos fiscales.", {"days": {"type": "integer", "description": "Días hacia "
                                                                   "delante (1-365)"}}, ["days"]),
    _tool("get_tax_report", "Estimación del IRPF (base del ahorro) del usuario para un año: rendimientos, "
          "transmisiones FIFO, compensaciones, cuota, doble imposición, retenciones y avisos.", {"year": YEAR},
          ["year"]),
    _tool("get_tax_obligations", "Obligaciones informativas y patrimoniales del usuario para un año: modelos "
          "720/721, Impuesto sobre el Patrimonio/Solidaridad y checklist de documentos.", {"year": YEAR}, ["year"]),
]


class AssistantError(RuntimeError):
    pass


def _has_credentials() -> bool:
    """API key/token in the environment, or a profile stored by `ant auth login` (~/.config/anthropic)."""
    if Config.ANTHROPIC_API_KEY or os.getenv("ANTHROPIC_AUTH_TOKEN") or os.getenv("ANTHROPIC_PROFILE"):
        return True
    cfg = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config") / "anthropic"
    return cfg.is_dir() and any(cfg.iterdir())


def status(household: Household) -> dict:
    return {"enabled": bool((household.settings or {}).get("assistant_enabled")),
            "configured": _has_credentials(),
            "model": Config.ASSISTANT_MODEL or DEFAULT_MODEL,
            "privacy": "Al activarlo, los datos que el asistente consulte (importes, posiciones, nombres de cuentas "
                       "y activos) se envían a la API de Anthropic para generar la respuesta. No se envían IBAN, "
                       "contraseñas ni claves. Solo el titular (owner) puede activarlo o desactivarlo."}


def _clip(obj) -> str:
    s = json.dumps(jsonable(obj), ensure_ascii=False, default=str)
    return s if len(s) <= MAX_RESULT_CHARS else s[:MAX_RESULT_CHARS] + '…"(recortado)"'


def _strip_holding(r: dict) -> dict:
    keep = ("name", "kind", "asset_class", "symbol", "isin", "account_name", "institution", "currency", "quantity",
            "price", "value_base", "cost_base", "unrealized_base", "unrealized_pct", "income_base", "tae",
            "maturity_date", "country", "sector", "liquidity", "risk_level", "status", "is_liability", "share")
    return {k: r.get(k) for k in keep if r.get(k) is not None}


def run_tool(name: str, args: dict, user: User) -> str:
    hh = user.household_id
    view_user = user.id if args.get("view") == "me" else None
    if name == "get_net_worth_summary":
        s = Book(SessionLocal, hh, user_id=view_user).summary()
        s.pop("holdings", None)
        s.pop("cash", None)
        return _clip(s)
    if name == "get_holdings":
        s = Book(SessionLocal, hh, user_id=view_user).summary()
        return _clip({"base": s["base"], "holdings": [_strip_holding(r) for r in s["holdings"] if not r["closed"]],
                      "cash": [{"account": c["account_name"], "currency": c["currency"], "value_base": c["value_base"]}
                               for c in s["cash"] if c["value_base"]]})
    if name == "get_performance":
        o = perf.overview(hh)
        for k in ("twr_index", "net_worth"):
            o.pop(k, None)
        return _clip(o)
    if name == "get_income":
        return _clip(insights.passive_income(Book(SessionLocal, hh), int(args["year"])))
    if name == "get_cashflow":
        return _clip(bud.cashflow(hh, date.fromisoformat(args["start"]), date.fromisoformat(args["end"])))
    if name == "get_calendar":
        days = max(1, min(int(args.get("days") or 60), 365))
        return _clip(insights.calendar(Book(SessionLocal, hh), date.today(), date.today() + timedelta(days=days)))
    if name == "get_tax_report":
        r = ts.year_report(user, int(args["year"]))
        r["disposals"] = [{"date": d.date, "name": d.name, "qty": d.qty, "proceeds_eur": d.proceeds_eur,
                           "cost_eur": d.cost_eur, "computable_gain": d.computable_gain, "category": d.category}
                          for d in r["disposals"]]
        r.pop("open_lots", None)
        return _clip(r)
    if name == "get_tax_obligations":
        y = int(args["year"])
        return _clip({"models_720_721": ts.models_720_721(user, y), "patrimonio": ts.wealth(user, y),
                      "checklist": [{"title": i["title"], "done": i["done"]} for i in ts.checklist(user, y)]})
    raise AssistantError(f"Herramienta desconocida: {name}")


def _clean_history(history: list[dict]) -> list[dict]:
    """Accept only plain-text user/assistant turns from the client; last must be the user's question."""
    out = []
    for m in history[-20:]:
        role, text = m.get("role"), m.get("content")
        if role in ("user", "assistant") and isinstance(text, str) and text.strip():
            out.append({"role": role, "content": text[:8000]})
    while out and out[0]["role"] != "user":
        out.pop(0)
    if not out or out[-1]["role"] != "user":
        raise AssistantError("Falta la pregunta del usuario")
    return out


def chat(user: User, history: list[dict]) -> dict:
    hh = SessionLocal.get(Household, user.household_id)
    st = status(hh)
    if not st["enabled"]:
        raise AssistantError("El asistente está desactivado. Un titular debe activarlo en Ajustes.")
    import anthropic
    messages = _clean_history(history)
    used: list[str] = []
    today = f"Fecha de hoy: {date.today().isoformat()}. Moneda base del hogar: {hh.base_currency}."
    messages[-1] = {"role": "user", "content": f"{messages[-1]['content']}\n\n<contexto>{today}</contexto>"}
    try:
        # credentials: ANTHROPIC_API_KEY, or an `ant auth login` profile resolved by the SDK
        client = anthropic.Anthropic(api_key=Config.ANTHROPIC_API_KEY or None)
        for _ in range(MAX_TOOL_ROUNDS):
            resp = client.beta.messages.create(
                model=st["model"], max_tokens=16000, system=SYSTEM, tools=TOOLS, messages=messages,
                output_config={"effort": "medium"},
                betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            )
            if resp.stop_reason == "refusal":
                return {"answer": "No puedo ayudar con esa petición.", "tools_used": used, "stop": "refusal"}
            if resp.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": resp.content})
                continue
            if resp.stop_reason != "tool_use":
                text = "".join(b.text for b in resp.content if b.type == "text").strip()
                return {"answer": text or "(sin respuesta)", "tools_used": used, "stop": resp.stop_reason,
                        "model": resp.model}
            messages.append({"role": "assistant", "content": resp.content})
            results = []
            for b in resp.content:
                if b.type != "tool_use":
                    continue
                used.append(b.name)
                try:
                    results.append({"type": "tool_result", "tool_use_id": b.id,
                                    "content": run_tool(b.name, dict(b.input or {}), user)})
                except Exception as exc:  # noqa: BLE001 — report tool failures to the model, never crash
                    log.warning("assistant tool %s failed: %s", b.name, exc)
                    SessionLocal.rollback()
                    results.append({"type": "tool_result", "tool_use_id": b.id, "is_error": True,
                                    "content": f"Error al obtener los datos: {exc}"})
            messages.append({"role": "user", "content": results})
        return {"answer": "La consulta necesitó demasiados pasos; prueba a concretar más la pregunta.",
                "tools_used": used, "stop": "max_rounds"}
    except anthropic.AuthenticationError as exc:
        raise AssistantError("Credenciales de Anthropic no válidas (ANTHROPIC_API_KEY).") from exc
    except anthropic.RateLimitError as exc:
        raise AssistantError("Límite de uso de la API alcanzado; inténtalo más tarde.") from exc
    except anthropic.APIStatusError as exc:
        raise AssistantError(f"Error de la API de Anthropic ({exc.status_code}).") from exc
    except anthropic.APIConnectionError as exc:
        raise AssistantError("No se pudo conectar con la API de Anthropic.") from exc
    except anthropic.AnthropicError as exc:   # e.g. no credentials configured
        raise AssistantError("El asistente no está configurado: define ANTHROPIC_API_KEY en el servidor.") from exc
