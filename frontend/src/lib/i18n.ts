// Minimal i18n: Spanish text is the key; English translations live here. Missing keys fall back to Spanish.
import { usePrefs } from "./prefs";

const EN: Record<string, string> = {
  // navigation
  "Resumen": "Overview", "Cuentas": "Accounts", "Movimientos": "Transactions", "Rentabilidad": "Performance",
  "Análisis": "Analysis", "Ingresos pasivos": "Passive income", "Calendario": "Calendar", "Fiscalidad": "Taxes",
  "Planificación": "Planning", "Presupuesto": "Budget", "Importar": "Import", "Conexiones": "Connections",
  "Alertas": "Alerts", "Mercado": "Market", "Documentos": "Documents", "Ajustes": "Settings", "Asistente": "Assistant",
  "Patrimonio": "Wealth", "Inversión": "Investing", "Finanzas personales": "Personal finance", "Datos": "Data",
  // common
  "Patrimonio neto": "Net worth", "Activos": "Assets", "Deudas": "Liabilities", "Liquidez": "Cash",
  "Invertido": "Invested", "Plusvalía latente": "Unrealised gain", "Hoy": "Today", "Guardar": "Save",
  "Cancelar": "Cancel", "Eliminar": "Delete", "Editar": "Edit", "Añadir": "Add", "Nuevo": "New", "Cerrar": "Close",
  "Cargando…": "Loading…", "Sin datos": "No data", "Buscar": "Search", "Fecha": "Date", "Importe": "Amount",
  "Cantidad": "Quantity", "Precio": "Price", "Comisión": "Fee", "Divisa": "Currency", "Cuenta": "Account",
  "Activo": "Asset", "Tipo": "Type", "Descripción": "Description", "Categoría": "Category", "Valor": "Value",
  "Coste": "Cost", "Peso": "Weight", "Total": "Total", "Nombre": "Name", "Entidad": "Institution", "País": "Country",
  "Ver tabla": "Show table", "Ver gráfico": "Show chart", "Descargar PDF": "Download PDF", "Exportar": "Export",
  "Todo el hogar": "Whole household", "Solo mi parte": "My share only", "Modo privado": "Privacy mode",
  "Tema": "Theme", "Idioma": "Language", "Salir": "Log out", "Entrar": "Log in", "Crear cuenta": "Create account",
  "Contraseña": "Password", "Correo electrónico": "Email", "Código 2FA": "2FA code", "Año": "Year",
  "Distribución": "Allocation", "Por clase de activo": "By asset class", "Por entidad": "By institution",
  "Objetivos": "Goals", "Próximos eventos": "Upcoming events", "Mayores movimientos de hoy": "Today's biggest moves",
  "Fondo de emergencia": "Emergency fund", "Evolución del patrimonio": "Net worth over time",
  "Tasa de ahorro": "Savings rate", "Gasto mensual medio": "Average monthly spending", "Ingresos": "Income",
  "Gastos": "Expenses", "Posiciones": "Holdings", "Efectivo": "Cash balances", "Revisar": "Review",
  "Pendiente": "Pending", "Hecho": "Done", "Aplicar": "Apply", "Vista previa": "Preview", "Deshacer": "Undo",
  "Sincronizar": "Sync", "Conectar": "Connect", "Estimación": "Estimate", "Aviso": "Notice",
  "Rendimientos": "Income items", "Transmisiones": "Disposals", "Compensaciones": "Carry-forwards",
  "Simulador de venta": "Sale simulator", "Cosecha de pérdidas": "Tax-loss harvesting", "Checklist": "Checklist",
  "Modelos 720/721": "Forms 720/721", "Patrimonio e ISGF": "Wealth tax", "Renta (ahorro)": "Income tax (savings)",
  "Proyección": "Projection", "Independencia financiera": "Financial independence", "Monte Carlo": "Monte Carlo",
  "Rebalanceo": "Rebalancing", "Aportaciones periódicas": "Recurring contributions",
};

export function translate(lang: string, s: string): string {
  return lang === "en" ? EN[s] ?? s : s;
}

export function useT() {
  const { lang } = usePrefs();
  return (s: string) => translate(lang, s);
}
