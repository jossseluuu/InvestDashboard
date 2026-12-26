// UI preferences persisted in localStorage: theme, privacy mode, language, household view, display currency.
import { createContext, ReactNode, useContext, useEffect, useMemo, useState } from "react";

export type Theme = "system" | "light" | "dark";
export type Lang = "es" | "en";

export interface Prefs {
  theme: Theme;
  privacy: boolean;
  lang: Lang;
  view: string; // household | me | user:N
  currency: string; // "" = household base
}

const DEFAULTS: Prefs = { theme: "system", privacy: false, lang: "es", view: "household", currency: "" };
const KEY = "id.prefs";

interface Ctx extends Prefs {
  set: (p: Partial<Prefs>) => void;
  locale: string;
  resolvedTheme: "light" | "dark";
}

const PrefsContext = createContext<Ctx | null>(null);

function load(): Prefs {
  try {
    return { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) || "{}") };
  } catch {
    return DEFAULTS;
  }
}

export function PrefsProvider({ children }: { children: ReactNode }) {
  const [prefs, setPrefs] = useState<Prefs>(load);
  const [systemDark, setSystemDark] = useState(
    () => typeof window !== "undefined" && window.matchMedia?.("(prefers-color-scheme: dark)").matches,
  );

  useEffect(() => {
    const mq = window.matchMedia?.("(prefers-color-scheme: dark)");
    const fn = (e: MediaQueryListEvent) => setSystemDark(e.matches);
    mq?.addEventListener?.("change", fn);
    return () => mq?.removeEventListener?.("change", fn);
  }, []);

  const resolvedTheme = prefs.theme === "system" ? (systemDark ? "dark" : "light") : prefs.theme;

  useEffect(() => {
    document.documentElement.dataset.theme = resolvedTheme;
    document.documentElement.lang = prefs.lang;
    document.documentElement.classList.toggle("privacy", prefs.privacy);
  }, [resolvedTheme, prefs.lang, prefs.privacy]);

  const value = useMemo<Ctx>(
    () => ({
      ...prefs,
      resolvedTheme,
      locale: prefs.lang === "en" ? "en-GB" : "es-ES",
      set: (p) =>
        setPrefs((old) => {
          const next = { ...old, ...p };
          localStorage.setItem(KEY, JSON.stringify(next));
          return next;
        }),
    }),
    [prefs, resolvedTheme],
  );
  return <PrefsContext.Provider value={value}>{children}</PrefsContext.Provider>;
}

export function usePrefs(): Ctx {
  const c = useContext(PrefsContext);
  if (!c) throw new Error("PrefsProvider missing");
  return c;
}

/** Query params every portfolio view sends (household/me/user:N and display currency). */
export function useViewQuery() {
  const { view, currency } = usePrefs();
  return { view, currency: currency || undefined };
}
