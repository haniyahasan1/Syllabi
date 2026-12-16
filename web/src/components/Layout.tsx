// Signed-in shell, after the Syllabi Figma template: a white sidebar with the five screens,
// a top bar with the page name and "Upload syllabus", and the page itself.

import { useState } from "react";
import { NavLink, Navigate, Outlet, useLocation, useOutletContext } from "react-router";
import { useMe } from "../api/hooks";
import { useAuth } from "../auth/AuthProvider";
import { maskEmail, termName } from "../lib/format";
import { Icon } from "./Icon";
import type { IconName } from "./Icon";
import { UploadDialog } from "./UploadDialog";

const SCREENS: { to: string; label: string; icon: IconName }[] = [
  { to: "/", label: "Overview", icon: "grid" },
  { to: "/courses", label: "My syllabi", icon: "file" },
  { to: "/ask", label: "Ask Syllabi", icon: "chat" },
  { to: "/calendar", label: "Calendar", icon: "calendar" },
  { to: "/settings", label: "Settings", icon: "settings" },
];

interface ShellContext {
  openUpload: () => void;
}

/** Lets any page open the upload pop-up owned by the shell. */
export function useShell(): ShellContext {
  return useOutletContext<ShellContext>();
}

export function Layout() {
  const { status } = useAuth();
  const location = useLocation();
  const [uploading, setUploading] = useState(false);
  if (status === "loading") return <p className="centered" role="status">Loading…</p>;
  if (status === "signedOut") return <Navigate to="/signin" replace />;

  const current = SCREENS.find((s) => s.to === location.pathname) ?? SCREENS[0];
  const context: ShellContext = { openUpload: () => setUploading(true) };

  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <aside className="sidebar">
        <NavLink to="/" className="brand" aria-label="Syllabi home">
          <span className="brand-mark">
            <Icon name="logo" size={23} />
          </span>
          Syllabi<span className="brand-dot">.</span>
        </NavLink>
        <p className="sidebar-label">Workspace</p>
        <nav aria-label="Workspace">
          <ul>
            {SCREENS.map((s) => (
              <li key={s.to}>
                {/* NavLink sets aria-current="page" on the active screen for screen readers;
                    `end` keeps "/" from matching every page. */}
                <NavLink to={s.to} end={s.to === "/"}>
                  <Icon name={s.icon} size={18} />
                  <span>{s.label}</span>
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <SidebarFooter />
      </aside>
      <div className="workspace">
        <header className="topbar">
          <div className="topbar-inner">
            <p className="crumbs">
              <span className="crumbs-root">Workspace</span>
              <Icon name="chevron" size={13} />
              <span className="crumbs-current">{current?.label}</span>
            </p>
            <button type="button" className="primary" onClick={context.openUpload}>
              <Icon name="plus" size={17} />
              Upload syllabus
            </button>
          </div>
        </header>
        <main id="main" className="content" tabIndex={-1}>
          <Outlet context={context} />
        </main>
      </div>
      <UploadDialog open={uploading} onClose={() => setUploading(false)} />
    </div>
  );
}

function SidebarFooter() {
  const me = useMe();
  const email = me.data?.email;
  return (
    <div className="sidebar-footer">
      <p className="term">
        <Icon name="calendar" size={16} />
        {termName()}
        <span className="term-dot" aria-hidden="true" />
      </p>
      {email && (
        <div className="who">
          <span className="avatar" aria-hidden="true">
            {email.slice(0, 1).toUpperCase()}
          </span>
          <div>
            {/* Masked: the full address is on Settings, not on every screen. */}
            <p className="who-email">{maskEmail(email)}</p>
            <p className="muted small">Student workspace</p>
          </div>
        </div>
      )}
    </div>
  );
}
