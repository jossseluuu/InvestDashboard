import { createContext, useContext, useState, useMemo } from "react";
import { Routes, Route } from "react-router-dom";
import Sidebar from "./components/layout/Sidebar";
import Header from "./components/layout/Header";
import Dashboard from "./pages/Dashboard";
import Portfolio from "./pages/Portfolio";
import News from "./pages/News";
import { usePerformance } from "./hooks/usePerformance";
import { useDarkMode } from "./hooks/useDarkMode";
import { useCurrencyRates } from "./hooks/useCurrencyRates";

export const CurrencyContext = createContext({
  currency: "USD",
  setCurrency: () => {},
  rates: null,
  convert: (v) => v,
});
export function useCurrency() { return useContext(CurrencyContext); }

export default function App() {
  const { loading, refetch } = usePerformance();
  const [dark, setDark] = useDarkMode();
  const [currency, setCurrencyState] = useState(
    () => localStorage.getItem("investdashboard-currency") ?? "USD"
  );
  const { rates } = useCurrencyRates(); // loads rates once, no targetCurrency arg

  function handleCurrencyChange(c) {
    setCurrencyState(c);
    localStorage.setItem("investdashboard-currency", c);
  }

  // Rebuild convert every time currency OR rates change
  const convert = useMemo(() => {
    return (usdAmount) => {
      if (usdAmount == null) return null;
      const cur = currency.toUpperCase();
      if (cur === "USD" || !rates) return usdAmount;
      const rate = rates[cur];
      return rate ? usdAmount * rate : usdAmount;
    };
  }, [currency, rates]);

  const ctx = useMemo(
    () => ({ currency, setCurrency: handleCurrencyChange, rates, convert }),
    [currency, rates, convert] // eslint-disable-line react-hooks/exhaustive-deps
  );

  return (
    <CurrencyContext.Provider value={ctx}>
      <div className="app-shell">
        <Sidebar />
        <div className="main-content">
          <Header
            onRefresh={refetch}
            loading={loading}
            dark={dark}
            onToggleDark={() => setDark((d) => !d)}
            currency={currency}
            onCurrencyChange={handleCurrencyChange}
          />
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/portfolio" element={<Portfolio />} />
            <Route path="/news" element={<News />} />
          </Routes>
        </div>
      </div>
    </CurrencyContext.Provider>
  );
}
