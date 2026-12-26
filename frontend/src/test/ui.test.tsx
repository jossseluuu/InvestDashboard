import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Status, Table } from "../components/ui";
import { PrefsProvider } from "../lib/prefs";

describe("ui components", () => {
  it("Status never relies on colour alone", () => {
    render(<Status level="critical">Vencido</Status>);
    const el = screen.getByText(/Vencido/);
    expect(el.closest(".status")?.className).toContain("critical");
    expect(el.closest(".status")?.textContent).toMatch(/\S+\s+Vencido/);
  });
  it("Table sorts when clicking a sortable header", () => {
    const rows = [{ id: 1, n: "b", v: 2 }, { id: 2, n: "a", v: 9 }, { id: 3, n: "c", v: 5 }];
    render(
      <PrefsProvider>
        <Table rows={rows} rowKey={(r) => r.id} cols={[{ key: "n", label: "Nombre" }, { key: "v", label: "Valor", num: true, sort: (r) => r.v }]} />
      </PrefsProvider>,
    );
    fireEvent.click(screen.getByText("Valor"));
    const first = () => screen.getAllByRole("row")[1].textContent;
    expect(first()).toContain("a"); // desc: 9 first
    fireEvent.click(screen.getByText(/Valor/));
    expect(first()).toContain("b"); // asc: 2 first
  });
  it("Table shows the empty state", () => {
    render(
      <PrefsProvider>
        <Table rows={[]} rowKey={() => 0} cols={[]} empty="Nada aquí" />
      </PrefsProvider>,
    );
    expect(screen.getByText("Nada aquí")).toBeTruthy();
  });
});
