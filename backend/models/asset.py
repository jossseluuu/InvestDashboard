"""CRUD operations for the assets table."""

from typing import Optional
from database import get_connection


def get_all_assets() -> list[dict]:
    """Return all assets ordered by purchase date then creation date."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM assets ORDER BY COALESCE(purchase_date, created_at) ASC"
        ).fetchall()
    return [dict(row) for row in rows]


def get_asset_by_id(asset_id: int) -> Optional[dict]:
    """Return a single asset by primary key, or None if not found."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM assets WHERE id = ?", (asset_id,)
        ).fetchone()
    return dict(row) if row else None


def create_asset(
    ticker: str,
    name: str,
    quantity: float,
    avg_cost: float,
    currency: str = "USD",
    asset_type: str = "stock",
    input_mode: str = "units",
    amount_invested: float = 0.0,
    purchase_date: Optional[str] = None,
    notes: Optional[str] = None,
) -> dict:
    """Insert a new asset and return the created record."""
    sql = """
        INSERT INTO assets
            (ticker, name, quantity, avg_cost, currency, asset_type,
             input_mode, amount_invested, purchase_date, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """
    with get_connection() as conn:
        cursor = conn.execute(sql, (
            ticker.upper(), name, quantity, avg_cost,
            currency.upper(), asset_type,
            input_mode, amount_invested,
            purchase_date, notes,
        ))
        new_id = cursor.lastrowid
    return get_asset_by_id(new_id)


def update_asset(
    asset_id: int,
    quantity: float,
    avg_cost: float,
    purchase_date: Optional[str] = None,
    notes: Optional[str] = None,
) -> Optional[dict]:
    """Update quantity, avg_cost, purchase_date and notes of an existing asset."""
    with get_connection() as conn:
        conn.execute(
            """UPDATE assets
               SET quantity = ?, avg_cost = ?, purchase_date = ?, notes = ?
               WHERE id = ?""",
            (quantity, avg_cost, purchase_date, notes, asset_id),
        )
    return get_asset_by_id(asset_id)


def delete_asset(asset_id: int) -> bool:
    """Delete an asset by ID. Returns True if a row was removed."""
    with get_connection() as conn:
        cursor = conn.execute("DELETE FROM assets WHERE id = ?", (asset_id,))
    return cursor.rowcount > 0
