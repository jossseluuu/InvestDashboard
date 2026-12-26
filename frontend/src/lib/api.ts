// Thin fetch client for the Flask API. Every response is an envelope {ok, data, error}.
// The bearer token lives in localStorage; downloads (PDF/CSV/backup/documents) are fetched as blobs because a
// plain <a href> would not carry the Authorization header.

const TOKEN_KEY = "id.token";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export const token = {
  get: () => localStorage.getItem(TOKEN_KEY),
  set: (t: string) => localStorage.setItem(TOKEN_KEY, t),
  clear: () => localStorage.removeItem(TOKEN_KEY),
};

let onUnauthorized: () => void = () => {};
export function setUnauthorizedHandler(fn: () => void) {
  onUnauthorized = fn;
}

export type Query = Record<string, string | number | boolean | null | undefined>;

export function qs(params?: Query): string {
  if (!params) return "";
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}

function headers(extra?: HeadersInit): Headers {
  const h = new Headers(extra);
  const t = token.get();
  if (t) h.set("Authorization", `Bearer ${t}`);
  return h;
}

async function handle<T>(res: Response): Promise<T> {
  let body: { ok?: boolean; data?: T; error?: string } | null = null;
  try {
    body = await res.json();
  } catch {
    /* non-JSON */
  }
  if (res.status === 401) {
    onUnauthorized();
    throw new ApiError(body?.error || "Sesión caducada", 401);
  }
  if (!res.ok || !body || body.ok === false) {
    throw new ApiError(body?.error || `Error ${res.status}`, res.status);
  }
  return body.data as T;
}

export async function request<T = unknown>(method: string, path: string, data?: unknown, query?: Query): Promise<T> {
  const init: RequestInit = { method, headers: headers() };
  if (data instanceof FormData) {
    init.body = data;
  } else if (data !== undefined) {
    (init.headers as Headers).set("Content-Type", "application/json");
    init.body = JSON.stringify(data);
  }
  const res = await fetch(`/api${path}${qs(query)}`, init);
  return handle<T>(res);
}

export const api = {
  get: <T = unknown>(path: string, query?: Query) => request<T>("GET", path, undefined, query),
  post: <T = unknown>(path: string, data?: unknown, query?: Query) => request<T>("POST", path, data ?? {}, query),
  put: <T = unknown>(path: string, data?: unknown) => request<T>("PUT", path, data ?? {}),
  del: <T = unknown>(path: string, query?: Query) => request<T>("DELETE", path, undefined, query),
  upload: <T = unknown>(path: string, fields: Record<string, string | Blob | undefined | null>) => {
    const fd = new FormData();
    for (const [k, v] of Object.entries(fields)) if (v !== undefined && v !== null) fd.append(k, v);
    return request<T>("POST", path, fd);
  },
};

/** Fetch a protected file and hand it to the browser (download or open in a new tab). */
export async function download(path: string, query?: Query, opts: { open?: boolean } = {}): Promise<void> {
  const res = await fetch(`/api${path}${qs(query)}`, { headers: headers() });
  if (!res.ok) {
    let msg = `Error ${res.status}`;
    try {
      msg = (await res.json()).error || msg;
    } catch {
      /* ignore */
    }
    if (res.status === 401) onUnauthorized();
    throw new ApiError(msg, res.status);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const cd = res.headers.get("Content-Disposition") || "";
  const name = /filename="?([^";]+)"?/.exec(cd)?.[1] || path.split("/").pop() || "archivo";
  if (opts.open) {
    window.open(url, "_blank", "noopener");
  } else {
    const a = document.createElement("a");
    a.href = url;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
  }
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
