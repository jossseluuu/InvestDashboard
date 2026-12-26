"""Default data for a new household: spending/income categories and auto-categorisation rules (F1)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from models import Category, CategoryRule

DEFAULT_CATEGORIES = {
    "income": [
        ("Nómina", "💼", ["nomina", "nómina", "salario", "payroll"]),
        ("Autónomo / facturas", "🧾", ["factura", "honorarios"]),
        ("Alquileres cobrados", "🏠", ["alquiler cobrado"]),
        ("Devolución Hacienda", "🏛️", ["devolucion aeat", "agencia tributaria devol"]),
        ("Otros ingresos", "➕", []),
    ],
    "expense": [
        ("Vivienda", "🏠", ["alquiler", "comunidad", "ibi"]),
        ("Hipoteca / préstamos", "🏦", ["prestamo", "préstamo", "hipoteca", "cuota"]),
        ("Suministros", "💡", ["iberdrola", "endesa", "naturgy", "agua", "gas natural", "repsol luz"]),
        ("Telecomunicaciones", "📱", ["movistar", "vodafone", "orange", "digi", "masmovil", "pepephone"]),
        ("Supermercado", "🛒", ["mercadona", "carrefour", "lidl", "dia ", "alcampo", "eroski", "aldi", "consum"]),
        ("Restaurantes", "🍽️", ["restaurante", "bar ", "glovo", "just eat", "uber eats"]),
        ("Transporte", "🚗", ["gasolinera", "repsol", "cepsa", "bp ", "renfe", "metro", "uber", "cabify", "parking"]),
        ("Salud", "🩺", ["farmacia", "dentista", "clinica", "sanitas", "adeslas"]),
        ("Seguros", "🛡️", ["seguro", "mapfre", "mutua", "axa", "allianz"]),
        ("Ocio y suscripciones", "🎬", ["netflix", "spotify", "hbo", "disney", "amazon prime", "steam"]),
        ("Compras", "🛍️", ["amazon", "zara", "el corte ingles", "decathlon", "aliexpress"]),
        ("Educación", "🎓", ["colegio", "universidad", "academia", "udemy"]),
        ("Viajes", "✈️", ["booking", "airbnb", "ryanair", "iberia", "vueling", "hotel"]),
        ("Impuestos", "🏛️", ["aeat", "agencia tributaria", "impuesto", "tributos"]),
        ("Comisiones bancarias", "💳", ["comision", "comisión", "mantenimiento"]),
        ("Donaciones", "🎁", ["donacion", "ong"]),
        ("Otros gastos", "➖", []),
    ],
    "transfer": [("Traspasos internos", "🔁", ["traspaso", "transferencia propia"]),
                 ("Inversión", "📈", ["broker", "degiro", "interactive brokers", "trade republic", "myinvestor",
                                      "indexa", "binance", "coinbase"])],
}


def seed_household_defaults(session: Session, household_id: int) -> None:
    for kind, cats in DEFAULT_CATEGORIES.items():
        for name, icon, patterns in cats:
            c = Category(household_id=household_id, name=name, kind=kind, icon=icon)
            session.add(c)
            session.flush()
            for i, p in enumerate(patterns):
                session.add(CategoryRule(household_id=household_id, pattern=p, category_id=c.id, priority=100 + i))
