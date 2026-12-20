# SmartStock — Intelligent Inventory, Billing, Financial Analytics & AI Retail Platform

> **Engineered for independent retail & Kirana businesses in Karnataka (commencing in Haveri district)**  
> **Live App:** `https://smartstock-ps.vercel.app/`  
> Built with **FastAPI**, **SQLAlchemy + Alembic**, **Neon PostgreSQL / SQLite WAL**, **NumPy & scikit-learn**, **Google Gemini (`google-genai`)**, **React 19**, **TypeScript 6 (`strict: true`)**, **Vite 8**, and **Tailwind CSS**.

---

## 1. Executive Summary & Engineering Principles

SmartStock is a multi-tenant retail ERP and AI decision platform built to replace paper khata books, manual billing, and guesswork restocking for independent shopkeepers.

1. **Real Business Data Only:** Zero synthetic dummy records or fabricated KPIs. Every metric is computed directly from tenant-scoped database records.
2. **Strict Multi-Tenant Isolation & RBAC:** Authenticated JWT sessions (access + refresh tokens) enforce `business_id` query isolation and `OWNER` / `MANAGER` / `CASHIER` tool and route permissions.
3. **Concurrency-Safe Financials:** `Decimal`-precision monetary columns (`migration 008`), atomic sequential invoice numbering (`INV-{YYYY}-{00001}`), idempotent POS billing retries, immutable stock movement ledger, FEFO batch tracking, and Weighted Average Cost (WAC).
4. **Governed Quantitative Engines (v3.0):**
   - **Demand Forecasting v3.0:** Stockout-censored demand masking, SBC/SBA/TSB intermittent-demand router, Ridge Regression with Indian festival & payday calendar features, Damped Holt smoothing, and a 14-day data sufficiency gate.
   - **What-If Simulator v3.0:** 500-trial vectorized NumPy Monte Carlo (`P10`/`P50`/`P90`), log-log price elasticity with cannibalization haircut and break-even guardrails, plus Khata/supplier Cash Conversion Cycle (CCC) stress testing.
   - **Financial Analytics v3.0:** Period deltas, P&L waterfall, Cash Flow & GST Reserve, CCC, RBI SMA Khata ageing, and annualized GMROI SKU quadrants.
   - **SmartStock AI v3.0:** Universal Gemini Q&A with **Gemini Native Function Calling** for live store DB tools, automatic model failover (`gemini-2.5-flash` / `3.8-flash` / `3.5-flash-lite` + OpenAI fallback), WYSIWYS SHA-256 `payload_hash` approval-gated writes, currency (`₹`) groundedness verification, and `/api/v1/ai/health`.
5. **Bilingual EN / KN & Offline-First POS:** Full English and Kannada (`kn-IN`) interface with per-business offline catalog caching, optimistic stock deduction, printable offline receipts, and automatic 30s background sync retry.

---

## 2. System Architecture

```mermaid
graph TD
    subgraph Client [Frontend — React 19 + TypeScript 6 + Vite 8 + Tailwind]
        UI[20 Operational Pages · EN/KN Bilingual]
        POS[Offline-First POS Counter]
        OffSync[OfflineSyncContext · Local Queue & 30s Auto-Retry]
    end

    subgraph Edge [Vercel Edge & Serverless Services]
        Vercel[Vercel Routing · CSP & Security Headers]
    end

    subgraph Backend [Backend — FastAPI + SQLAlchemy + Alembic]
        API[21 FastAPI Routers /api/v1]
        Core[Auth, Billing, Inventory/FEFO, Purchases, Khata, GST]
        Quant[Forecasting v3.0 · Simulator v3.0 · Financial Analytics v3.0]
        AI[SmartStock AI v3.0 · Native Gemini Tool Calling + WYSIWYS Guard]
    end

    subgraph Data [Persistence & External LLMs]
        DB[(Neon PostgreSQL / SQLite WAL · Migrations 000–009)]
        LLM[Google Gemini API / OpenAI Fallback]
    end

    UI --> Vercel
    POS --> OffSync --> Vercel
    Vercel --> API
    API --> Core --> DB
    API --> Quant --> DB
    API --> AI --> DB
    AI --> LLM
```

---

## 3. Core Modules (20 Integrated Pages)

| Module | Page | Primary Functionality |
| :--- | :--- | :--- |
| **Landing & Onboarding** | `LandingPage.tsx` | Public landing page, shop registration, owner account creation, and login. |
| **Overview Dashboard** | `DashboardPage.tsx` | Live store KPIs (net sales, gross profit, inventory valuation, active SKUs). |
| **Point of Sale (POS)** | `POSPage.tsx` | Barcode search, CGST/SGST billing, cash/UPI/Khata split, thermal receipts, offline billing (`F2`). |
| **Products & Catalogue** | `ProductsPage.tsx` | SKU/barcode catalog, WAC cost & selling price, categories, CSV bulk import with dry-run preview. |
| **Stock Ledger & Batches** | `InventoryPage.tsx` | Immutable stock movements, FEFO batch/lot tracking, expiry dates, audited adjustments. |
| **Purchase Orders** | `PurchasesPage.tsx` | Full PO lifecycle (Draft, Ordered, Partial Receive, Completed) with automatic WAC recalculation. |
| **Suppliers & Vendors** | `SuppliersPage.tsx` | Distributor directory, delivery lead times, credit terms, purchase history. |
| **Sales & Invoices** | `SalesHistoryPage.tsx` | Invoice ledger, receipt reprint, partial returns, audited cancellations & restock, GSTR-1 export. |
| **Customers & Khata** | `CustomersPage.tsx` | Digital Khata credit book, FIFO payment allocations, outstanding receivables, loyalty/promos. |
| **Operating Expenses** | `ExpensesPage.tsx` | Rent, utilities, wages, freight, packaging—deducted directly into operating profit. |
| **Financial Analytics v3.0** | `AnalyticsPage.tsx` | P&L waterfall, Cash & GST Reserve, CCC, RBI SMA Khata ageing, annualized GMROI quadrants. |
| **Demand Forecasting v3.0** | `ForecastingPage.tsx` | SBC/SBA/TSB + Ridge + Damped Holt forecasts, festival/payday calendar, MAE/WAPE metrics. |
| **Reorder Engine** | `ReorderPage.tsx` | Explainable Reorder Point ($ROP = \text{Lead Time Demand} + \text{Safety Stock}$) & 1-click Draft POs. |
| **Stock Ageing** | `StockAgeingPage.tsx` | 0–30d, 31–60d, 61–90d, 90d+ ageing cohorts and locked dead-stock capital in INR. |
| **What-If Simulator v3.0** | `SimulatorPage.tsx` | 500-trial Monte Carlo stress tests for price changes, supplier delays, and demand surges. |
| **SmartStock AI v3.0** | `AgentPage.tsx` | Universal EN/KN/HI/Hinglish AI copilot with live DB tool calling, charts, and approval-gated writes. |
| **Offline Sync Status** | `SyncStatusPage.tsx` | Offline queue inspector, network heartbeat, failed-item retry/discard, manual sync trigger. |
| **Staff & Permissions** | `StaffPage.tsx` | Staff invitations and RBAC (`OWNER`, `MANAGER`, `CASHIER`). |
| **Audit Logs** | `AuditPage.tsx` | Immutable forensic audit trail with actor, timestamp, entity, and JSON snapshots. |
| **Shop Settings** | `SettingsPage.tsx` | Legal entity name, 15-digit GSTIN, address, phone, and receipt preferences. |

---

## 4. Environment Variables & AI Setup

Configure these variables in **Vercel → Project Settings → Environment Variables** (or local `backend/.env`, which `backend/app/config.py` auto-loads):

- `DATABASE_URL` — Neon PostgreSQL connection string (defaults to local `sqlite:///./smartstock.db` in development)
- `SECRET_KEY` — 32+ character random JWT signing key (enforced in production/staging)
- `GEMINI_API_KEY` — Free or paid Google AI Studio key (`https://aistudio.google.com/apikey`) to enable SmartStock AI universal Q&A and native tool calling
- `OPENAI_API_KEY` — Optional fallback LLM provider

Check live AI provider status anytime at `GET /api/v1/ai/health` (returns non-secret boolean flags and active model name).

---

## 5. Local Development & CI

### Prerequisites
- Python 3.12+
- Node.js 20+ / npm 10+

### Backend
```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Run backend tests:
```powershell
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD="1"
python -m pytest tests/ --ignore=tests/test_ai_ultra_eval_ci.py -q
```

### Frontend
```powershell
cd frontend
npm ci
npm run lint
npm run build
npm run dev
```

### Docker Compose
```bash
docker compose up --build -d
```

### Continuous Integration
GitHub Actions (`.github/workflows/ci.yml`) automatically runs the backend `pytest` suite alongside frontend `oxlint` and `tsc -b && vite build` on every push and pull request to `main`.
