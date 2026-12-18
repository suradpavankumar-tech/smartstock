import { expect, test } from "@playwright/test";
import { API_BASE, loginViaUi, registerOwnerViaUi, uniqueId } from "./helpers";

test("Cashier login enforces RBAC UI hiding and backend 403 restrictions", async ({ page, request }) => {
  const slug = uniqueId("rbac");
  const ownerToken = await registerOwnerViaUi(page, {
    businessName: `E2E RBAC Store ${slug}`,
    fullName: "RBAC Owner",
    email: `${slug}@smartstock.in`,
    password: "StrongPassword123!",
  });

  const cashierEmail = `cashier-${slug}@smartstock.in`;
  const cashierPassword = "CashierPassword123!";

  // Owner invites Cashier via API and Cashier accepts invitation
  const inviteRes = await request.post(`${API_BASE}/businesses/staff`, {
    headers: { Authorization: `Bearer ${ownerToken}` },
    data: {
      email: cashierEmail,
      full_name: "Cashier Staff",
      role: "CASHIER",
    },
  });
  expect(inviteRes.ok()).toBeTruthy();
  const inviteJson = await inviteRes.json();
  expect(inviteJson.invite_token).toBeTruthy();

  const acceptRes = await request.post(`${API_BASE}/auth/invitations/accept`, {
    data: {
      token: inviteJson.invite_token,
      full_name: "Cashier Staff",
      password: cashierPassword,
    },
  });
  expect(acceptRes.ok()).toBeTruthy();

  // Log out Owner cleanly
  await page.locator("aside").getByRole("button", { name: "Log Out" }).click();
  await expect(page.getByText("Shopkeeper Login")).toBeVisible();

  // Sign in as Cashier via UI
  const cashierToken = await loginViaUi(page, cashierEmail, cashierPassword);

  const sidebar = page.locator("aside");
  await expect(sidebar.getByRole("button", { name: "Point of Sale (POS)" })).toBeVisible();
  await expect(sidebar.getByRole("button", { name: "Sales & Invoices" })).toBeVisible();

  // Privileged tabs must be hidden for CASHIER
  await expect(sidebar.getByRole("button", { name: "Financial Analytics" })).toHaveCount(0);
  await expect(sidebar.getByRole("button", { name: "Purchase Orders" })).toHaveCount(0);
  await expect(sidebar.getByRole("button", { name: "Staff & Permissions" })).toHaveCount(0);
  await expect(sidebar.getByRole("button", { name: "Shop Settings" })).toHaveCount(0);

  // Direct backend endpoints reject CASHIER with 403
  const month = new Date().toISOString().slice(0, 7);
  const gstr3bRes = await request.get(`${API_BASE}/analytics/gstr3b-report?month=${month}`, {
    headers: { Authorization: `Bearer ${cashierToken}` },
  });
  expect(gstr3bRes.status()).toBe(403);

  const staffRes = await request.get(`${API_BASE}/businesses/staff`, {
    headers: { Authorization: `Bearer ${cashierToken}` },
  });
  expect(staffRes.status()).toBe(403);
});
