"""SQLAlchemy models (v2). Importing this package registers every mapper on ``db.Base``."""

from models.core import (ACCOUNT_TYPES, ASSET_KINDS, TX_TYPES, Account, AccountOwner, Asset, AuditLog,
                         Budget, Category, CategoryRule, Document, Household, ImportBatch, Transaction,
                         User, Valuation)
from models.support import (Alert, AlertEvent, BankConnection, ExchangeConnection, Filing720, FxRate,
                            Goal, MacroSeries, MarketOffer, PriceHistory, Quote, RecurringContribution,
                            Snapshot, TargetAllocation, TaxCarryforward, TaxYearProfile)

__all__ = [
    "ACCOUNT_TYPES", "ASSET_KINDS", "TX_TYPES",
    "Account", "AccountOwner", "Alert", "AlertEvent", "Asset", "AuditLog", "BankConnection", "Budget",
    "Category", "CategoryRule", "Document", "ExchangeConnection", "Filing720", "FxRate", "Goal",
    "Household", "ImportBatch", "MacroSeries", "MarketOffer", "PriceHistory", "Quote",
    "RecurringContribution", "Snapshot", "TargetAllocation", "TaxCarryforward", "TaxYearProfile",
    "Transaction", "User", "Valuation",
]
