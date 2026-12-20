import React, { useState, useEffect, useMemo } from "react";
import { createPortal } from "react-dom";
import { StockAgeingReport, StockAgeingProduct, Supplier, Business } from "../types";
import { api } from "../services/api";
import { useLanguage } from "../context/LanguageContext";
import { KannadaText } from "../components/common/KannadaText";
import { getErrorMessage } from "../utils/errors";
import {
  Hourglass,
  AlertCircle,
  CheckCircle2,
  RefreshCw,
  ShieldAlert,
  Search,
  Download,
  MessageCircle,
  Package,
  ChevronRight,
  X,
  Send,
  Percent,
} from "lucide-react";
import { buildWhatsAppUrl, openWhatsAppUrl } from "../utils/whatsapp";

type CohortFilter = "ALL" | "SLOW" | "DORMANT" | "DEAD";
type SortOption = "VALUE_DESC" | "DAYS_DESC" | "STOCK_DESC";

export const StockAgeingPage: React.FC = () => {
  const { t, language, formatMoney } = useLanguage();
  const isKn = language === "kn";

  const [report, setReport] = useState<StockAgeingReport | null>(null);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [business, setBusiness] = useState<Business | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Filters & sorting
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedCohortFilter, setSelectedCohortFilter] = useState<CohortFilter>("ALL");
  const [sortBy, setSortBy] = useState<SortOption>("VALUE_DESC");

  // Clearance & Vendor Return Modal
  const [selectedProduct, setSelectedProduct] = useState<StockAgeingProduct | null>(null);
  const [selectedSupplierId, setSelectedSupplierId] = useState<number | undefined>();
  const [customPhone, setCustomPhone] = useState("");

  const fetchData = async () => {
    setLoading(true);
    setError(null);
    try {
      const [ageingData, supData, bizData] = await Promise.all([
        api.getStockAgeing(),
        api.getSuppliers().catch(() => []),
        api.getBusinessProfile().catch(() => null),
      ]);
      setReport(ageingData);
      setSuppliers(supData);
      setBusiness(bizData);
      if (supData.length > 0 && !selectedSupplierId) {
        setSelectedSupplierId(supData[0].id);
      }
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Failed to load stock ageing data"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, []);

  const summary = useMemo(() => {
    if (!report) {
      return {
        totalCapital: 0,
        healthScore: 100,
        deadCount: 0,
        dormantCount: 0,
        slowCount: 0,
        totalStagnant: 0,
      };
    }

    const totalCapital = report.cohorts.reduce((sum, c) => sum + c.total_tied_up_capital, 0);
    const active = report.cohorts.find((c) => c.cohort_name.includes("0-30"));
    const activeCapital = active ? active.total_tied_up_capital : 0;
    const healthScore = totalCapital > 0 ? Math.round((activeCapital / totalCapital) * 100) : 100;

    let deadCount = 0;
    let dormantCount = 0;
    let slowCount = 0;
    report.slow_and_dead_products.forEach((p) => {
      if (p.status === "DEAD" || p.status === "DEAD_STOCK") deadCount += 1;
      else if (p.status === "DORMANT") dormantCount += 1;
      else slowCount += 1;
    });

    return {
      totalCapital,
      healthScore,
      deadCount,
      dormantCount,
      slowCount,
      totalStagnant: report.slow_and_dead_products.length,
    };
  }, [report]);

  const displayedProducts = useMemo(() => {
    if (!report) return [];
    let list = [...report.slow_and_dead_products];

    if (selectedCohortFilter !== "ALL") {
      list = list.filter((p) => {
        if (selectedCohortFilter === "SLOW") return p.status === "SLOW";
        if (selectedCohortFilter === "DORMANT") return p.status === "DORMANT";
        if (selectedCohortFilter === "DEAD") return p.status === "DEAD" || p.status === "DEAD_STOCK";
        return true;
      });
    }

    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase();
      list = list.filter((p) => p.product_name.toLowerCase().includes(q));
    }

    list.sort((a, b) => {
      if (sortBy === "VALUE_DESC") return b.inventory_value - a.inventory_value;
      if (sortBy === "DAYS_DESC") return b.days_since_last_sale - a.days_since_last_sale;
      if (sortBy === "STOCK_DESC") return b.current_stock - a.current_stock;
      return 0;
    });

    return list;
  }, [report, selectedCohortFilter, searchQuery, sortBy]);

  const handleOpenLiquidation = (product: StockAgeingProduct) => {
    setSelectedProduct(product);
    if (suppliers.length > 0) {
      const currentSup = suppliers.find((s) => s.id === selectedSupplierId) || suppliers[0];
      setSelectedSupplierId(currentSup.id);
      setCustomPhone(currentSup.phone || "");
    }
  };

  const handleSendVendorReturn = () => {
    if (!selectedProduct) return;
    const sup = suppliers.find((s) => s.id === selectedSupplierId);
    const phone = customPhone || sup?.phone || "";
    const shopName = business?.name || "Store";
    const shopCity = business?.city ? ` (${business.city})` : "";

    let message = "";
    if (isKn) {
      message =
        `📦 *ಮಾರಾಟವಾಗದ ಸರಕು ವಾಪಸಾತಿ / ರಿಟರ್ನ್ ಮನವಿ*\n` +
        `ಅಂಗಡಿ: *${shopName}*${shopCity}\n` +
        `ವಿತರಕರಿಗೆ: *${sup?.name || "ವಿತರಕರು"}*\n` +
        `━━━━━━━━━━━━━━━━━━━━━\n` +
        `ನಮಸ್ಕಾರ,\n` +
        `ನಮ್ಮ ಅಂಗಡಿಯಲ್ಲಿ ಈ ಕೆಳಗಿನ ವಸ್ತುವು ಕಳೆದ ${selectedProduct.days_since_last_sale} ದಿನಗಳಿಂದ ಮಾರಾಟವಾಗದೆ ಉಳಿದಿದೆ:\n\n` +
        `• ವಸ್ತು: *${selectedProduct.product_name}*\n` +
        `• ಉಳಿದ ಸ್ಟಾಕ್: *${selectedProduct.current_stock} ಘಟಕಗಳು*\n` +
        `• ಅಂದಾಜು ಖರೀದಿ ಮೌಲ್ಯ: *₹${selectedProduct.inventory_value.toFixed(2)}*\n\n` +
        `ಮುಂದಿನ ಸ್ಟಾಕ್ ವಿತರಣೆಯಲ್ಲಿ ಈ ವಸ್ತುಗಳನ್ನು ವಾಪಸ್ ಪಡೆದು ಕ್ರೆಡಿಟ್ ನೋಟ್ ಅಥವಾ ಬದಲೀ ಸರಕು ನೀಡಲು ವಿನಂತಿ.\n` +
        `━━━━━━━━━━━━━━━━━━━━━\n` +
        `ಧನ್ಯವಾದಗಳು!`;
    } else {
      message =
        `📦 *STOCK RETURN / EXCHANGE REQUEST*\n` +
        `From: *${shopName}*${shopCity}\n` +
        `To: *${sup?.name || "Supplier"}*\n` +
        `━━━━━━━━━━━━━━━━━━━━━\n` +
        `Hello,\n` +
        `The following item has had no sales at our store for ${selectedProduct.days_since_last_sale} days:\n\n` +
        `• Product: *${selectedProduct.product_name}*\n` +
        `• Unsold Stock: *${selectedProduct.current_stock} units*\n` +
        `• Stock Value: *₹${selectedProduct.inventory_value.toFixed(2)}*\n\n` +
        `Kindly arrange a return credit or exchange during your next delivery visit.\n` +
        `━━━━━━━━━━━━━━━━━━━━━\n` +
        `Thank you!`;
    }

    const url = buildWhatsAppUrl(phone, message);
    if (url) {
      openWhatsAppUrl(url);
    } else {
      openWhatsAppUrl(`https://wa.me/?text=${encodeURIComponent(message)}`);
    }
  };

  const handleExportCSV = () => {
    if (!report || report.slow_and_dead_products.length === 0) {
      alert(isKn ? "ರಫ್ತು ಮಾಡಲು ಯಾವುದೇ ಮಾರಾಟವಾಗದ ಸ್ಟಾಕ್ ಇಲ್ಲ" : "No slow or dead stock records to export");
      return;
    }

    const headers = [
      "Product Name",
      "Current Stock",
      "Unit Cost (INR)",
      "Cash Tied Up (INR)",
      "Days Unsold",
      "Status",
    ];
    const rows = report.slow_and_dead_products.map((p) => [
      `"${p.product_name.replace(/"/g, '""')}"`,
      p.current_stock,
      p.unit_cost.toFixed(2),
      p.inventory_value.toFixed(2),
      p.days_since_last_sale,
      p.status,
    ]);

    const csvContent =
      "data:text/csv;charset=utf-8," +
      [headers.join(","), ...rows.map((r) => r.join(","))].join("\n");
    const encodedUri = encodeURI(csvContent);
    const link = document.createElement("a");
    link.setAttribute("href", encodedUri);
    link.setAttribute(
      "download",
      `Stock_Ageing_${new Date().toISOString().split("T")[0]}.csv`
    );
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const getStatusMeta = (status: string) => {
    const isDead = status === "DEAD" || status === "DEAD_STOCK";
    const isDormant = status === "DORMANT";
    if (isDead) {
      return {
        label: isKn ? "ಡೆಡ್ (90d+)" : "Dead (90d+)",
        badge: "bg-[#FB7185]/14 text-[#FB7185] border-[#FB7185]/35",
        dot: "bg-[#FB7185]",
      };
    }
    if (isDormant) {
      return {
        label: isKn ? "ನಿಧಾನ (61–90d)" : "Dormant (61–90d)",
        badge: "bg-[#FBBF24]/14 text-[#FBBF24] border-[#FBBF24]/35",
        dot: "bg-[#FBBF24]",
      };
    }
    return {
      label: isKn ? "ಮಂದ (31–60d)" : "Slow (31–60d)",
      badge: "bg-[#7DD3FC]/14 text-[#7DD3FC] border-[#7DD3FC]/35",
      dot: "bg-[#7DD3FC]",
    };
  };

  const hasActiveFilters = searchQuery.trim() !== "" || selectedCohortFilter !== "ALL";

  return (
    <div className="max-w-7xl mx-auto pb-2">
      <div className="rounded-2xl bg-[#0D121D]/90 border border-white/[0.08] shadow-sm relative overflow-hidden backdrop-blur-xl">
        {/* 1. Header & Toolbar */}
        <div className="relative z-10 flex flex-col sm:flex-row sm:items-center justify-between gap-4 px-5 sm:px-7 py-4 border-b border-white/[0.08]">
          <div className="flex items-center gap-3.5 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-white/[0.04] border border-white/10 text-[#FBBF24] flex items-center justify-center shrink-0">
              <Hourglass className="w-4 h-4" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-mono text-[#6EE7B7] tracking-wider uppercase font-semibold">
                  {isKn ? "ಸ್ಟಾಕ್ ವಯಸ್ಸು ಮತ್ತು ಡೆಡ್ ಸ್ಟಾಕ್" : "Stock Ageing & Dead Stock"}
                </span>
                <span className="text-[10.5px] font-mono px-2 py-0.5 rounded-md bg-white/[0.06] border border-white/[0.12] text-[#A1AEBB] tabular-nums">
                  {displayedProducts.length}{" "}
                  {isKn ? "ವಸ್ತುಗಳು" : displayedProducts.length === 1 ? "item" : "items"}
                </span>
              </div>
              <p className="text-[11.5px] text-[#A1AEBB] mt-0.5">
                {isKn
                  ? "30+ ದಿನಗಳಿಂದ ಮಾರಾಟವಾಗದ ವಸ್ತುಗಳನ್ನು ಗುರುತಿಸಿ, ಡಿಸ್ಕೌಂಟ್ ನೀಡಿ ಅಥವಾ ವಿತರಕರಿಗೆ ವಾಪಸ್ ಕಳುಹಿಸಿ"
                  : "Spot items unsold for 30+ days, clear slow stock, or return to suppliers before expiry"}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            <button
              type="button"
              onClick={fetchData}
              className="liquid-btn-secondary p-2 rounded-xl text-[#A1AEBB] hover:text-[#F8FAFC] shrink-0"
              title={t("refresh")}
              aria-label={t("refresh")}
            >
              <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin text-[#5EEAD4]" : ""}`} />
            </button>

            <button
              type="button"
              onClick={handleExportCSV}
              disabled={!report || report.slow_and_dead_products.length === 0}
              className="liquid-btn-secondary px-3.5 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 whitespace-nowrap shrink-0 disabled:opacity-45"
            >
              <Download className="w-3.5 h-3.5" />
              <span>{isKn ? "CSV ರಫ್ತು" : "Export CSV"}</span>
            </button>
          </div>
        </div>

        {/* Inline Error Banner */}
        {error && (
          <div className="relative z-10 px-5 sm:px-7 py-2.5 bg-[#FB7185]/12 border-b border-[#FB7185]/30 text-[#FB7185] text-xs flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
            <button
              type="button"
              onClick={fetchData}
              className="underline font-semibold hover:text-[#F8FAFC]"
            >
              {isKn ? "ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ" : "Retry"}
            </button>
          </div>
        )}

        {loading ? (
          <div className="py-16 text-center text-[#A1AEBB] text-xs space-y-2.5">
            <RefreshCw className="w-5 h-5 animate-spin mx-auto text-[#5EEAD4]" />
            <div>{t("loading")}</div>
          </div>
        ) : !report ? (
          <div className="py-14 px-6 text-center">
            <div className="w-10 h-10 rounded-xl bg-white/[0.04] border border-white/10 flex items-center justify-center text-[#A1AEBB] mx-auto mb-3">
              <Hourglass className="w-5 h-5" />
            </div>
            <h3 className="text-sm font-bold text-[#F8FAFC]">
              {isKn ? "ದಾಸ್ತಾನು ಮಾಹಿತಿ ಇಲ್ಲ" : "No Stock Ageing Data Yet"}
            </h3>
            <p className="text-xs text-[#A1AEBB] max-w-md mx-auto mt-1.5">
              {isKn
                ? "ಮಾರಾಟ ಮತ್ತು ಸ್ಟಾಕ್ ಚಲನೆ ದಾಖಲಾದಂತೆ ಇಲ್ಲಿ ಸ್ಟಾಕ್ ವಯಸ್ಸಿನ ವಿವರ ಕಾಣಿಸುತ್ತದೆ."
                : "Stock movements and counter sales will populate your stock ageing view here."}
            </p>
          </div>
        ) : (
          <>
            {/* 2. Calm 3-Number Summary Strip */}
            <div className="relative z-10 grid grid-cols-1 sm:grid-cols-3 divide-y sm:divide-y-0 sm:divide-x divide-white/[0.08] border-b border-white/[0.08]">
              {/* Col 1: Total Stock Value */}
              <div className="px-5 sm:px-6 py-4 flex flex-col justify-between min-w-0">
                <div className="flex items-center justify-between gap-2 min-w-0">
                  <span className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[#A1AEBB] truncate">
                    {isKn ? "ಒಟ್ಟು ಸ್ಟಾಕ್ ಮೌಲ್ಯ" : "Total Stock Value"}
                  </span>
                  <span
                    className={`text-[11px] font-semibold whitespace-nowrap shrink-0 tabular-nums ${
                      summary.healthScore >= 80 ? "text-[#6EE7B7]" : "text-[#FBBF24]"
                    }`}
                  >
                    {summary.healthScore}% {isKn ? "ತಾಜಾ" : "fresh"}
                  </span>
                </div>
                <div className="text-2xl sm:text-[28px] font-extrabold text-[#F8FAFC] tracking-tight tabular-nums mt-1.5">
                  {formatMoney(summary.totalCapital)}
                </div>
                <div className="mt-2 text-[11px] text-[#A1AEBB]">
                  {isKn ? "ಖರೀದಿ ದರದಲ್ಲಿ ಅಂಗಡಿ ಸ್ಟಾಕ್" : "Valued at purchase cost on shelves"}
                </div>
              </div>

              {/* Col 2: Dead Stock (90d+) */}
              <div className="px-5 sm:px-6 py-4 flex flex-col justify-between min-w-0">
                <div className="flex items-center justify-between gap-2 min-w-0">
                  <span className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[#A1AEBB] truncate">
                    {isKn ? "ಡೆಡ್ ಸ್ಟಾಕ್ (90d+)" : "Dead Stock (90d+)"}
                  </span>
                  {summary.deadCount > 0 ? (
                    <button
                      type="button"
                      onClick={() =>
                        setSelectedCohortFilter(selectedCohortFilter === "DEAD" ? "ALL" : "DEAD")
                      }
                      className="text-[11px] font-semibold text-[#FB7185] hover:underline whitespace-nowrap shrink-0"
                    >
                      {summary.deadCount} {isKn ? "ನೋಡಿ →" : "view →"}
                    </button>
                  ) : (
                    <span className="text-[11px] font-semibold text-[#6EE7B7] whitespace-nowrap shrink-0">
                      {isKn ? "ಶೂನ್ಯ" : "None"}
                    </span>
                  )}
                </div>
                <div
                  className={`text-2xl sm:text-[28px] font-extrabold tracking-tight tabular-nums mt-1.5 ${
                    report.total_dead_stock_value > 0 ? "text-[#FB7185]" : "text-[#6EE7B7]"
                  }`}
                >
                  {formatMoney(report.total_dead_stock_value)}
                </div>
                <div className="mt-2 text-[11px] text-[#A1AEBB]">
                  {report.total_dead_stock_value > 0
                    ? isKn
                      ? "ವಿತರಕರಿಗೆ ವಾಪಸ್ ಅಥವಾ ಡಿಸ್ಕೌಂಟ್ ನೀಡಿ"
                      : "Consider supplier return or clearance discount"
                    : isKn
                    ? "90+ ದಿನ ಮಾರಾಟವಾಗದ ಸ್ಟಾಕ್ ಇಲ್ಲ"
                    : "No cash locked in 90+ day stock"}
                </div>
              </div>

              {/* Col 3: Slow & Dead Items */}
              <div className="px-5 sm:px-6 py-4 flex flex-col justify-between min-w-0">
                <div className="flex items-center justify-between gap-2 min-w-0">
                  <span className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[#A1AEBB] truncate">
                    {isKn ? "ನಿಧಾನ & ಡೆಡ್ ವಸ್ತುಗಳು" : "Slow & Dead Items"}
                  </span>
                  <span className="text-[11px] font-medium text-[#FBBF24] whitespace-nowrap shrink-0">
                    {isKn ? "30+ ದಿನ" : "30+ days unsold"}
                  </span>
                </div>
                <div
                  className={`text-2xl sm:text-[28px] font-extrabold tracking-tight tabular-nums mt-1.5 ${
                    summary.totalStagnant > 0 ? "text-[#FBBF24]" : "text-[#6EE7B7]"
                  }`}
                >
                  {summary.totalStagnant}{" "}
                  <span className="text-xs font-medium text-[#A1AEBB]">
                    {isKn ? "ವಸ್ತುಗಳು" : summary.totalStagnant === 1 ? "item" : "items"}
                  </span>
                </div>
                <div className="mt-2 text-[11px] text-[#A1AEBB] tabular-nums">
                  {isKn
                    ? `ಮಂದ: ${summary.slowCount} · ನಿಧಾನ: ${summary.dormantCount} · ಡೆಡ್: ${summary.deadCount}`
                    : `Slow: ${summary.slowCount} · Dormant: ${summary.dormantCount} · Dead: ${summary.deadCount}`}
                </div>
              </div>
            </div>

            {/* 3. Integrated Search, Age Filter Tabs & Quick Sort */}
            <div className="relative z-10 px-5 sm:px-7 py-3 border-b border-white/[0.08] flex flex-col lg:flex-row lg:items-center justify-between gap-3">
              <div className="relative flex-1 lg:max-w-sm">
                <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-[#A1AEBB]" />
                <input
                  type="text"
                  placeholder={isKn ? "ವಸ್ತುವಿನ ಹೆಸರು ಹುಡುಕಿ..." : "Search slow or dead items..."}
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="w-full pl-9 pr-8 py-1.5 rounded-xl bg-[#080B10]/70 border border-white/[0.12] text-xs text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:border-[#5EEAD4] focus:outline-none focus:ring-2 focus:ring-[#5EEAD4]/20 transition-all"
                />
                {searchQuery && (
                  <button
                    type="button"
                    onClick={() => setSearchQuery("")}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#A1AEBB] hover:text-[#F8FAFC]"
                    aria-label="Clear search"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>

              <div className="flex flex-wrap items-center justify-between lg:justify-end gap-4">
                {/* Age Filter Pills */}
                <div className="flex flex-wrap items-center gap-1.5 text-xs">
                  {(
                    [
                      { key: "ALL" as CohortFilter, label: isKn ? "ಎಲ್ಲಾ" : "All", count: summary.totalStagnant },
                      { key: "SLOW" as CohortFilter, label: "31–60d", count: summary.slowCount },
                      { key: "DORMANT" as CohortFilter, label: "61–90d", count: summary.dormantCount },
                      { key: "DEAD" as CohortFilter, label: isKn ? "90d+ ಡೆಡ್" : "90d+ Dead", count: summary.deadCount },
                    ] as const
                  ).map((tab) => (
                    <button
                      key={tab.key}
                      type="button"
                      onClick={() => setSelectedCohortFilter(tab.key)}
                      className={`px-3 py-1 rounded-lg text-xs font-semibold transition-all whitespace-nowrap ${
                        selectedCohortFilter === tab.key
                          ? "bg-[#5EEAD4]/15 text-[#6EE7B7] border border-[#5EEAD4]/40"
                          : "bg-white/[0.03] text-[#A1AEBB] border border-white/[0.08] hover:text-[#F8FAFC]"
                      }`}
                    >
                      {tab.label}{" "}
                      <span className="font-mono text-[10.5px] opacity-80 tabular-nums">
                        ({tab.count})
                      </span>
                    </button>
                  ))}
                </div>

                {/* Quick Sort */}
                <select
                  value={sortBy}
                  onChange={(e) => setSortBy(e.target.value as SortOption)}
                  aria-label="Sort slow and dead stock"
                  className="px-3 py-1.5 bg-[#080B10]/80 border border-white/[0.12] rounded-xl text-xs font-medium text-[#F8FAFC] focus:border-[#5EEAD4] focus:outline-none focus:ring-2 focus:ring-[#5EEAD4]/20 transition-all shrink-0"
                >
                  <option value="VALUE_DESC" className="bg-[#111722] text-[#F8FAFC]">
                    {isKn ? "ಹೆಚ್ಚು ಹಣ ಲಾಕ್ ಆದವು" : "Highest Value"}
                  </option>
                  <option value="DAYS_DESC" className="bg-[#111722] text-[#F8FAFC]">
                    {isKn ? "ಹೆಚ್ಚು ದಿನ ಮಾರಾಟವಾಗದವು" : "Longest Unsold"}
                  </option>
                  <option value="STOCK_DESC" className="bg-[#111722] text-[#F8FAFC]">
                    {isKn ? "ಹೆಚ್ಚು ಸ್ಟಾಕ್ ಉಳಿದವು" : "Most Stock"}
                  </option>
                </select>
              </div>
            </div>

            {/* 4. Slow & Dead Stock Table / Mobile Cards */}
            <div className="relative z-10">
              {displayedProducts.length === 0 ? (
                <div className="py-12 px-6 flex flex-col items-center justify-center text-center">
                  <div className="w-10 h-10 rounded-xl bg-white/[0.04] border border-white/10 flex items-center justify-center text-[#6EE7B7] mb-3">
                    <CheckCircle2 className="w-5 h-5" />
                  </div>
                  <h3 className="text-sm font-bold text-[#F8FAFC] tracking-tight">
                    {hasActiveFilters
                      ? isKn
                        ? "ಯಾವುದೇ ವಸ್ತುಗಳು ಕಂಡುಬಂದಿಲ್ಲ"
                        : "No Matching Items"
                      : isKn
                      ? "ಯಾವುದೇ ಡೆಡ್ ಸ್ಟಾಕ್ ಇಲ್ಲ!"
                      : "Zero Dead Stock!"}
                  </h3>
                  <p className="text-xs text-[#A1AEBB] max-w-md mt-1.5 mb-4 leading-relaxed">
                    {hasActiveFilters
                      ? isKn
                        ? "ಬೇರೆ ವಸ್ತುಗಳನ್ನು ನೋಡಲು ಹುಡುಕಾಟ ಅಥವಾ ಫಿಲ್ಟರ್ ತೆರವುಗೊಳಿಸಿ."
                        : "Clear your search or switch age filter to see other items."
                      : isKn
                      ? "ನಿಮ್ಮ ಎಲ್ಲಾ ವಸ್ತುಗಳು ಕಳೆದ 30 ದಿನಗಳಲ್ಲಿ ಉತ್ತಮವಾಗಿ ಮಾರಾಟವಾಗುತ್ತಿವೆ."
                      : "All products in your store are moving steadily within 30 days."}
                  </p>
                  {hasActiveFilters && (
                    <button
                      type="button"
                      onClick={() => {
                        setSearchQuery("");
                        setSelectedCohortFilter("ALL");
                      }}
                      className="liquid-btn-secondary px-3.5 py-2 rounded-xl text-xs font-semibold"
                    >
                      {isKn ? "ಫಿಲ್ಟರ್ ತೆರವುಗೊಳಿಸಿ" : "Reset Filters"}
                    </button>
                  )}
                </div>
              ) : (
                <>
                  {/* Mobile Cards (<md) */}
                  <div className="block md:hidden divide-y divide-white/[0.08]">
                    {displayedProducts.map((p) => {
                      const statusMeta = getStatusMeta(p.status);
                      return (
                        <div key={p.product_id} className="p-4 space-y-3">
                          <div className="flex items-start justify-between gap-2">
                            <div className="min-w-0">
                              <div className="font-semibold text-[#F8FAFC] text-sm truncate">
                                <KannadaText text={p.product_name} />
                              </div>
                              <div className="text-[11px] text-[#A1AEBB] mt-0.5 tabular-nums">
                                {p.days_since_last_sale}{" "}
                                {isKn ? "ದಿನಗಳಿಂದ ಮಾರಾಟವಾಗಿಲ್ಲ" : "days unsold"}
                              </div>
                            </div>
                            <span
                              className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-lg text-[10px] font-bold border shrink-0 ${statusMeta.badge}`}
                            >
                              <span className={`w-1.5 h-1.5 rounded-full ${statusMeta.dot}`} />
                              {statusMeta.label}
                            </span>
                          </div>

                          <div className="grid grid-cols-3 gap-2 text-center p-2.5 rounded-xl bg-white/[0.02] border border-white/[0.06] text-xs font-mono tabular-nums">
                            <div>
                              <span className="text-[10px] text-[#A1AEBB] block font-sans">
                                {isKn ? "ಸ್ಟಾಕ್" : "Stock"}
                              </span>
                              <span className="font-bold text-[#F8FAFC]">{p.current_stock}</span>
                            </div>
                            <div>
                              <span className="text-[10px] text-[#A1AEBB] block font-sans">
                                {isKn ? "ದರ" : "Unit Cost"}
                              </span>
                              <span className="text-[#A1AEBB]">{formatMoney(p.unit_cost)}</span>
                            </div>
                            <div>
                              <span className="text-[10px] text-[#A1AEBB] block font-sans">
                                {isKn ? "ಲಾಕ್ ಹಣ" : "Cash Tied Up"}
                              </span>
                              <span className="font-bold text-[#FB7185]">
                                {formatMoney(p.inventory_value)}
                              </span>
                            </div>
                          </div>

                          <div className="flex justify-end pt-1">
                            <button
                              type="button"
                              onClick={() => handleOpenLiquidation(p)}
                              className="liquid-btn-secondary inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-bold text-[#FBBF24]"
                            >
                              <span>{isKn ? "ಕ್ಲಿಯರ್ / ವಾಪಸ್" : "Clear / Return"}</span>
                              <ChevronRight className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </div>
                      );
                    })}
                  </div>

                  {/* Desktop 6-Column Table (>=md) */}
                  <div className="hidden md:block overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-[#080B10]/35 border-b border-white/[0.08] text-[10.5px] text-[#A1AEBB] font-semibold uppercase tracking-[0.1em]">
                        <tr>
                          <th className="px-5 py-3">{isKn ? "ವಸ್ತು" : "Product"}</th>
                          <th className="px-3 py-3 text-right whitespace-nowrap">
                            {isKn ? "ಸ್ಟಾಕ್ ಮತ್ತು ದರ" : "Stock & Cost"}
                          </th>
                          <th className="px-3 py-3 text-right whitespace-nowrap">
                            {isKn ? "ಲಾಕ್ ಆದ ಹಣ" : "Cash Tied Up"}
                          </th>
                          <th className="px-3 py-3 text-right whitespace-nowrap">
                            {isKn ? "ಮಾರಾಟವಾಗದ ದಿನಗಳು" : "Days Unsold"}
                          </th>
                          <th className="px-3 py-3 whitespace-nowrap">
                            {isKn ? "ಸ್ಥಿತಿ" : "Status"}
                          </th>
                          <th className="px-5 py-3 text-right whitespace-nowrap">
                            {isKn ? "ಕ್ರಿಯೆ" : "Action"}
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-white/[0.06]">
                        {displayedProducts.map((p) => {
                          const statusMeta = getStatusMeta(p.status);
                          return (
                            <tr
                              key={p.product_id}
                              className="border-l-2 border-l-transparent hover:border-l-[#5EEAD4]/60 hover:bg-white/[0.025] transition-all"
                            >
                              <td className="px-5 py-3.5 font-semibold text-[#F8FAFC] text-[13px]">
                                <KannadaText text={p.product_name} />
                              </td>
                              <td className="px-3 py-3.5 text-right font-mono whitespace-nowrap tabular-nums">
                                <div className="text-[#F8FAFC] font-bold">
                                  {p.current_stock}{" "}
                                  <span className="text-[10px] font-normal text-[#A1AEBB]">
                                    {isKn ? "ಘಟಕ" : "units"}
                                  </span>
                                </div>
                                <div className="text-[10.5px] text-[#A1AEBB] mt-0.5">
                                  @ {formatMoney(p.unit_cost)}
                                </div>
                              </td>
                              <td className="px-3 py-3.5 text-right font-mono font-bold text-[#FB7185] text-[13px] whitespace-nowrap tabular-nums">
                                {formatMoney(p.inventory_value)}
                              </td>
                              <td className="px-3 py-3.5 text-right font-mono whitespace-nowrap tabular-nums">
                                <span className="font-bold text-[#F8FAFC]">
                                  {p.days_since_last_sale}
                                </span>
                                <span className="text-[10.5px] text-[#A1AEBB] ml-1">
                                  {isKn ? "ದಿನ" : "days"}
                                </span>
                              </td>
                              <td className="px-3 py-3.5 whitespace-nowrap">
                                <span
                                  className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-lg text-[10.5px] font-bold border ${statusMeta.badge}`}
                                >
                                  <span className={`w-1.5 h-1.5 rounded-full ${statusMeta.dot}`} />
                                  {statusMeta.label}
                                </span>
                              </td>
                              <td className="px-5 py-3.5 text-right whitespace-nowrap">
                                <button
                                  type="button"
                                  onClick={() => handleOpenLiquidation(p)}
                                  className="liquid-btn-secondary inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-bold text-[#FBBF24] hover:text-[#F8FAFC]"
                                >
                                  <span>{isKn ? "ಕ್ಲಿಯರ್ / ವಾಪಸ್" : "Clear / Return"}</span>
                                  <ChevronRight className="w-3.5 h-3.5" />
                                </button>
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                </>
              )}
            </div>
          </>
        )}
      </div>

      {/* Portalled Dark Glass Clearance & Supplier Return Modal */}
      {selectedProduct &&
        createPortal(
          <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-[#080B10]/80 backdrop-blur-md p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4 overflow-y-auto">
            <div className="liquid-modal max-w-lg w-full p-5 sm:p-6 text-[#F8FAFC] space-y-4 rounded-t-[28px] sm:rounded-2xl max-h-[90vh] overflow-y-auto">
              {/* Header */}
              <div className="flex items-start justify-between pb-3 border-b border-white/[0.08]">
                <div className="flex items-center gap-3 min-w-0">
                  <div className="w-8 h-8 rounded-full bg-[#080B10] border border-[#FBBF24]/40 text-[#FBBF24] flex items-center justify-center shrink-0">
                    <ShieldAlert className="w-4 h-4" />
                  </div>
                  <div className="min-w-0">
                    <h3 className="text-sm font-bold text-[#F8FAFC]">
                      {isKn ? "ಸ್ಟಾಕ್ ಕ್ಲಿಯರ್ / ವಾಪಸ್ ಯೋಜನೆ" : "Clear or Return Stock"}
                    </h3>
                    <p className="text-[11px] text-[#A1AEBB] mt-0.5 truncate">
                      <KannadaText text={selectedProduct.product_name} />
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setSelectedProduct(null)}
                  className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg"
                  aria-label="Close modal"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              {/* Snapshot */}
              <div className="p-3 rounded-xl bg-[#080B10]/60 border border-white/[0.1] grid grid-cols-3 gap-2 text-center text-xs tabular-nums">
                <div>
                  <p className="text-[10px] text-[#A1AEBB] uppercase tracking-wider">
                    {isKn ? "ಉಳಿದ ಸ್ಟಾಕ್" : "Unsold Stock"}
                  </p>
                  <p className="font-bold text-[#F8FAFC] mt-0.5 font-mono text-sm">
                    {selectedProduct.current_stock}
                  </p>
                </div>
                <div>
                  <p className="text-[10px] text-[#A1AEBB] uppercase tracking-wider">
                    {isKn ? "ಮಾರಾಟವಾಗದ ದಿನ" : "Days Unsold"}
                  </p>
                  <p className="font-bold text-[#FBBF24] mt-0.5 font-mono text-sm">
                    {selectedProduct.days_since_last_sale}d
                  </p>
                </div>
                <div>
                  <p className="text-[10px] text-[#A1AEBB] uppercase tracking-wider">
                    {isKn ? "ಲಾಕ್ ಹಣ" : "Cash Tied Up"}
                  </p>
                  <p className="font-bold text-[#FB7185] mt-0.5 font-mono text-sm">
                    {formatMoney(selectedProduct.inventory_value)}
                  </p>
                </div>
              </div>

              {/* Option 1: WhatsApp Supplier Return */}
              <div className="p-4 rounded-xl border border-[#6EE7B7]/30 bg-[#6EE7B7]/[0.06] space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-xs font-bold text-[#6EE7B7]">
                    <MessageCircle className="w-4 h-4" />
                    <span>
                      {isKn ? "1. ವಿತರಕರಿಗೆ ವಾಪಸ್ ಕೇಳಿ (WhatsApp)" : "1. Ask Supplier for Return / Exchange"}
                    </span>
                  </div>
                  <span className="text-[10px] bg-[#6EE7B7]/20 text-[#6EE7B7] px-2 py-0.5 rounded font-bold shrink-0">
                    {isKn ? "ಉತ್ತಮ" : "BEST"}
                  </span>
                </div>
                <p className="text-[11px] text-[#A1AEBB] leading-relaxed">
                  {isKn
                    ? "ಮುಂದಿನ ವಿತರಣೆಯಲ್ಲಿ ಮಾರಾಟವಾಗದ ಪ್ಯಾಕ್‌ಗಳನ್ನು ಬದಲಾಯಿಸಲು ಅಥವಾ ಕ್ರೆಡಿಟ್ ನೋಟ್ ಪಡೆಯಲು ವಿತರಕರಿಗೆ ಮೆಸೇಜ್ ಕಳುಹಿಸಿ."
                    : "Message your distributor to swap unsold packs or issue a credit note on their next delivery visit."}
                </p>

                {suppliers.length > 0 && (
                  <div className="space-y-1.5">
                    <label className="text-[10.5px] font-semibold uppercase tracking-wider text-[#A1AEBB] block">
                      {isKn ? "ವಿತರಕರನ್ನು ಆಯ್ಕೆಮಾಡಿ" : "Select Supplier"}
                    </label>
                    <select
                      value={selectedSupplierId || ""}
                      onChange={(e) => {
                        const id = Number(e.target.value);
                        setSelectedSupplierId(id);
                        const s = suppliers.find((x) => x.id === id);
                        if (s) setCustomPhone(s.phone || "");
                      }}
                      className="w-full px-3 py-2 text-xs rounded-xl border border-white/[0.14] bg-[#111722] text-[#F8FAFC] font-semibold focus:outline-none focus:border-[#5EEAD4]"
                    >
                      {suppliers.map((s) => (
                        <option key={s.id} value={s.id} className="bg-[#111722] text-[#F8FAFC]">
                          {s.name} {s.phone ? `(${s.phone})` : ""}
                        </option>
                      ))}
                    </select>
                  </div>
                )}

                <button
                  type="button"
                  onClick={handleSendVendorReturn}
                  className="liquid-btn-primary w-full py-2.5 px-3 rounded-xl font-bold text-xs flex items-center justify-center gap-2"
                >
                  <Send className="w-3.5 h-3.5" />
                  <span>{isKn ? "WhatsApp ನಲ್ಲಿ ರಿಟರ್ನ್ ಕೇಳಿ" : "Send Return Request on WhatsApp"}</span>
                </button>
              </div>

              {/* Option 2: Clearance Discount */}
              <div className="p-3.5 rounded-xl border border-white/[0.08] bg-white/[0.02] space-y-1 text-xs">
                <div className="flex items-center gap-1.5 font-bold text-[#F8FAFC]">
                  <Percent className="w-3.5 h-3.5 text-[#7DD3FC]" />
                  <span>{isKn ? "2. ಕೌಂಟರ್ ಡಿಸ್ಕೌಂಟ್ (15%–25% ಆಫ್)" : "2. Counter Clearance Discount (15%–25% Off)"}</span>
                </div>
                <p className="text-[11px] text-[#A1AEBB] leading-relaxed">
                  {isKn
                    ? `ಖರೀದಿ ದರಕ್ಕೆ (${formatMoney(selectedProduct.unit_cost)}) ಮಾರಿದರೂ ನಿಮ್ಮ ಪೂರ್ಣ ಬಂಡವಾಳ ವಾಪಸ್ ಸಿಗುತ್ತದೆ.`
                    : `Even selling near cost (${formatMoney(selectedProduct.unit_cost)}) frees up cash to restock fast-selling items.`}
                </p>
              </div>

              {/* Option 3: Combo Bundle */}
              <div className="p-3.5 rounded-xl border border-white/[0.08] bg-white/[0.02] space-y-1 text-xs">
                <div className="flex items-center gap-1.5 font-bold text-[#F8FAFC]">
                  <Package className="w-3.5 h-3.5 text-[#A78BFA]" />
                  <span>{isKn ? "3. ಕಾಂಬೊ ಬಂಡಲ್ ಆಫರ್" : "3. Fast-Mover Combo Bundle"}</span>
                </div>
                <p className="text-[11px] text-[#A1AEBB] leading-relaxed">
                  {isKn
                    ? "ಬೇಗ ಮಾರಾಟವಾಗುವ ಅಕ್ಕಿ, ಎಣ್ಣೆ ಅಥವಾ ಸಕ್ಕರೆಯ ಜೊತೆ ಕಾಂಬೊ ಆಫರ್ ಆಗಿ ಸೇರಿಸಿ."
                    : "Pair with daily essentials like atta, cooking oil, or sugar as a weekend combo pack."}
                </p>
              </div>

              <div className="pt-2 border-t border-white/[0.08] flex justify-end">
                <button
                  type="button"
                  onClick={() => setSelectedProduct(null)}
                  className="liquid-btn-secondary px-4 py-2 rounded-xl font-semibold text-xs"
                >
                  {isKn ? "ಮುಚ್ಚಿ" : "Done"}
                </button>
              </div>
            </div>
          </div>,
          document.body
        )}
    </div>
  );
};
