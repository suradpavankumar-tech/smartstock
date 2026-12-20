import React, { useState, useEffect, useMemo } from "react";
import { createPortal } from "react-dom";
import { Business, ReorderRecommendation, Supplier } from "../types";
import { api } from "../services/api";
import { useLanguage } from "../context/LanguageContext";
import { KannadaText } from "../components/common/KannadaText";
import { NavItemKey } from "../components/Sidebar";
import { buildWhatsAppUrl, openWhatsAppUrl } from "../utils/whatsapp";
import { getErrorMessage } from "../utils/errors";
import {
  ShoppingCart,
  ArrowRight,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  Filter,
  FilePlus,
  X,
  Plus,
  Minus,
  MessageCircle,
  ExternalLink,
  Search,
} from "lucide-react";

interface ReorderPageProps {
  onNavigateTab?: (tab: NavItemKey) => void;
}

type UrgencyTier = "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "HEALTHY";

const URGENCY_CONFIG: Record<UrgencyTier, { badge: string; dot: string; label: string }> = {
  CRITICAL: {
    badge: "bg-[#FB7185]/14 text-[#FB7185] border-[#FB7185]/35",
    dot: "bg-[#FB7185]",
    label: "Critical",
  },
  HIGH: {
    badge: "bg-[#FBBF24]/14 text-[#FBBF24] border-[#FBBF24]/35",
    dot: "bg-[#FBBF24]",
    label: "High Risk",
  },
  MEDIUM: {
    badge: "bg-[#7DD3FC]/14 text-[#7DD3FC] border-[#7DD3FC]/35",
    dot: "bg-[#7DD3FC]",
    label: "Medium",
  },
  LOW: {
    badge: "bg-[#A78BFA]/14 text-[#A78BFA] border-[#A78BFA]/35",
    dot: "bg-[#A78BFA]",
    label: "Low",
  },
  HEALTHY: {
    badge: "bg-[#6EE7B7]/14 text-[#6EE7B7] border-[#6EE7B7]/35",
    dot: "bg-[#6EE7B7]",
    label: "Healthy",
  },
};

const toLocalISODate = (dateObj: Date): string => {
  const y = dateObj.getFullYear();
  const m = String(dateObj.getMonth() + 1).padStart(2, "0");
  const d = String(dateObj.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
};

const addDaysLocalISO = (baseIso: string, days: number): string => {
  const [y, m, d] = baseIso.split("-").map(Number);
  const dt = new Date(y, (m || 1) - 1, d || 1);
  dt.setDate(dt.getDate() + Math.max(0, days));
  return toLocalISODate(dt);
};

export const ReorderPage: React.FC<ReorderPageProps> = ({ onNavigateTab }) => {
  const { t, language, formatMoney } = useLanguage();
  const isKn = language === "kn";

  const [recommendations, setRecommendations] = useState<ReorderRecommendation[]>([]);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [business, setBusiness] = useState<Business | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [searchTerm, setSearchTerm] = useState("");
  const [activeTab, setActiveTab] = useState<"NEEDS_REORDER" | "ALL_INVENTORY">("NEEDS_REORDER");
  const [urgencyFilter, setUrgencyFilter] = useState<"ALL" | UrgencyTier>("ALL");
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [customQuantities, setCustomQuantities] = useState<Record<number, number>>({});

  // Portalled PO Creation Modal
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [selectedSupplierId, setSelectedSupplierId] = useState<number | null>(null);
  const [poNotes, setPoNotes] = useState("");
  const [converting, setConverting] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);
  const [conversionSuccess, setConversionSuccess] = useState<{
    poNumber: string;
    itemCount: number;
    totalAmount: number;
    whatsappUrl: string | null;
  } | null>(null);

  const fetchRecommendationsAndSuppliers = async () => {
    setLoading(true);
    setError(null);
    try {
      const [recs, supps, profile] = await Promise.all([
        api.getRecommendations(true),
        api.getSuppliers(),
        api.getBusinessProfile().catch(() => null),
      ]);
      setRecommendations(recs);
      setSuppliers(supps);
      if (profile) setBusiness(profile);

      const initialQtys: Record<number, number> = {};
      recs.forEach((r) => {
        initialQtys[r.product_id] = r.recommended_order_qty;
      });
      setCustomQuantities(initialQtys);

      const needsReorderIds = recs.filter((d) => d.needs_reorder).map((d) => d.product_id);
      setSelectedIds(needsReorderIds);

      if (supps.length > 0 && !selectedSupplierId) {
        setSelectedSupplierId(supps[0].id);
      }
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Failed to load replenishment recommendations"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchRecommendationsAndSuppliers();
  }, []);

  // Summary stats across catalog
  const stats = useMemo(() => {
    let needsReorderCount = 0;
    let criticalCount = 0;
    let highCount = 0;
    let healthyCount = 0;
    let totalReplenishCost = 0;
    let totalInboundStock = 0;
    let inboundSkuCount = 0;

    recommendations.forEach((r) => {
      if (r.needs_reorder) {
        needsReorderCount += 1;
        totalReplenishCost += r.estimated_cost || 0;
      }
      if (r.incoming_po_stock > 0) {
        totalInboundStock += r.incoming_po_stock;
        inboundSkuCount += 1;
      }
      if (r.urgency_level === "CRITICAL") criticalCount += 1;
      else if (r.urgency_level === "HIGH") highCount += 1;
      else if (r.urgency_level === "HEALTHY") healthyCount += 1;
    });

    return {
      totalSkus: recommendations.length,
      needsReorderCount,
      criticalCount,
      highCount,
      urgentCount: criticalCount + highCount,
      healthyCount,
      totalReplenishCost,
      totalInboundStock,
      inboundSkuCount,
    };
  }, [recommendations]);

  const tabItems = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    return recommendations.filter((r) => {
      if (activeTab === "NEEDS_REORDER" && !r.needs_reorder) return false;
      if (q) {
        const matchName = r.product_name.toLowerCase().includes(q);
        const matchSku = (r.sku || "").toLowerCase().includes(q);
        const matchSup = (r.supplier_name || "").toLowerCase().includes(q);
        const matchReason = (r.reason || "").toLowerCase().includes(q);
        if (!matchName && !matchSku && !matchSup && !matchReason) return false;
      }
      return true;
    });
  }, [recommendations, activeTab, searchTerm]);

  const filtered = useMemo(() => {
    if (urgencyFilter === "ALL") return tabItems;
    return tabItems.filter((r) => r.urgency_level === urgencyFilter);
  }, [tabItems, urgencyFilter]);

  const allFilteredSelected =
    filtered.length > 0 && filtered.every((r) => selectedIds.includes(r.product_id));

  const handleToggleSelect = (id: number) => {
    setSelectedIds((prev) =>
      prev.includes(id) ? prev.filter((i) => i !== id) : [...prev, id]
    );
  };

  const handleToggleSelectAllVisible = () => {
    const visibleIds = filtered.map((r) => r.product_id);
    if (allFilteredSelected) {
      setSelectedIds((prev) => prev.filter((id) => !visibleIds.includes(id)));
    } else {
      setSelectedIds((prev) => Array.from(new Set([...prev, ...visibleIds])));
    }
  };

  const handleQuantityChange = (productId: number, qty: number) => {
    setCustomQuantities((prev) => ({
      ...prev,
      [productId]: Math.max(1, qty),
    }));
  };

  const handleOpenPOModal = (singleProductId?: number) => {
    setModalError(null);
    if (singleProductId) {
      setSelectedIds([singleProductId]);
    }
    const targetItems = recommendations.filter((r) =>
      singleProductId ? r.product_id === singleProductId : selectedIds.includes(r.product_id)
    );

    const firstItemSupplier = targetItems[0]?.supplier_id;
    if (firstItemSupplier && suppliers.some((s) => s.id === firstItemSupplier)) {
      setSelectedSupplierId(firstItemSupplier);
    } else if (suppliers.length > 0 && !selectedSupplierId) {
      setSelectedSupplierId(suppliers[0].id);
    }

    setConversionSuccess(null);
    setIsModalOpen(true);
  };

  const handleConfirmCreatePO = async () => {
    if (selectedIds.length === 0 || !selectedSupplierId) {
      setModalError("Select a supplier and at least one product to raise a Purchase Order.");
      return;
    }

    setConverting(true);
    setModalError(null);
    try {
      const orderItems = selectedIds.map((pid) => ({
        product_id: pid,
        quantity: customQuantities[pid] || 1,
      }));

      const po = await api.convertRecommendationsToPO(
        selectedSupplierId,
        undefined,
        orderItems,
        poNotes.trim() || "Generated via SmartStock Replenishment Intelligence"
      );

      const supplier = suppliers.find((item) => item.id === selectedSupplierId);
      const orderedLines = orderItems.map((item, index) => {
        const product = recommendations.find((rec) => rec.product_id === item.product_id);
        return `${index + 1}. ${product?.product_name || `Product ${item.product_id}`} - ${item.quantity} ${
          product?.unit || "units"
        }`;
      });
      const address = [
        business?.address_line,
        business?.city,
        business?.district,
        business?.state,
        business?.pincode,
      ]
        .filter(Boolean)
        .join(", ");
      const whatsappMessage = [
        `*ಹೊಸ ಖರೀದಿ ಆರ್ಡರ್ / Purchase Order #${po.po_number}*`,
        `To: ${supplier?.name || "Wholesale Distributor"}`,
        `From: ${business?.name || "Store"}${address ? `, ${address}` : ""}`,
        "--------------------------------",
        ...orderedLines,
        "--------------------------------",
        `ಒಟ್ಟು ಅಂದಾಜು ಮೊತ್ತ: ₹${po.total_amount.toFixed(2)}`,
        "ದಯವಿಟ್ಟು ಅನುಕೂಲವಾದಾಗ ಕಳುಹಿಸಿಕೊಡಿ.",
      ].join("\n");

      setConversionSuccess({
        poNumber: po.po_number,
        itemCount: po.items?.length || orderItems.length,
        totalAmount: po.total_amount || 0,
        whatsappUrl: buildWhatsAppUrl(supplier?.phone, whatsappMessage),
      });

      setIsModalOpen(false);
      await fetchRecommendationsAndSuppliers();
    } catch (err: unknown) {
      setModalError(getErrorMessage(err, "Failed to create Purchase Order"));
    } finally {
      setConverting(false);
    }
  };

  const selectedItems = recommendations.filter((r) => selectedIds.includes(r.product_id));
  const totalSelectedCost = selectedItems.reduce((sum, r) => {
    const qty =
      customQuantities[r.product_id] !== undefined
        ? customQuantities[r.product_id]
        : r.recommended_order_qty;
    return sum + qty * r.unit_cost;
  }, 0);

  const chosenSupplier = suppliers.find((s) => s.id === selectedSupplierId);
  const estimatedEta = chosenSupplier
    ? addDaysLocalISO(toLocalISODate(new Date()), chosenSupplier.lead_time_days || 3)
    : addDaysLocalISO(toLocalISODate(new Date()), 3);

  const hasActiveFilters =
    searchTerm.trim() !== "" || urgencyFilter !== "ALL" || activeTab !== "NEEDS_REORDER";

  const clearFilters = () => {
    setSearchTerm("");
    setUrgencyFilter("ALL");
    setActiveTab("NEEDS_REORDER");
  };

  return (
    <div className="max-w-7xl mx-auto pb-2">
      {/* Replenishment Terminal */}
      <div className="rounded-2xl bg-[#0D121D]/90 border border-white/[0.08] shadow-sm relative overflow-hidden backdrop-blur-xl">
        {/* 1. Terminal Header & Primary Toolbar */}
        <div className="relative z-10 flex flex-col sm:flex-row sm:items-center justify-between gap-4 px-5 sm:px-7 py-4 border-b border-white/[0.08]">
          <div className="flex items-center gap-3.5 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-white/[0.04] border border-white/10 text-[#FBBF24] flex items-center justify-center shrink-0">
              <ShoppingCart className="w-4 h-4" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-mono text-[#6EE7B7] tracking-wider uppercase font-semibold">
                  {t("navReorder")}
                </span>
                <span className="text-[10.5px] font-mono px-2 py-0.5 rounded-md bg-white/[0.06] border border-white/[0.12] text-[#A1AEBB] tabular-nums">
                  {filtered.length} {isKn ? "ವಸ್ತುಗಳು" : filtered.length === 1 ? "item" : "items"}
                </span>
              </div>
              <p className="text-[11.5px] text-[#A1AEBB] mt-0.5">
                {isKn
                  ? "ದೈನಂದಿನ ಮಾರಾಟ, ವಿತರಣಾ ಅವಧಿ ಮತ್ತು ಬರುತ್ತಿರುವ ಸ್ಟಾಕ್ ಆಧಾರಿತ ಆರ್ಡರ್ ಶಿಫಾರಸುಗಳು"
                  : "Suggested orders based on daily sales, supplier delivery time, and incoming stock"}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            <button
              type="button"
              onClick={fetchRecommendationsAndSuppliers}
              className="liquid-btn-secondary p-2 rounded-xl text-[#A1AEBB] hover:text-[#F8FAFC] shrink-0"
              title={t("refresh")}
              aria-label={t("refresh")}
            >
              <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin text-[#5EEAD4]" : ""}`} />
            </button>

            <button
              type="button"
              onClick={() => handleOpenPOModal()}
              disabled={selectedIds.length === 0}
              className="liquid-btn-primary px-4 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 whitespace-nowrap shrink-0 disabled:opacity-45"
            >
              <FilePlus className="w-4 h-4" />
              <span>
                {isKn ? `PO ರಚಿಸಿ (${selectedIds.length})` : `Create PO (${selectedIds.length})`}
              </span>
              {selectedIds.length > 0 && (
                <span className="hidden sm:inline font-mono text-[11px] opacity-90">
                  · {formatMoney(totalSelectedCost)}
                </span>
              )}
            </button>
          </div>
        </div>

        {/* Inline Success Notification Banner */}
        {conversionSuccess && (
          <div className="relative z-10 px-5 sm:px-7 py-3 bg-[#6EE7B7]/12 border-b border-[#6EE7B7]/30 flex flex-wrap items-center justify-between gap-3 text-xs">
            <div className="flex items-center gap-2.5 text-[#6EE7B7]">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>
                Purchase Order <strong className="font-mono">{conversionSuccess.poNumber}</strong>{" "}
                issued for <strong>{conversionSuccess.itemCount}</strong> line(s) (Est.{" "}
                <strong className="font-mono">{formatMoney(conversionSuccess.totalAmount)}</strong>).
              </span>
            </div>
            <div className="flex items-center gap-2">
              {conversionSuccess.whatsappUrl && (
                <button
                  type="button"
                  onClick={() => openWhatsAppUrl(conversionSuccess.whatsappUrl)}
                  className="liquid-btn-secondary px-3 py-1 rounded-lg text-[11px] font-bold text-[#6EE7B7] inline-flex items-center gap-1.5"
                >
                  <MessageCircle className="w-3.5 h-3.5" />
                  <span>{t("sendPurchaseOrder")}</span>
                </button>
              )}
              {onNavigateTab && (
                <button
                  type="button"
                  onClick={() => onNavigateTab("purchases")}
                  className="liquid-btn-primary px-3 py-1 rounded-lg text-[11px] font-bold inline-flex items-center gap-1.5"
                >
                  <span>{isKn ? "ಖರೀದಿಗಳಲ್ಲಿ ನೋಡಿ" : "View in Purchases"}</span>
                  <ExternalLink className="w-3 h-3" />
                </button>
              )}
              <button
                type="button"
                onClick={() => setConversionSuccess(null)}
                className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC]"
                aria-label="Dismiss PO confirmation"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}

        {/* 2. Calm 3-Number Summary Strip */}
        <div className="relative z-10 grid grid-cols-1 sm:grid-cols-3 divide-y sm:divide-y-0 sm:divide-x divide-white/[0.08] border-b border-white/[0.08]">
          {/* Col 1: Needs Reorder */}
          <div className="px-5 sm:px-6 py-4 flex flex-col justify-between min-w-0">
            <div className="flex items-center justify-between gap-2 min-w-0">
              <span className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[#A1AEBB] truncate">
                {isKn ? "ಮರು-ಆರ್ಡರ್ ಬೇಕು" : "Needs Reorder"}
              </span>
              {stats.urgentCount > 0 ? (
                <button
                  type="button"
                  onClick={() => {
                    setActiveTab("NEEDS_REORDER");
                    setUrgencyFilter(stats.criticalCount > 0 ? "CRITICAL" : "HIGH");
                  }}
                  className="text-[11px] font-semibold text-[#FB7185] hover:underline whitespace-nowrap shrink-0"
                >
                  {stats.urgentCount} {isKn ? "ತುರ್ತು →" : "urgent →"}
                </button>
              ) : (
                <span className="text-[11px] font-semibold text-[#6EE7B7] whitespace-nowrap shrink-0">
                  {isKn ? "ಎಲ್ಲಾ ಸ್ಟಾಕ್ ಇದೆ" : "All stocked"}
                </span>
              )}
            </div>
            <div
              className={`text-2xl sm:text-[28px] font-extrabold tracking-tight tabular-nums mt-1.5 ${
                stats.needsReorderCount > 0 ? "text-[#FBBF24]" : "text-[#6EE7B7]"
              }`}
            >
              {stats.needsReorderCount}{" "}
              <span className="text-xs font-medium text-[#A1AEBB]">
                {isKn ? "ವಸ್ತುಗಳು" : stats.needsReorderCount === 1 ? "item" : "items"}
              </span>
            </div>
            <div className="mt-2 text-[11px] text-[#A1AEBB] tabular-nums">
              {isKn
                ? `ತುರ್ತು: ${stats.criticalCount} · ಹೆಚ್ಚಿನ ಆದ್ಯತೆ: ${stats.highCount}`
                : `Critical: ${stats.criticalCount} · High: ${stats.highCount}`}
            </div>
          </div>

          {/* Col 2: Est. Order Cost */}
          <div className="px-5 sm:px-6 py-4 flex flex-col justify-between min-w-0">
            <div className="flex items-center justify-between gap-2 min-w-0">
              <span className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[#A1AEBB] truncate">
                {isKn ? "ಅಂದಾಜು ಆರ್ಡರ್ ವೆಚ್ಚ" : "Est. Order Cost"}
              </span>
              <span className="text-[11px] font-medium text-[#6EE7B7] whitespace-nowrap shrink-0 tabular-nums">
                {selectedIds.length} {isKn ? "ಆಯ್ಕೆ" : "selected"}
              </span>
            </div>
            <div className="text-2xl sm:text-[28px] font-extrabold text-[#F8FAFC] tracking-tight tabular-nums mt-1.5">
              {formatMoney(selectedIds.length > 0 ? totalSelectedCost : stats.totalReplenishCost)}
            </div>
            <div className="mt-2 text-[11px] text-[#A1AEBB] tabular-nums truncate">
              {isKn
                ? `ಒಟ್ಟು ಶಿಫಾರಸು: ${formatMoney(stats.totalReplenishCost)}`
                : `All recommended: ${formatMoney(stats.totalReplenishCost)}`}
            </div>
          </div>

          {/* Col 3: Incoming Stock */}
          <div className="px-5 sm:px-6 py-4 flex flex-col justify-between min-w-0">
            <div className="flex items-center justify-between gap-2 min-w-0">
              <span className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[#A1AEBB] truncate">
                {isKn ? "ಬರುತ್ತಿರುವ ಸ್ಟಾಕ್" : "Incoming Stock"}
              </span>
              <span className="text-[11px] font-medium text-[#7DD3FC] whitespace-nowrap shrink-0 tabular-nums">
                {stats.inboundSkuCount} {isKn ? "PO ನಲ್ಲಿ" : "on open POs"}
              </span>
            </div>
            <div className="text-2xl sm:text-[28px] font-extrabold text-[#7DD3FC] tracking-tight tabular-nums mt-1.5">
              {Number(stats.totalInboundStock.toFixed(1))}{" "}
              <span className="text-xs font-medium text-[#A1AEBB]">
                {isKn ? "ಘಟಕಗಳು" : "units"}
              </span>
            </div>
            <div className="mt-2 text-[11px] text-[#A1AEBB] tabular-nums">
              {isKn
                ? `${stats.healthyCount} ಆರೋಗ್ಯಕರ · ಒಟ್ಟು ${stats.totalSkus} ವಸ್ತುಗಳು`
                : `${stats.healthyCount} healthy · ${stats.totalSkus} total items`}
            </div>
          </div>
        </div>

        {/* 3. Integrated Search, Clean Tabs & Urgency Dropdown */}
        <div className="relative z-10 px-5 sm:px-7 py-3 border-b border-white/[0.08] flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div className="relative flex-1 lg:max-w-md">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-[#A1AEBB]" />
            <input
              type="text"
              placeholder={
                isKn
                  ? "ವಸ್ತು, SKU ಅಥವಾ ವಿತರಕರ ಹೆಸರು ಹುಡುಕಿ..."
                  : "Search product, SKU, or supplier..."
              }
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              className="w-full pl-9 pr-8 py-1.5 rounded-xl bg-[#080B10]/70 border border-white/[0.12] text-xs text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:border-[#5EEAD4] focus:outline-none focus:ring-2 focus:ring-[#5EEAD4]/20 transition-all"
            />
            {searchTerm && (
              <button
                type="button"
                onClick={() => setSearchTerm("")}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#A1AEBB] hover:text-[#F8FAFC]"
                aria-label="Clear reorder search"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between lg:justify-end gap-5">
            {/* Underline Tabs */}
            <div className="flex items-center gap-5 text-xs font-semibold">
              <button
                type="button"
                onClick={() => setActiveTab("NEEDS_REORDER")}
                className={`pb-1.5 relative transition-all whitespace-nowrap ${
                  activeTab === "NEEDS_REORDER"
                    ? "text-[#F8FAFC] font-bold"
                    : "text-[#A1AEBB] hover:text-[#F8FAFC]"
                }`}
              >
                {isKn ? "ಆರ್ಡರ್ ಬೇಕು" : "Needs Order"}
                <span className="ml-1 text-[10.5px] font-mono text-[#A1AEBB] tabular-nums">
                  ({stats.needsReorderCount})
                </span>
                {activeTab === "NEEDS_REORDER" && (
                  <span className="absolute bottom-0 left-0 right-0 h-0.5 rounded-full bg-[#FBBF24]" />
                )}
              </button>

              <button
                type="button"
                onClick={() => setActiveTab("ALL_INVENTORY")}
                className={`pb-1.5 relative transition-all whitespace-nowrap ${
                  activeTab === "ALL_INVENTORY"
                    ? "text-[#F8FAFC] font-bold"
                    : "text-[#A1AEBB] hover:text-[#F8FAFC]"
                }`}
              >
                {isKn ? "ಎಲ್ಲಾ ವಸ್ತುಗಳು" : "All Products"}
                <span className="ml-1 text-[10.5px] font-mono text-[#A1AEBB] tabular-nums">
                  ({stats.totalSkus})
                </span>
                {activeTab === "ALL_INVENTORY" && (
                  <span className="absolute bottom-0 left-0 right-0 h-0.5 rounded-full bg-[#6EE7B7]" />
                )}
              </button>
            </div>

            {/* Dark Urgency Dropdown */}
            <div className="flex items-center gap-2 shrink-0">
              <Filter className="w-3.5 h-3.5 text-[#A1AEBB]" />
              <select
                value={urgencyFilter}
                onChange={(e) => setUrgencyFilter(e.target.value as "ALL" | UrgencyTier)}
                aria-label="Filter by urgency"
                className="px-3 py-1.5 bg-[#080B10]/80 border border-white/[0.12] rounded-xl text-xs font-medium text-[#F8FAFC] focus:border-[#5EEAD4] focus:outline-none focus:ring-2 focus:ring-[#5EEAD4]/20 transition-all"
              >
                <option value="ALL" className="bg-[#111722] text-[#F8FAFC]">
                  {isKn ? `ಎಲ್ಲಾ ಆದ್ಯತೆಗಳು (${tabItems.length})` : `All Urgencies (${tabItems.length})`}
                </option>
                <option value="CRITICAL" className="bg-[#111722] text-[#F8FAFC]">
                  {isKn ? "ತಕ್ಷಣ ಆರ್ಡರ್ (ತುರ್ತು)" : "Order Now (Critical)"}
                </option>
                <option value="HIGH" className="bg-[#111722] text-[#F8FAFC]">
                  {isKn ? "ಹೆಚ್ಚಿನ ಆದ್ಯತೆ" : "High Priority"}
                </option>
                <option value="MEDIUM" className="bg-[#111722] text-[#F8FAFC]">
                  {isKn ? "ಶೀಘ್ರದಲ್ಲೇ ಗಮನಿಸಿ" : "Watch Soon"}
                </option>
                <option value="LOW" className="bg-[#111722] text-[#F8FAFC]">
                  {isKn ? "ಕಡಿಮೆ ಆದ್ಯತೆ" : "Low Priority"}
                </option>
                <option value="HEALTHY" className="bg-[#111722] text-[#F8FAFC]">
                  {isKn ? "ಸಾಕಷ್ಟು ಸ್ಟಾಕ್ ಇದೆ" : "Healthy Stock"}
                </option>
              </select>
            </div>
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
              onClick={fetchRecommendationsAndSuppliers}
              className="underline font-semibold hover:text-[#F8FAFC]"
            >
              Retry
            </button>
          </div>
        )}

        {/* 5. Replenishment Ledger Table / Cardless Empty State */}
        <div className="relative z-10">
          {loading ? (
            <div className="py-16 text-center text-[#A1AEBB] text-xs space-y-2.5">
              <RefreshCw className="w-5 h-5 animate-spin mx-auto text-[#5EEAD4]" />
              <div>{t("loading")}</div>
            </div>
          ) : filtered.length === 0 ? (
            <div className="py-12 px-6 flex flex-col items-center justify-center text-center">
              <div className="w-10 h-10 rounded-xl bg-white/[0.04] border border-white/10 flex items-center justify-center text-[#6EE7B7] mb-3">
                <CheckCircle2 className="w-5 h-5" />
              </div>
              <h3 className="text-sm font-bold text-[#F8FAFC] tracking-tight">
                {activeTab === "NEEDS_REORDER" && urgencyFilter === "ALL" && !searchTerm
                  ? isKn
                    ? "ಎಲ್ಲಾ ಸ್ಟಾಕ್ ಮಟ್ಟಗಳು ಸರಿಯಾಗಿವೆ"
                    : "All Stock Levels Healthy"
                  : isKn
                  ? "ಯಾವುದೇ ವಸ್ತುಗಳು ಕಂಡುಬಂದಿಲ್ಲ"
                  : "No Matching Products"}
              </h3>
              <p className="text-xs text-[#A1AEBB] max-w-md mt-1.5 mb-5 leading-relaxed">
                {activeTab === "NEEDS_REORDER" && urgencyFilter === "ALL" && !searchTerm
                  ? isKn
                    ? "ಎಲ್ಲಾ ವಸ್ತುಗಳು ಕನಿಷ್ಠ ಸ್ಟಾಕ್ ಮಟ್ಟಕ್ಕಿಂತ ಹೆಚ್ಚಿವೆ. ಎಲ್ಲಾ ವಸ್ತುಗಳನ್ನು ಪರಿಶೀಲಿಸಲು ಕೆಳಗಿನ ಬಟನ್ ಒತ್ತಿ."
                    : "Every tracked product is above its minimum stock level. Switch to All Products to check full stock status."
                  : isKn
                  ? "ಬೇರೆ ವಸ್ತುಗಳನ್ನು ನೋಡಲು ಹುಡುಕಾಟ ಅಥವಾ ಫಿಲ್ಟರ್ ಬದಲಾಯಿಸಿ."
                  : "Try clearing your search or changing the urgency filter."}
              </p>
              <div className="flex items-center gap-2.5">
                {hasActiveFilters && (
                  <button
                    type="button"
                    onClick={clearFilters}
                    className="liquid-btn-secondary px-3.5 py-2 rounded-xl text-xs font-semibold"
                  >
                    {isKn ? "ಫಿಲ್ಟರ್ ತೆರವುಗೊಳಿಸಿ" : "Reset Filters"}
                  </button>
                )}
                {activeTab === "NEEDS_REORDER" && (
                  <button
                    type="button"
                    onClick={() => {
                      setActiveTab("ALL_INVENTORY");
                      setUrgencyFilter("ALL");
                    }}
                    className="liquid-btn-primary px-4 py-2 rounded-xl text-xs font-bold"
                  >
                    {isKn ? "ಎಲ್ಲಾ ವಸ್ತುಗಳನ್ನು ನೋಡಿ" : "View All Products"}
                  </button>
                )}
              </div>
            </div>
          ) : (
            <>
              {/* Mobile Card List View (<md) */}
              <div className="block md:hidden divide-y divide-white/[0.08]">
                {filtered.map((r) => {
                  const isSelected = selectedIds.includes(r.product_id);
                  const qty =
                    customQuantities[r.product_id] !== undefined
                      ? customQuantities[r.product_id]
                      : r.recommended_order_qty;
                  const lineTotal = qty * r.unit_cost;
                  const cfg =
                    URGENCY_CONFIG[r.urgency_level as UrgencyTier] || URGENCY_CONFIG.HEALTHY;

                  return (
                    <div
                      key={r.product_id}
                      className={`p-4 space-y-3 transition-colors ${
                        isSelected ? "bg-[#5EEAD4]/[0.04]" : ""
                      }`}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex items-start gap-2.5 min-w-0">
                          <input
                            type="checkbox"
                            checked={isSelected}
                            onChange={() => handleToggleSelect(r.product_id)}
                            aria-label={`Select ${r.product_name}`}
                            className="mt-1 rounded border-white/25 bg-[#080B10] text-[#5EEAD4] focus:ring-[#5EEAD4] cursor-pointer"
                          />
                          <div className="min-w-0">
                            <div className="font-semibold text-[#F8FAFC] text-sm truncate">
                              <KannadaText text={r.product_name} />
                            </div>
                            <div className="text-[11px] text-[#7DD3FC] mt-0.5 truncate">
                              {r.supplier_name ? `Distributor: ${r.supplier_name}` : "Assign supplier on PO"}
                              {r.sku ? <span className="text-[#A1AEBB]/75 font-mono"> • {r.sku}</span> : null}
                            </div>
                          </div>
                        </div>

                        <span
                          className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-lg text-[10px] font-bold border shrink-0 ${cfg.badge}`}
                        >
                          <span className={`w-1.5 h-1.5 rounded-full ${cfg.dot}`} />
                          {cfg.label}
                        </span>
                      </div>

                      <p className="text-[11px] text-[#A1AEBB]/90 line-clamp-2">
                        {r.reason}
                      </p>

                      <div className="grid grid-cols-2 gap-2 text-xs bg-white/[0.02] p-2.5 rounded-xl border border-white/[0.06] font-mono tabular-nums">
                        <div>
                          <span className="text-[10px] font-sans text-[#A1AEBB] uppercase tracking-wider block">
                            {isKn ? "ಸ್ಟಾಕ್ / ಬಾಕಿ ದಿನಗಳು" : "Stock / Days Left"}
                          </span>
                          <span className="text-[#F8FAFC] font-bold">
                            {Number(Number(r.current_stock ?? 0).toFixed(1))} {r.unit}
                          </span>
                          <span
                            className={`block text-[10.5px] ${
                              r.stockout_risk_days != null && r.stockout_risk_days <= 3
                                ? "text-[#FB7185] font-semibold"
                                : "text-[#A1AEBB]"
                            }`}
                          >
                            {r.stockout_risk_days != null && r.stockout_risk_days < 900
                              ? isKn
                                ? `~${Number(r.stockout_risk_days).toFixed(1)} ದಿನ ಬಾಕಿ`
                                : `~${Number(r.stockout_risk_days).toFixed(1)}d left`
                              : isKn
                              ? "ಸಾಕಷ್ಟು ಸ್ಟಾಕ್"
                              : "Well stocked"}
                          </span>
                        </div>

                        <div className="text-right">
                          <span className="text-[10px] font-sans text-[#A1AEBB] uppercase tracking-wider block">
                            {isKn ? "ಆರ್ಡರ್ ಪ್ರಮಾಣ" : "Suggested Order"}
                          </span>
                          <span className="text-[#6EE7B7] font-bold">
                            +{Number(Number(qty ?? 0).toFixed(1))} {r.unit}
                          </span>
                          <span className="block text-[10.5px] text-[#A1AEBB]">
                            {formatMoney(lineTotal)}
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center justify-between pt-1">
                        <span className="text-[11px] text-[#A1AEBB] font-mono">
                          {isKn ? "ಕನಿಷ್ಠ:" : "Min:"} {Number(r.reorder_point ?? 0).toFixed(1)}
                        </span>

                        <button
                          type="button"
                          onClick={() => handleOpenPOModal(r.product_id)}
                          className={`inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-bold ${
                            r.urgency_level === "CRITICAL" || r.urgency_level === "HIGH"
                              ? "liquid-btn-primary"
                              : "liquid-btn-secondary text-[#6EE7B7]"
                          }`}
                        >
                          <span>{isKn ? "ಆರ್ಡರ್ ಮಾಡಿ" : "Order"}</span>
                          <ArrowRight className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Desktop Table View (>=md) */}
              <div className="hidden md:block overflow-x-auto">
                <table className="w-full text-left text-xs">
                <thead className="bg-[#080B10]/35 border-b border-white/[0.08] text-[10.5px] text-[#A1AEBB] font-semibold uppercase tracking-[0.1em]">
                  <tr>
                    <th className="px-3 sm:px-5 py-3 text-center w-10">
                      <input
                        type="checkbox"
                        checked={allFilteredSelected}
                        onChange={handleToggleSelectAllVisible}
                        aria-label="Select all visible reorder items"
                        className="rounded border-white/25 bg-[#080B10] text-[#5EEAD4] focus:ring-[#5EEAD4] cursor-pointer"
                      />
                    </th>
                    <th className="px-2.5 py-3">{isKn ? "ವಸ್ತು ಮತ್ತು ವಿತರಕರು" : "Product & Supplier"}</th>
                    <th className="px-2.5 py-3 whitespace-nowrap">{isKn ? "ಆದ್ಯತೆ" : "Urgency"}</th>
                    <th className="px-2.5 py-3 text-right whitespace-nowrap">{isKn ? "ಸ್ಟಾಕ್ ಮತ್ತು ಕನಿಷ್ಠ" : "Stock & Min"}</th>
                    <th className="px-2.5 py-3 text-right whitespace-nowrap">{isKn ? "ದೈನಂದಿನ ಮಾರಾಟ" : "Daily Sales"}</th>
                    <th className="px-2.5 py-3 text-right whitespace-nowrap">{isKn ? "ಆರ್ಡರ್ ಪ್ರಮಾಣ ಮತ್ತು ವೆಚ್ಚ" : "Order Qty & Cost"}</th>
                    <th className="px-3 sm:px-5 py-3 text-right whitespace-nowrap">{isKn ? "ಕ್ರಿಯೆ" : "Action"}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.06]">
                  {filtered.map((r) => {
                    const isSelected = selectedIds.includes(r.product_id);
                    const qty =
                      customQuantities[r.product_id] !== undefined
                        ? customQuantities[r.product_id]
                        : r.recommended_order_qty;
                    const lineTotal = qty * r.unit_cost;
                    const cfg =
                      URGENCY_CONFIG[r.urgency_level as UrgencyTier] || URGENCY_CONFIG.HEALTHY;

                    return (
                      <tr
                        key={r.product_id}
                        className={`border-l-2 transition-all ${
                          isSelected
                            ? "border-l-[#5EEAD4] bg-[#5EEAD4]/[0.04]"
                            : "border-l-transparent hover:border-l-[#5EEAD4]/60 hover:bg-white/[0.025]"
                        }`}
                      >
                        <td className="px-3 sm:px-5 py-3.5 text-center">
                          <input
                            type="checkbox"
                            checked={isSelected}
                            onChange={() => handleToggleSelect(r.product_id)}
                            aria-label={`Select ${r.product_name}`}
                            className="rounded border-white/25 bg-[#080B10] text-[#5EEAD4] focus:ring-[#5EEAD4] cursor-pointer"
                          />
                        </td>

                        <td className="px-2.5 py-3.5 max-w-[270px]">
                          <div className="font-semibold text-[#F8FAFC] text-[13px] truncate">
                            <KannadaText text={r.product_name} />
                          </div>
                          <div className="text-[10.5px] text-[#7DD3FC] mt-0.5 truncate">
                            {r.supplier_name ? `Distributor: ${r.supplier_name}` : "Assign supplier on PO"}
                            {r.sku ? <span className="text-[#A1AEBB]/75 font-mono"> • {r.sku}</span> : null}
                          </div>
                          <div
                            className="text-[10.5px] text-[#A1AEBB]/80 mt-0.5 line-clamp-1"
                            title={r.reason}
                          >
                            {r.reason}
                          </div>
                        </td>

                        <td className="px-2.5 py-3.5 whitespace-nowrap">
                          <span
                            className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-lg text-[10.5px] font-bold border ${cfg.badge}`}
                          >
                            <span className={`w-1.5 h-1.5 rounded-full ${cfg.dot}`} />
                            {cfg.label}
                          </span>
                        </td>

                        <td className="px-2.5 py-3.5 text-right font-mono whitespace-nowrap tabular-nums">
                          <div className="text-[#F8FAFC] font-bold text-[13px]">
                            {Number(Number(r.current_stock ?? 0).toFixed(1))}{" "}
                            <span className="text-[10px] font-normal text-[#A1AEBB]">{r.unit}</span>
                            {(r.incoming_po_stock ?? 0) > 0 && (
                              <span className="text-[#6EE7B7] text-[10.5px] ml-1">
                                (+{Number(Number(r.incoming_po_stock ?? 0).toFixed(1))} PO)
                              </span>
                            )}
                          </div>
                          <div className="text-[10.5px] text-[#A1AEBB] mt-0.5">
                            {isKn ? "ಕನಿಷ್ಠ:" : "Min:"} {Number(r.reorder_point ?? 0).toFixed(1)} · {isKn ? "ವಿತರಣೆ" : "Delivery"} {r.supplier_lead_time_days ?? 0}d
                          </div>
                        </td>

                        <td className="px-2.5 py-3.5 text-right font-mono whitespace-nowrap tabular-nums">
                          <div className="text-[#F8FAFC]/90 font-semibold">
                            {(r.avg_daily_demand ?? 0) > 0
                              ? `${Number(r.avg_daily_demand ?? 0).toFixed(1)}/day`
                              : "0.0/day"}
                          </div>
                          <div
                            className={`text-[10.5px] mt-0.5 ${
                              r.stockout_risk_days != null && r.stockout_risk_days <= 3
                                ? "text-[#FB7185] font-semibold"
                                : "text-[#A1AEBB]"
                            }`}
                          >
                            {r.stockout_risk_days != null && r.stockout_risk_days < 900
                              ? isKn
                                ? `~${Number(r.stockout_risk_days).toFixed(1)} ದಿನ ಬಾಕಿ`
                                : `~${Number(r.stockout_risk_days).toFixed(1)}d left`
                              : isKn
                              ? "ಸಾಕಷ್ಟು ಸ್ಟಾಕ್"
                              : "Well stocked"}
                          </div>
                        </td>

                        <td className="px-2.5 py-3.5 text-right font-mono whitespace-nowrap tabular-nums">
                          <div className="font-bold text-[#6EE7B7] text-[13px]">
                            {Number(Number(qty ?? 0).toFixed(1))}{" "}
                            <span className="text-[10px] font-normal text-[#A1AEBB]">{r.unit}</span>
                          </div>
                          <div className="text-[10.5px] text-[#A1AEBB] mt-0.5">
                            {formatMoney(lineTotal)}
                          </div>
                        </td>

                        <td className="px-3 sm:px-5 py-3.5 text-right whitespace-nowrap">
                          <button
                            type="button"
                            onClick={() => handleOpenPOModal(r.product_id)}
                            className={`inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-bold ${
                              r.urgency_level === "CRITICAL" || r.urgency_level === "HIGH"
                                ? "liquid-btn-primary"
                                : "liquid-btn-secondary text-[#6EE7B7]"
                            }`}
                          >
                            <span>{isKn ? "ಆರ್ಡರ್" : "Order"}</span>
                            <ArrowRight className="w-3 h-3" />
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
      </div>

      {/* Purchase Order Generation Modal (Portalled) */}
      {isModalOpen &&
        createPortal(
          <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-[#080B10]/80 backdrop-blur-md p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4 overflow-y-auto">
            <div className="liquid-modal max-w-2xl w-full p-5 sm:p-6 text-[#F8FAFC] space-y-4 rounded-t-[28px] sm:rounded-2xl max-h-[90vh] overflow-y-auto">
              <div className="flex items-start justify-between pb-3 border-b border-white/[0.08]">
                <div className="flex items-center gap-3">
                  <div className="w-8 h-8 rounded-full bg-[#080B10] border border-[#5EEAD4]/40 text-[#6EE7B7] flex items-center justify-center shrink-0">
                    <FilePlus className="w-4 h-4" />
                  </div>
                  <div>
                    <h3 className="text-sm font-bold text-[#F8FAFC]">
                      {isKn ? "ಖರೀದಿ ಆರ್ಡರ್ ರಚಿಸಿ" : "Create Purchase Order"}
                    </h3>
                    <p className="text-[11px] text-[#A1AEBB] mt-0.5">
                      {isKn
                        ? "ಆರ್ಡರ್ ಪ್ರಮಾಣವನ್ನು ಸರಿಹೊಂದಿಸಿ ಮತ್ತು ನಿಮ್ಮ ವಿತರಕರಿಗೆ ಕಳುಹಿಸಿ."
                        : "Adjust quantities if needed and send directly to your supplier."}
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => setIsModalOpen(false)}
                  className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg"
                  aria-label="Close generate PO modal"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>

              {modalError && (
                <div className="p-2.5 rounded-xl bg-[#FB7185]/15 border border-[#FB7185]/35 text-[#FB7185] text-xs flex items-center gap-2">
                  <AlertCircle className="w-4 h-4 shrink-0" />
                  <span>{modalError}</span>
                </div>
              )}

              <div className="space-y-4 text-xs">
                <div className="p-3.5 rounded-xl bg-[#080B10]/60 border border-white/[0.1] space-y-2">
                  <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB]">
                    Target Supplier / Distributor *
                  </label>
                  {suppliers.length === 0 ? (
                    <div className="text-[#FBBF24] text-xs">
                      No suppliers registered yet. Register one in Suppliers &amp; Vendors first.
                    </div>
                  ) : (
                    <select
                      value={selectedSupplierId || ""}
                      onChange={(e) => setSelectedSupplierId(Number(e.target.value))}
                      className="w-full px-3 py-2 rounded-xl border border-white/[0.14] bg-[#111722] text-[#F8FAFC] font-semibold focus:outline-none focus:border-[#5EEAD4]"
                    >
                      {suppliers.map((s) => (
                        <option key={s.id} value={s.id} className="bg-[#111722] text-[#F8FAFC]">
                          {s.name} (Lead: {s.lead_time_days}d · Net {s.payment_terms_days}d)
                        </option>
                      ))}
                    </select>
                  )}

                  {chosenSupplier && (
                    <div className="text-[11px] text-[#A1AEBB] flex flex-wrap items-center justify-between gap-2 pt-1 tabular-nums">
                      <span>Phone: {chosenSupplier.phone || "Direct Wholesale"}</span>
                      <span>Est. Delivery: {estimatedEta}</span>
                    </div>
                  )}
                </div>

                {/* Selected Line Items */}
                <div className="rounded-xl border border-white/[0.1] overflow-hidden bg-[#080B10]/45">
                  <div className="px-4 py-2.5 bg-white/[0.04] border-b border-white/[0.08] flex items-center justify-between text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB]">
                    <span>Selected Products ({selectedItems.length})</span>
                    <span>Adjust Order Qty</span>
                  </div>
                  <div className="divide-y divide-white/[0.06] max-h-56 overflow-y-auto">
                    {selectedItems.map((item) => {
                      const currentQty =
                        customQuantities[item.product_id] !== undefined
                          ? customQuantities[item.product_id]
                          : item.recommended_order_qty;
                      const lineCost = currentQty * item.unit_cost;

                      return (
                        <div
                          key={item.product_id}
                          className="px-4 py-2.5 flex items-center justify-between gap-3"
                        >
                          <div className="min-w-0">
                            <div className="font-semibold text-[#F8FAFC] truncate">
                              <KannadaText text={item.product_name} />
                            </div>
                            <div className="text-[10.5px] text-[#A1AEBB] font-mono tabular-nums mt-0.5">
                              In Stock: {item.current_stock} {item.unit} • Unit:{" "}
                              {formatMoney(item.unit_cost)}
                            </div>
                          </div>

                          <div className="flex items-center gap-3 shrink-0">
                            <div className="flex items-center rounded-lg border border-white/[0.14] bg-[#080B10]/85 overflow-hidden">
                              <button
                                type="button"
                                onClick={() =>
                                  handleQuantityChange(item.product_id, currentQty - 1)
                                }
                                className="p-1.5 text-[#A1AEBB] hover:text-[#F8FAFC] hover:bg-white/[0.08]"
                                aria-label={`Decrease quantity for ${item.product_name}`}
                              >
                                <Minus className="w-3 h-3" />
                              </button>
                              <input
                                type="number"
                                min="1"
                                step="1"
                                value={currentQty}
                                onChange={(e) =>
                                  handleQuantityChange(
                                    item.product_id,
                                    parseFloat(e.target.value) || 1
                                  )
                                }
                                className="w-14 text-center text-xs font-bold font-mono bg-transparent text-[#F8FAFC] tabular-nums focus:outline-none"
                              />
                              <button
                                type="button"
                                onClick={() =>
                                  handleQuantityChange(item.product_id, currentQty + 1)
                                }
                                className="p-1.5 text-[#A1AEBB] hover:text-[#F8FAFC] hover:bg-white/[0.08]"
                                aria-label={`Increase quantity for ${item.product_name}`}
                              >
                                <Plus className="w-3 h-3" />
                              </button>
                            </div>

                            <div className="w-24 text-right font-mono font-bold text-[#F8FAFC] tabular-nums">
                              {formatMoney(lineCost)}
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>

                <div>
                  <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1">
                    PO Notes / Dispatch Instructions (Optional)
                  </label>
                  <input
                    type="text"
                    value={poNotes}
                    onChange={(e) => setPoNotes(e.target.value)}
                    placeholder="e.g., Urgent morning dispatch requested"
                    className="w-full px-3 py-2 rounded-xl border border-white/[0.14] bg-[#080B10]/85 text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4]"
                  />
                </div>

                <div className="p-3.5 rounded-xl bg-[#5EEAD4]/[0.08] border border-[#5EEAD4]/25 flex items-center justify-between tabular-nums">
                  <span className="font-semibold text-[#F8FAFC]">
                    {isKn ? "ಒಟ್ಟು ಅಂದಾಜು ವೆಚ್ಚ" : "Total Estimated Cost"}
                  </span>
                  <span className="text-base font-mono font-extrabold text-[#6EE7B7]">
                    {formatMoney(totalSelectedCost)}
                  </span>
                </div>
              </div>

              <div className="pt-3 flex items-center justify-end gap-2.5 border-t border-white/[0.08]">
                <button
                  type="button"
                  onClick={() => setIsModalOpen(false)}
                  className="liquid-btn-secondary px-4 py-2 rounded-xl text-xs font-semibold"
                >
                  {isKn ? "ರದ್ದುಮಾಡಿ" : "Cancel"}
                </button>
                <button
                  type="button"
                  onClick={handleConfirmCreatePO}
                  disabled={converting || selectedIds.length === 0 || !selectedSupplierId}
                  className="liquid-btn-primary px-5 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 disabled:opacity-50"
                >
                  <FilePlus className="w-4 h-4" />
                  <span>
                    {converting
                      ? isKn
                        ? "ರಚಿಸಲಾಗುತ್ತಿದೆ..."
                        : "Creating PO..."
                      : isKn
                      ? "ದೃಢೀಕರಿಸಿ ಮತ್ತು PO ರಚಿಸಿ"
                      : "Confirm & Create PO"}
                  </span>
                </button>
              </div>
            </div>
          </div>,
          document.body
        )}
    </div>
  );
};
