import { expect, test } from "@playwright/test";
import { API_BASE, clickSidebarTab, registerOwnerViaUi, seedProductViaApi, uniqueId } from "./helpers";

test("Owner downloads GSTR-1 & GSTR-3B CSV reports and previews printable GST invoice", async ({ page, request }) => {
  const slug = uniqueId("gst");
  const token = await registerOwnerViaUi(page, {
    businessName: `E2E GST Mart ${slug}`,
    fullName: "GST Owner",
    email: `${slug}@smartstock.in`,
    password: "StrongPassword123!",
  });

  const headers = { Authorization: `Bearer ${token}` };
  const product = await seedProductViaApi(request, token, {
    name: `GST Spices ${slug}`,
    sku: `GST-${slug}`,
    sellingPrice: 200,
    taxRatePercent: 5,
    initialStock: 10,
  });

  const invRes = await request.post(`${API_BASE}/invoices/`, {
    headers,
    data: {
      customer_name: "GST Test Buyer",
      payment_method: "UPI",
      items: [{ product_id: product.id, quantity: 2, unit_price: 200 }],
    },
  });
  expect(invRes.ok()).toBeTruthy();
  const inv = await invRes.json();

  // Navigate to Financial Analytics -> GST Filing Exports
  await clickSidebarTab(page, "Financial Analytics");
  await page.getByRole("button", { name: /GST Filing Exports/ }).click();
  await expect(page.getByText("GST Filing Exports (GSTR-1 & GSTR-3B)")).toBeVisible();

  // Download GSTR-1 CSV
  const [gstr1Download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: /Download GSTR-1 CSV/ }).click(),
  ]);
  expect(gstr1Download.suggestedFilename()).toMatch(/\.csv$/i);

  // Switch to GSTR-3B Monthly & ITC tab and download GSTR-3B CSV
  await page.getByRole("button", { name: /5\. GSTR-3B Monthly & ITC/ }).click();
  await expect(page.getByText("Table 3.1", { exact: false }).first()).toBeVisible();

  const [gstr3bDownload] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: /Download GSTR-3B CSV/ }).click(),
  ]);
  expect(gstr3bDownload.suggestedFilename()).toMatch(/\.csv$/i);

  await page.getByRole("button", { name: "Close GSTR-1 Exporter" }).click();

  // Navigate to Sales & Invoices and open print preview
  await clickSidebarTab(page, "Sales & Invoices");
  await expect(page.getByText(inv.invoice_number).first()).toBeVisible();
  await page.getByRole("button", { name: `Print ${inv.invoice_number}` }).click();
  await expect(page.locator("#printable-receipt")).toBeVisible();
  await expect(page.locator("#printable-receipt")).toContainText(inv.invoice_number);
  await expect(page.locator("#printable-receipt")).toContainText("Tax Invoice");
});
