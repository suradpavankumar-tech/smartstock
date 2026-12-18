import { APIRequestContext, expect, Page } from "@playwright/test";

export const API_BASE = "http://127.0.0.1:8199/api/v1";

export interface StoreOwnerInput {
  businessName: string;
  fullName: string;
  email: string;
  password: string;
}

export function uniqueId(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
}

export async function registerOwnerViaUi(page: Page, input: StoreOwnerInput): Promise<string> {
  await page.goto("/");
  await page.getByRole("button", { name: /New retailer\? Register your shop on SmartStock/i }).click();

  await page.getByPlaceholder("e.g. Haveri Kirana & General Store").fill(input.businessName);
  await page.getByPlaceholder("e.g. Manjunath Patil").fill(input.fullName);
  await page.getByPlaceholder("owner@yourstore.in").fill(input.email);
  await page.getByPlaceholder("••••••••••••").fill(input.password);
  await page.locator('form button[type="submit"]').click();

  await expect(page.locator("aside")).toBeVisible();
  await expect(page.getByText("Net Sales", { exact: false }).first()).toBeVisible();

  const token = await page.evaluate(() => localStorage.getItem("smartstock_token") || "");
  expect(token.length).toBeGreaterThan(20);
  return token;
}

export async function loginViaUi(page: Page, email: string, password: string): Promise<string> {
  await page.goto("/");
  await page.getByPlaceholder("owner@yourstore.in").fill(email);
  await page.getByPlaceholder("••••••••••••").fill(password);
  await page.locator('form button[type="submit"]').click();

  await expect(page.locator("aside")).toBeVisible();
  const token = await page.evaluate(() => localStorage.getItem("smartstock_token") || "");
  expect(token.length).toBeGreaterThan(20);
  return token;
}

export async function clickSidebarTab(page: Page, label: string): Promise<void> {
  await page.locator("aside").getByRole("button", { name: label }).first().click();
}

export async function seedProductViaApi(
  request: APIRequestContext,
  accessToken: string,
  opts: {
    name: string;
    sku: string;
    sellingPrice: number;
    purchaseCost?: number;
    taxRatePercent?: number;
    initialStock?: number;
  }
) {
  const headers = { Authorization: `Bearer ${accessToken}` };
  const supRes = await request.post(`${API_BASE}/suppliers/`, {
    headers,
    data: { name: `Supplier ${opts.sku}`, lead_time_days: 2 },
  });
  expect(supRes.ok()).toBeTruthy();
  const supplier = await supRes.json();

  const prodRes = await request.post(`${API_BASE}/products/`, {
    headers,
    data: {
      name: opts.name,
      sku: opts.sku,
      barcode: opts.sku,
      supplier_id: supplier.id,
      unit: "piece",
      purchase_cost: opts.purchaseCost ?? Math.round(opts.sellingPrice * 0.6),
      selling_price: opts.sellingPrice,
      tax_rate_percent: opts.taxRatePercent ?? 5.0,
      initial_stock: opts.initialStock ?? 25,
    },
  });
  expect(prodRes.ok()).toBeTruthy();
  return prodRes.json();
}
