// Who is signed in. On page load the refresh cookie (if any) is traded for an access
// token, so a reload keeps the student signed in without storing tokens in the page.

import { useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { api, refreshSession, setAccessToken, setSessionEndedHandler } from "../api/client";

type Status = "loading" | "signedIn" | "signedOut";

interface AuthValue {
  status: Status;
  signIn: (accessToken: string) => void;
  signOut: () => Promise<void>;
  /** Forget the session locally (e.g. after the account was deleted). */
  endSession: () => void;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<Status>("loading");

  const endSession = useCallback(() => {
    setAccessToken(null);
    queryClient.clear(); // never show one user's cached data to the next
    setStatus("signedOut");
  }, [queryClient]);

  useEffect(() => {
    setSessionEndedHandler(endSession);
    let active = true;
    void refreshSession().then((ok) => {
      if (active) setStatus(ok ? "signedIn" : "signedOut");
    });
    return () => {
      active = false;
    };
  }, [endSession]);

  const value = useMemo<AuthValue>(
    () => ({
      status,
      signIn: (token) => {
        setAccessToken(token);
        setStatus("signedIn");
      },
      signOut: async () => {
        try {
          await api<void>("/auth/logout", { method: "POST" });
        } finally {
          endSession();
        }
      },
      endSession,
    }),
    [status, endSession],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside <AuthProvider>");
  return value;
}
