// Settings: who is signed in, Claude Desktop tokens, download all data, delete the account.

import { useState } from "react";
import { useNavigate } from "react-router";
import { api, downloadFile } from "../api/client";
import { useMe } from "../api/hooks";
import { useAuth } from "../auth/AuthProvider";
import { AccessTokens } from "../components/AccessTokens";
import { ErrorNotice } from "../components/Notice";

export function SettingsPage() {
  const me = useMe();
  const { signOut, endSession } = useAuth();
  const navigate = useNavigate();
  const [error, setError] = useState<unknown>(null);
  const [confirmText, setConfirmText] = useState("");
  const [busy, setBusy] = useState(false);

  async function deleteAccount() {
    setBusy(true);
    setError(null);
    try {
      await api<void>("/me", { method: "DELETE" });
      endSession();
      navigate("/signin", { replace: true });
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby="settings-heading">
      <h1 id="settings-heading">Settings</h1>
      <div className="card stack">
        <h2>Account</h2>
        <p>Signed in as {me.data?.email ?? "…"}</p>
        <button type="button" className="secondary" onClick={() => void signOut().then(() => navigate("/signin"))}>
          Sign out
        </button>
      </div>

      <AccessTokens />

      <div className="card stack">
        <h2>Your data</h2>
        <p className="muted">Download everything Syllabi stores about you as a JSON file.</p>
        <button
          type="button"
          className="secondary"
          onClick={() => {
            setError(null);
            downloadFile("/me/export", "syllabi-data.json").catch(setError);
          }}
        >
          Download my data
        </button>
      </div>

      <div className="card stack danger-zone">
        <h2>Delete account</h2>
        <p>This permanently deletes your account, every PDF, all search data and every deadline.</p>
        <label htmlFor="confirm-delete">Type DELETE to confirm</label>
        <input id="confirm-delete" value={confirmText} onChange={(e) => setConfirmText(e.target.value)} autoComplete="off" />
        <button type="button" className="danger" disabled={confirmText !== "DELETE" || busy} onClick={() => void deleteAccount()}>
          {busy ? "Deleting…" : "Delete my account"}
        </button>
      </div>
      <ErrorNotice error={error} rateLimitLabel="You've downloaded your data several times recently." />
    </section>
  );
}
