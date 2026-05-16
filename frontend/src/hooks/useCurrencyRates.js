import { useState, useEffect } from "react";
import client from "../api/client";

// Module-level singleton — fetched once, shared across all component instances
let _rates = null;
let _fetching = false;
let _listeners = new Set();

function notifyAll() {
  _listeners.forEach((fn) => fn(_rates));
}

function ensureLoaded() {
  if (_rates || _fetching) return;
  _fetching = true;
  client
    .get("/market/currency?base=USD")
    .then((res) => {
      _rates = res.data.data?.rates ?? {};
      console.log("[Currency] rates (base=USD):", _rates);
      notifyAll();
    })
    .catch((err) => {
      console.error("[Currency] fetch failed:", err?.response?.data ?? err.message);
      _fetching = false; // allow retry on next mount
    });
}

/**
 * Returns { rates } where rates = { USD: 1, EUR: 0.886, JPY: 144.5, ... }
 * Triggers a re-render in all subscribers when rates arrive.
 * Convert logic lives in App.jsx via useMemo so it reacts to both
 * rates changes AND currency changes cleanly.
 */
export function useCurrencyRates() {
  const [rates, setRates] = useState(_rates);

  useEffect(() => {
    const handler = (r) => setRates({ ...r });
    _listeners.add(handler);

    // If rates already loaded (e.g. hot-reload), sync immediately
    if (_rates) setRates({ ..._rates });
    else ensureLoaded();

    return () => _listeners.delete(handler);
  }, []);

  return { rates };
}
