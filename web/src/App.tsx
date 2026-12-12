import { useEffect, useState } from "react";

type ApiStatus = "checking" | "ok" | "down";

// Placeholder screen for Milestone 0: proves the web app can reach the API through the Vite proxy.
// The real Sign in / Courses / Ask / Calendar / Settings screens arrive in Milestone 5.
export function App() {
  const [status, setStatus] = useState<ApiStatus>("checking");

  useEffect(() => {
    // AbortController cancels the request if the component unmounts (avoids state updates after unmount).
    const controller = new AbortController();
    fetch("/api/health", { signal: controller.signal })
      .then((res) => setStatus(res.ok ? "ok" : "down"))
      .catch((err: unknown) => {
        if (!(err instanceof DOMException && err.name === "AbortError")) setStatus("down");
      });
    return () => controller.abort();
  }, []);

  return (
    <main>
      <h1>Syllabi</h1>
      <p>
        API status: <strong>{status}</strong>
      </p>
    </main>
  );
}
