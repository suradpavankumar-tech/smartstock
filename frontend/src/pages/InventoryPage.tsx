import React, { useState, useEffect, useMemo } from "react";
import {
  ClipboardList,
  AlertTriangle,
  Plus,
  Search,
  CheckCircle2,
  RefreshCw,
  Tag,
  Trash2,
  X,
  ArrowDownLeft,
  ArrowUpRight,
} from "lucide-react";
import { api } from "../services/api";
import { StockMovement, ProductBatch, Product } from "../types";
import { useLanguage } from "../context/LanguageContext";
import { BarcodeStickerModal } from "../components/BarcodeStickerModal";
import { KannadaText } from "../components/common/KannadaText";
import { getErrorMessage } from "../utils/errors";

type LedgerTab = "ledger" | "batches" | "expiry";
type MovementFilter = "ALL" | "SALE" | "PURCHASE" | "ADJUSTMENT";

const QUICK_REASONS = [
  { key: "Damaged / Expired", kn: "ಹಾಳಾದ / ಅವಧಿ ಮುಗಿದ" },
  { key: "Stock Count Fix", kn: "ದಾಸ್ತಾನು ಎಣಿಕೆ ತಿದ್ದುಪಡಿ" },
  { key: "Supplier Return", kn: "ಪೂರೈಕೆದಾರರಿಗೆ ವಾಪಸ್" },
  { key: "Extra Stock Found", kn: "ಹೆಚ್ಚುವರಿ ದಾಸ್ತಾನು ಸಿಕ್ಕಿದೆ" },
];

export const InventoryPage: React.FC = () => {
  const { t, language, tData, formatMoney } = useLanguage();
  const isKn = language === "kn";

  const [activeTab, setActiveTab] = useState<LedgerTab>("ledger");
  const [search, setSearch] = useState("");
  const [movementFilter, setMovementFilter] = useState<MovementFilter>("ALL");

  const [movements, setMovements] = useState<StockMovement[]>([]);
  const [batches, setBatches] = useState<ProductBatch[]>([]);
  const [expiringBatches, setExpiringBatches] = useState<ProductBatch[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [loading, setLoading] = useState(true);

  // Clearance sticker modal
  const [stickerProduct, setStickerProduct] = useState<Product | null>(null);

  // Simple Mistake-Proof Stock Adjustment Modal
  const [isAdjustModalOpen, setIsAdjustModalOpen] = useState(false);
  const [selectedProductId, setSelectedProductId] = useState<number | undefined>();
  const [adjustDirection, setAdjustDirection] = useState<"ADD" | "REMOVE">("REMOVE");
  const [adjustQty, setAdjustQty] = useState<string>("");
  const [adjustReason, setAdjustReason] = useState("");
  const [adjustNotes, setAdjustNotes] = useState("");
  const [adjustSubmitting, setAdjustSubmitting] = useState(false);
  const [adjustError, setAdjustError] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    try {
      const [moves, bts, prods, expBts] = await Promise.all([
        api.getStockLedger(),
        api.getBatches(),
        api.getProducts(),
        api.getExpiringBatches(60),
      ]);
      setMovements(moves);
      setBatches(bts);
      setProducts(prods);
      setExpiringBatches(expBts);
    } catch (err) {
      console.error("Failed to load inventory data", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  const productMap = useMemo(() => {
    const map = new Map<number, Product>();
    products.forEach((p) => map.set(p.id, p));
    return map;
  }, [products]);

  const summary = useMemo(() => {
    let stockInCount = 0;
    let stockOutCount = 0;
    movements.forEach((m) => {
      if (m.quantity > 0) stockInCount += 1;
      else if (m.quantity < 0) stockOutCount += 1;
    });
    const expiredCount = expiringBatches.filter((b) => (b.days_until_expiry ?? 0) < 0).length;
    return {
      totalMovements: movements.length,
      stockInCount,
      stockOutCount,
      expiringCount: expiringBatches.length,
      expiredCount,
    };
  }, [movements, expiringBatches]);

  const filteredMovements = useMemo(() => {
    const q = search.trim().toLowerCase();
    return movements.filter((m) => {
      if (movementFilter === "SALE" && m.movement_type !== "SALE") return false;
      if (
        movementFilter === "PURCHASE" &&
        m.movement_type !== "PURCHASE_RECEIVE" &&
        m.movement_type !== "OPENING_STOCK"
      ) {
        return false;
      }
      if (
        movementFilter === "ADJUSTMENT" &&
        (m.movement_type === "SALE" || m.movement_type === "PURCHASE_RECEIVE")
      ) {
        return false;
      }
      if (!q) return true;
      return (
        (m.product_name || "").toLowerCase().includes(q) ||
        (m.reason || "").toLowerCase().includes(q) ||
        (m.reference_id || "").toLowerCase().includes(q) ||
        (m.created_by_name || "").toLowerCase().includes(q)
      );
    });
  }, [movements, search, movementFilter]);

  const filteredBatches = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return batches;
    return batches.filter((b) => {
      const prodName = b.product_name || (b.product_id ? productMap.get(b.product_id)?.name : "") || "";
      return (
        prodName.toLowerCase().includes(q) ||
        (b.batch_number || "").toLowerCase().includes(q)
      );
    });
  }, [batches, search, productMap]);

  const filteredExpiring = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return expiringBatches;
    return expiringBatches.filter((b) => {
      const prodName = b.product_name || (b.product_id ? productMap.get(b.product_id)?.name : "") || "";
      return (
        prodName.toLowerCase().includes(q) ||
        (b.batch_number || "").toLowerCase().includes(q)
      );
    });
  }, [expiringBatches, search, productMap]);

  const selectedProduct = selectedProductId ? productMap.get(selectedProductId) : undefined;
  const parsedAdjustQty = Math.abs(parseFloat(adjustQty) || 0);
  const signedQuantityChange = adjustDirection === "ADD" ? parsedAdjustQty : -parsedAdjustQty;
  const previewNewStock = selectedProduct
    ? Math.round((selectedProduct.current_stock + signedQuantityChange) * 1000) / 1000
    : null;

  const openAdjustModal = (preset?: {
    productId?: number;
    direction?: "ADD" | "REMOVE";
    qty?: number;
    reason?: string;
    notes?: string;
  }) => {
    setSelectedProductId(preset?.productId);
    setAdjustDirection(preset?.direction ?? "REMOVE");
    setAdjustQty(preset?.qty ? String(Math.abs(preset.qty)) : "");
    setAdjustReason(preset?.reason ?? "");
    setAdjustNotes(preset?.notes ?? "");
    setAdjustError(null);
    setIsAdjustModalOpen(true);
  };

  const handleAdjustSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedProductId) return;
    if (parsedAdjustQty <= 0) {
      setAdjustError(isKn ? "ಪ್ರಮಾಣವು 0 ಕ್ಕಿಂತ ಹೆಚ್ಚಿರಬೇಕು." : "Please enter a quantity greater than 0.");
      return;
    }
    setAdjustSubmitting(true);
    setAdjustError(null);

    try {
      await api.adjustStock({
        product_id: selectedProductId,
        quantity_change: signedQuantityChange,
        reason: adjustReason.trim(),
        notes: adjustNotes.trim() || undefined,
      });
      setIsAdjustModalOpen(false);
      loadData();
    } catch (err: unknown) {
      setAdjustError(getErrorMessage(err, "Failed to save stock adjustment"));
    } finally {
      setAdjustSubmitting(false);
    }
  };

  return (
    <div className="max-w-7xl mx-auto pb-2">
      <div className="rounded-2xl bg-[#0D121D]/90 border border-white/[0.08] shadow-sm relative overflow-hidden backdrop-blur-xl">
        {/* 1. Clean Header */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 px-5 sm:px-7 py-4 border-b border-white/[0.08]">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-white/[0.04] border border-white/10 text-[#6EE7B7] flex items-center justify-center shrink-0">
              <ClipboardList className="w-4 h-4 text-[#6EE7B7]" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-semibold text-[#6EE7B7] tracking-wider uppercase">
                  {t("navInventory")}
                </span>
                <span className="text-[10.5px] font-mono px-2 py-0.5 rounded-md bg-white/[0.06] border border-white/[0.1] text-[#A1AEBB] tabular-nums">
                  {movements.length} {isKn ? "ದಾಖಲೆಗಳು" : "entries"}
                </span>
              </div>
              <p className="text-[11.5px] text-[#A1AEBB] mt-0.5">
                {isKn
                  ? "ಅಂಗಡಿಗೆ ಬರುವ ಮತ್ತು ಹೋಗುವ ಪ್ರತಿಯೊಂದು ದಾಸ್ತಾನು ಹಾಗೂ ಅವಧಿ ದಿನಾಂಕಗಳನ್ನು ನೋಡಿ"
                  : "Track every item going in or out of your shop, plus batch expiry dates"}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={loadData}
              className="liquid-btn-secondary p-2 rounded-lg text-[#A1AEBB] hover:text-[#F8FAFC]"
              title={t("refresh")}
              aria-label={t("refresh")}
            >
              <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin text-[#5EEAD4]" : ""}`} />
            </button>
            <button
              type="button"
              onClick={() => openAdjustModal()}
              className="liquid-btn-primary px-3.5 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 whitespace-nowrap"
            >
              <Plus className="w-4 h-4" />
              <span>{isKn ? "ದಾಸ್ತಾನು ಸರಿಪಡಿಸಿ" : "Adjust Stock"}</span>
            </button>
          </div>
        </div>

        {/* 2. Mode Tabs */}
        <div className="px-5 sm:px-7 pt-2.5 flex items-center gap-6 border-b border-white/[0.08] bg-[#080B10]/20 text-xs font-semibold overflow-x-auto">
          <button
            type="button"
            onClick={() => setActiveTab("ledger")}
            className={`pb-2.5 relative transition-all whitespace-nowrap ${
              activeTab === "ledger" ? "text-[#F8FAFC] font-bold" : "text-[#A1AEBB] hover:text-[#F8FAFC]"
            }`}
          >
            {isKn ? "ದಾಸ್ತಾನು ಇತಿಹಾಸ" : "Stock History"}
            <span className="ml-1.5 text-[10.5px] font-mono text-[#A1AEBB] tabular-nums">
              ({movements.length})
            </span>
            {activeTab === "ledger" && (
              <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-[#6EE7B7] rounded-full" />
            )}
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("batches")}
            className={`pb-2.5 relative transition-all whitespace-nowrap ${
              activeTab === "batches" ? "text-[#F8FAFC] font-bold" : "text-[#A1AEBB] hover:text-[#F8FAFC]"
            }`}
          >
            {isKn ? "ಬ್ಯಾಚ್‌ಗಳು" : "Batches"}
            <span className="ml-1.5 text-[10.5px] font-mono text-[#A1AEBB] tabular-nums">
              ({batches.length})
            </span>
            {activeTab === "batches" && (
              <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-[#6EE7B7] rounded-full" />
            )}
          </button>

          <button
            type="button"
            onClick={() => setActiveTab("expiry")}
            className={`pb-2.5 relative transition-all whitespace-nowrap flex items-center gap-1.5 ${
              activeTab === "expiry" ? "text-[#FBBF24] font-bold" : "text-[#A1AEBB] hover:text-[#F8FAFC]"
            }`}
          >
            <AlertTriangle className="w-3.5 h-3.5 text-[#FBBF24]" />
            <span>{isKn ? "ಅವಧಿ ಎಚ್ಚರಿಕೆ" : "Expiry Alerts"}</span>
            {expiringBatches.length > 0 && (
              <span className="px-1.5 py-px rounded-full text-[10px] font-bold bg-[#FBBF24]/18 text-[#FBBF24] border border-[#FBBF24]/35 tabular-nums">
                {expiringBatches.length}
              </span>
            )}
            {activeTab === "expiry" && (
              <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-[#FBBF24] rounded-full" />
            )}
          </button>
        </div>

        {/* 3. Calm 3-Number Summary Strip */}
        <div className="grid grid-cols-1 sm:grid-cols-3 divide-y sm:divide-y-0 sm:divide-x divide-white/[0.08] border-b border-white/[0.08]">
          <div className="px-5 sm:px-6 py-3.5">
            <div className="text-[11px] font-medium text-[#A1AEBB]">
              {isKn ? "ಒಟ್ಟು ದಾಖಲೆಗಳು" : "Total Entries"}
            </div>
            <div className="text-2xl font-extrabold text-[#F8FAFC] tabular-nums mt-1">
              {summary.totalMovements}
            </div>
            <div className="text-[11px] text-[#A1AEBB]/80 mt-1">
              {batches.length} {isKn ? "ಬ್ಯಾಚ್‌ಗಳು ದಾಖಲಾಗಿವೆ" : "batches tracked"}
            </div>
          </div>

          <div className="px-5 sm:px-6 py-3.5">
            <div className="text-[11px] font-medium text-[#A1AEBB]">
              {isKn ? "ಒಳಗೆ / ಹೊರಗೆ" : "Stock In vs Out"}
            </div>
            <div className="flex items-center gap-4 mt-1.5">
              <span className="inline-flex items-center gap-1 text-lg font-extrabold text-[#6EE7B7] tabular-nums">
                <ArrowDownLeft className="w-4 h-4" />
                {summary.stockInCount}
              </span>
              <span className="inline-flex items-center gap-1 text-lg font-extrabold text-[#7DD3FC] tabular-nums">
                <ArrowUpRight className="w-4 h-4" />
                {summary.stockOutCount}
              </span>
            </div>
            <div className="text-[11px] text-[#A1AEBB]/80 mt-1">
              {isKn ? "ಖರೀದಿ / ಮಾರಾಟ ಚಲನೆಗಳು" : "Added entries vs deducted entries"}
            </div>
          </div>

          <button
            type="button"
            onClick={() => setActiveTab("expiry")}
            className="px-5 sm:px-6 py-3.5 text-left hover:bg-white/[0.025] transition-colors"
          >
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-medium text-[#A1AEBB]">
                {isKn ? "ಶೀಘ್ರ ಅವಧಿ ಮುಗಿಯುವವು" : "Expiring Soon (60d)"}
              </span>
              {summary.expiringCount > 0 && (
                <span className="text-[10.5px] font-semibold text-[#FBBF24]">
                  {isKn ? "ನೋಡಿ →" : "View →"}
                </span>
              )}
            </div>
            <div
              className={`text-2xl font-extrabold tabular-nums mt-1 ${
                summary.expiredCount > 0
                  ? "text-[#FB7185]"
                  : summary.expiringCount > 0
                  ? "text-[#FBBF24]"
                  : "text-[#6EE7B7]"
              }`}
            >
              {summary.expiringCount}
            </div>
            <div className="text-[11px] text-[#A1AEBB]/80 mt-1">
              {summary.expiringCount === 0
                ? isKn
                  ? "ಎಲ್ಲಾ ದಾಸ್ತಾನು ತಾಜಾವಾಗಿದೆ"
                  : "All stock fresh"
                : isKn
                ? `${summary.expiredCount} ಅವಧಿ ಮುಗಿದಿವೆ`
                : `${summary.expiredCount} already expired`}
            </div>
          </button>
        </div>

        {/* 4. Search & Type Filter Bar */}
        <div className="px-5 sm:px-7 py-3 border-b border-white/[0.08] flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="relative flex-1 md:max-w-md">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-[#A1AEBB]" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={
                activeTab === "ledger"
                  ? isKn
                    ? "ಉತ್ಪನ್ನ, ಕಾರಣ ಅಥವಾ ಬಿಲ್ ಸಂಖ್ಯೆ ಹುಡುಕಿ..."
                    : "Search product, reason, or reference..."
                  : isKn
                  ? "ಉತ್ಪನ್ನ ಅಥವಾ ಬ್ಯಾಚ್ ಸಂಖ್ಯೆ ಹುಡುಕಿ..."
                  : "Search product or batch number..."
              }
              className="w-full pl-9 pr-8 py-1.5 rounded-xl bg-[#080B10]/70 border border-white/[0.12] text-xs text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:border-[#5EEAD4] focus:outline-none focus:ring-2 focus:ring-[#5EEAD4]/20 transition-all"
            />
            {search && (
              <button
                type="button"
                onClick={() => setSearch("")}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#A1AEBB] hover:text-[#F8FAFC]"
                aria-label="Clear search"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          {activeTab === "ledger" && (
            <div className="flex items-center gap-4 text-xs font-semibold overflow-x-auto">
              {(
                [
                  { key: "ALL", label: isKn ? "ಎಲ್ಲಾ" : "All" },
                  { key: "SALE", label: isKn ? "ಮಾರಾಟ" : "Sales" },
                  { key: "PURCHASE", label: isKn ? "ಖರೀದಿ" : "Purchases" },
                  { key: "ADJUSTMENT", label: isKn ? "ತಿದ್ದುಪಡಿ" : "Adjustments" },
                ] as const
              ).map((tab) => {
                const isActive = movementFilter === tab.key;
                return (
                  <button
                    key={tab.key}
                    type="button"
                    onClick={() => setMovementFilter(tab.key)}
                    className={`pb-1.5 relative transition-all whitespace-nowrap ${
                      isActive ? "text-[#F8FAFC] font-bold" : "text-[#A1AEBB] hover:text-[#F8FAFC]"
                    }`}
                  >
                    {tab.label}
                    {isActive && (
                      <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-[#6EE7B7] rounded-full" />
                    )}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* 5. Main Tab Body */}
        <div>
          {loading ? (
            <div className="py-16 text-center text-[#A1AEBB] text-xs space-y-2.5">
              <RefreshCw className="w-5 h-5 animate-spin mx-auto text-[#5EEAD4]" />
              <div>{t("loading")}</div>
            </div>
          ) : activeTab === "ledger" ? (
            filteredMovements.length === 0 ? (
              <div className="py-14 px-6 text-center text-[#A1AEBB] text-xs">
                {search || movementFilter !== "ALL"
                  ? isKn
                    ? "ಈ ಫಿಲ್ಟರ್‌ಗೆ ಯಾವುದೇ ದಾಖಲೆಗಳಿಲ್ಲ."
                    : "No stock movements match your filter."
                  : isKn
                  ? "ಇನ್ನೂ ಯಾವುದೇ ದಾಸ್ತಾನು ಚಲನೆ ದಾಖಲಾಗಿಲ್ಲ. POS ಮಾರಾಟ ಮತ್ತು ಖರೀದಿಗಳಿಂದ ಇಲ್ಲಿ ಸ್ವಯಂಚಾಲಿತವಾಗಿ ಕಾಣಿಸುತ್ತದೆ."
                  : "No stock movements recorded yet. Movements appear automatically from POS sales and purchases."}
              </div>
            ) : (
              <>
                {/* Desktop Ledger Table (>=md) */}
                <div className="hidden md:block overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#080B10]/35 border-b border-white/[0.08] text-[10.5px] text-[#A1AEBB] font-semibold uppercase tracking-[0.1em]">
                      <tr>
                        <th className="px-5 py-3">{isKn ? "ದಿನಾಂಕ & ಸಮಯ" : "Date & Time"}</th>
                        <th className="px-3 py-3">{isKn ? "ಪ್ರಕಾರ" : "Type"}</th>
                        <th className="px-3 py-3">{isKn ? "ಉತ್ಪನ್ನ" : "Product"}</th>
                        <th className="px-3 py-3 text-right">{isKn ? "ಬದಲಾವಣೆ" : "Change"}</th>
                        <th className="px-3 py-3 text-right">{isKn ? "ಬಾಕಿ" : "Balance"}</th>
                        <th className="px-3 py-3">{isKn ? "ಕಾರಣ / ಉಲ್ಲೇಖ" : "Reason / Ref"}</th>
                        <th className="px-5 py-3 text-right">{isKn ? "ದಾಖಲಿಸಿದವರು" : "By"}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.06]">
                      {filteredMovements.map((m) => {
                        const isPositive = m.quantity > 0;
                        return (
                          <tr
                            key={m.id}
                            className="border-l-2 border-l-transparent hover:border-l-[#5EEAD4]/75 hover:bg-white/[0.025] transition-all"
                          >
                            <td className="px-5 py-3 whitespace-nowrap text-[#A1AEBB] text-[11px] tabular-nums">
                              {new Date(m.created_at).toLocaleString("en-IN", {
                                timeZone: "Asia/Kolkata",
                                day: "2-digit",
                                month: "short",
                                hour: "2-digit",
                                minute: "2-digit",
                              })}
                            </td>
                            <td className="px-3 py-3 whitespace-nowrap">
                              <span
                                className={`px-2 py-0.5 rounded-md text-[10px] font-bold border ${
                                  m.movement_type === "SALE"
                                    ? "bg-[#7DD3FC]/12 text-[#7DD3FC] border-[#7DD3FC]/30"
                                    : m.movement_type === "PURCHASE_RECEIVE"
                                    ? "bg-[#6EE7B7]/12 text-[#6EE7B7] border-[#6EE7B7]/30"
                                    : m.movement_type === "AUDIT_CORRECTION"
                                    ? "bg-[#FBBF24]/12 text-[#FBBF24] border-[#FBBF24]/30"
                                    : "bg-white/[0.06] text-[#A1AEBB] border-white/[0.12]"
                                }`}
                              >
                                {tData(m.movement_type)}
                              </span>
                            </td>
                            <td className="px-3 py-3 font-semibold text-[#F8FAFC] text-[13px]">
                              <KannadaText text={m.product_name} />
                            </td>
                            <td
                              className={`px-3 py-3 text-right font-mono font-bold tabular-nums ${
                                isPositive ? "text-[#6EE7B7]" : "text-[#FB7185]"
                              }`}
                            >
                              {isPositive ? `+${m.quantity}` : m.quantity}
                            </td>
                            <td className="px-3 py-3 text-right font-mono font-semibold text-[#F8FAFC] tabular-nums">
                              {m.balance_after}
                            </td>
                            <td className="px-3 py-3 text-[#A1AEBB] text-[11px]">
                              <div>
                                <KannadaText text={m.reason || "—"} />
                              </div>
                              {m.reference_id && (
                                <span className="text-[10px] font-mono text-[#A1AEBB]/65">
                                  {m.reference_id}
                                </span>
                              )}
                            </td>
                            <td className="px-5 py-3 text-right text-[#A1AEBB] text-[11px] whitespace-nowrap">
                              {m.created_by_name || "System"}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                {/* Mobile Ledger Cards (<md) */}
                <div className="block md:hidden divide-y divide-white/[0.08]">
                  {filteredMovements.map((m) => {
                    const isPositive = m.quantity > 0;
                    return (
                      <div key={m.id} className="p-3.5 space-y-2 hover:bg-white/[0.02]">
                        <div className="flex items-start justify-between gap-2">
                          <div className="font-bold text-sm text-[#F8FAFC]">
                            <KannadaText text={m.product_name} />
                          </div>
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-bold shrink-0 border ${
                              m.movement_type === "SALE"
                                ? "bg-[#7DD3FC]/12 text-[#7DD3FC] border-[#7DD3FC]/30"
                                : m.movement_type === "PURCHASE_RECEIVE"
                                ? "bg-[#6EE7B7]/12 text-[#6EE7B7] border-[#6EE7B7]/30"
                                : "bg-[#FBBF24]/12 text-[#FBBF24] border-[#FBBF24]/30"
                            }`}
                          >
                            {tData(m.movement_type)}
                          </span>
                        </div>

                        <div className="flex items-center justify-between text-xs tabular-nums">
                          <div>
                            <span className="text-[10px] text-[#A1AEBB]">
                              {isKn ? "ಬದಲಾವಣೆ: " : "Change: "}
                            </span>
                            <span
                              className={`font-mono font-bold ${
                                isPositive ? "text-[#6EE7B7]" : "text-[#FB7185]"
                              }`}
                            >
                              {isPositive ? `+${m.quantity}` : m.quantity}
                            </span>
                          </div>
                          <div>
                            <span className="text-[10px] text-[#A1AEBB]">
                              {isKn ? "ಬಾಕಿ: " : "Balance: "}
                            </span>
                            <span className="font-mono font-bold text-[#F8FAFC]">
                              {m.balance_after}
                            </span>
                          </div>
                          <span className="font-mono text-[10px] text-[#A1AEBB]">
                            {new Date(m.created_at).toLocaleDateString("en-IN")}
                          </span>
                        </div>

                        {(m.reason || m.reference_id) && (
                          <div className="text-[10.5px] text-[#A1AEBB] pt-1 border-t border-white/[0.05] truncate">
                            <KannadaText text={m.reason || ""} />
                            {m.reference_id && (
                              <span className="font-mono text-[10px] ml-1.5 text-[#A1AEBB]/70">
                                ({m.reference_id})
                              </span>
                            )}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              </>
            )
          ) : activeTab === "batches" ? (
            filteredBatches.length === 0 ? (
              <div className="py-14 px-6 text-center text-[#A1AEBB] text-xs">
                {isKn
                  ? "ಯಾವುದೇ ಬ್ಯಾಚ್ ದಾಖಲೆಗಳಿಲ್ಲ. ಖರೀದಿ ಸ್ವೀಕರಿಸುವಾಗ ಬ್ಯಾಚ್‌ಗಳು ಇಲ್ಲಿ ಸೇರುತ್ತವೆ."
                  : "No product batches recorded yet. Batches are added automatically when receiving purchases."}
              </div>
            ) : (
              <>
                {/* Desktop Batches Table (>=md) — Now with Product Name! */}
                <div className="hidden md:block overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#080B10]/35 border-b border-white/[0.08] text-[10.5px] text-[#A1AEBB] font-semibold uppercase tracking-[0.1em]">
                      <tr>
                        <th className="px-5 py-3">{isKn ? "ಉತ್ಪನ್ನ" : "Product"}</th>
                        <th className="px-3 py-3">{isKn ? "ಬ್ಯಾಚ್ ಸಂಖ್ಯೆ" : "Batch #"}</th>
                        <th className="px-3 py-3 text-right">{isKn ? "ಪ್ರಮಾಣ" : "Qty"}</th>
                        <th className="px-3 py-3 text-right">{isKn ? "ಖರೀದಿ ಬೆಲೆ" : "Unit Cost"}</th>
                        <th className="px-3 py-3">{isKn ? "ಬಂದ ದಿನಾಂಕ" : "Received"}</th>
                        <th className="px-3 py-3">{isKn ? "ಅವಧಿ ದಿನಾಂಕ" : "Expiry Date"}</th>
                        <th className="px-5 py-3 text-center">{isKn ? "ಸ್ಥಿತಿ" : "Status"}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.06]">
                      {filteredBatches.map((b) => {
                        const prodName =
                          b.product_name ||
                          (b.product_id ? productMap.get(b.product_id)?.name : undefined) ||
                          (isKn ? "ಉತ್ಪನ್ನ" : "Product");
                        const daysToExpiry = b.expiry_date
                          ? Math.ceil(
                              (new Date(b.expiry_date).getTime() - new Date().getTime()) /
                                (1000 * 3600 * 24)
                            )
                          : null;
                        const isExpired = daysToExpiry !== null && daysToExpiry <= 0;
                        const isExpiringSoon =
                          daysToExpiry !== null && daysToExpiry > 0 && daysToExpiry <= 30;

                        return (
                          <tr
                            key={b.id}
                            className="border-l-2 border-l-transparent hover:border-l-[#5EEAD4]/75 hover:bg-white/[0.025] transition-all"
                          >
                            <td className="px-5 py-3 font-semibold text-[#F8FAFC] text-[13px]">
                              <KannadaText text={prodName} />
                            </td>
                            <td className="px-3 py-3 font-mono text-[#A1AEBB]">{b.batch_number}</td>
                            <td className="px-3 py-3 text-right font-mono font-bold text-[#F8FAFC] tabular-nums">
                              {b.quantity}
                            </td>
                            <td className="px-3 py-3 text-right font-mono text-[#A1AEBB] tabular-nums">
                              {formatMoney(b.purchase_cost)}
                            </td>
                            <td className="px-3 py-3 text-[#A1AEBB] tabular-nums">
                              {b.received_date || "—"}
                            </td>
                            <td className="px-3 py-3 font-medium tabular-nums">
                              {b.expiry_date ? (
                                <span
                                  className={
                                    isExpired
                                      ? "text-[#FB7185] font-bold"
                                      : isExpiringSoon
                                      ? "text-[#FBBF24] font-bold"
                                      : "text-[#F8FAFC]"
                                  }
                                >
                                  {b.expiry_date}{" "}
                                  <span className="text-[10.5px] opacity-80">
                                    ({daysToExpiry}d)
                                  </span>
                                </span>
                              ) : (
                                <span className="text-[#A1AEBB]/60">
                                  {isKn ? "ಅವಧಿ ಇಲ್ಲ" : "No expiry"}
                                </span>
                              )}
                            </td>
                            <td className="px-5 py-3 text-center">
                              {isExpired ? (
                                <span className="px-2 py-0.5 rounded-md text-[10px] font-bold bg-[#FB7185]/15 text-[#FB7185] border border-[#FB7185]/35">
                                  {isKn ? "ಅವಧಿ ಮುಗಿದಿದೆ" : "Expired"}
                                </span>
                              ) : isExpiringSoon ? (
                                <span className="px-2 py-0.5 rounded-md text-[10px] font-bold bg-[#FBBF24]/15 text-[#FBBF24] border border-[#FBBF24]/35">
                                  {isKn ? "ಶೀಘ್ರ ಮುಗಿಯುತ್ತದೆ" : "Expiring Soon"}
                                </span>
                              ) : (
                                <span className="px-2 py-0.5 rounded-md text-[10px] font-bold bg-[#6EE7B7]/12 text-[#6EE7B7] border border-[#6EE7B7]/30">
                                  {isKn ? "ತಾಜಾ" : "Fresh"}
                                </span>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                {/* Mobile Batches Cards (<md) */}
                <div className="block md:hidden divide-y divide-white/[0.08]">
                  {filteredBatches.map((b) => {
                    const prodName =
                      b.product_name ||
                      (b.product_id ? productMap.get(b.product_id)?.name : undefined) ||
                      "Product";
                    const daysToExpiry = b.expiry_date
                      ? Math.ceil(
                          (new Date(b.expiry_date).getTime() - new Date().getTime()) /
                            (1000 * 3600 * 24)
                        )
                      : null;
                    const isExpired = daysToExpiry !== null && daysToExpiry <= 0;
                    const isExpiringSoon =
                      daysToExpiry !== null && daysToExpiry > 0 && daysToExpiry <= 30;

                    return (
                      <div key={b.id} className="p-3.5 space-y-2 hover:bg-white/[0.02]">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="font-bold text-sm text-[#F8FAFC] truncate">
                              <KannadaText text={prodName} />
                            </div>
                            <div className="text-[10.5px] font-mono text-[#A1AEBB]">
                              Batch #{b.batch_number}
                            </div>
                          </div>
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-bold border shrink-0 ${
                              isExpired
                                ? "bg-[#FB7185]/15 text-[#FB7185] border-[#FB7185]/35"
                                : isExpiringSoon
                                ? "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/35"
                                : "bg-[#6EE7B7]/12 text-[#6EE7B7] border-[#6EE7B7]/30"
                            }`}
                          >
                            {isExpired
                              ? isKn
                                ? "ಮುಗಿದಿದೆ"
                                : "Expired"
                              : isExpiringSoon
                              ? isKn
                                ? "ಶೀಘ್ರ"
                                : "Soon"
                              : isKn
                              ? "ತಾಜಾ"
                              : "Fresh"}
                          </span>
                        </div>

                        <div className="grid grid-cols-3 gap-2 p-2 rounded-xl bg-white/[0.03] border border-white/[0.06] text-center text-xs tabular-nums">
                          <div>
                            <div className="text-[10px] text-[#A1AEBB]">{isKn ? "ಪ್ರಮಾಣ" : "Qty"}</div>
                            <div className="font-mono font-bold text-[#F8FAFC]">{b.quantity}</div>
                          </div>
                          <div>
                            <div className="text-[10px] text-[#A1AEBB]">{isKn ? "ಬೆಲೆ" : "Cost"}</div>
                            <div className="font-mono font-bold text-[#6EE7B7]">
                              {formatMoney(b.purchase_cost)}
                            </div>
                          </div>
                          <div>
                            <div className="text-[10px] text-[#A1AEBB]">{isKn ? "ಅವಧಿ" : "Expiry"}</div>
                            <div className="font-mono text-[10.5px] font-bold text-[#F8FAFC]">
                              {b.expiry_date ? `${daysToExpiry}d` : "—"}
                            </div>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </>
            )
          ) : filteredExpiring.length === 0 ? (
            <div className="py-14 px-6 text-center space-y-2">
              <CheckCircle2 className="w-8 h-8 text-[#6EE7B7] mx-auto" />
              <div className="font-bold text-[#F8FAFC] text-sm">
                {isKn ? "ಎಲ್ಲಾ ದಾಸ್ತಾನು ತಾಜಾವಾಗಿದೆ" : "All Inventory Fresh"}
              </div>
              <p className="text-xs text-[#A1AEBB]">
                {isKn
                  ? "ಮುಂದಿನ 60 ದಿನಗಳಲ್ಲಿ ಅವಧಿ ಮುಗಿಯುವ ಯಾವುದೇ ಬ್ಯಾಚ್ ಇಲ್ಲ."
                  : "No batches expiring within the next 60 days."}
              </p>
            </div>
          ) : (
            <div>
              <div className="px-5 sm:px-7 py-2.5 bg-[#FBBF24]/[0.06] border-b border-[#FBBF24]/20 text-xs text-[#FBBF24] flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0" />
                <span>
                  {isKn
                    ? `${filteredExpiring.length} ಬ್ಯಾಚ್‌ಗಳ ಅವಧಿ ಶೀಘ್ರ ಮುಗಿಯುತ್ತಿದೆ — ರಿಯಾಯಿತಿ ನೀಡಿ ಮಾರಿ ಅಥವಾ ವಾಪಸ್ ಮಾಡಿ.`
                    : `${filteredExpiring.length} batch(es) expiring soon or expired — print a discount tag or return to supplier.`}
                </span>
              </div>

              {/* Desktop Expiry Table (>=md) */}
              <div className="hidden md:block overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-[#080B10]/35 border-b border-white/[0.08] text-[10.5px] text-[#A1AEBB] font-semibold uppercase tracking-[0.1em]">
                    <tr>
                      <th className="px-5 py-3">{isKn ? "ಉತ್ಪನ್ನ & ಬ್ಯಾಚ್" : "Product & Batch"}</th>
                      <th className="px-3 py-3 text-right">{isKn ? "ಪ್ರಮಾಣ" : "Qty"}</th>
                      <th className="px-3 py-3 text-right">{isKn ? "ವೆಚ್ಚ ಮೌಲ್ಯ" : "At-Risk Cost"}</th>
                      <th className="px-3 py-3">{isKn ? "ಅವಧಿ" : "Expiry"}</th>
                      <th className="px-3 py-3 text-center">{isKn ? "ತುರ್ತು" : "Status"}</th>
                      <th className="px-5 py-3 text-right">{isKn ? "ಕ್ರಿಯೆ" : "Action"}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06]">
                    {filteredExpiring.map((b) => {
                      const days = b.days_until_expiry !== undefined ? b.days_until_expiry : 0;
                      const isExpired = days < 0;
                      const isCritical = days >= 0 && days <= 15;
                      const matchedProd = b.product_id ? productMap.get(b.product_id) : undefined;

                      return (
                        <tr key={b.id} className="hover:bg-white/[0.025] transition-colors">
                          <td className="px-5 py-3">
                            <div className="font-semibold text-[#F8FAFC] text-[13px]">
                              <KannadaText text={b.product_name || matchedProd?.name || "Product"} />
                            </div>
                            <div className="text-[10.5px] font-mono text-[#A1AEBB]">
                              Batch #{b.batch_number} · {b.received_date || "—"}
                            </div>
                          </td>
                          <td className="px-3 py-3 text-right font-mono font-bold text-[#F8FAFC] tabular-nums">
                            {b.quantity}
                          </td>
                          <td className="px-3 py-3 text-right font-mono text-[#FB7185] font-semibold tabular-nums">
                            {formatMoney(b.quantity * b.purchase_cost)}
                          </td>
                          <td className="px-3 py-3 font-medium tabular-nums">
                            <span
                              className={
                                isExpired
                                  ? "text-[#FB7185] font-bold"
                                  : isCritical
                                  ? "text-[#FBBF24] font-bold"
                                  : "text-[#7DD3FC]"
                              }
                            >
                              {b.expiry_date} (
                              {isExpired
                                ? `${Math.abs(days)}d ${isKn ? "ಹಿಂದೆ" : "ago"}`
                                : `${days}d ${isKn ? "ಬಾಕಿ" : "left"}`}
                              )
                            </span>
                          </td>
                          <td className="px-3 py-3 text-center">
                            {isExpired ? (
                              <span className="px-2 py-0.5 rounded-md text-[10px] font-bold bg-[#FB7185]/15 text-[#FB7185] border border-[#FB7185]/35">
                                {isKn ? "ಅವಧಿ ಮುಗಿದಿದೆ" : "Expired"}
                              </span>
                            ) : isCritical ? (
                              <span className="px-2 py-0.5 rounded-md text-[10px] font-bold bg-[#FBBF24]/15 text-[#FBBF24] border border-[#FBBF24]/35">
                                &lt; 15 {isKn ? "ದಿನ" : "Days"}
                              </span>
                            ) : (
                              <span className="px-2 py-0.5 rounded-md text-[10px] font-bold bg-[#7DD3FC]/15 text-[#7DD3FC] border border-[#7DD3FC]/35">
                                {isKn ? "60 ದಿನದೊಳಗೆ" : "Within 60d"}
                              </span>
                            )}
                          </td>
                          <td className="px-5 py-3 text-right">
                            <div className="inline-flex items-center justify-end gap-1.5">
                              {matchedProd && (
                                <button
                                  type="button"
                                  onClick={() => setStickerProduct(matchedProd)}
                                  className="px-2.5 py-1 rounded-lg bg-[#FBBF24]/12 text-[#FBBF24] border border-[#FBBF24]/30 hover:bg-[#FBBF24]/20 text-[11px] font-semibold inline-flex items-center gap-1"
                                >
                                  <Tag className="w-3 h-3" />
                                  <span>{isKn ? "ಟ್ಯಾಗ್" : "Discount Tag"}</span>
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() =>
                                  openAdjustModal({
                                    productId: b.product_id,
                                    direction: "REMOVE",
                                    qty: b.quantity,
                                    reason: isExpired ? "Damaged / Expired" : "Supplier Return",
                                    notes: `Batch ${b.batch_number} (Exp: ${b.expiry_date})`,
                                  })
                                }
                                className="px-2.5 py-1 rounded-lg bg-[#FB7185]/12 text-[#FB7185] border border-[#FB7185]/30 hover:bg-[#FB7185]/20 text-[11px] font-semibold inline-flex items-center gap-1"
                              >
                                <Trash2 className="w-3 h-3" />
                                <span>
                                  {isExpired
                                    ? isKn
                                      ? "ತೆಗೆಯಿರಿ"
                                      : "Write-off"
                                    : isKn
                                    ? "ವಾಪಸ್"
                                    : "Return"}
                                </span>
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>

              {/* Mobile Expiry Cards (<md) */}
              <div className="block md:hidden divide-y divide-white/[0.08]">
                {filteredExpiring.map((b) => {
                  const days = b.days_until_expiry !== undefined ? b.days_until_expiry : 0;
                  const isExpired = days < 0;
                  const isCritical = days >= 0 && days <= 15;
                  const matchedProd = b.product_id ? productMap.get(b.product_id) : undefined;

                  return (
                    <div key={b.id} className="p-3.5 space-y-2.5">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-bold text-sm text-[#F8FAFC] truncate">
                            <KannadaText text={b.product_name || matchedProd?.name || "Product"} />
                          </div>
                          <div className="text-[10px] font-mono text-[#A1AEBB]">
                            Batch #{b.batch_number} · {b.expiry_date}
                          </div>
                        </div>
                        <span
                          className={`px-2 py-0.5 rounded text-[10px] font-bold border shrink-0 ${
                            isExpired
                              ? "bg-[#FB7185]/15 text-[#FB7185] border-[#FB7185]/35"
                              : isCritical
                              ? "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/35"
                              : "bg-[#7DD3FC]/15 text-[#7DD3FC] border-[#7DD3FC]/35"
                          }`}
                        >
                          {isExpired ? `${Math.abs(days)}d ago` : `${days}d left`}
                        </span>
                      </div>

                      <div className="flex items-center justify-between text-xs">
                        <span className="text-[#A1AEBB]">
                          {isKn ? "ಪ್ರಮಾಣ:" : "Qty:"} <strong className="text-[#F8FAFC]">{b.quantity}</strong>
                        </span>
                        <span className="font-mono font-bold text-[#FB7185]">
                          {formatMoney(b.quantity * b.purchase_cost)}
                        </span>
                      </div>

                      <div className="flex items-center justify-end gap-1.5">
                        {matchedProd && (
                          <button
                            type="button"
                            onClick={() => setStickerProduct(matchedProd)}
                            className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-[#FBBF24]/15 border border-[#FBBF24]/30 text-[#FBBF24] flex items-center gap-1"
                          >
                            <Tag className="w-3.5 h-3.5" />
                            <span>{isKn ? "ಟ್ಯಾಗ್" : "Tag"}</span>
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() =>
                            openAdjustModal({
                              productId: b.product_id,
                              direction: "REMOVE",
                              qty: b.quantity,
                              reason: isExpired ? "Damaged / Expired" : "Supplier Return",
                              notes: `Batch ${b.batch_number} (Exp: ${b.expiry_date})`,
                            })
                          }
                          className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-[#FB7185]/15 border border-[#FB7185]/30 text-[#FB7185] flex items-center gap-1"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                          <span>{isExpired ? (isKn ? "ತೆಗೆಯಿರಿ" : "Write-off") : isKn ? "ವಾಪಸ್" : "Return"}</span>
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Simple Mistake-Proof Stock Adjustment Modal */}
      {isAdjustModalOpen && (
        <div className="fixed inset-0 z-50 bg-[#080B10]/80 backdrop-blur-md flex items-end sm:items-center justify-center p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))]">
          <div className="liquid-modal rounded-t-[28px] sm:rounded-2xl max-w-md w-full p-5 sm:p-6 shadow-2xl border border-white/16 max-h-[90vh] overflow-y-auto text-[#F8FAFC]">
            <div className="flex items-center justify-between pb-3 border-b border-white/[0.08] mb-4">
              <h3 className="text-sm font-bold text-[#F8FAFC]">
                {isKn ? "ದಾಸ್ತಾನು ಸರಿಪಡಿಸಿ" : "Adjust Stock"}
              </h3>
              <button
                type="button"
                onClick={() => setIsAdjustModalOpen(false)}
                className="text-[#A1AEBB] hover:text-[#F8FAFC]"
                aria-label="Close"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {adjustError && (
              <div className="mb-4 p-2.5 rounded-xl bg-[#FB7185]/12 text-[#FB7185] text-xs border border-[#FB7185]/30">
                {adjustError}
              </div>
            )}

            <form onSubmit={handleAdjustSubmit} className="space-y-3.5 text-xs">
              <div>
                <label className="block font-semibold text-[#A1AEBB] mb-1">
                  {isKn ? "ಉತ್ಪನ್ನ ಆಯ್ಕೆಮಾಡಿ *" : "Product *"}
                </label>
                <select
                  required
                  value={selectedProductId || ""}
                  onChange={(e) => setSelectedProductId(Number(e.target.value) || undefined)}
                  className="w-full px-3 py-2 rounded-xl bg-[#080B10]/80 border border-white/[0.14] text-[#F8FAFC] focus:border-[#5EEAD4] focus:outline-none"
                >
                  <option value="" className="bg-[#111722]">
                    {isKn ? "-- ಉತ್ಪನ್ನ ಆಯ್ಕೆಮಾಡಿ --" : "-- Choose Product --"}
                  </option>
                  {products.map((p) => (
                    <option key={p.id} value={p.id} className="bg-[#111722]">
                      {p.name} ({isKn ? "ಇರುವ ದಾಸ್ತಾನು:" : "Current:"} {p.current_stock} {p.unit})
                    </option>
                  ))}
                </select>
              </div>

              {/* Add (+) vs Remove (-) Toggle */}
              <div>
                <label className="block font-semibold text-[#A1AEBB] mb-1">
                  {isKn ? "ಏನು ಮಾಡಬೇಕು?" : "Action"}
                </label>
                <div className="grid grid-cols-2 gap-2 p-1 rounded-xl bg-white/[0.04] border border-white/[0.08]">
                  <button
                    type="button"
                    onClick={() => setAdjustDirection("ADD")}
                    className={`py-2 rounded-lg text-xs font-bold transition-all ${
                      adjustDirection === "ADD"
                        ? "bg-[#6EE7B7]/18 text-[#6EE7B7] border border-[#6EE7B7]/40"
                        : "text-[#A1AEBB] hover:text-[#F8FAFC] border border-transparent"
                    }`}
                  >
                    + {isKn ? "ದಾಸ್ತಾನು ಸೇರಿಸಿ" : "Add Stock"}
                  </button>
                  <button
                    type="button"
                    onClick={() => setAdjustDirection("REMOVE")}
                    className={`py-2 rounded-lg text-xs font-bold transition-all ${
                      adjustDirection === "REMOVE"
                        ? "bg-[#FB7185]/18 text-[#FB7185] border border-[#FB7185]/40"
                        : "text-[#A1AEBB] hover:text-[#F8FAFC] border border-transparent"
                    }`}
                  >
                    − {isKn ? "ದಾಸ್ತಾನು ಕಳೆಯಿರಿ" : "Remove Stock"}
                  </button>
                </div>
              </div>

              <div>
                <label className="block font-semibold text-[#A1AEBB] mb-1">
                  {isKn ? "ಪ್ರಮಾಣ *" : "Quantity *"}
                </label>
                <input
                  type="number"
                  min="0.001"
                  step="any"
                  required
                  value={adjustQty}
                  onChange={(e) => setAdjustQty(e.target.value)}
                  placeholder="e.g. 5"
                  className="w-full px-3 py-2 rounded-xl bg-[#080B10]/80 border border-white/[0.14] text-[#F8FAFC] font-mono font-bold focus:border-[#5EEAD4] focus:outline-none"
                />
                {selectedProduct && parsedAdjustQty > 0 && previewNewStock !== null && (
                  <div className="mt-1.5 text-[11px] flex items-center justify-between px-2.5 py-1.5 rounded-lg bg-white/[0.04] border border-white/[0.08]">
                    <span className="text-[#A1AEBB]">
                      {isKn ? "ಹೊಸ ದಾಸ್ತಾನು:" : "New Stock:"}
                    </span>
                    <span className="font-mono font-bold tabular-nums">
                      <span className="text-[#A1AEBB]">{selectedProduct.current_stock}</span>
                      <span className="mx-1.5 text-white/30">→</span>
                      <span className={previewNewStock < 0 ? "text-[#FB7185]" : "text-[#6EE7B7]"}>
                        {previewNewStock} {selectedProduct.unit}
                      </span>
                    </span>
                  </div>
                )}
              </div>

              <div>
                <label className="block font-semibold text-[#A1AEBB] mb-1">
                  {isKn ? "ಕಾರಣ *" : "Reason *"}
                </label>
                <div className="flex flex-wrap gap-1.5 mb-2">
                  {QUICK_REASONS.map((r) => (
                    <button
                      key={r.key}
                      type="button"
                      onClick={() => setAdjustReason(isKn ? r.kn : r.key)}
                      className={`px-2 py-1 rounded-md text-[10.5px] font-medium border transition-colors ${
                        adjustReason === (isKn ? r.kn : r.key)
                          ? "bg-[#5EEAD4]/18 text-[#6EE7B7] border-[#5EEAD4]/40"
                          : "bg-white/[0.04] text-[#A1AEBB] border-white/[0.1] hover:text-[#F8FAFC]"
                      }`}
                    >
                      {isKn ? r.kn : r.key}
                    </button>
                  ))}
                </div>
                <input
                  type="text"
                  required
                  minLength={3}
                  value={adjustReason}
                  onChange={(e) => setAdjustReason(e.target.value)}
                  placeholder={isKn ? "ಕಾರಣ ಬರೆಯಿರಿ..." : "Or type a custom reason..."}
                  className="w-full px-3 py-2 rounded-xl bg-[#080B10]/80 border border-white/[0.14] text-[#F8FAFC] focus:border-[#5EEAD4] focus:outline-none"
                />
              </div>

              <div>
                <label className="block font-semibold text-[#A1AEBB] mb-1">
                  {isKn ? "ಹೆಚ್ಚುವರಿ ಟಿಪ್ಪಣಿ (ಐಚ್ಛಿಕ)" : "Notes (optional)"}
                </label>
                <textarea
                  rows={2}
                  value={adjustNotes}
                  onChange={(e) => setAdjustNotes(e.target.value)}
                  placeholder={isKn ? "ಐಚ್ಛಿಕ ವಿವರ..." : "Optional details..."}
                  className="w-full px-3 py-2 rounded-xl bg-[#080B10]/80 border border-white/[0.14] text-[#F8FAFC] focus:border-[#5EEAD4] focus:outline-none"
                />
              </div>

              <div className="pt-3 flex justify-end gap-2 border-t border-white/[0.08]">
                <button
                  type="button"
                  onClick={() => setIsAdjustModalOpen(false)}
                  className="liquid-btn-secondary px-4 py-2 rounded-xl text-xs font-semibold"
                >
                  {isKn ? "ರದ್ದುಮಾಡಿ" : "Cancel"}
                </button>
                <button
                  type="submit"
                  disabled={adjustSubmitting}
                  className="liquid-btn-primary px-4 py-2 rounded-xl text-xs font-bold disabled:opacity-50"
                >
                  {adjustSubmitting
                    ? isKn
                      ? "ಉಳಿಸಲಾಗುತ್ತಿದೆ..."
                      : "Saving..."
                    : isKn
                    ? "ಉಳಿಸಿ"
                    : "Save Adjustment"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Clearance Price Tag & Barcode Modal */}
      {stickerProduct && (
        <BarcodeStickerModal
          product={stickerProduct}
          onClose={() => setStickerProduct(null)}
        />
      )}
    </div>
  );
};
