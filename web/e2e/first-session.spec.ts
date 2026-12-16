// The whole first session from the spec: sign in, upload, confirm a deadline, ask, open a
// citation. Runs against the real API, worker, Postgres, Redis and LocalStack S3/SQS, with
// the offline AI stand-ins so it is free and deterministic.
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { API_PORT, OUTBOX, SYLLABUS_PDF } from "./env";

function latestCode(maskedEmail: string): string | undefined {
  const lines = readFileSync(OUTBOX, "utf-8").trim().split("\n").filter(Boolean);
  const entries = lines.map((l) => JSON.parse(l) as { to: string; code: string });
  return entries.reverse().find((e) => e.to === maskedEmail)?.code;
}

/** Automated WCAG 2 A/AA check (labels, contrast, roles, landmarks) of the current screen. */
async function expectAccessible(page: Page, screen: string): Promise<void> {
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa"]).analyze();
  const problems = results.violations.map((v) => `${screen}: ${v.id} (${v.nodes.length}) ${v.help}`);
  expect(problems).toEqual([]);
}

test("first session: sign in, upload, confirm a deadline, ask, open a citation", async ({ page }) => {
  // 1. Sign in with the emailed code.
  await page.goto("/");
  await expect(page).toHaveURL(/\/signin$/);
  await page.getByLabel("Email address").fill("maya@example.edu");
  await page.getByRole("button", { name: "Send sign-in code" }).click();
  await expect(page.getByLabel("Sign-in code")).toBeVisible();
  await expectAccessible(page, "sign in");
  let code: string | undefined;
  await expect.poll(() => (code = latestCode("m***@example.edu"))).toBeTruthy();
  await page.getByLabel("Sign-in code").fill(code ?? "");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: /Your semester,\s*sorted\./ })).toBeVisible();
  await expectAccessible(page, "overview");

  // 2. Upload a syllabus straight to S3 from the top-bar pop-up; My syllabi then shows
  //    Processing -> Ready -> deadlines found.
  await page.getByRole("button", { name: "Upload syllabus" }).click();
  const upload = page.getByRole("dialog", { name: "Upload a syllabus" });
  await upload.locator("#file").setInputFiles(SYLLABUS_PDF);
  await upload.getByLabel("Course name").fill("PSYC 1010");
  await upload.getByRole("button", { name: "Add syllabus" }).click();
  await expect(page.getByRole("heading", { name: "My syllabi" })).toBeVisible();
  await expect(page.getByText("Ready · 2 deadlines found")).toBeVisible({ timeout: 60_000 });
  await expectAccessible(page, "my syllabi");

  // 3. Review and confirm a deadline on the calendar.
  await page.getByRole("link", { name: "Calendar" }).click();
  await expect(page.getByText("2 deadlines to review")).toBeVisible();
  await page.getByRole("button", { name: "Confirm Essay 1" }).click();
  await expect(page.locator(".deadline", { hasText: "Essay 1" }).getByText("Confirmed", { exact: true })).toBeVisible();
  await expect(page.getByText("1 deadline to review")).toBeVisible();
  await expectAccessible(page, "calendar");

  // 4. Ask a question; the answer cites the syllabus.
  await page.getByRole("link", { name: "Ask Syllabi" }).click();
  await page.getByLabel("Your question").fill("When is the midterm exam?");
  await page.getByRole("button", { name: "Ask" }).click();
  await expect(page.locator(".answer")).toContainText("The midterm exam is on");
  await expectAccessible(page, "ask");

  // 5. Open the citation: the PDF opens at the cited page with the passage highlighted.
  await page.getByRole("button", { name: "Source 1: PSYC 1010, page 1" }).click();
  const dialog = page.getByRole("dialog", { name: "PSYC 1010, page 1" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText("Page 1 of 1")).toBeVisible();
  await expect(dialog.locator("mark.pdf-highlight").first()).toBeVisible({ timeout: 30_000 });

  // Keyboard: Escape closes the dialog.
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();

  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page.getByText("Signed in as maya@example.edu")).toBeVisible();
  await expectAccessible(page, "settings");

  // 6. Milestone 6: create an access token for Claude Desktop, use it the way the MCP server
  //    does (straight against the API), then revoke it and check it is refused.
  await page.getByRole("button", { name: "Create token" }).click();
  const token = await page.getByLabel(/Access token for/).inputValue();
  expect(token).toMatch(/^syl_/);
  await expectAccessible(page, "settings with a new token");

  const mcpDeadlines = (t: string) =>
    page.request.get(`http://localhost:${API_PORT}/mcp/deadlines`, {
      headers: { Authorization: `Bearer ${t}` },
      params: { from_date: "2000-01-01", to_date: "2100-12-31" },
    });
  const before = await mcpDeadlines(token);
  expect(before.status()).toBe(200);
  expect((await before.json()).items.map((d: { title: string }) => d.title)).toContain("Essay 1");

  await page.getByRole("button", { name: "Done" }).click();
  await page.getByRole("button", { name: "Revoke Claude Desktop" }).click();
  await expect(page.getByText("No access tokens yet.")).toBeVisible();
  expect((await mcpDeadlines(token)).status()).toBe(401);
});
