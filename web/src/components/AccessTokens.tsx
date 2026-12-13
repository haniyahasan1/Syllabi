// Settings -> Connect Claude Desktop: create, copy and revoke personal access tokens for
// the Syllabi MCP server. A token is shown exactly once, right after it is created.

import { type FormEvent, useId, useState } from "react";
import { API_BASE } from "../api/client";
import { useAccessTokens, useCreateAccessToken, useRevokeAccessToken } from "../api/hooks";
import type { CreatedPersonalToken } from "../api/types";
import { formatTimestamp } from "../lib/format";
import { ErrorNotice } from "./Notice";

/** The Claude Desktop config block for this token, ready to paste. */
export function desktopConfig(token: string, apiUrl: string): string {
  const config = {
    mcpServers: {
      syllabi: {
        command: "uv",
        args: ["--directory", "/path/to/Syllabi/mcp", "run", "syllabi-mcp"],
        env: { SYLLABI_API_URL: apiUrl, SYLLABI_TOKEN: token },
      },
    },
  };
  return JSON.stringify(config, null, 2);
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      className="secondary"
      onClick={() =>
        void navigator.clipboard.writeText(text).then(() => {
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        })
      }
    >
      {copied ? "Copied" : label}
    </button>
  );
}

function NewToken({ created, onDone }: { created: CreatedPersonalToken; onDone: () => void }) {
  const config = desktopConfig(created.token, `${window.location.origin}${API_BASE}`);
  const tokenId = useId();
  return (
    <div className="notice notice-info stack" role="status">
      <p>
        <strong>Copy this token now.</strong> You won't be able to see it again.
      </p>
      <label htmlFor={tokenId}>Access token for “{created.name}”</label>
      <div className="row">
        <input id={tokenId} className="token-value" readOnly value={created.token} onFocus={(e) => e.target.select()} />
        <CopyButton text={created.token} label="Copy token" />
      </div>
      <p className="muted">
        Add this to Claude Desktop's config file (Settings → Developer → Edit Config), replacing
        <code> /path/to/Syllabi/mcp</code> with where the project lives on your computer. If Claude
        Desktop can't find <code>uv</code>, use its full path (run <code>which uv</code>).
      </p>
      <pre className="config-snippet" aria-label="Claude Desktop configuration">{config}</pre>
      <div className="row">
        <CopyButton text={config} label="Copy configuration" />
        <button type="button" onClick={onDone}>
          Done
        </button>
      </div>
    </div>
  );
}

export function AccessTokens() {
  const tokens = useAccessTokens();
  const create = useCreateAccessToken();
  const revoke = useRevokeAccessToken();
  const [name, setName] = useState("Claude Desktop");
  const [created, setCreated] = useState<CreatedPersonalToken | null>(null);

  function submit(event: FormEvent) {
    event.preventDefault();
    revoke.reset();
    create.mutate(name.trim(), { onSuccess: setCreated });
  }

  return (
    <div className="card stack" aria-labelledby="tokens-heading">
      <h2 id="tokens-heading">Connect Claude Desktop</h2>
      <p className="muted">
        An access token lets Claude Desktop (or another MCP client) search your syllabi and list your
        deadlines. It can only read, never change or delete anything, and expires after 90 days.
      </p>

      {created ? (
        <NewToken created={created} onDone={() => setCreated(null)} />
      ) : (
        <form className="row" onSubmit={submit}>
          <label htmlFor="token-name">Token name</label>
          <input
            id="token-name"
            value={name}
            maxLength={60}
            onChange={(e) => setName(e.target.value)}
            autoComplete="off"
          />
          <button type="submit" disabled={!name.trim() || create.isPending}>
            {create.isPending ? "Creating…" : "Create token"}
          </button>
        </form>
      )}
      <ErrorNotice error={create.error ?? revoke.error ?? tokens.error} rateLimitLabel="You've created many tokens today." />

      {tokens.data && tokens.data.length > 0 && (
        <ul className="token-list" aria-label="Your access tokens">
          {tokens.data.map((t) => (
            <li key={t.id} className="row spread">
              <div>
                <strong>{t.name}</strong> <code>{t.prefix}…</code>
                <div className="muted">
                  Created {formatTimestamp(t.created_at)} · expires {formatTimestamp(t.expires_at)} ·{" "}
                  {t.last_used_at ? `last used ${formatTimestamp(t.last_used_at)}` : "never used"}
                </div>
              </div>
              <button
                type="button"
                className="danger"
                aria-label={`Revoke ${t.name}`}
                disabled={revoke.isPending && revoke.variables === t.id}
                onClick={() => {
                  create.reset();
                  revoke.mutate(t.id);
                }}
              >
                Revoke
              </button>
            </li>
          ))}
        </ul>
      )}
      {tokens.data?.length === 0 && <p className="muted">No access tokens yet.</p>}
    </div>
  );
}
