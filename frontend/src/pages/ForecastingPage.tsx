import React, { useState, useEffect, useMemo } from "react";
import { ProductForecastReport, ForecastItemDetail, ForecastActionStatus } from "../types";
import { api } from "../services/api";
import { useLanguage } from "../context/LanguageContext";
import { EmptyState } from "../components/EmptyState";
import { getErrorMessage } from "../utils/errors";
import { ForecastDetailDrawer } from "../features/forecasting/ForecastDetailDrawer";
import {
  Sparkles,
  RefreshCw,
  Search,
  ShoppingCart,
  ArrowRight,
  AlertCircle,
  Clock,
  CheckCircle2,
  AlertTriangle,
  Truck,
  TrendingUp,
  TrendingDown,
  ChevronRight,
  Filter,
} from "lucide-react";
import { NavItemKey } from "../components/Sidebar";

interface ForecastingPageProps {
  onNavigateTab?: (tab: NavItemKey) => void;
}

type ActionTab = "ALL" | ForecastActionStatus;

export const ForecastingPage: React.FC<ForecastingPageProps> = ({ onNavigateTab }) => {
  const { t, language } = useLanguage();
  const isKn = language === "kn";

  const [reports, setReports] = useState<ProductForecastReport[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedDetail, setSelectedDetail] = useState<ForecastItemDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailHorizon, setDetailHorizon] = useState<number>(7);

  // Simple shopkeeper filters
  const [activeTab, setActiveTab] = useState<ActionTab>("ALL");
  const [searchQuery, setSearchQuery] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [selectedHorizon, setSelectedHorizon] = useState<7 | 14 | 30>(7);

  const fetchOverview = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await api.getForecastingOverview();
      setReports(data);
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Failed to load demand forecast"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchOverview();
  }, []);

  const handleOpenDetail = async (productId: number, horizon: number = selectedHorizon) => {
    setDetailLoading(true);
    setDetailHorizon(horizon);
    try {
      const detail = await api.getProductForecastDetail(productId, horizon);
      setSelectedDetail(detail);
    } catch (err: unknown) {
      alert(getErrorMessage(err, "Failed to load item forecast"));
    } finally {
      setDetailLoading(false);
    }
  };

  const handleSwitchDetailHorizon = async (horizon: number) => {
    if (!selectedDetail) return;
    setDetailHorizon(horizon);
    try {
      const detail = await api.getProductForecastDetail(selectedDetail.product_id, horizon);
      setSelectedDetail(detail);
    } catch (err: unknown) {
      console.error(err);
    }
  };

  const categories = useMemo(
    () => Array.from(new Set(reports.map((r) => r.category_name || "General"))).sort(),
    [reports]
  );

  // Action bucket counts
  const counts = useMemo(() => {
    let orderToday = 0;
    let orderSoon = 0;
    let healthy = 0;
    let expiryRisk = 0;
    let totalOrderCost = 0;

    for (const r of reports) {
      const st = r.action_status || "HEALTHY";
      if (st === "ORDER_TODAY") {
        orderToday += 1;
        totalOrderCost += r.estimated_order_cost || 0;
      } else if (st === "ORDER_SOON") {
        orderSoon += 1;
      } else if (st === "EXPIRY_RISK") {
        expiryRisk += 1;
      } else if (st === "HEALTHY") {
        healthy += 1;
      }
    }
    return { orderToday, orderSoon, healthy, expiryRisk, totalOrderCost };
  }, [reports]);

  const filteredReports = useMemo(() => {
    return reports.filter((r) => {
      if (activeTab !== "ALL" && (r.action_status || "HEALTHY") !== activeTab) {
        return false;
      }
      if (categoryFilter !== "ALL" && (r.category_name || "General") !== categoryFilter) {
        return false;
      }
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase();
        const matchName = r.product_name.toLowerCase().includes(q);
        const matchSku = r.sku ? r.sku.toLowerCase().includes(q) : false;
        const matchCat = r.category_name ? r.category_name.toLowerCase().includes(q) : false;
        if (!matchName && !matchSku && !matchCat) return false;
      }
      return true;
    });
  }, [reports, activeTab, categoryFilter, searchQuery]);

  const getHorizonDemand = (r: ProductForecastReport) => {
    if (selectedHorizon === 7) return r.forecast_7d ?? 0;
    if (selectedHorizon === 14) return r.forecast_14d ?? 0;
    return r.forecast_30d ?? 0;
  };

  const renderRunwayPill = (r: ProductForecastReport) => {
    if (r.action_status === "EXPIRY_RISK" && r.nearest_expiry_days !== undefined && r.nearest_expiry_days !== null) {
      return (
        <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-bold bg-purple-50 dark:bg-purple-950/40 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-800">
          <AlertTriangle className="w-3 h-3" />
          {r.nearest_expiry_days <= 0 ? (isKn ? "ಅವಧಿ ಮುಗಿದಿದೆ" : "Expired") : `Expires ${r.nearest_expiry_days}d`}
        </span>
      );
    }
    const days = r.stockout_risk_days;
    if (r.action_status === "NO_DATA" || days === undefined) {
      return <span className="text-xs text-slate-400">—</span>;
    }
    if (days >= 90) {
      return (
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
          90+ days
        </span>
      );
    }
    if (r.action_status === "ORDER_TODAY" || days <= 4) {
      return (
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-rose-50 dark:bg-rose-950/40 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800">
          ~{Math.max(0, Math.round(days))} days
        </span>
      );
    }
    if (r.action_status === "ORDER_SOON" || days <= 14) {
      return (
        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-amber-50 dark:bg-amber-950/40 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
          ~{Math.round(days)} days
        </span>
      );
    }
    return (
      <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
        ~{Math.round(days)} days
      </span>
    );
  };

  return (
    <div className="space-y-5">
      {/* Clean Top Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-emerald-500/20 to-brand-500/20 border border-emerald-500/30 text-emerald-600 dark:text-emerald-400 flex items-center justify-center shrink-0">
            <Sparkles className="w-4.5 h-4.5" />
          </div>
          <div>
            <h1 className="text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
              {t("navForecasting")}
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400">
              {isKn
                ? "ಮುಂದೆ ಏನು ಖಾಲಿಯಾಗುತ್ತದೆ, ಎಷ್ಟು ಆರ್ಡರ್ ಮಾಡಬೇಕು ಎಂಬ ಸರಳ ಮಾರ್ಗದರ್ಶಿ"
                : "What will run out next, how much to order, and what to clear before expiry"}
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {onNavigateTab && (
            <button
              onClick={() => onNavigateTab("reorder")}
              className="flex items-center gap-1.5 px-3.5 py-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl text-xs font-bold transition-all shadow-sm"
            >
              <ShoppingCart className="w-3.5 h-3.5" />
              <span>{isKn ? "ಆಟೋ ಆರ್ಡರ್" : "Auto Reorder"}</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          )}

          {/* Horizon Selector */}
          <div className="flex items-center bg-slate-100 dark:bg-slate-800 p-1 rounded-xl border border-slate-200 dark:border-slate-700 text-xs font-medium">
            {([7, 14, 30] as const).map((h) => (
              <button
                key={h}
                onClick={() => setSelectedHorizon(h)}
                className={`px-3 py-1 rounded-lg transition-all ${
                  selectedHorizon === h
                    ? "bg-white dark:bg-slate-900 text-brand-600 dark:text-brand-400 shadow-sm font-bold"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
                }`}
              >
                {isKn ? `${h} ದಿನ` : `${h}d`}
              </button>
            ))}
          </div>

          <button
            onClick={fetchOverview}
            disabled={loading}
            className="p-2 text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200 border border-slate-200 dark:border-slate-700 rounded-xl hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors"
            title={t("refresh")}
          >
            <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {/* 4 Action-First Interactive Filter Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <button
          type="button"
          onClick={() => setActiveTab(activeTab === "ORDER_TODAY" ? "ALL" : "ORDER_TODAY")}
          className={`text-left rounded-2xl p-4 border transition-all ${
            activeTab === "ORDER_TODAY"
              ? "bg-rose-50 dark:bg-rose-950/40 border-rose-400 dark:border-rose-600 ring-2 ring-rose-500/20"
              : "bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 hover:border-rose-300 dark:hover:border-rose-800"
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-rose-600 dark:text-rose-400">
              {isKn ? "ಇಂದೇ ಆರ್ಡರ್ ಮಾಡಿ" : "Order Today"}
            </span>
            <AlertCircle className="w-4 h-4 text-rose-500" />
          </div>
          <div className="text-2xl font-bold font-mono text-slate-900 dark:text-white mt-1.5">
            {counts.orderToday}
          </div>
          <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
            {counts.totalOrderCost > 0
              ? `Est. ₹${Math.round(counts.totalOrderCost).toLocaleString("en-IN")} PO`
              : isKn
              ? "ತುರ್ತು ಮರುಪೂರಣ"
              : "Will run out before delivery"}
          </div>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab(activeTab === "ORDER_SOON" ? "ALL" : "ORDER_SOON")}
          className={`text-left rounded-2xl p-4 border transition-all ${
            activeTab === "ORDER_SOON"
              ? "bg-amber-50 dark:bg-amber-950/40 border-amber-400 dark:border-amber-600 ring-2 ring-amber-500/20"
              : "bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 hover:border-amber-300 dark:hover:border-amber-800"
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-amber-600 dark:text-amber-400">
              {isKn ? "ಈ ವಾರ ಆರ್ಡರ್ ಮಾಡಿ" : "Order Soon"}
            </span>
            <Clock className="w-4 h-4 text-amber-500" />
          </div>
          <div className="text-2xl font-bold font-mono text-slate-900 dark:text-white mt-1.5">
            {counts.orderSoon}
          </div>
          <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
            {isKn ? "7–14 ದಿನಗಳ ಸ್ಟಾಕ್ ಇದೆ" : "7–14 days of stock left"}
          </div>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab(activeTab === "HEALTHY" ? "ALL" : "HEALTHY")}
          className={`text-left rounded-2xl p-4 border transition-all ${
            activeTab === "HEALTHY"
              ? "bg-emerald-50 dark:bg-emerald-950/40 border-emerald-400 dark:border-emerald-600 ring-2 ring-emerald-500/20"
              : "bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 hover:border-emerald-300 dark:hover:border-emerald-800"
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-emerald-600 dark:text-emerald-400">
              {isKn ? "ಸ್ಟಾಕ್ ಉತ್ತಮ" : "Healthy Stock"}
            </span>
            <CheckCircle2 className="w-4 h-4 text-emerald-500" />
          </div>
          <div className="text-2xl font-bold font-mono text-slate-900 dark:text-white mt-1.5">
            {counts.healthy}
          </div>
          <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
            {isKn ? "14+ ದಿನಗಳಿಗೆ ಸಾಕು" : "Covered for 14+ days"}
          </div>
        </button>

        <button
          type="button"
          onClick={() => setActiveTab(activeTab === "EXPIRY_RISK" ? "ALL" : "EXPIRY_RISK")}
          className={`text-left rounded-2xl p-4 border transition-all ${
            activeTab === "EXPIRY_RISK"
              ? "bg-purple-50 dark:bg-purple-950/40 border-purple-400 dark:border-purple-600 ring-2 ring-purple-500/20"
              : "bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 hover:border-purple-300 dark:hover:border-purple-800"
          }`}
        >
          <div className="flex items-center justify-between">
            <span className="text-xs font-bold text-purple-600 dark:text-purple-400">
              {isKn ? "ಅವಧಿ ಅಪಾಯ" : "Slow / Expiry Risk"}
            </span>
            <AlertTriangle className="w-4 h-4 text-purple-500" />
          </div>
          <div className="text-2xl font-bold font-mono text-slate-900 dark:text-white mt-1.5">
            {counts.expiryRisk}
          </div>
          <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-1">
            {isKn ? "ಮೊದಲು ಖಾಲಿ ಮಾಡಿ" : "Clear before ordering more"}
          </div>
        </button>
      </div>

      {/* Search & Category Bar */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-3 flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
        <div className="relative flex-1 max-w-md">
          <Search className="w-4 h-4 absolute left-3 top-2.5 text-slate-400" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder={isKn ? "ಉತ್ಪನ್ನ ಅಥವಾ SKU ಹುಡುಕಿ..." : "Search product, SKU, or category..."}
            className="w-full pl-9 pr-3 py-1.5 bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 rounded-xl text-xs text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-brand-500"
          />
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {activeTab !== "ALL" && (
            <button
              onClick={() => setActiveTab("ALL")}
              className="text-xs font-semibold px-2.5 py-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-200 hover:bg-slate-200 dark:hover:bg-slate-700"
            >
              {isKn ? "ಎಲ್ಲಾ ತೋರಿಸಿ" : "Show All"} ({reports.length})
            </button>
          )}
          <div className="flex items-center gap-1.5">
            <Filter className="w-3.5 h-3.5 text-slate-400" />
            <select
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              className="px-3 py-1.5 bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 rounded-xl text-xs text-slate-700 dark:text-slate-300 focus:outline-none focus:ring-2 focus:ring-brand-500"
            >
              <option value="ALL">All Categories ({reports.length})</option>
              {categories.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {/* Main List */}
      {loading ? (
        <div className="p-12 text-center text-slate-500 dark:text-slate-400 text-sm animate-pulse">
          {t("loading")}
        </div>
      ) : error ? (
        <div className="p-4 bg-rose-50 dark:bg-rose-950/30 border border-rose-200 dark:border-rose-900 rounded-xl text-rose-700 dark:text-rose-400 text-sm">
          {error}
        </div>
      ) : filteredReports.length === 0 ? (
        <EmptyState
          title={isKn ? "ಯಾವುದೇ ಉತ್ಪನ್ನಗಳಿಲ್ಲ" : "Nothing in this view"}
          description={
            activeTab !== "ALL"
              ? "Great news — no products match this status filter right now."
              : "Record sales at the POS terminal to start generating daily reorder guidance."
          }
        />
      ) : (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl overflow-hidden shadow-sm">
          {/* Mobile Cards (<md) */}
          <div className="block md:hidden divide-y divide-slate-100 dark:divide-slate-800">
            {filteredReports.map((r) => {
              const demand = getHorizonDemand(r);
              return (
                <div
                  key={r.product_id}
                  onClick={() => handleOpenDetail(r.product_id, selectedHorizon)}
                  className="p-4 space-y-2.5 active:bg-slate-50 dark:active:bg-slate-800/50 cursor-pointer"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="font-semibold text-sm text-slate-900 dark:text-white truncate">
                        {r.product_name}
                      </div>
                      <div className="text-[11px] text-slate-400 mt-0.5">
                        {r.pattern_label || "Item"} • {r.category_name || "General"}
                      </div>
                    </div>
                    {renderRunwayPill(r)}
                  </div>

                  <div className="grid grid-cols-3 gap-2 text-xs bg-slate-50 dark:bg-slate-800/50 rounded-xl p-2.5">
                    <div>
                      <span className="text-[10px] text-slate-400 block">In Stock</span>
                      <span className="font-mono font-bold text-slate-900 dark:text-white">
                        {r.current_stock} {r.unit}
                      </span>
                    </div>
                    <div>
                      <span className="text-[10px] text-slate-400 block">Next {selectedHorizon}d</span>
                      <span className="font-mono font-bold text-brand-600 dark:text-brand-400">
                        {demand.toFixed(1)} {r.unit}
                      </span>
                    </div>
                    <div className="text-right">
                      <span className="text-[10px] text-slate-400 block">Action</span>
                      {(r.suggested_order_qty ?? 0) > 0 ? (
                        <span className="font-bold text-emerald-600 dark:text-emerald-400">
                          Order {r.suggested_order_qty}
                        </span>
                      ) : r.action_status === "EXPIRY_RISK" ? (
                        <span className="font-bold text-purple-600 dark:text-purple-400">Clear</span>
                      ) : (
                        <span className="text-slate-500">All good</span>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Clean 5-Column Desktop Table (>=md) */}
          <div className="hidden md:block overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-slate-50 dark:bg-slate-800/60 border-b border-slate-200 dark:border-slate-800 text-[11px] text-slate-500 dark:text-slate-400 uppercase tracking-wider font-semibold">
                <tr>
                  <th className="px-5 py-3">{isKn ? "ಉತ್ಪನ್ನ" : "Product"}</th>
                  <th className="px-5 py-3 text-right">{isKn ? "ಸ್ಟಾಕ್" : "Stock"}</th>
                  <th className="px-5 py-3 text-center">{isKn ? "ಎಷ್ಟು ದಿನ ಸಾಕು" : "Will Last"}</th>
                  <th className="px-5 py-3 text-right">
                    {isKn ? `ಮುಂದಿನ ${selectedHorizon} ದಿನ` : `Next ${selectedHorizon}d Sales`}
                  </th>
                  <th className="px-5 py-3 text-right">{isKn ? "ಶಿಫಾರಸು" : "Suggested Action"}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {filteredReports.map((r) => {
                  const demand = getHorizonDemand(r);
                  const orderQty = r.suggested_order_qty ?? 0;

                  return (
                    <tr
                      key={r.product_id}
                      onClick={() => handleOpenDetail(r.product_id, selectedHorizon)}
                      className="hover:bg-slate-50/80 dark:hover:bg-slate-800/40 transition-colors cursor-pointer group"
                    >
                      <td className="px-5 py-3.5">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-slate-900 dark:text-white group-hover:text-brand-600 dark:group-hover:text-brand-400 transition-colors">
                            {r.product_name}
                          </span>
                          {r.pattern_label && (
                            <span className="text-[10px] font-medium px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-500 dark:text-slate-400">
                              {r.pattern_label}
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-slate-400 mt-0.5 truncate max-w-md">
                          {r.plain_summary || r.category_name || "General"}
                        </div>
                      </td>

                      <td className="px-5 py-3.5 text-right font-mono">
                        <div className="font-bold text-slate-900 dark:text-white">
                          {r.current_stock}{" "}
                          <span className="text-[11px] font-normal text-slate-400">{r.unit}</span>
                        </div>
                        {(r.incoming_po_stock ?? 0) > 0 && (
                          <div className="text-[10px] font-sans text-emerald-600 dark:text-emerald-400 inline-flex items-center gap-1 justify-end">
                            <Truck className="w-3 h-3" /> +{r.incoming_po_stock} on way
                          </div>
                        )}
                      </td>

                      <td className="px-5 py-3.5 text-center">{renderRunwayPill(r)}</td>

                      <td className="px-5 py-3.5 text-right font-mono">
                        <div className="font-bold text-brand-600 dark:text-brand-400 inline-flex items-center gap-1 justify-end">
                          {demand.toFixed(1)}{" "}
                          <span className="text-[11px] font-normal text-slate-400">{r.unit}</span>
                          {r.trend_direction === "UP" && <TrendingUp className="w-3.5 h-3.5 text-emerald-500" />}
                          {r.trend_direction === "DOWN" && <TrendingDown className="w-3.5 h-3.5 text-rose-500" />}
                        </div>
                        <div className="text-[10px] font-sans text-slate-400">
                          ~{r.daily_velocity.toFixed(1)}/day
                        </div>
                      </td>

                      <td
                        className="px-5 py-3.5 text-right"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="flex items-center justify-end gap-2">
                          {r.action_status === "EXPIRY_RISK" ? (
                            <span className="text-xs font-bold text-purple-600 dark:text-purple-400">
                              {isKn ? "ಮೊದಲು ಮಾರಿ" : "Clear Batch"}
                            </span>
                          ) : orderQty > 0 ? (
                            <button
                              onClick={() => (onNavigateTab ? onNavigateTab("reorder") : handleOpenDetail(r.product_id, selectedHorizon))}
                              className={`inline-flex items-center gap-1.5 text-xs font-bold px-3 py-1.5 rounded-xl transition-colors ${
                                r.action_status === "ORDER_TODAY"
                                  ? "bg-rose-600 hover:bg-rose-700 text-white shadow-sm"
                                  : "bg-amber-50 hover:bg-amber-100 dark:bg-amber-950/60 text-amber-800 dark:text-amber-300 border border-amber-300 dark:border-amber-800"
                              }`}
                            >
                              <ShoppingCart className="w-3.5 h-3.5" />
                              <span>
                                Order {orderQty} {r.unit}
                              </span>
                            </button>
                          ) : (
                            <span className="text-xs font-medium text-slate-400">
                              {r.action_status === "NO_DATA"
                                ? isKn
                                  ? "ಮಾರಾಟ ಕಾಯುತ್ತಿದೆ"
                                  : "Awaiting sales"
                                : isKn
                                ? "ಸರಿ ಇದೆ"
                                : "No action"}
                            </span>
                          )}

                          <button
                            onClick={() => handleOpenDetail(r.product_id, selectedHorizon)}
                            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
                            title="View forecast details"
                          >
                            <ChevronRight className="w-4 h-4" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Loading indicator when opening drawer */}
      {detailLoading && (
        <div className="fixed bottom-6 right-6 z-50 px-4 py-2 rounded-xl bg-slate-900 text-white text-xs font-semibold shadow-lg">
          Loading forecast details...
        </div>
      )}

      {/* Detail Drawer */}
      {selectedDetail && (
        <ForecastDetailDrawer
          detail={selectedDetail}
          horizon={detailHorizon}
          isKn={isKn}
          onSwitchHorizon={handleSwitchDetailHorizon}
          onClose={() => setSelectedDetail(null)}
          onGoToReorder={onNavigateTab ? () => onNavigateTab("reorder") : undefined}
        />
      )}
    </div>
  );
};
