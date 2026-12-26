import { createContext, ReactNode, useCallback, useContext, useEffect, useState } from "react";
import { api, setUnauthorizedHandler, token } from "./api";
import type { Me } from "./types";

interface AuthCtx {
  user: Me | null;
  ready: boolean;
  login: (email: string, password: string, totp?: string) => Promise<"ok" | "totp">;
  register: (data: Record<string, string>) => Promise<void>;
  logout: () => void;
  refresh: () => Promise<void>;
}

const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);

  const logout = useCallback(() => {
    token.clear();
    setUser(null);
  }, []);

  const refresh = useCallback(async () => {
    if (!token.get()) {
      setUser(null);
      return;
    }
    try {
      setUser(await api.get<Me>("/auth/me"));
    } catch {
      token.clear();
      setUser(null);
    }
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      token.clear();
      setUser(null);
    });
    refresh().finally(() => setReady(true));
  }, [refresh]);

  const login = async (email: string, password: string, totp?: string) => {
    const r = await api.post<{ token?: string; totp_required?: boolean }>("/auth/login", { email, password, totp });
    if (r.totp_required) return "totp" as const;
    token.set(r.token!);
    await refresh();
    return "ok" as const;
  };

  const register = async (data: Record<string, string>) => {
    const r = await api.post<{ token: string }>("/auth/register", data);
    token.set(r.token);
    await refresh();
  };

  return <Ctx.Provider value={{ user, ready, login, register, logout, refresh }}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthCtx {
  const c = useContext(Ctx);
  if (!c) throw new Error("AuthProvider missing");
  return c;
}
