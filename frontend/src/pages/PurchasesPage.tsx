import React, { useState, useEffect, useMemo } from "react";
import {
  Truck,
  Plus,
  CheckCircle,
  CheckCircle2,
  AlertCircle,
  RefreshCw,
  MessageCircle,
  Printer,
  Search,
  Filter,
  PackageCheck,
  ShieldCheck,
  Eye,
  X,
} from "lucide-react";
import { api } from "../services/api";
import { PurchaseOrder, Supplier, Product, Business } from "../types";
import { useLanguage } from "../context/LanguageContext";
import { KannadaText } from "../components/common/KannadaText";
import {
  buildPurchaseOrderWhatsAppMessage,
  buildWhatsAppUrl,
  openWhatsAppUrl,
} from "../utils/whatsapp";
import { getErrorMessage } from "../utils/errors";
import {
  addDaysLocalISO,
  DraftOrderItem,
  POStatusTab,
  ReceiveInputEntry,
  STATUS_CONFIG,
  toLocalISODate,
} from "../features/purchases/poHelpers";
import { PurchaseOrderDetailModal } from "../features/purchases/PurchaseOrderDetailModal";
import { PurchaseTransmitModal } from "../features/purchases/PurchaseTransmitModal";
import { PurchasePrintModal } from "../features/purchases/PurchasePrintModal";
import { PurchaseCreateModal } from "../features/purchases/PurchaseCreateModal";
import { PurchaseReceiveModal } from "../features/purchases/PurchaseReceiveModal";
import { QuickSupplierModal } from "../features/purchases/QuickSupplierModal";

export const PurchasesPage: React.FC = () => {
  const { t, language, formatMoney, tData } = useLanguage();
  const isKn = language === "kn";

  const [orders, setOrders] = useState<PurchaseOrder[]>([]);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [business, setBusiness] = useState<Business | null>(null);
  const [loading, setLoading] = useState(true);
  const [pageError, setPageError] = useState<string | null>(null);

  // Filters & search
  const [searchTerm, setSearchTerm] = useState("");
  const [statusTab, setStatusTab] = useState<POStatusTab>("ALL");
  const [supplierFilter, setSupplierFilter] = useState<string>("ALL");

  // PO Detail Modal
  const [detailPO, setDetailPO] = useState<PurchaseOrder | null>(null);

  // New PO Modal
  const [isNewOrderModalOpen, setIsNewOrderModalOpen] = useState(false);
  const [selectedSupplierId, setSelectedSupplierId] = useState<number | undefined>();
  const [orderDate, setOrderDate] = useState<string>(() => toLocalISODate(new Date()));
  const [expectedDeliveryDate, setExpectedDeliveryDate] = useState<string>(() =>
    addDaysLocalISO(toLocalISODate(new Date()), 3)
  );
  const [poNotes, setPoNotes] = useState("");
  const [orderItems, setOrderItems] = useState<DraftOrderItem[]>([]);
  const [createSubmitting, setCreateSubmitting] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);

  // Post-Creation Supplier Transmission Modal
  const [transmittedPO, setTransmittedPO] = useState<PurchaseOrder | null>(null);
  const [supplierPhoneInput, setSupplierPhoneInput] = useState("");
  const [supplierEmailInput, setSupplierEmailInput] = useState("");
  const [showTextPreview, setShowTextPreview] = useState(false);
  const [copiedText, setCopiedText] = useState(false);

  // Printable PO Modal
  const [printPO, setPrintPO] = useState<PurchaseOrder | null>(null);

  // Receive PO Modal
  const [receivingPO, setReceivingPO] = useState<PurchaseOrder | null>(null);
  const [receiveInputs, setReceiveInputs] = useState<Record<number, ReceiveInputEntry>>({});
  const [receiveNotes, setReceiveNotes] = useState("");
  const [receiveIdempotencyKey, setReceiveIdempotencyKey] = useState<string>("");
  const [receiveSubmitting, setReceiveSubmitting] = useState(false);
  const [receiveError, setReceiveError] = useState<string | null>(null);

  // Quick Add Supplier Modal
  const [isQuickSupplierOpen, setIsQuickSupplierOpen] = useState(false);
  const [quickSupplierName, setQuickSupplierName] = useState("");
  const [quickSupplierPhone, setQuickSupplierPhone] = useState("");
  const [quickSupplierGstin, setQuickSupplierGstin] = useState("");
  const [quickSupplierLeadTime, setQuickSupplierLeadTime] = useState(3);
  const [quickSupplierSaving, setQuickSupplierSaving] = useState(false);
  const [quickSupplierError, setQuickSupplierError] = useState<string | null>(null);

  const loadData = async () => {
    setLoading(true);
    setPageError(null);
    try {
      const [pos, sups, prods, biz] = await Promise.all([
        api.getPurchaseOrders(200),
        api.getSuppliers(),
        api.getProducts({ limit: 500 }),
        api.getBusinessProfile().catch(() => null),
      ]);
      setOrders(pos);
      setSuppliers(sups);
      setProducts(prods);
      if (biz) setBusiness(biz);

      // Support seamless "Raise PO →" handoff from Suppliers & Vendors page
      const handoffSupplierId = sessionStorage.getItem("smartstock_po_supplier_id");
      if (handoffSupplierId) {
        sessionStorage.removeItem("smartstock_po_supplier_id");
        const supId = Number(handoffSupplierId);
        const sup = sups.find((s) => s.id === supId);
        if (sup) {
          const todayIso = toLocalISODate(new Date());
          setSelectedSupplierId(sup.id);
          setOrderDate(todayIso);
          setExpectedDeliveryDate(addDaysLocalISO(todayIso, sup.lead_time_days || 3));
          setPoNotes("");
          setCreateError(null);
          setOrderItems(
            prods.length > 0
              ? [
                  {
                    product_id: prods[0].id,
                    quantity: 10,
                    cost: prods[0].purchase_cost,
                    tax_rate_percent: prods[0].tax_rate_percent || 0,
                  },
                ]
              : []
          );
          setIsNewOrderModalOpen(true);
        }
      }
    } catch (err: unknown) {
      setPageError(getErrorMessage(err, "Failed to load purchase orders"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, []);

  // Filtered base before status tab (search + supplier dropdown)
  const baseMatchedOrders = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    return orders.filter((po) => {
      if (supplierFilter !== "ALL" && String(po.supplier_id) !== supplierFilter) {
        return false;
      }
      if (q) {
        const matchNumber = po.po_number.toLowerCase().includes(q);
        const matchSup = (po.supplier_name || "").toLowerCase().includes(q);
        const matchPhone = (po.supplier_phone || "").toLowerCase().includes(q);
        const matchNotes = (po.notes || "").toLowerCase().includes(q);
        const matchItem = po.items?.some((it) =>
          (it.product_name || "").toLowerCase().includes(q)
        );
        if (!matchNumber && !matchSup && !matchPhone && !matchNotes && !matchItem) {
          return false;
        }
      }
      return true;
    });
  }, [orders, searchTerm, supplierFilter]);

  const stats = useMemo(() => {
    let totalValue = 0;
    let orderedCount = 0;
    let partialCount = 0;
    let completedCount = 0;
    let cancelledCount = 0;
    let openValue = 0;
    let completedValue = 0;
    let totalOrderedUnits = 0;
    let totalReceivedUnits = 0;

    baseMatchedOrders.forEach((po) => {
      if (po.status === "CANCELLED") {
        cancelledCount += 1;
        return;
      }
      totalValue += po.total_amount;
      if (po.status === "COMPLETED") {
        completedCount += 1;
        completedValue += po.total_amount;
      } else if (po.status === "PARTIALLY_RECEIVED") {
        partialCount += 1;
        openValue += po.total_amount;
      } else {
        orderedCount += 1;
        openValue += po.total_amount;
      }

      po.items?.forEach((it) => {
        totalOrderedUnits += it.quantity_ordered || 0;
        totalReceivedUnits += it.quantity_received || 0;
      });
    });

    const openCount = orderedCount + partialCount;
    const fillRatePct =
      totalOrderedUnits > 0
        ? Math.min(100, Math.round((totalReceivedUnits / totalOrderedUnits) * 100))
        : 0;
    const activeTotal = Math.max(0, baseMatchedOrders.length - cancelledCount);
    const completionRatePct =
      activeTotal > 0 ? Math.round((completedCount / activeTotal) * 100) : 0;

    return {
      totalCount: baseMatchedOrders.length,
      activeTotal,
      totalValue,
      orderedCount,
      partialCount,
      completedCount,
      cancelledCount,
      openCount,
      openValue,
      completedValue,
      totalOrderedUnits,
      totalReceivedUnits,
      fillRatePct,
      completionRatePct,
    };
  }, [baseMatchedOrders]);

  const filtered = useMemo(() => {
    if (statusTab === "ALL") return baseMatchedOrders;
    return baseMatchedOrders.filter((po) => po.status === statusTab);
  }, [baseMatchedOrders, statusTab]);

  const hasActiveFilters =
    searchTerm.trim() !== "" || statusTab !== "ALL" || supplierFilter !== "ALL";

  const clearFilters = () => {
    setSearchTerm("");
    setStatusTab("ALL");
    setSupplierFilter("ALL");
  };

  const openNewOrderModal = () => {
    const todayIso = toLocalISODate(new Date());
    const defaultSup = suppliers[0];
    setSelectedSupplierId(defaultSup?.id);
    setOrderDate(todayIso);
    setExpectedDeliveryDate(
      addDaysLocalISO(todayIso, defaultSup?.lead_time_days || 3)
    );
    setPoNotes("");
    setCreateError(null);
    setOrderItems(
      products.length > 0
        ? [
            {
              product_id: products[0].id,
              quantity: 10,
              cost: products[0].purchase_cost,
              tax_rate_percent: products[0].tax_rate_percent || 0,
            },
          ]
        : []
    );
    setIsNewOrderModalOpen(true);
  };

  const handleSelectSupplierInCreate = (supIdStr: string) => {
    const supId = supIdStr ? Number(supIdStr) : undefined;
    setSelectedSupplierId(supId);
    const sup = suppliers.find((s) => s.id === supId);
    if (sup && orderDate) {
      setExpectedDeliveryDate(addDaysLocalISO(orderDate, sup.lead_time_days || 3));
    }
  };

  const handleAddOrderItem = () => {
    if (products.length === 0) return;
    // Prefer a product not already in the list if available
    const existingIds = new Set(orderItems.map((i) => i.product_id));
    const nextProd = products.find((p) => !existingIds.has(p.id)) || products[0];
    setOrderItems((prev) => [
      ...prev,
      {
        product_id: nextProd.id,
        quantity: 10,
        cost: nextProd.purchase_cost,
        tax_rate_percent: nextProd.tax_rate_percent || 0,
      },
    ]);
  };

  const draftTotals = useMemo(() => {
    let subtotal = 0;
    let tax = 0;
    orderItems.forEach((item) => {
      const lineSub = (Number(item.quantity) || 0) * (Number(item.cost) || 0);
      const lineTax = (lineSub * (Number(item.tax_rate_percent) || 0)) / 100;
      subtotal += lineSub;
      tax += lineTax;
    });
    return {
      subtotal,
      tax,
      grandTotal: subtotal + tax,
    };
  }, [orderItems]);

  const handleCreatePO = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreateError(null);
    if (!selectedSupplierId) {
      setCreateError("Please select or quick-add a wholesale supplier.");
      return;
    }
    if (orderItems.length === 0) {
      setCreateError("Add at least one item line to issue a Purchase Order.");
      return;
    }
    const invalidItem = orderItems.find(
      (i) => !i.product_id || Number(i.quantity) <= 0 || Number(i.cost) < 0
    );
    if (invalidItem) {
      setCreateError("All item lines must have quantity > 0 and valid unit cost.");
      return;
    }

    setCreateSubmitting(true);
    try {
      const created = await api.createPurchaseOrder({
        supplier_id: selectedSupplierId,
        order_date: orderDate || toLocalISODate(new Date()),
        expected_delivery_date: expectedDeliveryDate || undefined,
        notes: poNotes.trim() || undefined,
        items: orderItems.map((item) => ({
          product_id: item.product_id,
          quantity_ordered: Number(item.quantity),
          unit_cost: Number(item.cost),
          tax_rate_percent: Number(item.tax_rate_percent) || 0,
        })),
      });

      setIsNewOrderModalOpen(false);
      setOrderItems([]);
      await loadData();

      // Open Supplier Transmission Modal
      const supplier = suppliers.find((s) => s.id === selectedSupplierId);
      setSupplierPhoneInput(created.supplier_phone || supplier?.phone || "");
      setSupplierEmailInput(created.supplier_email || supplier?.email || "");
      setShowTextPreview(false);
      setCopiedText(false);
      setTransmittedPO(created);
    } catch (err: unknown) {
      setCreateError(getErrorMessage(err, "Failed to create Purchase Order"));
    } finally {
      setCreateSubmitting(false);
    }
  };

  const handleQuickAddSupplier = async (e: React.FormEvent) => {
    e.preventDefault();
    setQuickSupplierError(null);
    if (!quickSupplierName.trim()) {
      setQuickSupplierError("Supplier / firm name is required.");
      return;
    }
    setQuickSupplierSaving(true);
    try {
      const created = await api.createSupplier({
        name: quickSupplierName.trim(),
        phone: quickSupplierPhone.trim() || undefined,
        gstin: quickSupplierGstin.trim().toUpperCase() || undefined,
        lead_time_days: quickSupplierLeadTime || 3,
        payment_terms_days: 15,
      });
      setSuppliers((prev) => [...prev, created]);
      setSelectedSupplierId(created.id);
      if (orderDate) {
        setExpectedDeliveryDate(addDaysLocalISO(orderDate, created.lead_time_days || 3));
      }
      setIsQuickSupplierOpen(false);
      setQuickSupplierName("");
      setQuickSupplierPhone("");
      setQuickSupplierGstin("");
    } catch (err: unknown) {
      setQuickSupplierError(getErrorMessage(err, "Failed to register supplier"));
    } finally {
      setQuickSupplierSaving(false);
    }
  };

  const getIndentMessage = (po: PurchaseOrder) => {
    const matchingSupplier = suppliers.find((s) => s.id === po.supplier_id);
    const sName = po.supplier_name || matchingSupplier?.name || "Wholesale Distributor";
    const sContact = matchingSupplier?.contact_person;
    const shopName = business?.name || "SmartStock Retail Store";
    const shopCity = business?.city || "Haveri";
    const shopPhone = business?.phone || "";

    return buildPurchaseOrderWhatsAppMessage(
      po,
      sName,
      sContact,
      shopName,
      shopCity,
      shopPhone,
      isKn
    );
  };

  const handleSendWhatsApp = (po: PurchaseOrder, targetPhone?: string) => {
    const matchingSupplier = suppliers.find((s) => s.id === po.supplier_id);
    const phone =
      targetPhone !== undefined
        ? targetPhone
        : po.supplier_phone || matchingSupplier?.phone || "";
    const message = getIndentMessage(po);

    const url = buildWhatsAppUrl(phone, message);
    if (url) {
      openWhatsAppUrl(url);
    } else {
      openWhatsAppUrl(`https://wa.me/?text=${encodeURIComponent(message)}`);
    }
  };

  const handleSendEmail = (po: PurchaseOrder, targetEmail?: string) => {
    const matchingSupplier = suppliers.find((s) => s.id === po.supplier_id);
    const email =
      targetEmail !== undefined
        ? targetEmail
        : po.supplier_email || matchingSupplier?.email || "";
    const shopName = business?.name || "SmartStock Retail Store";
    const subject = `Purchase Order ${po.po_number} - ${shopName}`;
    const body = getIndentMessage(po);

    const mailtoUrl = `mailto:${encodeURIComponent(email)}?subject=${encodeURIComponent(
      subject
    )}&body=${encodeURIComponent(body)}`;
    window.open(mailtoUrl, "_blank");
  };

  const handleCopyMessage = async (po: PurchaseOrder) => {
    const message = getIndentMessage(po);
    try {
      await navigator.clipboard.writeText(message);
      setCopiedText(true);
      setTimeout(() => setCopiedText(false), 2500);
    } catch {
      // Fallback ignored if clipboard blocked
    }
  };

  const createReceiptIdempotencyKey = () => {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return `grn-${crypto.randomUUID()}`;
    }
    return `grn-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  };

  const openReceiveModal = (po: PurchaseOrder) => {
    setReceivingPO(po);
    setReceiveError(null);
    setReceiveNotes("");
    setReceiveIdempotencyKey(createReceiptIdempotencyKey());
    const initialInputs: {
      [itemId: number]: { qty: number; batch?: string; expiry?: string };
    } = {};
    po.items.forEach((item) => {
      const pending = Math.max(0, Number((item.quantity_ordered - item.quantity_received).toFixed(4)));
      initialInputs[item.id] = { qty: pending, batch: "", expiry: "" };
    });
    setReceiveInputs(initialInputs);
  };

  const fillAllPendingReceive = () => {
    if (!receivingPO) return;
    const next: {
      [itemId: number]: { qty: number; batch?: string; expiry?: string };
    } = {};
    receivingPO.items.forEach((item) => {
      const pending = Math.max(0, Number((item.quantity_ordered - item.quantity_received).toFixed(4)));
      next[item.id] = {
        ...receiveInputs[item.id],
        qty: pending,
      };
    });
    setReceiveInputs(next);
  };

  const handleReceiveSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!receivingPO) return;
    setReceiveError(null);

    for (const item of receivingPO.items) {
      const rawQty = Number(receiveInputs[item.id]?.qty ?? 0);
      const pending = Math.max(0, Number((item.quantity_ordered - item.quantity_received).toFixed(4)));
      if (!Number.isFinite(rawQty) || rawQty < 0) {
        setReceiveError(`Enter a valid non-negative quantity for ${item.product_name || "item"}.`);
        return;
      }
      if (rawQty > pending + 1e-4) {
        setReceiveError(
          `Cannot receive ${rawQty} for ${item.product_name || "item"}: only ${pending} remaining (Ordered ${item.quantity_ordered}, Received ${item.quantity_received}).`
        );
        return;
      }
    }

    const receiptItems = Object.entries(receiveInputs)
      .filter(([_, val]) => (val?.qty || 0) > 0)
      .map(([itemId, val]) => ({
        po_item_id: Number(itemId),
        quantity_received_now: Number(val.qty),
        batch_number: val.batch?.trim() || undefined,
        expiry_date: val.expiry || undefined,
      }));

    if (receiptItems.length === 0) {
      setReceiveError("Enter at least one item quantity greater than 0 to record stock receipt.");
      return;
    }

    setReceiveSubmitting(true);
    try {
      await api.receivePurchaseOrder(receivingPO.id, {
        notes: receiveNotes.trim() || undefined,
        idempotency_key: receiveIdempotencyKey || createReceiptIdempotencyKey(),
        items: receiptItems,
      });
      setReceivingPO(null);
      setReceiveIdempotencyKey("");
      await loadData();
    } catch (err: unknown) {
      setReceiveError(getErrorMessage(err, "Failed to receive purchase items"));
    } finally {
      setReceiveSubmitting(false);
    }
  };

  return (
    <div className="max-w-7xl mx-auto pb-2">
      {/* Print CSS styling for formal letterhead A4 PO */}
      <style>{`
        @media print {
          body * {
            visibility: hidden !important;
          }
          #printable-purchase-order, #printable-purchase-order * {
            visibility: visible !important;
          }
          #printable-purchase-order {
            position: absolute !important;
            left: 0 !important;
            top: 0 !important;
            width: 100% !important;
            padding: 24px !important;
            background: #ffffff !important;
            color: #0f172a !important;
            box-shadow: none !important;
            border: none !important;
          }
          .no-print {
            display: none !important;
          }
        }
      `}</style>

      {/* Procurement Terminal */}
      <div className="rounded-2xl bg-[#0D121D]/90 border border-white/[0.08] shadow-sm relative overflow-hidden backdrop-blur-xl">
        {/* 1. Terminal Header & Primary Toolbar */}
        <div className="relative z-10 flex flex-col sm:flex-row sm:items-center justify-between gap-4 px-5 sm:px-7 py-4 border-b border-white/[0.08]">
          <div className="flex items-center gap-3.5 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-white/[0.04] border border-white/10 text-[#6EE7B7] flex items-center justify-center shrink-0">
              <Truck className="w-4 h-4" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-mono text-[#6EE7B7] tracking-wider uppercase font-semibold">
                  {t("navPurchases")}
                </span>
                <span className="text-[10.5px] font-mono px-2 py-0.5 rounded-md bg-white/[0.06] border border-white/[0.12] text-[#A1AEBB] tabular-nums">
                  {filtered.length} {filtered.length === 1 ? "order" : "orders"}
                </span>
              </div>
              <p className="text-[11.5px] text-[#A1AEBB] mt-0.5">
                {isKn
                  ? "ಖರೀದಿ ಆದೇಶಗಳನ್ನು ರಚಿಸಿ, ವಾಟ್ಸಾಪ್/ಇಮೇಲ್ ಮೂಲಕ ಪೂರೈಕೆದಾರರಿಗೆ ಕಳುಹಿಸಿ ಮತ್ತು ದಾಸ್ತಾನು ಸ್ವೀಕರಿಸಿ"
                  : "Issue stock purchase indents, dispatch via WhatsApp or Email, and receive batch deliveries"}
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2.5 shrink-0">
            <button
              type="button"
              onClick={loadData}
              className="liquid-btn-secondary p-2 rounded-xl text-[#A1AEBB] hover:text-[#F8FAFC] shrink-0"
              title={t("refresh")}
              aria-label={t("refresh")}
            >
              <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin text-[#5EEAD4]" : ""}`} />
            </button>

            <button
              type="button"
              onClick={openNewOrderModal}
              className="liquid-btn-primary px-4 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 whitespace-nowrap shrink-0"
            >
              <Plus className="w-4 h-4" />
              <span>{isKn ? "ಹೊಸ ಖರೀದಿ ಆದೇಶ" : "New Purchase Order"}</span>
            </button>
          </div>
        </div>

        {/* 2. Cardless Architectural 4-Column KPI Telemetry Strip */}
        <div className="relative z-10 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 divide-y sm:divide-y-0 sm:divide-x divide-white/[0.08] border-b border-white/[0.08]">
          {/* Col 1: Total Procurement Spend */}
          <div className="px-5 sm:px-6 py-4 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[10.5px] font-semibold uppercase tracking-[0.11em] text-[#A1AEBB] whitespace-nowrap">
                {isKn ? "ಒಟ್ಟು ಖರೀದಿ ಮೊತ್ತ" : "Procurement Volume"}
              </span>
              <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-[#6EE7B7] tabular-nums whitespace-nowrap">
                <span className="w-1.5 h-1.5 rounded-full bg-[#6EE7B7]" />
                {stats.activeTotal} active POs
              </span>
            </div>
            <div className="text-2xl sm:text-[28px] font-extrabold text-[#F8FAFC] tracking-tight tabular-nums mt-2">
              {formatMoney(stats.totalValue)}
            </div>
            <div className="mt-2.5 flex items-center justify-between text-[11px] text-[#A1AEBB] tabular-nums">
              <span>Settled: {formatMoney(stats.completedValue)}</span>
              <span>{stats.completionRatePct}% closed</span>
            </div>
          </div>

          {/* Col 2: Awaiting / Partial Delivery */}
          <div className="px-5 sm:px-6 py-4 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[10.5px] font-semibold uppercase tracking-[0.11em] text-[#A1AEBB] whitespace-nowrap">
                {isKn ? "ಬಾಕಿ ಇರುವ ಸರಬರಾಜು" : "Open / Pending POs"}
              </span>
              {stats.openCount > 0 ? (
                <button
                  type="button"
                  onClick={() =>
                    setStatusTab(stats.orderedCount > 0 ? "ORDERED" : "PARTIALLY_RECEIVED")
                  }
                  className="text-[11px] font-semibold text-[#FBBF24] hover:underline whitespace-nowrap"
                >
                  Filter Open →
                </button>
              ) : (
                <span className="text-[11px] font-semibold text-[#6EE7B7]">All Received</span>
              )}
            </div>
            <div
              className={`text-2xl sm:text-[28px] font-extrabold tracking-tight tabular-nums mt-2 ${
                stats.openCount > 0 ? "text-[#FBBF24]" : "text-[#F8FAFC]"
              }`}
            >
              {formatMoney(stats.openValue)}
            </div>
            <div className="mt-2.5 flex items-center justify-between text-[11px] text-[#A1AEBB] tabular-nums">
              <span>Ordered: {stats.orderedCount}</span>
              <span>Partial: {stats.partialCount}</span>
            </div>
          </div>

          {/* Col 3: Completed & Received */}
          <div className="px-5 sm:px-6 py-4 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[10.5px] font-semibold uppercase tracking-[0.11em] text-[#A1AEBB] whitespace-nowrap">
                {isKn ? "ಪೂರ್ಣಗೊಂಡ ಆದೇಶಗಳು" : "Completed Receipts"}
              </span>
              <span className="text-[11px] font-medium text-[#6EE7B7] whitespace-nowrap">
                Stock Posted
              </span>
            </div>
            <div className="text-2xl sm:text-[28px] font-extrabold text-[#6EE7B7] tracking-tight tabular-nums mt-2">
              {stats.completedCount}{" "}
              <span className="text-xs font-medium text-[#A1AEBB]">
                {stats.completedCount === 1 ? "order" : "orders"}
              </span>
            </div>
            <div className="mt-2.5 flex items-center justify-between text-[11px] text-[#A1AEBB] tabular-nums">
              <span>Closed value: {formatMoney(stats.completedValue)}</span>
            </div>
          </div>

          {/* Col 4: Real Receiving Fill Rate */}
          <div className="px-5 sm:px-6 py-4 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[10.5px] font-semibold uppercase tracking-[0.11em] text-[#A1AEBB] whitespace-nowrap">
                {isKn ? "ವಸ್ತುಗಳ ಪೂರೈಕೆ ದರ" : "Unit Fill Rate"}
              </span>
              <span className="text-[11px] font-medium text-[#7DD3FC] whitespace-nowrap">
                Received vs Ordered
              </span>
            </div>
            <div className="text-2xl sm:text-[28px] font-extrabold text-[#7DD3FC] tracking-tight tabular-nums mt-2">
              {stats.fillRatePct}%
            </div>
            <div className="mt-2.5 flex items-center justify-between text-[11px] text-[#A1AEBB] tabular-nums">
              <span>
                {Number(stats.totalReceivedUnits.toFixed(1))} /{" "}
                {Number(stats.totalOrderedUnits.toFixed(1))} units
              </span>
              <span className="text-[#7DD3FC] font-medium">Audited GRN</span>
            </div>
          </div>
        </div>

        {/* 3. Interactive Delivery Pipeline Mix Bar */}
        {stats.activeTotal > 0 && (
          <div className="relative z-10 px-5 sm:px-7 py-3 border-b border-white/[0.08] bg-[#080B10]/20">
            <div className="flex flex-wrap items-center justify-between gap-2 mb-2">
              <span className="text-[10.5px] font-semibold uppercase tracking-[0.1em] text-[#A1AEBB]">
                PO Pipeline Mix (Click Status to Filter)
              </span>
              <div className="flex flex-wrap items-center gap-3 text-[11px] text-[#A1AEBB] tabular-nums">
                {(
                  [
                    {
                      key: "COMPLETED" as POStatusTab,
                      label: "Completed",
                      val: stats.completedValue,
                      count: stats.completedCount,
                      dot: "bg-[#6EE7B7]",
                    },
                    {
                      key: "PARTIALLY_RECEIVED" as POStatusTab,
                      label: "Partial",
                      val: stats.partialCount > 0 ? stats.openValue : 0,
                      count: stats.partialCount,
                      dot: "bg-[#7DD3FC]",
                    },
                    {
                      key: "ORDERED" as POStatusTab,
                      label: "Ordered",
                      val: stats.orderedCount > 0 ? stats.openValue : 0,
                      count: stats.orderedCount,
                      dot: "bg-[#FBBF24]",
                    },
                  ] as const
                )
                  .filter((seg) => seg.count > 0)
                  .map((seg) => {
                    const pct =
                      stats.activeTotal > 0
                        ? Math.round((seg.count / stats.activeTotal) * 100)
                        : 0;
                    return (
                      <button
                        key={seg.key}
                        type="button"
                        onClick={() =>
                          setStatusTab(statusTab === seg.key ? "ALL" : seg.key)
                        }
                        className={`inline-flex items-center gap-1.5 transition-opacity hover:opacity-100 ${
                          statusTab !== "ALL" && statusTab !== seg.key
                            ? "opacity-45"
                            : "opacity-100"
                        }`}
                      >
                        <span className={`w-2 h-2 rounded-full ${seg.dot}`} />
                        <span className="text-[#F8FAFC]/90 font-medium">{seg.label}</span>
                        <span className="font-mono text-[#A1AEBB]">
                          {seg.count} ({pct}%)
                        </span>
                      </button>
                    );
                  })}
              </div>
            </div>

            <div className="h-1.5 w-full rounded-full bg-white/[0.06] overflow-hidden flex gap-0.5">
              {stats.completedCount > 0 && (
                <button
                  type="button"
                  onClick={() =>
                    setStatusTab(statusTab === "COMPLETED" ? "ALL" : "COMPLETED")
                  }
                  style={{ width: `${(stats.completedCount / stats.activeTotal) * 100}%` }}
                  title={`Completed: ${stats.completedCount} order(s)`}
                  className="h-full bg-[#6EE7B7] transition-all duration-500"
                />
              )}
              {stats.partialCount > 0 && (
                <button
                  type="button"
                  onClick={() =>
                    setStatusTab(
                      statusTab === "PARTIALLY_RECEIVED" ? "ALL" : "PARTIALLY_RECEIVED"
                    )
                  }
                  style={{ width: `${(stats.partialCount / stats.activeTotal) * 100}%` }}
                  title={`Partial Delivery: ${stats.partialCount} order(s)`}
                  className="h-full bg-[#7DD3FC] transition-all duration-500"
                />
              )}
              {stats.orderedCount > 0 && (
                <button
                  type="button"
                  onClick={() =>
                    setStatusTab(statusTab === "ORDERED" ? "ALL" : "ORDERED")
                  }
                  style={{ width: `${(stats.orderedCount / stats.activeTotal) * 100}%` }}
                  title={`Ordered (Awaiting Dispatch): ${stats.orderedCount} order(s)`}
                  className="h-full bg-[#FBBF24] transition-all duration-500"
                />
              )}
            </div>
          </div>
        )}

        {/* 4. Integrated Search, Status Underline Tabs & Supplier Filter */}
        <div className="relative z-10 px-5 sm:px-7 py-3 border-b border-white/[0.08] flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          <div className="relative flex-1 lg:max-w-md">
            <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-[#A1AEBB]" />
            <input
              type="text"
              placeholder={
                isKn
                  ? "PO ಸಂಖ್ಯೆ, ಪೂರೈಕೆದಾರರ ಹೆಸರು ಅಥವಾ ವಸ್ತು ಹುಡುಕಿ..."
                  : "Search by PO # (PO-2026-...), supplier, phone or item..."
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
                aria-label="Clear purchase order search"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center justify-between lg:justify-end gap-5">
            {/* Underline Status Tabs */}
            <div className="flex items-center gap-5 text-xs font-semibold">
              {(
                [
                  { key: "ALL", label: isKn ? "ಎಲ್ಲಾ" : "All", count: stats.totalCount },
                  {
                    key: "ORDERED",
                    label: isKn ? "ಆದೇಶಿಸಲಾಗಿದೆ" : "Ordered",
                    count: stats.orderedCount,
                  },
                  {
                    key: "PARTIALLY_RECEIVED",
                    label: isKn ? "ಭಾಗಶಃ" : "Partial",
                    count: stats.partialCount,
                  },
                  {
                    key: "COMPLETED",
                    label: isKn ? "ಪೂರ್ಣ" : "Completed",
                    count: stats.completedCount,
                  },
                ] as const
              ).map((tab) => {
                const isActive = statusTab === tab.key;
                return (
                  <button
                    key={tab.key}
                    type="button"
                    onClick={() => setStatusTab(tab.key)}
                    className={`pb-1.5 relative transition-all whitespace-nowrap ${
                      isActive ? "text-[#F8FAFC] font-bold" : "text-[#A1AEBB] hover:text-[#F8FAFC]"
                    }`}
                  >
                    {tab.label}
                    <span className="ml-1 text-[10.5px] font-mono text-[#A1AEBB] tabular-nums">
                      ({tab.count})
                    </span>
                    {isActive && (
                      <span
                        className={`absolute bottom-0 left-0 right-0 h-0.5 rounded-full ${
                          tab.key === "ORDERED"
                            ? "bg-[#FBBF24]"
                            : tab.key === "PARTIALLY_RECEIVED"
                            ? "bg-[#7DD3FC]"
                            : "bg-[#6EE7B7]"
                        }`}
                      />
                    )}
                  </button>
                );
              })}
            </div>

            {/* Dark Supplier Select */}
            <div className="flex items-center gap-2 shrink-0">
              <Filter className="w-3.5 h-3.5 text-[#A1AEBB]" />
              <select
                value={supplierFilter}
                onChange={(e) => setSupplierFilter(e.target.value)}
                aria-label="Filter by supplier"
                className="px-3 py-1.5 bg-[#080B10]/80 border border-white/[0.12] rounded-xl text-xs font-medium text-[#F8FAFC] focus:border-[#5EEAD4] focus:outline-none focus:ring-2 focus:ring-[#5EEAD4]/20 transition-all max-w-[200px]"
              >
                <option value="ALL" className="bg-[#111722] text-[#F8FAFC]">
                  All Suppliers
                </option>
                {suppliers.map((s) => (
                  <option key={s.id} value={String(s.id)} className="bg-[#111722] text-[#F8FAFC]">
                    {s.name}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>

        {/* Inline Error Banner */}
        {pageError && (
          <div className="relative z-10 px-5 sm:px-7 py-2.5 bg-[#FB7185]/12 border-b border-[#FB7185]/30 text-[#FB7185] text-xs flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{pageError}</span>
            </div>
            <button
              type="button"
              onClick={loadData}
              className="underline font-semibold hover:text-[#F8FAFC]"
            >
              Retry
            </button>
          </div>
        )}

        {/* 5. Ledger Table Body / Empty State */}
        <div className="relative z-10">
          {loading ? (
            <div className="py-16 text-center text-[#A1AEBB] text-xs space-y-2.5">
              <RefreshCw className="w-5 h-5 animate-spin mx-auto text-[#5EEAD4]" />
              <div>{t("loading")}</div>
            </div>
          ) : filtered.length === 0 ? (
            <div className="py-12 px-6 flex flex-col items-center justify-center text-center">
              <div className="w-10 h-10 rounded-xl bg-white/[0.04] border border-white/10 flex items-center justify-center text-[#6EE7B7] mb-3">
                <Truck className="w-5 h-5" />
              </div>
              <h3 className="text-sm font-bold text-[#F8FAFC] tracking-tight">
                {hasActiveFilters
                  ? "No Purchase Orders Match Filters"
                  : "No Purchase Orders Created Yet"}
              </h3>
              <p className="text-xs text-[#A1AEBB] max-w-md mt-1.5 mb-5 leading-relaxed">
                {hasActiveFilters
                  ? "Clear the search query, status tab, or supplier filter to inspect other procurement orders."
                  : "Submit a purchase order to generate an audited indent, transmit via WhatsApp/Email, and receive stock batches."}
              </p>
              <div className="flex items-center gap-2.5">
                {hasActiveFilters && (
                  <button
                    type="button"
                    onClick={clearFilters}
                    className="liquid-btn-secondary px-3.5 py-2 rounded-xl text-xs font-semibold"
                  >
                    Reset Filters
                  </button>
                )}
                <button
                  type="button"
                  onClick={openNewOrderModal}
                  className="liquid-btn-primary px-4 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>New Purchase Order</span>
                </button>
              </div>
            </div>
          ) : (
            <>
              {/* Mobile PO Card List View (<md) */}
              <div className="block md:hidden divide-y divide-white/[0.08]">
                {filtered.map((po) => {
                  const matchingSup = suppliers.find((s) => s.id === po.supplier_id);
                  const phone = po.supplier_phone || matchingSup?.phone;
                  const cfg = STATUS_CONFIG[po.status] || STATUS_CONFIG.ORDERED;
                  const orderedQty = po.items?.reduce((s, it) => s + (it.quantity_ordered || 0), 0) || 0;
                  const receivedQty = po.items?.reduce((s, it) => s + (it.quantity_received || 0), 0) || 0;

                  return (
                    <div key={po.id} className="p-4 space-y-3">
                      <div className="flex items-start justify-between gap-3">
                        <div className="min-w-0">
                          <button
                            type="button"
                            onClick={() => setDetailPO(po)}
                            className="font-mono font-bold text-sm text-[#F8FAFC] hover:text-[#6EE7B7] transition-colors tabular-nums text-left flex items-center gap-1.5"
                          >
                            <span>{po.po_number}</span>
                            <span className="text-[10px] font-normal font-sans text-[#A1AEBB]">
                              ({po.items?.length || 0} {(po.items?.length || 0) === 1 ? "item" : "items"})
                            </span>
                          </button>
                          <div className="font-semibold text-[#F8FAFC] text-[13px] truncate mt-1">
                            <KannadaText
                              text={po.supplier_name || matchingSup?.name || "Supplier"}
                            />
                          </div>
                          {phone && (
                            <div className="text-[11px] font-mono text-[#A1AEBB] mt-0.5">
                              {phone}
                            </div>
                          )}
                        </div>

                        <div className="text-right shrink-0">
                          <span
                            className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded-lg text-[10px] font-bold border ${cfg.badge}`}
                          >
                            <span className={`w-1.5 h-1.5 rounded-full ${cfg.dot}`} />
                            {tData(cfg.label)}
                          </span>
                          <div className="font-mono font-bold text-sm text-[#F8FAFC] mt-1 tabular-nums">
                            {formatMoney(po.total_amount)}
                          </div>
                        </div>
                      </div>

                      <div className="grid grid-cols-2 gap-2 text-xs bg-white/[0.02] p-2.5 rounded-xl border border-white/[0.06]">
                        <div>
                          <span className="text-[10px] text-[#A1AEBB] uppercase tracking-wider block">
                            Order Date / ETA
                          </span>
                          <span className="font-mono text-[11px] text-[#F8FAFC]/90">
                            {po.order_date}
                          </span>
                          {po.expected_delivery_date && (
                            <span className="block text-[10px] text-[#A1AEBB]">
                              ETA: {po.expected_delivery_date}
                            </span>
                          )}
                        </div>

                        <div className="text-right">
                          <span className="text-[10px] text-[#A1AEBB] uppercase tracking-wider block">
                            Fill Progress
                          </span>
                          <span className="font-mono text-[11px] font-bold text-[#7DD3FC]">
                            {Number(receivedQty.toFixed(1))} / {Number(orderedQty.toFixed(1))} units
                          </span>
                          {orderedQty > 0 && (
                            <div className="w-full bg-white/[0.08] h-1.5 rounded-full mt-1 overflow-hidden">
                              <div
                                className="h-full bg-[#6EE7B7] rounded-full transition-all"
                                style={{
                                  width: `${Math.min(100, Math.round((receivedQty / orderedQty) * 100))}%`,
                                }}
                              />
                            </div>
                          )}
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center justify-end gap-1.5 pt-1">
                        <button
                          type="button"
                          onClick={() => setDetailPO(po)}
                          className="px-2.5 py-1.5 rounded-lg text-xs font-medium text-[#A1AEBB] hover:text-[#F8FAFC] border border-white/[0.08] transition-colors"
                          aria-label={`View ${po.po_number}`}
                        >
                          <Eye className="w-3.5 h-3.5 inline mr-1" />
                          <span>Details</span>
                        </button>

                        <button
                          type="button"
                          onClick={() => handleSendWhatsApp(po)}
                          className="liquid-btn-secondary inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold text-[#6EE7B7]"
                        >
                          <MessageCircle className="w-3.5 h-3.5" />
                          <span>WhatsApp</span>
                        </button>

                        <button
                          type="button"
                          onClick={() => setPrintPO(po)}
                          className="liquid-btn-secondary inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-semibold text-[#A1AEBB]"
                        >
                          <Printer className="w-3.5 h-3.5 text-[#7DD3FC]" />
                          <span>Indent</span>
                        </button>

                        {po.status !== "COMPLETED" && po.status !== "CANCELLED" && (
                          <button
                            type="button"
                            onClick={() => openReceiveModal(po)}
                            className="liquid-btn-primary inline-flex items-center gap-1 px-3 py-1.5 rounded-lg text-xs font-bold"
                          >
                            <PackageCheck className="w-3.5 h-3.5" />
                            <span>Receive</span>
                          </button>
                        )}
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
                    <th className="px-4 sm:px-6 py-3 whitespace-nowrap">PO Number</th>
                    <th className="px-3 py-3">Supplier</th>
                    <th className="px-3 py-3 whitespace-nowrap">Order &amp; ETA</th>
                    <th className="px-3 py-3">Status &amp; Fill</th>
                    <th className="px-3 py-3 text-right whitespace-nowrap">Total Amount</th>
                    <th className="px-3 py-3 text-center">Transmit</th>
                    <th className="px-4 sm:px-6 py-3 text-right">Stock Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.06]">
                  {filtered.map((po) => {
                    const matchingSup = suppliers.find((s) => s.id === po.supplier_id);
                    const phone = po.supplier_phone || matchingSup?.phone;
                    const cfg = STATUS_CONFIG[po.status] || STATUS_CONFIG.ORDERED;
                    const orderedQty = po.items?.reduce((s, it) => s + (it.quantity_ordered || 0), 0) || 0;
                    const receivedQty = po.items?.reduce((s, it) => s + (it.quantity_received || 0), 0) || 0;

                    return (
                      <tr
                        key={po.id}
                        className="border-l-2 border-l-transparent hover:border-l-[#5EEAD4]/75 hover:bg-white/[0.025] transition-all"
                      >
                        <td className="px-4 sm:px-6 py-3.5 whitespace-nowrap">
                          <button
                            type="button"
                            onClick={() => setDetailPO(po)}
                            className="font-mono font-bold text-[#F8FAFC] hover:text-[#6EE7B7] transition-colors tabular-nums text-left"
                          >
                            {po.po_number}
                          </button>
                          <div className="text-[10.5px] text-[#A1AEBB]/80 mt-0.5 tabular-nums">
                            {po.items?.length || 0}{" "}
                            {(po.items?.length || 0) === 1 ? "line" : "lines"}
                          </div>
                        </td>

                        <td className="px-3 py-3.5 max-w-[200px]">
                          <div className="font-semibold text-[#F8FAFC] text-[13px] truncate">
                            <KannadaText
                              text={po.supplier_name || matchingSup?.name || "Supplier"}
                            />
                          </div>
                          {phone && (
                            <div className="text-[10.5px] font-mono text-[#A1AEBB] mt-0.5">
                              {phone}
                            </div>
                          )}
                        </td>

                        <td className="px-3 py-3.5 font-mono text-[11px] text-[#A1AEBB] tabular-nums whitespace-nowrap">
                          <div className="text-[#F8FAFC]/90">{po.order_date}</div>
                          {po.expected_delivery_date && (
                            <div className="text-[10px] text-[#A1AEBB]/75 mt-0.5">
                              ETA: {po.expected_delivery_date}
                            </div>
                          )}
                        </td>

                        <td className="px-3 py-3.5 whitespace-nowrap">
                          <span
                            className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-lg text-[10.5px] font-bold border ${cfg.badge}`}
                          >
                            <span className={`w-1.5 h-1.5 rounded-full ${cfg.dot}`} />
                            {tData(cfg.label)}
                          </span>
                          {orderedQty > 0 && (
                            <div className="text-[10px] font-mono text-[#A1AEBB]/80 mt-1 tabular-nums">
                              {Number(receivedQty.toFixed(1))} / {Number(orderedQty.toFixed(1))} units
                            </div>
                          )}
                        </td>

                        <td className="px-3 py-3.5 text-right whitespace-nowrap tabular-nums">
                          <div className="font-mono font-bold text-[13px] text-[#F8FAFC]">
                            {formatMoney(po.total_amount)}
                          </div>
                          {po.tax_amount > 0 && (
                            <div className="text-[10px] text-[#A1AEBB]/75">
                              Incl. tax {formatMoney(po.tax_amount)}
                            </div>
                          )}
                        </td>

                        <td className="px-3 py-3.5 text-center whitespace-nowrap">
                          <div className="inline-flex items-center justify-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => handleSendWhatsApp(po)}
                              title="Send Order Indent on WhatsApp"
                              className="liquid-btn-secondary inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-semibold text-[#6EE7B7]"
                            >
                              <MessageCircle className="w-3 h-3" />
                              <span>WhatsApp</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => setPrintPO(po)}
                              title="Print Formal PO Indent"
                              className="liquid-btn-secondary inline-flex items-center gap-1 px-2 py-1 rounded-lg text-[11px] font-semibold text-[#A1AEBB] hover:text-[#F8FAFC]"
                            >
                              <Printer className="w-3 h-3 text-[#7DD3FC]" />
                              <span>Indent</span>
                            </button>
                          </div>
                        </td>

                        <td className="px-4 sm:px-6 py-3.5 text-right whitespace-nowrap">
                          <div className="inline-flex items-center justify-end gap-1.5">
                            <button
                              type="button"
                              onClick={() => setDetailPO(po)}
                              title="Inspect PO Line Items"
                              aria-label={`View ${po.po_number}`}
                              className="p-1.5 rounded-lg text-[#A1AEBB] hover:text-[#F8FAFC] hover:bg-white/[0.08] transition-colors"
                            >
                              <Eye className="w-3.5 h-3.5" />
                            </button>

                            {po.status !== "COMPLETED" && po.status !== "CANCELLED" ? (
                              <button
                                type="button"
                                onClick={() => openReceiveModal(po)}
                                className="liquid-btn-primary inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-bold"
                              >
                                <PackageCheck className="w-3.5 h-3.5" />
                                <span>Receive</span>
                              </button>
                            ) : (
                              <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-[#6EE7B7] px-2">
                                <CheckCircle2 className="w-3.5 h-3.5" />
                                <span>Received</span>
                              </span>
                            )}
                          </div>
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

      <PurchaseOrderDetailModal
        detailPO={detailPO}
        formatMoney={formatMoney}
        onClose={() => setDetailPO(null)}
        onSendWhatsApp={(po) => handleSendWhatsApp(po)}
        onPrint={(po) => setPrintPO(po)}
        onReceive={(po) => openReceiveModal(po)}
      />

      <PurchaseTransmitModal
        transmittedPO={transmittedPO}
        supplierPhoneInput={supplierPhoneInput}
        setSupplierPhoneInput={setSupplierPhoneInput}
        supplierEmailInput={supplierEmailInput}
        setSupplierEmailInput={setSupplierEmailInput}
        copiedText={copiedText}
        showTextPreview={showTextPreview}
        setShowTextPreview={setShowTextPreview}
        formatMoney={formatMoney}
        getIndentMessage={getIndentMessage}
        onSendWhatsApp={handleSendWhatsApp}
        onSendEmail={handleSendEmail}
        onCopyMessage={handleCopyMessage}
        onOpenPrint={(po) => setPrintPO(po)}
        onClose={() => setTransmittedPO(null)}
      />

      <PurchasePrintModal
        printPO={printPO}
        business={business}
        suppliers={suppliers}
        onSendWhatsApp={(po) => handleSendWhatsApp(po)}
        onClose={() => setPrintPO(null)}
      />

      <PurchaseCreateModal
        isOpen={isNewOrderModalOpen}
        suppliers={suppliers}
        products={products}
        selectedSupplierId={selectedSupplierId}
        orderDate={orderDate}
        setOrderDate={setOrderDate}
        expectedDeliveryDate={expectedDeliveryDate}
        setExpectedDeliveryDate={setExpectedDeliveryDate}
        orderItems={orderItems}
        setOrderItems={setOrderItems}
        poNotes={poNotes}
        setPoNotes={setPoNotes}
        draftTotals={draftTotals}
        createSubmitting={createSubmitting}
        createError={createError}
        formatMoney={formatMoney}
        onSelectSupplier={handleSelectSupplierInCreate}
        onAddOrderItem={handleAddOrderItem}
        onOpenQuickSupplier={() => {
          setQuickSupplierError(null);
          setIsQuickSupplierOpen(true);
        }}
        onSubmit={handleCreatePO}
        onClose={() => setIsNewOrderModalOpen(false)}
      />

      <PurchaseReceiveModal
        receivingPO={receivingPO}
        receiveInputs={receiveInputs}
        setReceiveInputs={setReceiveInputs}
        receiveNotes={receiveNotes}
        setReceiveNotes={setReceiveNotes}
        receiveSubmitting={receiveSubmitting}
        receiveError={receiveError}
        onFillAllPending={fillAllPendingReceive}
        onSubmit={handleReceiveSubmit}
        onClose={() => setReceivingPO(null)}
      />

      <QuickSupplierModal
        isOpen={isQuickSupplierOpen}
        name={quickSupplierName}
        setName={setQuickSupplierName}
        phone={quickSupplierPhone}
        setPhone={setQuickSupplierPhone}
        gstin={quickSupplierGstin}
        setGstin={setQuickSupplierGstin}
        leadTime={quickSupplierLeadTime}
        setLeadTime={setQuickSupplierLeadTime}
        saving={quickSupplierSaving}
        error={quickSupplierError}
        onSubmit={handleQuickAddSupplier}
        onClose={() => setIsQuickSupplierOpen(false)}
      />
    </div>
  );
};
