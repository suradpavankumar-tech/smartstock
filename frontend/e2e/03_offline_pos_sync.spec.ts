import { expect, test } from "@playwright/test";
import { API_BASE, clickSidebarTab, registerOwnerViaUi, seedProductViaApi, uniqueId } from "./helpers";

test("Offline POS queues invoice while offline and syncs on reconnect", async ({ context, page, request }) => {
  const slug = uniqueId("offline");
  const token = await registerOwnerViaUi(page, {
    businessName: `E2E Offline Store ${slug}`,
    fullName: "Offline Owner",
    email: `${slug}@smartstock.in`,
    password: "StrongPassword123!",
  });

  await seedProductViaApi(request, token, {
    name: `Offline Sugar ${slug}`,
    sku: `OFF-${slug}`,
    sellingPrice: 50,
    taxRatePercent: 0,
    initialStock: 15,
  });

  // Pre-warm lazy SyncStatusPage chunk while online (in dev mode Vite loads route chunks on demand)
  await clickSidebarTab(page, "Offline Sync Status");
  await expect(page.getByText("Queue is empty.")).toBeVisible();

  await clickSidebarTab(page, "Point of Sale (POS)");
  const searchInput = page.getByPlaceholder("Scan barcode or search product / SKU (Enter to add)...");
  await expect(searchInput).toBeVisible();
  await searchInput.fill(`OFF-${slug}`);
  await searchInput.press("Enter");
  await expect(page.getByText(`Offline Sugar ${slug}`).first()).toBeVisible();

  // Simulate device loss of connectivity
  await context.setOffline(true);
  await page.evaluate(() => window.dispatchEvent(new Event("offline")));

  await page.getByRole("button", { name: /Complete Sale \(Print Receipt\)/ }).click();
  await expect(page.getByText("Offline mode: invoice queued for automatic cloud sync.")).toBeVisible();

  // Inspect Offline Sync queue shows 1 pending transaction
  await clickSidebarTab(page, "Offline Sync Status");
  await expect(page.getByText("Disconnected (Offline)")).toBeVisible();
  await expect(page.getByText("Pending Queue Length").locator("..")).toContainText("1");

  // Restore connectivity and verify queued sale synchronizes cleanly
  await context.setOffline(false);
  await page.evaluate(() => window.dispatchEvent(new Event("online")));

  const syncBtn = page.getByRole("button", { name: "Sync Pending Queue" });
  if (await syncBtn.isEnabled().catch(() => false)) {
    await syncBtn.click();
  }

  await expect(page.getByText("Queue is empty.")).toBeVisible();

  // Verify backend received the synced invoice
  const invRes = await request.get(`${API_BASE}/invoices/`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  expect(invRes.ok()).toBeTruthy();
  const invoices = await invRes.json();
  expect(invoices.length).toBeGreaterThanOrEqual(1);
});
