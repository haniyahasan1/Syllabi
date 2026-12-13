// Runs once before the tests: generate the syllabus PDF the test uploads.
import { execFileSync } from "node:child_process";
import path from "node:path";
import { API_DIR, SYLLABUS_PDF } from "./env";

export default function globalSetup(): void {
  const uv = path.join(process.env.HOME ?? "", ".local/bin/uv");
  execFileSync(uv, ["run", "python", "../web/e2e/make_syllabus.py", SYLLABUS_PDF], {
    cwd: API_DIR,
    stdio: "inherit",
  });
}
