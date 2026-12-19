import { NavLink, Outlet, useLocation } from "react-router-dom";
import { PipelineBanner } from "./PipelineBanner";

const LINKS = [
  { to: "/", label: "Overview" },
  { to: "/orders", label: "Orders" },
  { to: "/quality", label: "Data quality" },
  { to: "/metrics", label: "Metric dictionary" },
];

export function Layout() {
  const { search } = useLocation();
  // Keep filters (and the time zone) when moving between Overview and Orders.
  const keep = (to: string) => (to === "/" || to === "/orders" ? `${to}${search}` : to);
  return (
    <div className="app">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="topbar">
        <span className="brand">Operations analytics</span>
        <span className="muted small">Fictional order-fulfilment data</span>
        <nav aria-label="Main" className="nav">
          {LINKS.map((l) => (
            <NavLink key={l.to} to={keep(l.to)} end={l.to === "/"}>
              {l.label}
            </NavLink>
          ))}
        </nav>
      </header>
      <main id="main" className="main">
        <PipelineBanner />
        <Outlet />
        <footer className="app-credit">
          Created and maintained by Manikanth Olapuwar ·{" "}
          <a href="https://github.com/olapuwarmanikanth-dev/operations-data-analytics-dashboard">Source on GitHub</a> · MIT License
        </footer>
      </main>
    </div>
  );
}
