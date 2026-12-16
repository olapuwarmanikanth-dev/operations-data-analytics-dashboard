import { expect, type Page, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { backendDir, backendEnv, python } from "../playwright.config";

// README screenshots are produced by this suite, not edited by hand.
const shots = path.resolve(import.meta.dirname, "../../docs/screenshots");
mkdirSync(shots, { recursive: true });
const shot = (page: Page, name: string) => page.screenshot({ path: `${shots}/${name}.png`, fullPage: true });

const tile = (page: Page, label: string) => page.getByRole("list", { name: "Key metrics" }).locator("li", { hasText: label });

test("overview shows the same figures as the generated report", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Up to date")).toBeVisible();
  await expect(tile(page, "Order volume")).toContainText("6,792");
  await expect(tile(page, "On-time delivery rate")).toContainText("78.1%");
  await expect(tile(page, "On-time delivery rate")).toContainText("4,600 of 5,889");
  await expect(tile(page, "On-time delivery rate")).toContainText("+7.0 pp");
  await expect(tile(page, "Backlog at end of window")).toContainText("350");
  await expect(page.getByRole("img", { name: "On-time delivery rate by day" })).toBeVisible();
  await shot(page, "overview");
});

test("breakdown drill-down narrows every figure", async ({ page }) => {
  await page.goto("/?start=2026-10-01&end=2026-10-31");
  const card = page.getByRole("region", { name: /by region/ });
  await card.getByLabel("Metric").selectOption("avg_processing_hours");
  await page.getByRole("region", { name: /by region/ }).getByLabel("By").selectOption("warehouse");
  const bars = page.getByRole("region", { name: /Average processing time by warehouse/ });
  await expect(bars.getByRole("button", { name: "Filter to warehouse WH-E2" })).toBeVisible();
  await expect(tile(page, "Order volume")).toContainText("6,892");
  await shot(page, "breakdown-warehouse");
  await bars.getByRole("button", { name: "Filter to warehouse WH-E2" }).click();
  await expect(page).toHaveURL(/warehouse=WH-E2/);
  await expect(page.locator(".multi summary", { hasText: "Warehouse" })).toHaveText("Warehouse: WH-E2");
  await expect(tile(page, "Average processing time")).toContainText("34.6 h");
});

test("exception list drills to orders and the CSV export matches the table", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("link", { name: /View \d+ orders: Not shipped/ }).click();
  await expect(page).toHaveURL(/\/orders\?.*exception=stuck/);
  await expect(page.getByText(/^20 orders · page 1 of 1/)).toBeVisible();
  await page.getByLabel("Show times in").selectOption("Asia/Kolkata");
  await expect(page.getByRole("columnheader", { name: "Placed (Asia/Kolkata)" })).toBeVisible();
  await expect(page.getByRole("textbox", { name: "To" })).toHaveValue("2026-11-30");
  await shot(page, "orders-drilldown");

  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: /Export CSV/ }).click();
  const file = await (await download).path();
  const lines = readFileSync(file, "utf8").replace(/^﻿/, "").trim().split("\n");
  expect(lines[0].startsWith("order_id,placed_at,")).toBe(true);
  expect(lines).toHaveLength(21); // header + 20 rows
  expect(lines.slice(1).every((l) => /Z,/.test(l))).toBe(true); // timestamps exported in UTC
});

test("formula-like notes are neutralised in the export", async ({ request }) => {
  const response = await request.get("http://localhost:8000/api/v1/records.csv?start=2026-06-01&end=2026-11-30");
  const text = await response.text();
  const cells = text.split(/[\n,]/);
  expect(cells.some((c) => c.startsWith("'@") || c.startsWith("'+") || c.startsWith("'-") || c.startsWith('"\'='))).toBe(true);
  expect(cells.some((c) => /^"?[=+@]/.test(c))).toBe(false);
});

test("data quality traces a rejected row back to the raw file", async ({ page }) => {
  await page.goto("/quality");
  await expect(page.getByRole("row", { name: /source rows rejected for completeness/ })).toContainText("Pass");
  await page.getByRole("button", { name: "unknown_region" }).click();
  await expect(page.getByRole("heading", { name: "Rows broken by unknown_region" })).toBeVisible();
  await page.getByRole("button", { name: /^Source row \d+ of orders_2026-06.csv/ }).first().click();
  await expect(page.getByRole("region", { name: /Source row/ })).toContainText("Atlantis");
  await shot(page, "data-quality");
});

test("metric dictionary lists every KPI", async ({ page }) => {
  await page.goto("/metrics");
  await expect(page.getByRole("article")).toHaveCount(8);
  await expect(page.getByRole("article", { name: "Completion rate" })).toContainText("Right-censored");
  await shot(page, "metric-dictionary");
});

test("overview on a phone @mobile", async ({ page }) => {
  await page.goto("/");
  await expect(tile(page, "Order volume")).toContainText("6,792");
  await shot(page, "mobile-overview");
});

// Runs last (its own project): it leaves a failed run behind.
test("a failed pipeline run is shown on every page @failure", async ({ page }) => {
  const bad = path.join(os.tmpdir(), "orders_broken.csv");
  writeFileSync(bad, "order_id,customer_id\nX,Y\n");
  try {
    execFileSync(python, ["-m", "opsdash.cli", "ingest", bad], { cwd: backendDir, env: { ...process.env, ...backendEnv }, stdio: "pipe" });
  } catch {
    /* expected: the CLI exits non-zero after recording the failure */
  }
  await page.goto("/orders");
  await expect(page.getByRole("alert")).toContainText("Last pipeline run failed");
  await expect(page.getByRole("alert")).toContainText("orders_broken.csv");
  await shot(page, "failed-pipeline-banner");
});
