import asyncio
from contextlib import asynccontextmanager
import logging
import os
import time
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

from app.config import resolve_environment, settings, validate_runtime_security
from app.database import Base, SessionLocal, engine, ensure_tables_initialized
import app.models  # ensures all models are imported before create_all

# Routers
from app.routers import (
    auth,
    businesses,
    categories,
    products,
    inventory,
    invoices,
    purchases,
    suppliers,
    customers,
    expenses,
    analytics,
    forecasting,
    recommendations,
    reconciliation,
    simulator,
    assistant,
    agent,
    ai_ultra,
    anomalies,
    sync,
    audit,
    cash_drawer,
    promos,
)
from app.models.business import Business
from app.smartstock_ai.monitoring.proactive_engine import run_proactive_scan

# Schema initialization / governance verification runs on application startup lifecycle


def _run_proactive_monitor_tick() -> None:
    db = SessionLocal()
    try:
        businesses_list = db.query(Business).filter(Business.is_active == True).all()
        for biz in businesses_list:
            try:
                run_proactive_scan(db, biz.id, force=False)
            except Exception:
                db.rollback()
                logger.exception("Proactive scan failed for business_id=%s", biz.id)
    finally:
        db.close()


async def _proactive_monitor_loop():
    """Periodic background health evaluator for active workspaces."""
    interval = max(60, settings.AI_PROACTIVE_SCAN_INTERVAL_SEC)
    while True:
        try:
            await asyncio.to_thread(_run_proactive_monitor_tick)
        except Exception:
            logger.exception("Unhandled error in proactive monitor loop")
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_runtime_security(check_cors=True)
    if (
        resolve_environment() in ("production", "staging")
        or "PYTEST_CURRENT_TEST" not in os.environ
        or os.getenv("RUN_STARTUP_SCHEMA_INIT_IN_TEST") == "1"
    ):
        ensure_tables_initialized()
    bg_task = None
    if (
        settings.AI_ENABLE_BACKGROUND_MONITOR
        and not settings.IS_SERVERLESS
        and "PYTEST_CURRENT_TEST" not in os.environ
    ):
        bg_task = asyncio.create_task(_proactive_monitor_loop())
    try:
        yield
    finally:
        if bg_task:
            bg_task.cancel()


validate_runtime_security(check_cors=True)

_is_prod = resolve_environment() == "production"

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="SmartStock — Intelligent Inventory, Billing, Sales Analytics & Business Decision Platform for Independent Retailers in India.",
    docs_url=None if _is_prod else "/docs",
    redoc_url=None if _is_prod else "/redoc",
    lifespan=lifespan,
)

# CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.BACKEND_CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Add correlation and timing headers
@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    start_time = time.time()
    response = await call_next(request)
    process_time = time.time() - start_time
    response.headers["X-Process-Time"] = f"{process_time:.4f}s"
    return response

# Health check
@app.get("/health", tags=["System"])
@app.get(f"{settings.API_V1_STR}/health", tags=["System"])
def health_check():
    return {
        "status": "HEALTHY",
        "service": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "timezone": settings.DEFAULT_TIMEZONE,
        "currency": settings.DEFAULT_CURRENCY,
        "locale": settings.DEFAULT_LOCALE
    }

# Register all API v1 routers
prefix = settings.API_V1_STR
app.include_router(auth.router, prefix=prefix)
app.include_router(businesses.router, prefix=prefix)
app.include_router(categories.router, prefix=prefix)
app.include_router(products.router, prefix=prefix)
app.include_router(inventory.router, prefix=prefix)
app.include_router(invoices.router, prefix=prefix)
app.include_router(purchases.router, prefix=prefix)
app.include_router(suppliers.router, prefix=prefix)
app.include_router(customers.router, prefix=prefix)
app.include_router(expenses.router, prefix=prefix)
app.include_router(analytics.router, prefix=prefix)
app.include_router(forecasting.router, prefix=prefix)
app.include_router(recommendations.router, prefix=prefix)
app.include_router(reconciliation.router, prefix=prefix)
app.include_router(simulator.router, prefix=prefix)
app.include_router(assistant.router, prefix=prefix)
app.include_router(agent.router, prefix=prefix)
app.include_router(ai_ultra.router, prefix=prefix)
app.include_router(anomalies.router, prefix=prefix)
app.include_router(sync.router, prefix=prefix)
app.include_router(audit.router, prefix=prefix)
app.include_router(cash_drawer.router, prefix=prefix)
app.include_router(promos.router, prefix=prefix)
