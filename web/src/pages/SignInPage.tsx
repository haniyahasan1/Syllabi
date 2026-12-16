// Sign in with a 6-digit code sent by email. No passwords to store, leak or reset.

import { useState } from "react";
import type { FormEvent } from "react";
import { Navigate, useNavigate } from "react-router";
import { api, jsonBody } from "../api/client";
import type { TokenOut } from "../api/types";
import { useAuth } from "../auth/AuthProvider";
import { Icon } from "../components/Icon";
import { ErrorNotice } from "../components/Notice";

export function SignInPage() {
  const { status, signIn } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState<"email" | "code">("email");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  if (status === "signedIn") return <Navigate to="/" replace />;

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  const requestCode = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      await api("/auth/request-code", jsonBody("POST", { email }));
      setStep("code");
    });
  };

  const verify = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const tokens = await api<TokenOut>("/auth/verify", jsonBody("POST", { email, code }));
      signIn(tokens.access_token);
      navigate("/", { replace: true });
    });
  };

  return (
    <main className="signin" id="main">
      <h1 className="brand signin-brand">
        <span className="brand-mark">
          <Icon name="logo" size={23} />
        </span>
        Syllabi<span className="brand-dot">.</span>
      </h1>
      <p className="signin-lead">
        Your semester, <span className="accent">sorted.</span>
      </p>
      <p className="muted">Ask questions about your syllabi and keep every deadline in one place.</p>
      {step === "email" ? (
        <form onSubmit={requestCode} className="card stack">
          <label htmlFor="email">Email address</label>
          <input
            id="email"
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => setEmail(e.target.value)}
          />
          <button type="submit" className="primary" disabled={busy}>
            {busy ? "Sending…" : "Send sign-in code"}
          </button>
        </form>
      ) : (
        <form onSubmit={verify} className="card stack">
          <p>If {email} can receive email, a 6-digit code is on its way.</p>
          <label htmlFor="code">Sign-in code</label>
          <input
            id="code"
            inputMode="numeric"
            autoComplete="one-time-code"
            pattern="\d{6}"
            maxLength={6}
            required
            value={code}
            onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))}
          />
          <button type="submit" className="primary" disabled={busy}>
            {busy ? "Checking…" : "Sign in"}
          </button>
          <button type="button" className="link" onClick={() => setStep("email")}>
            Use a different email
          </button>
        </form>
      )}
      <ErrorNotice error={error} rateLimitLabel="Too many code requests." />
    </main>
  );
}
