import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, api, qs, setUnauthorizedHandler, token } from "../lib/api";

function mockFetch(status: number, body: unknown) {
  return vi.fn(async () => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
}

afterEach(() => {
  vi.unstubAllGlobals();
  token.clear();
});

describe("api client", () => {
  it("builds query strings skipping empty values", () => {
    expect(qs({ a: 1, b: "", c: null, d: undefined, e: "x y" })).toBe("?a=1&e=x+y");
    expect(qs()).toBe("");
  });
  it("unwraps the envelope and sends the bearer token", async () => {
    token.set("tkn");
    const f = mockFetch(200, { ok: true, data: { n: 1 } });
    vi.stubGlobal("fetch", f);
    await expect(api.get("/x", { y: 2 })).resolves.toEqual({ n: 1 });
    const [url, init] = f.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/x?y=2");
    expect((init.headers as Headers).get("Authorization")).toBe("Bearer tkn");
  });
  it("raises ApiError with the server message", async () => {
    vi.stubGlobal("fetch", mockFetch(400, { ok: false, error: "malo" }));
    await expect(api.post("/x", {})).rejects.toMatchObject({ message: "malo", status: 400 });
  });
  it("calls the unauthorized handler only on 401", async () => {
    const h = vi.fn();
    setUnauthorizedHandler(h);
    vi.stubGlobal("fetch", mockFetch(400, { ok: false, error: "x" }));
    await api.get("/x").catch(() => {});
    expect(h).not.toHaveBeenCalled();
    vi.stubGlobal("fetch", mockFetch(401, { ok: false, error: "no" }));
    await expect(api.get("/x")).rejects.toBeInstanceOf(ApiError);
    expect(h).toHaveBeenCalledOnce();
  });
});
