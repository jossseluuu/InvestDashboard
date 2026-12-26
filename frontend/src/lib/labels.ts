// Human labels for API enums (Spanish; English through i18n where it matters).

export const ACCOUNT_TYPES: Record<string, string> = {
  checking: "Cuenta corriente", savings: "Cuenta remunerada / ahorro", broker: "Bróker / valores",
  fund_platform: "Plataforma de fondos", crypto_exchange: "Exchange cripto", crypto_wallet: "Monedero cripto propio",
  pension: "Plan de pensiones / EPSV", cash: "Efectivo", real_estate: "Inmuebles", crowdlending: "Crowdlending / P2P",
  insurance: "Seguros de ahorro", loan: "Préstamos e hipotecas", credit_card: "Tarjeta de crédito", other: "Otros bienes",
};

export const ASSET_KINDS: Record<string, string> = {
  stock: "Acción", etf: "ETF", fund: "Fondo de inversión", money_market_fund: "Fondo monetario",
  bond_fund: "Fondo de renta fija", bond: "Bono / obligación", bill: "Letra del Tesoro", deposit: "Depósito a plazo",
  crypto: "Criptomoneda", commodity: "Materia prima / oro", pension: "Plan de pensiones", insurance: "Seguro de ahorro / unit linked",
  real_estate: "Inmueble", vehicle: "Vehículo", collectible: "Coleccionable / arte", private_equity: "Participación privada / startup",
  p2p: "Préstamo P2P / crowdlending", loan_given: "Préstamo concedido", mortgage: "Hipoteca", loan: "Préstamo",
  credit_card_debt: "Deuda de tarjeta", other: "Otro",
};

export const ASSET_CLASSES: Record<string, string> = {
  cash: "Liquidez", cash_equivalent: "Equivalentes de liquidez", fixed_income: "Renta fija", equity: "Renta variable",
  crypto: "Cripto", commodity: "Materias primas", pension: "Pensiones", insurance: "Seguros", real_estate: "Inmobiliario",
  alternative: "Alternativos", liability: "Deudas", other: "Otros",
};

export const TX_TYPES: Record<string, string> = {
  deposit: "Ingreso en cuenta", withdrawal: "Retirada", income: "Ingreso (nómina, etc.)", expense: "Gasto",
  transfer_in: "Traspaso recibido", transfer_out: "Traspaso enviado", buy: "Compra", sell: "Venta",
  dividend: "Dividendo", interest: "Intereses", coupon: "Cupón", fee: "Comisión", tax: "Impuesto",
  tax_refund: "Devolución de impuestos", split: "Split / contrasplit", swap_out: "Permuta (sale)", swap_in: "Permuta (entra)",
  fund_transfer_out: "Traspaso de fondo (sale)", fund_transfer_in: "Traspaso de fondo (entra)", maturity: "Vencimiento / amortización",
  contribution: "Aportación", benefit: "Prestación / rescate", loan_disbursement: "Disposición de préstamo",
  loan_payment: "Cuota de préstamo", write_off: "Fallido / baja", staking_reward: "Recompensa staking",
  airdrop: "Airdrop", rent: "Alquiler cobrado", opening_balance: "Saldo inicial", balance_adjustment: "Ajuste de saldo",
};

export const LIQUIDITY: Record<string, string> = {
  immediate: "Inmediata", days: "Días", weeks: "Semanas", months: "Meses", illiquid: "Ilíquido", locked: "Bloqueado",
};

export const DOC_CATEGORIES: Record<string, string> = {
  tax_certificate: "Certificado fiscal de la entidad", aeat: "Datos fiscales AEAT", statement: "Extracto",
  contract: "Contrato", receipt: "Justificante / recibo", deed: "Escritura", insurance_policy: "Póliza de seguro",
  pension_certificate: "Certificado de plan de pensiones", withholding: "Certificado de retenciones",
  declaration: "Declaración presentada", other: "Otro",
};

export const ALERT_KINDS: Record<string, string> = {
  price_above: "Precio por encima de", price_below: "Precio por debajo de", change_pct: "Variación diaria superior a",
  maturity: "Vencimientos próximos", rebalance: "Desviación de la cartera objetivo", net_worth_below: "Patrimonio por debajo de",
  cash_below: "Liquidez por debajo de", budget_exceeded: "Presupuesto superado",
};

export const EVENT_TYPES: Record<string, string> = {
  tax_deadline: "Plazo fiscal", loan_payment: "Cuota de préstamo", contribution: "Aportación periódica", maturity: "Vencimiento",
  coupon: "Cupón", dividend: "Dividendo", interest: "Intereses", earnings: "Resultados", rent: "Alquiler",
};

export const label = (map: Record<string, string>, k: string | null | undefined) => (k ? map[k] ?? k : "—");
