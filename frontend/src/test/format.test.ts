import { describe, expect, it } from "vitest";
import { date, money, pct, sign, toNum } from "../lib/format";

describe("format", () => {
  it("parses numbers and strings, rejects junk", () => {
    expect(toNum("12.5")).toBe(12.5);
    expect(toNum(null)).toBeNull();
    expect(toNum("")).toBeNull();
    expect(toNum("abc")).toBeNull();
  });
  it("formats money in es-ES", () => {
    const s = money(1234.5, "EUR", "es-ES");
    expect(s).toMatch(/1\.?234,50/);
    expect(s).toContain("€");
    expect(money(null)).toBe("—");
  });
  it("falls back for unknown currency codes", () => {
    expect(money(10, "XXXX" as string)).toContain("XXXX");
  });
  it("formats percentages with sign", () => {
    expect(pct(3.2, "es-ES", { sign: true })).toMatch(/^\+3,20 %$/);
    expect(pct(-1, "es-ES")).toMatch(/-1,00 %$/);
  });
  it("formats ISO dates without timezone drift", () => {
    expect(date("2025-01-01", "es-ES")).toBe("01/01/2025");
    expect(date(null)).toBe("—");
  });
  it("classifies sign", () => {
    expect(sign(-2)).toBe("neg");
    expect(sign("0")).toBe("zero");
    expect(sign(5)).toBe("pos");
  });
});
