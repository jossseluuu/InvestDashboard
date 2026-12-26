"""Core ledger models: households, users, accounts, assets, transactions, valuations, documents."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint, func)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db import Base, Dec, EncryptedText, JSONText

# ── Enumerations (kept as plain strings for portability) ─────────────────────

ACCOUNT_TYPES = (
    "checking",        # cuenta corriente
    "savings",         # cuenta remunerada
    "broker",          # bróker / depositario de valores
    "fund_platform",   # plataforma de fondos / roboadvisor
    "crypto_exchange",
    "crypto_wallet",
    "pension",         # gestora de planes de pensiones / EPSV
    "cash",            # efectivo físico / monedero
    "real_estate",     # contenedor para inmuebles
    "crowdlending",
    "insurance",
    "loan",            # préstamos / hipotecas (pasivos)
    "credit_card",
    "other",
)

ASSET_KINDS = {
    # kind: (asset_class, valuation_method)
    "stock": ("equity", "market"),
    "etf": ("equity", "market"),            # asset_class may be overridden (bond ETF, gold ETC…)
    "fund": ("equity", "market"),
    "money_market_fund": ("cash_equivalent", "market"),
    "bond_fund": ("fixed_income", "market"),
    "crypto": ("crypto", "market"),
    "commodity": ("commodity", "market"),   # physical metals, ETC
    "deposit": ("cash_equivalent", "fixed_income"),
    "bill": ("fixed_income", "fixed_income"),   # Letras del Tesoro
    "bond": ("fixed_income", "fixed_income"),   # Bonos/Obligaciones/corporativos
    "pension": ("pension", "market"),       # units × NAV (manual or market)
    "real_estate": ("real_estate", "manual"),
    "p2p": ("alternative", "manual"),       # crowdlending / crowdfunding
    "insurance": ("insurance", "manual"),   # PIAS, SIALP, unit linked, seguros de ahorro
    "vehicle": ("alternative", "manual"),
    "collectible": ("alternative", "manual"),
    "private_equity": ("alternative", "manual"),
    "loan_given": ("alternative", "manual"),
    "other": ("alternative", "manual"),
    "mortgage": ("liability", "loan"),
    "loan": ("liability", "loan"),
    "credit_card_debt": ("liability", "manual"),
}

TX_TYPES = (
    "opening_balance",   # saldo inicial de cuenta (cash) o posición inicial (asset)
    "deposit",           # entrada de dinero externo a la cuenta
    "withdrawal",        # salida de dinero externo
    "transfer_out", "transfer_in",   # traspaso interno de efectivo entre cuentas (link_id)
    "buy", "sell",
    "dividend", "interest", "coupon", "rent",
    "staking_reward", "airdrop",
    "fee", "tax", "tax_refund",
    "split",             # quantity = ratio nuevo/antiguo (p.ej. 2 para 2x1)
    "swap_out", "swap_in",             # permuta cripto-cripto (evento fiscal, link_id)
    "fund_transfer_out", "fund_transfer_in",   # traspaso entre IIC (no tributa, link_id)
    "maturity",          # amortización/vencimiento de letra, bono o depósito
    "contribution",      # aportación a plan de pensiones / seguro
    "benefit",           # rescate/prestación de plan de pensiones
    "loan_disbursement", # disposición de préstamo (aumenta deuda)
    "loan_payment",      # cuota de préstamo: amount = principal, fee = intereses
    "write_off",         # impago crowdlending / pérdida
    "balance_adjustment",  # ajuste del saldo de efectivo a un valor (amount = nuevo saldo)
    "income",            # ingreso categorizado (nómina, etc.) — finanzas personales
    "expense",           # gasto categorizado
)


class Household(Base):
    __tablename__ = "households"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    base_currency: Mapped[str] = mapped_column(String(3), default="EUR")
    settings: Mapped[Optional[dict]] = mapped_column(JSONText, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    users: Mapped[list["User"]] = relationship(back_populates="household")


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(16), default="owner")  # owner | member | viewer
    totp_secret: Mapped[Optional[str]] = mapped_column(EncryptedText)
    totp_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    locale: Mapped[str] = mapped_column(String(8), default="es")
    tax_residence: Mapped[str] = mapped_column(String(16), default="ES-common")  # ES-common | ES-MD | ES-NA | ES-PV ...
    settings: Mapped[Optional[dict]] = mapped_column(JSONText, default=dict)
    token_version: Mapped[int] = mapped_column(Integer, default=0)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[Optional[datetime]] = mapped_column(DateTime)
    last_login_at: Mapped[Optional[datetime]] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    household: Mapped[Household] = relationship(back_populates="users")


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    institution: Mapped[Optional[str]] = mapped_column(String(120))
    type: Mapped[str] = mapped_column(String(24))
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    country: Mapped[str] = mapped_column(String(2), default="ES")  # ubicación de la entidad (Modelo 720/721)
    iban: Mapped[Optional[str]] = mapped_column(EncryptedText)
    track_cash: Mapped[bool] = mapped_column(Boolean, default=True)
    params: Mapped[Optional[dict]] = mapped_column(JSONText, default=dict)  # tae, interest_frequency, credit_limit…
    color: Mapped[Optional[str]] = mapped_column(String(16))
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    opened_at: Mapped[Optional[date]] = mapped_column(Date)
    closed_at: Mapped[Optional[date]] = mapped_column(Date)
    external_ref: Mapped[Optional[str]] = mapped_column(String(255))
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    owners: Mapped[list["AccountOwner"]] = relationship(cascade="all, delete-orphan", lazy="selectin")
    assets: Mapped[list["Asset"]] = relationship(back_populates="account")


class AccountOwner(Base):
    """Titularidad: porcentaje de la cuenta que pertenece a cada miembro (fiscalidad individual)."""
    __tablename__ = "account_owners"
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    share: Mapped[Decimal] = mapped_column(Dec, default=Decimal("1"))


class Asset(Base):
    __tablename__ = "assets_v2"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    asset_class: Mapped[str] = mapped_column(String(24))
    name: Mapped[str] = mapped_column(String(200))
    symbol: Mapped[Optional[str]] = mapped_column(String(40), index=True)   # ticker de proveedor de precios
    isin: Mapped[Optional[str]] = mapped_column(String(12), index=True)
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    price_source: Mapped[str] = mapped_column(String(16), default="manual")  # yfinance|coingecko|ft|metal|manual|none
    params: Mapped[Optional[dict]] = mapped_column(JSONText, default=dict)
    country: Mapped[Optional[str]] = mapped_column(String(2))
    region: Mapped[Optional[str]] = mapped_column(String(32))
    sector: Mapped[Optional[str]] = mapped_column(String(64))
    risk_level: Mapped[Optional[int]] = mapped_column(Integer)  # 1..7 (escala ISRR/PRIIPs)
    liquidity: Mapped[str] = mapped_column(String(16), default="days")  # immediate|days|months|illiquid
    ter: Mapped[Optional[Decimal]] = mapped_column(Dec)   # % anual
    listed: Mapped[bool] = mapped_column(Boolean, default=True)  # regla antiaplicación: 2 meses vs 1 año
    transfer_eligible: Mapped[bool] = mapped_column(Boolean, default=False)  # IIC traspasable (régimen diferimiento)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    account: Mapped[Account] = relationship(back_populates="assets")

    @property
    def is_liability(self) -> bool:
        return self.asset_class == "liability"

    @property
    def valuation_method(self) -> str:
        return ASSET_KINDS.get(self.kind, ("alternative", "manual"))[1]

    @property
    def tax_key(self) -> str:
        """Clave de 'valores homogéneos' para FIFO entre cuentas."""
        return (self.isin or self.symbol or f"asset:{self.id}").upper()


class Transaction(Base):
    __tablename__ = "transactions"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[Optional[int]] = mapped_column(ForeignKey("assets_v2.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date, index=True)
    type: Mapped[str] = mapped_column(String(24))
    quantity: Mapped[Optional[Decimal]] = mapped_column(Dec)
    price: Mapped[Optional[Decimal]] = mapped_column(Dec)
    # Gross amount, always positive, in `currency`. For buys: quantity*price; for income: gross income.
    amount: Mapped[Decimal] = mapped_column(Dec, default=Decimal("0"))
    fee: Mapped[Decimal] = mapped_column(Dec, default=Decimal("0"))
    tax_withheld: Mapped[Decimal] = mapped_column(Dec, default=Decimal("0"))         # retención en España
    tax_withheld_foreign: Mapped[Decimal] = mapped_column(Dec, default=Decimal("0"))  # retención en origen
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    # Optional explicit FX: EUR per 1 unit of `currency` on that date. If null, ECB rate is used.
    fx_rate: Mapped[Optional[Decimal]] = mapped_column(Dec)
    source_country: Mapped[Optional[str]] = mapped_column(String(2))  # país de origen de la renta (doble imposición)
    category_id: Mapped[Optional[int]] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))
    description: Mapped[Optional[str]] = mapped_column(String(500))
    counterparty: Mapped[Optional[str]] = mapped_column(String(200))
    link_id: Mapped[Optional[str]] = mapped_column(String(40), index=True)  # agrupa traspasos/permutas
    external_id: Mapped[Optional[str]] = mapped_column(String(200), index=True)  # deduplicación de importaciones
    import_batch_id: Mapped[Optional[int]] = mapped_column(ForeignKey("import_batches.id", ondelete="SET NULL"), index=True)
    document_id: Mapped[Optional[int]] = mapped_column(ForeignKey("documents.id", ondelete="SET NULL"))
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[Optional[str]] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    asset: Mapped[Optional[Asset]] = relationship(lazy="joined")

    __table_args__ = (
        Index("ix_tx_household_date", "household_id", "date"),
        UniqueConstraint("household_id", "account_id", "external_id", name="uq_tx_external"),
    )


class Valuation(Base):
    """Valor de mercado manual/estimado de un activo en una fecha (inmuebles, planes, P2P…)
    o precio unitario (NAV) cuando is_unit_price es True."""
    __tablename__ = "valuations"
    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets_v2.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date)
    value: Mapped[Decimal] = mapped_column(Dec)
    is_unit_price: Mapped[bool] = mapped_column(Boolean, default=False)
    source: Mapped[Optional[str]] = mapped_column(String(64))
    notes: Mapped[Optional[str]] = mapped_column(String(500))
    __table_args__ = (UniqueConstraint("asset_id", "date", "is_unit_price", name="uq_valuation"),)


class Document(Base):
    """Acopio documental: certificados fiscales, contratos, extractos, justificantes."""
    __tablename__ = "documents"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    tax_year: Mapped[Optional[int]] = mapped_column(Integer, index=True)
    category: Mapped[str] = mapped_column(String(40), default="other")
    title: Mapped[str] = mapped_column(String(255))
    filename: Mapped[str] = mapped_column(String(255))
    mime: Mapped[Optional[str]] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_path: Mapped[str] = mapped_column(String(500))
    encrypted: Mapped[bool] = mapped_column(Boolean, default=True)
    account_id: Mapped[Optional[int]] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    asset_id: Mapped[Optional[int]] = mapped_column(ForeignKey("assets_v2.id", ondelete="SET NULL"))
    checklist_key: Mapped[Optional[str]] = mapped_column(String(120))
    notes: Mapped[Optional[str]] = mapped_column(Text)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ImportBatch(Base):
    __tablename__ = "import_batches"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(40))
    filename: Mapped[Optional[str]] = mapped_column(String(255))
    account_id: Mapped[Optional[int]] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    row_count: Mapped[int] = mapped_column(Integer, default=0)
    created_count: Mapped[int] = mapped_column(Integer, default=0)
    skipped_count: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(16), default="applied")  # applied | undone
    summary: Mapped[Optional[dict]] = mapped_column(JSONText)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    undone_at: Mapped[Optional[datetime]] = mapped_column(DateTime)


class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(12), default="expense")  # income | expense | transfer
    parent_id: Mapped[Optional[int]] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))
    color: Mapped[Optional[str]] = mapped_column(String(16))
    icon: Mapped[Optional[str]] = mapped_column(String(32))


class CategoryRule(Base):
    __tablename__ = "category_rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    pattern: Mapped[str] = mapped_column(String(200))  # subcadena (sin distinguir mayúsculas) o regex con prefijo 're:'
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"))
    priority: Mapped[int] = mapped_column(Integer, default=100)


class Budget(Base):
    __tablename__ = "budgets"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[int] = mapped_column(ForeignKey("households.id", ondelete="CASCADE"), index=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"))
    month: Mapped[Optional[str]] = mapped_column(String(7))  # 'YYYY-MM' o NULL = todos los meses
    amount: Mapped[Decimal] = mapped_column(Dec)
    __table_args__ = (UniqueConstraint("household_id", "category_id", "month", name="uq_budget"),)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    household_id: Mapped[Optional[int]] = mapped_column(Integer, index=True)
    user_id: Mapped[Optional[int]] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(60))
    entity: Mapped[Optional[str]] = mapped_column(String(40))
    entity_id: Mapped[Optional[int]] = mapped_column(Integer)
    ip: Mapped[Optional[str]] = mapped_column(String(64))
    details: Mapped[Optional[dict]] = mapped_column(JSONText)
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
