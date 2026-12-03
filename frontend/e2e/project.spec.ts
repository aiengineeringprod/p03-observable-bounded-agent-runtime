import { expect, test } from "@playwright/test";
import type { Page } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { join } from "node:path";

const screenshotDirectory = process.env.P03_SCREENSHOT_DIR ||
  fileURLToPath(new URL("../../docs/screenshots", import.meta.url));

/** Waits until the run list shows a finished run with the expected reason. */
async function expectReason(page: Page, reason: string) {
  await expect(page.locator(".outcome-line").first()).toContainText(reason, { timeout: 25000 });
}

test("runs bounded agents, shows the timeline, budgets and trace, and documents the runtime", async ({ page }) => {
  const key = process.env.P03_OPERATOR_KEY;
  if (!key) throw new Error("P03_OPERATOR_KEY is required for end-to-end testing");
  const failures: string[] = [];
  page.on("pageerror", (error) => failures.push(error.message));

  await page.goto("/");
  await page.getByLabel("API key", { exact: true }).fill(key);
  await page.getByRole("button", { name: "Connect", exact: true }).click();
  await expect(page.getByText("Connected workspace")).toBeVisible();

  // Happy path with a verified answer.
  await page.getByRole("button", { name: "Start run", exact: true }).click();
  await expect(page.locator(".timeline")).toBeVisible();
  await expectReason(page, "Completed");
  await expect(page.locator('.bar[data-span="tool.policy_lookup"]')).toHaveCount(1);
  await expect(page.locator(".answer-box")).toContainText("1.5 days");
  await page.screenshot({ path: join(screenshotDirectory, "run-lab.png"), fullPage: true });

  // Transient failures retried within the limit.
  await page.getByLabel("Scenario").selectOption("transient-retry");
  await page.getByRole("button", { name: "Start run", exact: true }).click();
  await expectReason(page, "Completed");
  await expect(page.locator('[data-meter="retries"]')).toContainText("2 of");
  await page.screenshot({ path: join(screenshotDirectory, "budgets-and-retries.png"), fullPage: true });

  // Runaway loop stops at the budget with a reason, not forever.
  await page.getByLabel("Scenario").selectOption("runaway-loop");
  await page.getByRole("button", { name: "Start run", exact: true }).click();
  await expectReason(page, "Budget exhausted");
  await expect(page.locator('[data-meter="tool_calls"]')).toContainText("4 of 4");

  // Runs history and trace waterfall.
  await page.getByRole("button", { name: "Runs", exact: true }).click();
  await page.locator(".history-table tbody tr").first().getByRole("button").first().click();
  await expect(page.locator(".trace-table")).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "runs-trace.png"), fullPage: true });

  // Operations: percentiles, reasons, tool roles and scenario catalogue.
  await page.getByRole("button", { name: "Operations", exact: true }).click();
  await expect(page.getByText("P95 LATENCY")).toBeVisible();
  await expect(page.locator(".reasons-card")).toContainText("Budget exhausted");
  await page.screenshot({ path: join(screenshotDirectory, "operations.png"), fullPage: true });

  // Knowledge Base pages.
  await page.getByRole("button", { name: "About this Project", exact: true }).click();
  await expect(page.getByRole("heading", { name: /Every run stops for a reason/ })).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "knowledge-base.png"), fullPage: true });
  await page.getByRole("button", { name: "Code Explained", exact: true }).click();
  await expect(page.locator(".source-code")).toContainText("def build_graph", { timeout: 10000 });
  await page.screenshot({ path: join(screenshotDirectory, "code-explained.png"), fullPage: true });
  await page.getByRole("button", { name: "API Explorer", exact: true }).click();
  await expect(page.locator(".api-list")).toContainText("/api/v1/runs", { timeout: 10000 });
  await page.screenshot({ path: join(screenshotDirectory, "api-explorer.png"), fullPage: true });

  // Check My Understanding at the bottom of the left menu.
  await page.getByRole("button", { name: "Check My Understanding", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Check My Understanding" })).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "understanding.png"), fullPage: true });

  expect(failures).toEqual([]);
});

test("stays usable at phone width", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(page.getByLabel("API key", { exact: true })).toBeVisible();
  await page.screenshot({ path: join(screenshotDirectory, "mobile.png"), fullPage: true });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
});
