import { expect, test } from "@playwright/test";
import { registerOwnerViaUi, uniqueId } from "./helpers";

test("Owner registers store, sees dashboard telemetry, and toggles dark/light theme", async ({ page }) => {
  const slug = uniqueId("owner1");
  await registerOwnerViaUi(page, {
    businessName: `E2E Kirana ${slug}`,
    fullName: "Pavan E2E Owner",
    email: `${slug}@smartstock.in`,
    password: "StrongPassword123!",
  });

  // Dashboard telemetry visible
  await expect(page.getByText("Overview Dashboard", { exact: false }).first()).toBeVisible();
  await expect(page.getByText("Net Sales", { exact: false }).first()).toBeVisible();

  // Dark mode is default -> toggle to Light mode and back to Dark mode
  const htmlRoot = page.locator("html");
  await expect(htmlRoot).toHaveClass(/\bdark\b/);

  const themeBtn = page.locator('button[title="Toggle Theme"]');
  await themeBtn.click();
  await expect(htmlRoot).not.toHaveClass(/\bdark\b/);
  expect(await page.evaluate(() => localStorage.getItem("smartstock_theme"))).toBe("light");

  // Reload persists light theme with valid authenticated session
  await page.reload();
  await expect(page.locator("aside")).toBeVisible();
  await expect(htmlRoot).not.toHaveClass(/\bdark\b/);

  // Toggle back to Dark
  await page.locator('button[title="Toggle Theme"]').click();
  await expect(htmlRoot).toHaveClass(/\bdark\b/);
});
