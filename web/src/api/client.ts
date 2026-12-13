// Fetch wrapper for the API: adds the access token, refreshes it once on a 401, and turns
// error responses into ApiError (with the Retry-After seconds for 429s).
//
// The access token lives only in memory (never localStorage), so a script injected into
// the page can't read a long-lived credential. The refresh token is an HttpOnly cookie.

import type { TokenOut } from "./types";

export const API_BASE = "/api";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly retryAfterSeconds: number | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

let accessToken: string | null = null;
let refreshing: Promise<boolean> | null = null;
let onSessionEnded: () => void = () => {};

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function setSessionEndedHandler(handler: () => void): void {
  onSessionEnded = handler;
}

/**
 * Trade the refresh cookie for a new access token. Concurrent callers share one request:
 * refresh tokens rotate, and sending the same one twice would look like token theft to
 * the API (which then signs the user out everywhere).
 */
export function refreshSession(): Promise<boolean> {
  refreshing ??= (async () => {
    try {
      const res = await fetch(`${API_BASE}/auth/refresh`, { method: "POST" });
      if (!res.ok) {
        accessToken = null;
        return false;
      }
      accessToken = ((await res.json()) as TokenOut).access_token;
      return true;
    } catch {
      return false;
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

function withAuth(init: RequestInit): RequestInit {
  const headers = new Headers(init.headers);
  if (accessToken) headers.set("Authorization", `Bearer ${accessToken}`);
  return { ...init, headers };
}

async function toApiError(res: Response): Promise<ApiError> {
  const retry = Number(res.headers.get("Retry-After"));
  let message = `Request failed (${res.status})`;
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body.detail === "string") message = body.detail;
    // FastAPI validation errors: a list of {msg} objects.
    else if (Array.isArray(body.detail) && body.detail.length > 0) {
      const first = body.detail[0] as { msg?: unknown };
      if (typeof first.msg === "string") message = first.msg.replace(/^Value error, /, "");
    }
  } catch {
    // Not JSON: keep the generic message.
  }
  return new ApiError(res.status, message, Number.isFinite(retry) && retry > 0 ? retry : null);
}

/** fetch() against the API. Throws ApiError for any non-2xx response. */
export async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  let res = await fetch(API_BASE + path, withAuth(init));
  if (res.status === 401 && !path.startsWith("/auth/")) {
    // Access tokens last 15 minutes: refresh once and retry, otherwise the session is over.
    if (await refreshSession()) res = await fetch(API_BASE + path, withAuth(init));
    else onSessionEnded();
  }
  if (!res.ok) throw await toApiError(res);
  return res;
}

/** JSON request helper; resolves to undefined for 204 No Content. */
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(path, init);
  return (res.status === 204 ? undefined : await res.json()) as T;
}

export function jsonBody(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

/** Download an authenticated response as a file (e.g. .ics or the data export). */
export async function downloadFile(path: string, filename: string): Promise<void> {
  const blob = await (await apiFetch(path)).blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
