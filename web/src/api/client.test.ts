import { ApiError, api, refreshSession, setAccessToken, setSessionEndedHandler } from "./client";

function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
}

describe("api client", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    setAccessToken(null);
  });

  it("sends the access token", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ ok: true }));
    setAccessToken("abc");
    await api("/documents");
    const headers = new Headers(fetchMock.mock.calls[0]?.[1]?.headers);
    expect(headers.get("Authorization")).toBe("Bearer abc");
  });

  it("refreshes once on 401 and retries the request", async () => {
    const fetchMock = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json({ detail: "expired" }, 401))
      .mockResolvedValueOnce(json({ access_token: "new", expires_in: 900 }))
      .mockResolvedValueOnce(json({ items: [] }));
    setAccessToken("old");

    await expect(api("/documents")).resolves.toEqual({ items: [] });
    expect(fetchMock.mock.calls.map((c) => String(c[0]))).toEqual([
      "/api/documents",
      "/api/auth/refresh",
      "/api/documents",
    ]);
    expect(new Headers(fetchMock.mock.calls[2]?.[1]?.headers).get("Authorization")).toBe("Bearer new");
  });

  it("ends the session when the refresh fails", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json({ detail: "expired" }, 401))
      .mockResolvedValueOnce(json({ detail: "no session" }, 401));
    const ended = vi.fn();
    setSessionEndedHandler(ended);

    await expect(api("/documents")).rejects.toMatchObject({ status: 401 });
    expect(ended).toHaveBeenCalledOnce();
  });

  it("shares one refresh request between concurrent callers", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValue(json({ access_token: "t", expires_in: 900 }));
    await Promise.all([refreshSession(), refreshSession(), refreshSession()]);
    expect(fetchMock).toHaveBeenCalledOnce(); // a reused refresh token would sign the user out
  });

  it("exposes Retry-After on 429s and readable validation messages", async () => {
    vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(json({ detail: "Too many requests." }, 429, { "Retry-After": "720" }))
      .mockResolvedValueOnce(json({ detail: [{ msg: "Value error, title must be 1 to 120 characters" }] }, 422));

    const limited = await api("/ask").catch((e: unknown) => e);
    expect(limited).toBeInstanceOf(ApiError);
    expect((limited as ApiError).retryAfterSeconds).toBe(720);

    const invalid = await api("/deadlines/1").catch((e: unknown) => e);
    expect((invalid as ApiError).message).toBe("title must be 1 to 120 characters");
  });
});
