// Consistent error/info boxes. Errors use role="alert" so screen readers announce them.

import { ApiError } from "../api/client";
import { retryText } from "../lib/format";

export function errorMessage(error: unknown, rateLimitLabel = "You've hit a limit."): string {
  if (error instanceof ApiError) {
    if (error.status === 429) return `${rateLimitLabel} ${retryText(error.retryAfterSeconds)}`;
    return error.message;
  }
  return error instanceof Error ? error.message : "Something went wrong.";
}

export function ErrorNotice({ error, rateLimitLabel }: { error: unknown; rateLimitLabel?: string }) {
  if (!error) return null;
  return (
    <p className="notice notice-error" role="alert">
      {errorMessage(error, rateLimitLabel)}
    </p>
  );
}
