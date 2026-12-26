"""Supporting models: market data cache, FX, snapshots, planning, alerts, integrations, tax inputs."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from db import Base, Dec, EncryptedText, JSONText


# ── Market data ───────────────────────────────────────────────────────────────

class PriceHistory(Base):
    """Daily close cache (A6). `close` is the *unadjusted for dividends* close in `currency`
    (pence already converted to pounds)."""
    __tablename__ = "price_history"
    symbol: Mapped[str] = mapped_column(String(40), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    close: Mapped[Decimal] = mapped_column(Dec)
    currency: Mapped[str] = mapped_column(String(3))
    source: Mapped[str] = mapped_column(String(16), default="yfinance")


class Quote(Base):
    """Latest quote per symbol with freshness metadata."""
    __tablename__ = "quotes"
    symbol: Mapped[str] = mapped_column(String(40), primary_key=True)
    price: Mapped[Decimal] = mapped_column(Dec)
    prev_close: Mapped[Optional[Decimal]] = mapped_column(Dec)
    currency: Mapped[str] = mapped_column(String(3))
    source: Mapped[str] = mapped_column(String(16))
    name: Mapped[Optional[str]] = mapped_column(String(200))
    fetched_at: Mapped[datetime] = mapped_column(DateTime)
    market_time: Mapped[Optional[datetime]] = mapped_column(DateTime)


class FxRate(Base):
    """ECB reference rate: units of `currency` per 1 EUR on `date`."""
    __tablename__ = "fx_rates"
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    currency: Mapped[str] = mapped_column(String(3), primary_key=True)
    per_eur: Mapped[Decimal] = mapped_column(Dec)


class MacroSeries(Base):
    """Generic dated macro series cache: HICP Spain, ECB deposit rate, Euribor…"""
    __tablename__ = "macro_series"
    series: Mapped[str] = mapped_column(String(40), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    value: Mapped[Decimal] = mapped_column(Dec)
    source: Mapped[Optional[str]] = mapped_column(String(255))


class Snapshot(Base):
    """Daily net-worth snapshot (A5). Idempotent per (household, date)."""
    __tablename__ = "snapshots"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(3))
    assets_total: Mapped[Decimal] = mapped_column(Dec)
    liabilities_total: Mapped[Decimal] = mapped_column(Dec)
    net_worth: Mapped[Decimal] = mapped_column(Dec)
    invested_total: Mapped[Decimal] = mapped_column(Dec, default=Decimal("0"))
    external_flow: Mapped[Decimal] = mapped_column(Dec, default=Decimal("0"))  # aportaciones netas del día
    breakdown: Mapped[Optional[dict]] = mapped_column(JSONText)  # por clase, cuenta, activo
    per_user: Mapped[Optional[dict]] = mapped_column(JSONText)
    stale: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    __table_args__ = (UniqueConstraint("household_id", "date", name="uq_snapshot_day"),)


# ── Planning ──────────────────────────────────────────────────────────────────

class Goal(Base):
    __tablename__ = "goals"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(24), default="custom")  # emergency | house | fire | retirement | custom
    target_amount: Mapped[Decimal] = mapped_column(Dec)
    target_date: Mapped[Optional[date]] = mapped_column(Date)
    account_ids: Mapped[Optional[list]] = mapped_column(JSONText)   # cuentas que computan (vacío = todo el patrimonio)
    asset_ids: Mapped[Optional[list]] = mapped_column(JSONText)
    monthly_contribution: Mapped[Optional[Decimal]] = mapped_column(Dec)
    expected_return_pct: Mapped[Optional[Decimal]] = mapped_column(Dec)
    priority: Mapped[int] = mapped_column(Integer, default=100)
    color: Mapped[Optional[str]] = mapped_column(String(16))
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class TargetAllocation(Base):
    __tablename__ = "target_allocations"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    dimension: Mapped[str] = mapped_column(String(24), default="asset_class")  # asset_class | asset | region
    key: Mapped[str] = mapped_column(String(60))
    target_pct: Mapped[Decimal] = mapped_column(Dec)
    band_pct: Mapped[Decimal] = mapped_column(Dec, default=Decimal("5"))
    __table_args__ = (UniqueConstraint("household_id", "dimension", "key", name="uq_target"),)


class RecurringContribution(Base):
    """Aportaciones periódicas (DCA) — seguimiento de plan vs. real (E5)."""
    __tablename__ = "recurring_contributions"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[Optional[int]] = mapped_column(ForeignKey("assets_v2.id", ondelete="CASCADE"))
    account_id: Mapped[Optional[int]] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    amount: Mapped[Decimal] = mapped_column(Dec)
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    frequency: Mapped[str] = mapped_column(String(12), default="monthly")  # weekly | monthly | quarterly | yearly
    day: Mapped[int] = mapped_column(Integer, default=1)
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[Optional[date]] = mapped_column(Date)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[Optional[str]] = mapped_column(String(255))


# ── Alerts ────────────────────────────────────────────────────────────────────

class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # price_above | price_below | change_pct | maturity | rebalance | net_worth_below | budget_exceeded | cash_below
    kind: Mapped[str] = mapped_column(String(24))
    asset_id: Mapped[Optional[int]] = mapped_column(ForeignKey("assets_v2.id", ondelete="CASCADE"))
    params: Mapped[Optional[dict]] = mapped_column(JSONText, default=dict)
    channels: Mapped[Optional[list]] = mapped_column(JSONText, default=lambda: ["in_app"])  # in_app | telegram | email
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    cooldown_hours: Mapped[int] = mapped_column(Integer, default=24)
    last_triggered_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AlertEvent(Base):
    __tablename__ = "alert_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    alert_id: Mapped[Optional[int]] = mapped_column(ForeignKey("alerts.id", ondelete="SET NULL"))
    kind: Mapped[str] = mapped_column(String(24))
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(Text)
    dedupe_key: Mapped[Optional[str]] = mapped_column(String(200), index=True)
    delivered: Mapped[Optional[dict]] = mapped_column(JSONText)
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# ── Integrations ──────────────────────────────────────────────────────────────

class BankConnection(Base):
    __tablename__ = "bank_connections"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(24))  # enable_banking | gocardless
    institution_id: Mapped[str] = mapped_column(String(120))
    institution_name: Mapped[Optional[str]] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(24), default="pending")  # pending | linked | expired | error
    external_id: Mapped[Optional[str]] = mapped_column(String(200))      # requisition id / session id
    secret_state: Mapped[Optional[str]] = mapped_column(EncryptedText)   # state/tokens
    account_map: Mapped[Optional[dict]] = mapped_column(JSONText)        # external account id -> local account id
    valid_until: Mapped[Optional[datetime]] = mapped_column(DateTime)
    last_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    last_error: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ExchangeConnection(Base):
    __tablename__ = "exchange_connections"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    exchange: Mapped[str] = mapped_column(String(40))  # ccxt id: binance, kraken, coinbase, bitvavo…
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    api_key: Mapped[str] = mapped_column(EncryptedText)
    api_secret: Mapped[str] = mapped_column(EncryptedText)
    passphrase: Mapped[Optional[str]] = mapped_column(EncryptedText)
    last_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    last_error: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# ── Tax inputs ────────────────────────────────────────────────────────────────

class TaxCarryforward(Base):
    """Saldos negativos pendientes de compensar de ejercicios anteriores (introducidos por el usuario
    o generados por el motor). kind: 'gp' (ganancias/pérdidas patrimoniales del ahorro) | 'rcm' (rendimientos
    del capital mobiliario del ahorro)."""
    __tablename__ = "tax_carryforwards"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    origin_year: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(8))
    amount: Mapped[Decimal] = mapped_column(Dec)  # importe pendiente (positivo)
    notes: Mapped[Optional[str]] = mapped_column(String(255))


class TaxYearProfile(Base):
    """Datos del contribuyente por ejercicio que no salen del libro mayor (rendimientos del trabajo,
    retenciones de nómina, CCAA, checklist documental…)."""
    __tablename__ = "tax_year_profiles"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    year: Mapped[int] = mapped_column(Integer)
    data: Mapped[Optional[dict]] = mapped_column(JSONText, default=dict)
    checklist: Mapped[Optional[dict]] = mapped_column(JSONText, default=dict)  # key -> {done, notes, document_id}
    __table_args__ = (UniqueConstraint("user_id", "year", name="uq_tax_profile"),)


class Filing720(Base):
    """Último valor declarado por categoría en el Modelo 720/721 (para la regla de +20.000 €)."""
    __tablename__ = "filings_720"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    model: Mapped[str] = mapped_column(String(3))   # 720 | 721
    year: Mapped[int] = mapped_column(Integer)
    category: Mapped[str] = mapped_column(String(24))  # accounts | securities | real_estate | crypto
    declared_value: Mapped[Decimal] = mapped_column(Dec)
    __table_args__ = (UniqueConstraint("user_id", "model", "year", "category", name="uq_filing"),)


class MarketOffer(Base):
    """Ofertas de cuentas remuneradas / depósitos introducidas por el usuario con fuente y fecha (K3)."""
    __tablename__ = "market_offers"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(120))
    product_type: Mapped[str] = mapped_column(String(24))  # savings | deposit | bill | mmf
    name: Mapped[Optional[str]] = mapped_column(String(200))
    tae: Mapped[Decimal] = mapped_column(Dec)
    term_months: Mapped[Optional[int]] = mapped_column(Integer)
    max_amount: Mapped[Optional[Decimal]] = mapped_column(Dec)
    conditions: Mapped[Optional[str]] = mapped_column(Text)
    source_url: Mapped[Optional[str]] = mapped_column(String(500))
    as_of: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
