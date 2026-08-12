import { expect, test } from "@playwright/test";

test("operator core flow exposes landmarks, keyboard focus, and live status", async ({ page }) => {
  await page.goto("/");

  await expect(page.getByRole("main")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Rejected listings" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Plan and state timeline" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Approval inspector" })).toBeVisible();

  const listing = page.getByRole("button", { name: /Acne Cure Gel Cleanser/ });
  const start = page.getByRole("button", { name: "Inspect and plan repair" });
  await listing.focus();
  await expect(listing).toBeFocused();
  await expect(listing).toHaveAttribute("aria-pressed", "true");
  await start.focus();
  await expect(start).toBeFocused();

  await page.keyboard.press("Enter");
  await expect(page.getByRole("status")).toContainText("Evidence retrieved and plan verified");
  await expect(page.getByRole("button", { name: "Approve exact plan" })).toBeVisible();
});
