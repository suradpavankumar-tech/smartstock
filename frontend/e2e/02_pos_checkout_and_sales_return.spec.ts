import { expect, test } from "@playwright/test";
import { API_BASE, clickSidebarTab, registerOwnerViaUi, seedProductViaApi, uniqueId } from "./helpers";

test("POS checkout with promo discount creates invoice and Sales Return restores stock", async ({ page, request }) => {
  const slug = uniqueId("posret");
  const token = await registerOwnerViaUi(page, {
    businessName: `E2E POS Store ${slug}`,
    fullName: "POS Owner",
    email: `${slug}@smartstock.in`,
    password: "StrongPassword123!",
  });

  const headers = { Authorization: `Bearer ${token}` };
  const product = await seedProductViaApi(request, token, {
    name: `E2E Rice ${slug}`,
    sku: `SKU-${slug}`,
    sellingPrice: 100,
    taxRatePercent: 0,
    initialStock: 20,
  });

  const promoRes = await request.post(`${API_BASE}/promos/`, {
    headers,
    data: {
      code: "E2ESAVE10",
      description: "10% off E2E",
      discount_type: "PERCENT",
      discount_value: 10,
      is_active: true,
    },
  });
  expect(promoRes.ok()).toBeTruthy();

  // Open POS and scan/add item to cart
  await clickSidebarTab(page, "Point of Sale (POS)");
  const searchInput = page.getByPlaceholder("Scan barcode or search product / SKU (Enter to add)...");
  await searchInput.fill(`SKU-${slug}`);
  await searchInput.press("Enter");

  await expect(page.getByText(`E2E Rice ${slug}`).first()).toBeVisible();

  // Apply promo code in POS
  await page.getByPlaceholder("Promo code (optional)").fill("E2ESAVE10");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await expect(page.getByRole("button", { name: /Remove \(-₹10\)/ })).toBeVisible();

  // Complete sale
  await page.getByRole("button", { name: /Complete Sale \(Print Receipt\)/ }).click();
  await expect(page.getByText("Sale Completed")).toBeVisible();
  await expect(page.getByText("Promo (E2ESAVE10):")).toBeVisible();
  const invoiceNumber = (await page.locator("div.bg-white\\/\\[0\\.04\\] span.font-mono").first().innerText()).trim();
  expect(invoiceNumber).toMatch(/^INV-/);

  // Close receipt modal
  await page.getByRole("button", { name: "Close invoice modal" }).click();

  // Navigate to Sales & Invoices and process Sales Return for 1 item
  await clickSidebarTab(page, "Sales & Invoices");
  await expect(page.getByText(invoiceNumber).first()).toBeVisible();
  await page.getByRole("button", { name: `Return items for ${invoiceNumber}` }).click();
  await expect(page.getByText(`Process Return — ${invoiceNumber}`)).toBeVisible();

  // Set quantity to 1 and reason
  const modal = page.locator("form").filter({ hasText: "Confirm Return" });
  await modal.locator('input[type="number"]').first().fill("1");
  await modal.locator("textarea, input[type='text']").first().fill("E2E returned unit");
  await modal.getByRole("button", { name: "Confirm Return" }).click();

  await expect(page.getByText(`Process Return — ${invoiceNumber}`)).toBeHidden();

  // Verify stock returned back to 20 (sold 1, returned 1)
  const checkProd = await request.get(`${API_BASE}/products/${product.id}`, { headers });
  expect(checkProd.ok()).toBeTruthy();
  const prodJson = await checkProd.json();
  expect(prodJson.current_stock).toBe(20);
});
