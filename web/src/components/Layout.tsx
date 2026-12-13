// Signed-in shell: a skip link, the left sidebar with the four screens, and the page.

import { NavLink, Navigate, Outlet } from "react-router";
import { useAuth } from "../auth/AuthProvider";

const SCREENS = [
  { to: "/courses", label: "Courses" },
  { to: "/ask", label: "Ask" },
  { to: "/calendar", label: "Calendar" },
  { to: "/settings", label: "Settings" },
];

export function Layout() {
  const { status } = useAuth();
  if (status === "loading") return <p className="centered" role="status">Loading…</p>;
  if (status === "signedOut") return <Navigate to="/signin" replace />;

  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <nav className="sidebar" aria-label="Main">
        <p className="brand">Syllabi</p>
        <ul>
          {SCREENS.map((s) => (
            <li key={s.to}>
              {/* NavLink sets aria-current="page" on the active screen for screen readers. */}
              <NavLink to={s.to}>{s.label}</NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <main id="main" className="content" tabIndex={-1}>
        <Outlet />
      </main>
    </div>
  );
}
