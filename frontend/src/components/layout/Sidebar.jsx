import { NavLink } from "react-router-dom";

const NAV_ITEMS = [
  { to: "/", label: "Dashboard", icon: "▦" },
  { to: "/portfolio", label: "Portfolio", icon: "◈" },
  { to: "/news", label: "News", icon: "◎" },
];

export default function Sidebar() {
  return (
    <aside
      style={{
        width: "220px",
        minHeight: "100vh",
        background: "var(--color-surface)",
        borderRight: "1px solid var(--color-border)",
        display: "flex",
        flexDirection: "column",
        padding: "24px 0",
        flexShrink: 0,
      }}
    >
      <div
        style={{
          padding: "0 24px 32px",
          borderBottom: "1px solid var(--color-border)",
        }}
      >
        <span
          style={{
            fontSize: "16px",
            fontWeight: 600,
            color: "var(--color-text-primary)",
            letterSpacing: "-0.02em",
          }}
        >
          Invest<span style={{ color: "var(--color-accent)" }}>Dashboard</span>
        </span>
      </div>

      <nav style={{ padding: "16px 12px", flex: 1 }}>
        {NAV_ITEMS.map(({ to, label, icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/"}
            style={({ isActive }) => ({
              display: "flex",
              alignItems: "center",
              gap: "10px",
              padding: "8px 12px",
              borderRadius: "var(--radius-md)",
              color: isActive ? "var(--color-accent)" : "var(--color-text-muted)",
              background: isActive ? "rgba(37, 99, 235, 0.06)" : "transparent",
              fontWeight: isActive ? 500 : 400,
              fontSize: "14px",
              marginBottom: "2px",
              textDecoration: "none",
              transition: "all 0.12s",
            })}
          >
            <span style={{ fontSize: "16px" }}>{icon}</span>
            {label}
          </NavLink>
        ))}
      </nav>

      <div
        style={{
          padding: "16px 24px",
          borderTop: "1px solid var(--color-border)",
          fontSize: "11px",
          color: "var(--color-neutral)",
        }}
      >
        v1.0.0
      </div>
    </aside>
  );
}
