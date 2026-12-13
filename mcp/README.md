# Syllabi MCP server

Lets Claude Desktop, or any other MCP client, read your Syllabi courses. Two tools, both
read-only:

| Tool | What it does |
|---|---|
| `search_documents(query, course?)` | Up to 5 passages from your documents, each with course, file and page |
| `list_deadlines(from_date, to_date)` | Your deadlines between two dates, in date order, with today's date |

The server runs on your computer. Claude Desktop starts it and talks to it over stdio. It
reaches the Syllabi API over HTTPS with a personal access token, never the database, so the
API's protections apply to every call:
- **Your data only:** every query is scoped to the token's owner.
- **Read-only:** tokens can't use any other endpoint.
- **Shared limits:** searches count toward the same 30-per-hour limit as questions in the app.
- **Deadline reads:** 120 per hour.

## Set up Claude Desktop

1. **Create a token.** In Syllabi, open **Settings → Connect Claude Desktop** and create a
   token. Copy it straight away, because it is shown only once.
2. **Install the server's dependencies.** Run `make setup` from the repository root, or
   `uv sync` in this folder.
3. **Edit Claude Desktop's config.** In Claude Desktop, open **Settings → Developer → Edit
   Config** and add:

   ```json
   {
     "mcpServers": {
       "syllabi": {
         "command": "/Users/you/.local/bin/uv",
         "args": ["--directory", "/path/to/Syllabi/mcp", "run", "syllabi-mcp"],
         "env": {
           "SYLLABI_API_URL": "http://localhost:5173/api",
           "SYLLABI_TOKEN": "syl_..."
         }
       }
     }
   }
   ```

   - **`command`:** use the full path to `uv` (run `which uv`), because desktop apps don't
     read your shell's PATH.
   - **`SYLLABI_API_URL`:** the address the web app uses for its API. Locally that is
     `http://localhost:5173/api` while `make dev` is running.
   - **HTTPS:** the server only sends the token over HTTPS. The one exception is localhost.
4. **Restart Claude Desktop.** Then ask "What's due next week?".

## Revoking a token

Press **Revoke** next to the token in Settings. It is refused from the very next call: the
API checks every token on every request. Tokens also expire on their own after 90 days.

## Development

```
uv run pytest     # tools driven by a real MCP client, against a fake API
uv run ruff check . && uv run mypy src tests
```
