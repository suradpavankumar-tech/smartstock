import React, { useState, useEffect, useRef } from "react";
import {
  Search, Barcode, Plus, Minus, Trash2, CheckCircle,
  CreditCard, QrCode, User, Phone, AlertCircle,
  Layers, X, Edit2, Sparkles, ShoppingCart, Tag, Award,
  PauseCircle, PlayCircle, SlidersHorizontal, ChevronDown, ChevronUp, Banknote
} from "lucide-react";
import { api } from "../services/api";
import {
  Product,
  Invoice,
  PaymentMethod,
  Business,
  CashShift,
  Customer,
  PromoCode,
  PromoValidateResponse,
} from "../types";
import { useLanguage } from "../context/LanguageContext";
import { useAuth } from "../context/AuthContext";
import { useOfflineSync } from "../context/OfflineSyncContext";
import { announcePayment } from "../utils/soundbox";
import { buildWhatsAppUrl, buildInvoiceWhatsAppMessage } from "../utils/whatsapp";
import { qrCodeSvgDataUrl } from "../utils/qrCode";
import { DayEndReportModal } from "../components/DayEndReportModal";
import { CameraBarcodeScannerModal } from "../components/common/CameraBarcodeScannerModal";
import { KannadaText } from "../components/common/KannadaText";
import { getErrorMessage } from "../utils/errors";
import { CartItem, CatalogFilter, HeldBill } from "../features/pos/posTypes";
import { PosCatalogPanel } from "../features/pos/PosCatalogPanel";
import { PosReceiptModal } from "../features/pos/PosReceiptModal";
import { PosCashDrawerModal } from "../features/pos/PosCashDrawerModal";
import { PosOwnerUpiModal } from "../features/pos/PosOwnerUpiModal";

export const POSPage: React.FC = () => {
  const { t, language, formatMoney, tData } = useLanguage();
  const { currentBusiness } = useAuth();
  const { isOnline, enqueueAction } = useOfflineSync();
  const bizId = currentBusiness?.id ?? null;
  const posProductsCacheKey = bizId ? `smartstock_pos_products_biz_${bizId}` : null;
  const posCustomersCacheKey = bizId ? `smartstock_pos_customers_biz_${bizId}` : null;
  const posBusinessCacheKey = bizId ? `smartstock_pos_business_biz_${bizId}` : null;
  const [business, setBusiness] = useState<Business | null>(null);
  const [businessLoaded, setBusinessLoaded] = useState(false);
  
  const [products, setProducts] = useState<Product[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [catalogFilter, setCatalogFilter] = useState<CatalogFilter>("ALL");
  const [cart, setCart] = useState<CartItem[]>([]);
  const [customerName, setCustomerName] = useState("");
  const [customerPhone, setCustomerPhone] = useState("");
  const [paymentMethod, setPaymentMethod] = useState<PaymentMethod>("CASH");
  const [overallDiscount, setOverallDiscount] = useState<number>(0);
  const [notes, setNotes] = useState("");
  const [paidNowAmount, setPaidNowAmount] = useState<string>("0");
  const [upfrontTender, setUpfrontTender] = useState<"CASH" | "UPI">("CASH");
  
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [completedInvoice, setCompletedInvoice] = useState<Invoice | null>(null);
  const [receiptPhoneInput, setReceiptPhoneInput] = useState("");
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [quantityDrafts, setQuantityDrafts] = useState<Record<number, string>>({});
  const [valueModeId, setValueModeId] = useState<number | null>(null);
  const [valueAmount, setValueAmount] = useState("");
  const [receiptWidth, setReceiptWidth] = useState<58 | 80>(58);

  const [currentShift, setCurrentShift] = useState<CashShift | null>(null);
  const [closedShiftReport, setClosedShiftReport] = useState<CashShift | null>(null);
  const [showDrawerModal, setShowDrawerModal] = useState(false);
  const [openingFloatInput, setOpeningFloatInput] = useState("2000");
  const [countedCashInput, setCountedCashInput] = useState("");
  const [drawerLoading, setDrawerLoading] = useState(false);
  const [drawerError, setDrawerError] = useState<string | null>(null);

  // Barcode Scanner & Real Owner UPI Modal State
  const [mobilePosTab, setMobilePosTab] = useState<"catalog" | "cart">("catalog");
  const [showCameraScanner, setShowCameraScanner] = useState(false);
  const [scannedToast, setScannedToast] = useState<string | null>(null);
  const [showOwnerUpiModal, setShowOwnerUpiModal] = useState(false);
  const [editOwnerPhone, setEditOwnerPhone] = useState("");
  const [editOwnerHandle, setEditOwnerHandle] = useState("@ybl");
  const [savingUpi, setSavingUpi] = useState(false);

  // Promo & Loyalty State
  const [customersList, setCustomersList] = useState<Customer[]>([]);
  const [availablePromos, setAvailablePromos] = useState<PromoCode[]>([]);
  const [promoInput, setPromoInput] = useState("");
  const [appliedPromo, setAppliedPromo] = useState<PromoValidateResponse | null>(null);
  const [promoError, setPromoError] = useState<string | null>(null);
  const [applyingPromo, setApplyingPromo] = useState(false);
  const [redeemLoyaltyEnabled, setRedeemLoyaltyEnabled] = useState(false);
  const [redeemLoyaltyInput, setRedeemLoyaltyInput] = useState("");

  // Simple Counter Ergonomics: Held Bills, Cash Tender, Collapsible Options, Customer Picker
  const HELD_BILLS_KEY = "smartstock_pos_held_bills_v1";
  const [heldBills, setHeldBills] = useState<HeldBill[]>(() => {
    try {
      const raw = localStorage.getItem(HELD_BILLS_KEY);
      return raw ? (JSON.parse(raw) as HeldBill[]) : [];
    } catch {
      return [];
    }
  });
  const [showHeldMenu, setShowHeldMenu] = useState(false);
  const [cashReceivedInput, setCashReceivedInput] = useState("");
  const [showExtraOptions, setShowExtraOptions] = useState(false);
  const [customerPickerOpen, setCustomerPickerOpen] = useState(false);

  const isKn = language === "kn";
  const searchInputRef = useRef<HTMLInputElement>(null);
  const checkoutRef = useRef<() => void>(() => {});

  useEffect(() => {
    try {
      localStorage.setItem(HELD_BILLS_KEY, JSON.stringify(heldBills));
    } catch {
      // Ignore storage quota errors
    }
  }, [heldBills]);

  // Active Owner UPI VPA (defaults to Owner's real mobile number handle)
  const activeOwnerUpi =
    business?.upi_vpa ||
    (business?.phone ? `${business.phone.replace(/\D/g, "").slice(-10)}@ybl` : "9845123456@ybl");

  const handleBarcodeScanSubmit = (query: string) => {
    const q = query.trim().toLowerCase();
    if (!q) return;

    let match = products.find(
      (p) =>
        (p.barcode && p.barcode.toLowerCase() === q) ||
        (p.sku && p.sku.toLowerCase() === q) ||
        p.name.toLowerCase() === q
    );

    if (!match && filteredProducts.length === 1) {
      match = filteredProducts[0];
    }

    if (match) {
      addToCart(match);
      setSearchQuery("");
      setScannedToast(`Scanned & Added: ${match.name} (₹${match.selling_price.toFixed(2)})`);
      setTimeout(() => setScannedToast(null), 2500);
    } else {
      setErrorMessage(`Barcode "${query}" not found in catalogue`);
      setTimeout(() => setErrorMessage(null), 3500);
    }
  };

  const handleSaveOwnerUpi = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanDigits = editOwnerPhone.replace(/\D/g, "").slice(-10);
    if (cleanDigits.length !== 10) {
      alert("Please enter a valid 10-digit mobile number");
      return;
    }
    const newVpa = `${cleanDigits}${editOwnerHandle}`;
    setSavingUpi(true);
    try {
      if (business) {
        const updated = await api.updateBusinessProfile({ ...business, upi_vpa: newVpa });
        setBusiness(updated);
      }
      setShowOwnerUpiModal(false);
      setScannedToast(`Owner UPI updated to ${newVpa}`);
      setTimeout(() => setScannedToast(null), 3000);
    } catch (err: unknown) {
      alert(getErrorMessage(err, "Failed to update UPI ID"));
    } finally {
      setSavingUpi(false);
    }
  };

  const loadCashShift = async () => {
    try {
      const shift = await api.getCurrentCashShift();
      setCurrentShift(shift);
      if (shift && shift.expected_cash !== undefined) {
        setCountedCashInput(shift.expected_cash.toFixed(2));
      }
    } catch (err) {
      console.error("Failed to load cash shift", err);
    }
  };

  const handleOpenShift = async (e: React.FormEvent) => {
    e.preventDefault();
    const floatVal = parseFloat(openingFloatInput) || 0;
    setDrawerLoading(true);
    setDrawerError(null);
    try {
      const shift = await api.openCashShift(floatVal);
      setCurrentShift(shift);
      setCountedCashInput(shift.expected_cash?.toFixed(2) || "");
    } catch (err: unknown) {
      setDrawerError(getErrorMessage(err, "Failed to open cash drawer shift"));
    } finally {
      setDrawerLoading(false);
    }
  };

  const handleCloseShift = async (e: React.FormEvent) => {
    e.preventDefault();
    const countedVal = parseFloat(countedCashInput);
    if (isNaN(countedVal) || countedVal < 0) {
      setDrawerError("Please enter a valid non-negative physical cash count.");
      return;
    }
    setDrawerLoading(true);
    setDrawerError(null);
    try {
      const shift = await api.closeCashShift(countedVal);
      setCurrentShift(null);
      setShowDrawerModal(false);
      setClosedShiftReport(shift);
    } catch (err: unknown) {
      setDrawerError(getErrorMessage(err, "Failed to close cash drawer shift"));
    } finally {
      setDrawerLoading(false);
    }
  };

  const loadCustomersAndPromos = async () => {
    try {
      const [custs, promos] = await Promise.all([
        api.getCustomers(),
        api.getPromos(true).catch(() => [] as PromoCode[]),
      ]);
      setCustomersList(custs);
      setAvailablePromos(promos);
      if (posCustomersCacheKey) {
        try {
          localStorage.setItem(posCustomersCacheKey, JSON.stringify(custs));
        } catch {
          // Ignore storage quota errors
        }
      }
    } catch {
      // Offline fallback: load cached customers for Khata autocomplete
      if (posCustomersCacheKey) {
        try {
          const cached = localStorage.getItem(posCustomersCacheKey);
          if (cached) setCustomersList(JSON.parse(cached) as Customer[]);
        } catch {
          // Ignore corrupt cache
        }
      }
    }
  };

  // Load products on mount
  useEffect(() => {
    loadProducts();
    loadCashShift();
    loadCustomersAndPromos();
    api.getBusinessProfile()
      .then((profile) => {
        setBusiness(profile);
        setBusinessLoaded(true);
        if (posBusinessCacheKey) {
          try {
            localStorage.setItem(posBusinessCacheKey, JSON.stringify(profile));
          } catch {
            // Ignore quota errors
          }
        }
      })
      .catch((err) => {
        console.error("Failed to load shop receipt settings", err);
        if (posBusinessCacheKey) {
          try {
            const cachedBiz = localStorage.getItem(posBusinessCacheKey);
            if (cachedBiz) {
              setBusiness(JSON.parse(cachedBiz) as Business);
              setBusinessLoaded(true);
              return;
            }
          } catch {
            // Ignore corrupt cache
          }
        }
        setErrorMessage(t("loadBusinessSettingsForBilling"));
      });

    // Global keyboard shortcuts: F2 focuses search, F9 / Ctrl+Enter completes sale
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "F2") {
        e.preventDefault();
        searchInputRef.current?.focus();
      } else if (e.key === "F9" || ((e.ctrlKey || e.metaKey) && e.key === "Enter")) {
        e.preventDefault();
        checkoutRef.current();
      } else if (e.key === "Escape") {
        setShowHeldMenu(false);
        setCustomerPickerOpen(false);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  const loadProducts = async () => {
    try {
      const data = await api.getProducts();
      setProducts(data);
      if (posProductsCacheKey) {
        try {
          localStorage.setItem(posProductsCacheKey, JSON.stringify(data));
        } catch {
          // Ignore storage quota errors
        }
      }
    } catch (err: unknown) {
      console.error("Failed to load products for POS", err);
      if (posProductsCacheKey) {
        try {
          const cached = localStorage.getItem(posProductsCacheKey);
          if (cached) {
            setProducts(JSON.parse(cached) as Product[]);
            setScannedToast("Offline mode: loaded cached product catalog.");
            setTimeout(() => setScannedToast(null), 3500);
          }
        } catch {
          // Ignore corrupt cache
        }
      }
    }
  };

  // Barcode / Name search filter
  const filteredProducts = products.filter((p) => {
    if (!searchQuery.trim()) return false;
    const q = searchQuery.toLowerCase().trim();
    return (
      p.name.toLowerCase().includes(q) ||
      (p.barcode && p.barcode.toLowerCase().includes(q)) ||
      (p.sku && p.sku.toLowerCase().includes(q))
    );
  });

  const addToCart = (product: Product) => {
    setErrorMessage(null);
    if (product.current_stock <= 0) {
      setErrorMessage(t("outOfStock").replace("{product}", product.name));
      return;
    }

    setCart((prev) => {
      const existing = prev.find((item) => item.product.id === product.id);
      if (existing) {
        if (existing.quantity + 1 > product.current_stock) {
          setErrorMessage(t("addStockLimit").replace("{product}", product.name).replace("{stock}", String(product.current_stock)).replace("{unit}", product.unit));
          return prev;
        }
        return prev.map((item) => item.product.id === product.id
          ? { ...item, quantity: item.quantity + 1, discount_amount: 0, requested_value: undefined }
          : item);
      } else {
        return [...prev, { product, quantity: 1, unit_price: product.selling_price, discount_amount: 0 }];
      }
    });
    setQuantityDrafts((prev) => {
      if (!(product.id in prev)) return prev;
      const next = { ...prev };
      delete next[product.id];
      return next;
    });
    setSearchQuery("");
  };

  const updateQuantity = (productId: number, delta: number) => {
    setCart((prev) =>
      prev
        .map((item) => {
          if (item.product.id === productId) {
            const newQty = item.quantity + delta;
            if (newQty > item.product.current_stock) {
              setErrorMessage(t("quantityExceedsStock").replace("{stock}", String(item.product.current_stock)).replace("{unit}", item.product.unit));
              return item;
            }
            return newQty > 0 ? { ...item, quantity: newQty, discount_amount: 0, requested_value: undefined } : null;
          }
          return item;
        })
        .filter(Boolean) as CartItem[]
    );
    setQuantityDrafts((prev) => {
      if (!(productId in prev)) return prev;
      const next = { ...prev };
      delete next[productId];
      return next;
    });
  };

  const setExactQuantity = (productId: number, quantity: number) => {
    const rounded = Math.round(quantity * 1000) / 1000;
    setCart((prev) => prev.map((item) => {
      if (item.product.id !== productId) return item;
      if (!Number.isFinite(rounded) || rounded <= 0) return item;
      if (rounded > item.product.current_stock) {
        setErrorMessage(t("quantityExceedsStock").replace("{stock}", String(item.product.current_stock)).replace("{unit}", item.product.unit));
        return item;
      }
      return { ...item, quantity: rounded, discount_amount: 0, requested_value: undefined };
    }));
  };

  const applyValueAmount = (item: CartItem) => {
    const amount = Math.round(Number(valueAmount) * 100) / 100;
    if (!Number.isFinite(amount) || amount <= 0 || item.unit_price <= 0) {
      setErrorMessage(t("invalidValueAmount"));
      return;
    }
    // Round quantity upward to 0.001 so the requested amount can be matched with a small line discount.
    const quantity = Math.ceil((amount / item.unit_price) * 1000) / 1000;
    if (quantity > item.product.current_stock) {
      setErrorMessage(t("valueExceedsStock").replace("{quantity}", String(quantity)).replace("{unit}", item.product.unit).replace("{stock}", String(item.product.current_stock)));
      return;
    }
    const gross = Math.round(quantity * item.unit_price * 100) / 100;
    const lineDiscount = Math.max(0, Math.round((gross - amount) * 100) / 100);
    setCart((prev) => prev.map((current) => current.product.id === item.product.id
      ? { ...current, quantity, discount_amount: lineDiscount, requested_value: amount }
      : current));
    setQuantityDrafts((prev) => {
      if (!(item.product.id in prev)) return prev;
      const next = { ...prev };
      delete next[item.product.id];
      return next;
    });
    setValueModeId(null);
    setValueAmount("");
    setErrorMessage(null);
  };

  const removeFromCart = (productId: number) => {
    setCart((prev) => prev.filter((item) => item.product.id !== productId));
    setQuantityDrafts((prev) => {
      if (!(productId in prev)) return prev;
      const next = { ...prev };
      delete next[productId];
      return next;
    });
  };

  useEffect(() => {
    if (cart.length === 0) {
      setAppliedPromo(null);
      setPromoInput("");
      setPromoError(null);
      setRedeemLoyaltyEnabled(false);
      setRedeemLoyaltyInput("");
      setCashReceivedInput("");
      setShowExtraOptions(false);
    }
  }, [cart.length]);

  const customerSuggestions = React.useMemo(() => {
    if (customersList.length === 0) return [];
    const nameQ = customerName.trim().toLowerCase();
    const phoneQ = customerPhone.trim();
    if (!nameQ && !phoneQ) {
      // When Khata is selected and fields are empty, show top 5 customers with Khata balance first
      return [...customersList]
        .sort((a, b) => (b.outstanding_balance || 0) - (a.outstanding_balance || 0))
        .slice(0, 5);
    }
    return customersList
      .filter((c) => {
        const nMatch = nameQ ? c.name.toLowerCase().includes(nameQ) : false;
        const pMatch = phoneQ ? (c.phone || "").includes(phoneQ) : false;
        return nMatch || pMatch;
      })
      .slice(0, 5);
  }, [customersList, customerName, customerPhone]);

  const matchedCustomer = React.useMemo(() => {
    const phoneTrim = customerPhone.trim();
    const nameTrim = customerName.trim().toLowerCase();
    if (phoneTrim.length >= 4) {
      const byPhone = customersList.find((c) => (c.phone || "").trim() === phoneTrim);
      if (byPhone) return byPhone;
    }
    if (nameTrim.length >= 2) {
      return customersList.find((c) => c.name.trim().toLowerCase() === nameTrim) || null;
    }
    return null;
  }, [customersList, customerPhone, customerName]);

  // Calculations
  const subtotal = cart.reduce((sum, item) => sum + item.quantity * item.unit_price, 0);
  const lineDiscounts = cart.reduce((sum, item) => sum + item.discount_amount, 0);
  const netAfterLineDiscounts = Math.max(0, subtotal - lineDiscounts);
  const manualOverallDiscount = Math.min(netAfterLineDiscounts, Math.max(0, overallDiscount));
  const remainingAfterManual = Math.max(0, netAfterLineDiscounts - manualOverallDiscount);
  const promoDiscount = appliedPromo
    ? Math.min(remainingAfterManual, Math.max(0, appliedPromo.discount_amount))
    : 0;
  const remainingAfterPromo = Math.max(0, remainingAfterManual - promoDiscount);
  const availableLoyaltyPoints = matchedCustomer?.loyalty_points || 0;
  const maxRedeemablePoints = Math.min(availableLoyaltyPoints, remainingAfterPromo);
  const parsedRedeemInput = parseFloat(redeemLoyaltyInput) || 0;
  const loyaltyDiscount =
    redeemLoyaltyEnabled && matchedCustomer
      ? Math.round(Math.min(maxRedeemablePoints, Math.max(0, parsedRedeemInput)) * 100) / 100
      : 0;
  const effectiveOverallDiscount = manualOverallDiscount + promoDiscount + loyaltyDiscount;

  const showTax = !business || business.tax_mode === "REGULAR_GST";
  const discountScaleFactor =
    netAfterLineDiscounts > 0
      ? Math.max(0, netAfterLineDiscounts - effectiveOverallDiscount) / netAfterLineDiscounts
      : 1;
  const totalTax = cart.reduce((sum, item) => {
    if (!showTax) return sum;
    const lineTotal =
      (item.quantity * item.unit_price - item.discount_amount) * discountScaleFactor;
    return sum + (lineTotal * item.product.tax_rate_percent) / 100;
  }, 0);
  const grandTotal = Math.max(0, netAfterLineDiscounts - effectiveOverallDiscount + totalTax);
  const parsedPaidNow = Math.max(0, Math.min(grandTotal, parseFloat(paidNowAmount) || 0));
  const creditDue = Math.max(0, grandTotal - parsedPaidNow);

  // Cash tender & change calculator
  const parsedCashReceived = parseFloat(cashReceivedInput) || 0;
  const cashChangeDue = Math.round((parsedCashReceived - grandTotal) * 100) / 100;
  const cashQuickNotes = React.useMemo(() => {
    if (grandTotal <= 0) return [];
    const standard = [50, 100, 200, 500, 1000, 2000];
    const above = standard.filter((n) => n > grandTotal).slice(0, 3);
    if (above.length < 3) {
      const next500 = Math.ceil(grandTotal / 500) * 500;
      if (next500 > grandTotal && !above.includes(next500)) above.push(next500);
      const next1000 = Math.ceil((grandTotal + 1) / 1000) * 1000;
      if (next1000 > grandTotal && !above.includes(next1000)) above.push(next1000);
    }
    return above.slice(0, 3);
  }, [grandTotal]);

  const resetCurrentBill = () => {
    setCart([]);
    setQuantityDrafts({});
    setValueModeId(null);
    setCustomerName("");
    setCustomerPhone("");
    setOverallDiscount(0);
    setPromoInput("");
    setAppliedPromo(null);
    setPromoError(null);
    setRedeemLoyaltyEnabled(false);
    setRedeemLoyaltyInput("");
    setPaidNowAmount("0");
    setCashReceivedInput("");
    setNotes("");
    setShowExtraOptions(false);
  };

  const handleHoldCurrentBill = () => {
    if (cart.length === 0) return;
    const snapshot: HeldBill = {
      id: `hold-${Date.now()}`,
      heldAt: new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }),
      cart,
      customerName,
      customerPhone,
      paymentMethod,
      overallDiscount,
      notes,
    };
    setHeldBills((prev) => [snapshot, ...prev].slice(0, 6));
    resetCurrentBill();
    setScannedToast(isKn ? "ಬಿಲ್ ತಡೆಹಿಡಿಯಲಾಗಿದೆ" : "Bill parked — ready for next customer");
    setTimeout(() => setScannedToast(null), 2500);
  };

  const handleResumeHeldBill = (billId: string) => {
    const target = heldBills.find((b) => b.id === billId);
    if (!target) return;
    const remaining = heldBills.filter((b) => b.id !== billId);
    // If there is an active cart, park it automatically so nothing is lost
    if (cart.length > 0) {
      remaining.unshift({
        id: `hold-${Date.now()}`,
        heldAt: new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }),
        cart,
        customerName,
        customerPhone,
        paymentMethod,
        overallDiscount,
        notes,
      });
    }
    setHeldBills(remaining.slice(0, 6));
    setCart(target.cart);
    setCustomerName(target.customerName);
    setCustomerPhone(target.customerPhone);
    setPaymentMethod(target.paymentMethod);
    setOverallDiscount(target.overallDiscount);
    setNotes(target.notes);
    setCashReceivedInput("");
    setPaidNowAmount("0");
    setShowHeldMenu(false);
    setScannedToast(isKn ? "ತಡೆಹಿಡಿದ ಬಿಲ್ ಮರುಸ್ಥಾಪಿಸಲಾಗಿದೆ" : "Held bill restored");
    setTimeout(() => setScannedToast(null), 2200);
  };

  const handleDiscardHeldBill = (billId: string) => {
    setHeldBills((prev) => prev.filter((b) => b.id !== billId));
  };

  const handleApplyPromo = async (codeOverride?: string) => {
    const raw = (codeOverride ?? promoInput).trim().toUpperCase();
    if (!raw) {
      setPromoError("Enter a promo code first.");
      return;
    }
    setApplyingPromo(true);
    setPromoError(null);
    try {
      const res = await api.validatePromo(raw, netAfterLineDiscounts);
      setAppliedPromo(res);
      setPromoInput(res.code);
    } catch (err: unknown) {
      setAppliedPromo(null);
      setPromoError(getErrorMessage(err, "Invalid promo code"));
    } finally {
      setApplyingPromo(false);
    }
  };

  const targetPhone = receiptPhoneInput.trim() || completedInvoice?.customer_phone;
  const whatsappBillUrl = completedInvoice && targetPhone
    ? buildWhatsAppUrl(
        targetPhone,
        buildInvoiceWhatsAppMessage(
          completedInvoice,
          business?.name || "SmartStock Retail",
          business?.phone,
          language === "kn"
        )
      )
    : null;

  const handleCheckout = async () => {
    if (cart.length === 0) return;
    setIsSubmitting(true);
    setErrorMessage(null);

    if (paymentMethod === "CREDIT" && !customerName.trim() && !customerPhone.trim()) {
      setErrorMessage("Please enter customer name or mobile number for Khata credit billing.");
      setIsSubmitting(false);
      return;
    }

    const idempotency_key = "pos-inv-" + Date.now() + "-" + Math.random().toString(36).substring(2, 8);
    const extraNote = paymentMethod === "CREDIT" && parsedPaidNow > 0
      ? `Upfront Paid: ₹${parsedPaidNow.toFixed(2)} (${upfrontTender}), Khata Due: ₹${creditDue.toFixed(2)}`
      : "";
    const combinedNotes = [notes.trim(), extraNote].filter(Boolean).join(" • ") || undefined;

    const invoiceData = {
      customer_id: matchedCustomer?.id,
      customer_name: customerName.trim() || undefined,
      customer_phone: customerPhone.trim() || undefined,
      payment_method: paymentMethod,
      discount_amount: overallDiscount,
      promo_code: appliedPromo?.code || undefined,
      redeem_loyalty_points: loyaltyDiscount > 0 ? loyaltyDiscount : 0,
      paid_amount: paymentMethod === "CREDIT" ? parsedPaidNow : grandTotal,
      notes: combinedNotes,
      idempotency_key,
      items: cart.map((item) => ({
        product_id: item.product.id,
        quantity: item.quantity,
        unit_price: item.unit_price,
        discount_amount: item.discount_amount,
      })),
    };

    const queueOfflineBill = async () => {
      const clientUuid = await enqueueAction("CREATE_INVOICE", invoiceData);

      // Optimistically deduct stock locally so offline counter cannot oversell
      const qtyByProductId = new Map<number, number>();
      cart.forEach((item) => {
        qtyByProductId.set(item.product.id, (qtyByProductId.get(item.product.id) || 0) + item.quantity);
      });
      setProducts((prev) => {
        const updated = prev.map((p) => {
          const sold = qtyByProductId.get(p.id);
          return sold ? { ...p, current_stock: Math.max(0, Math.round((p.current_stock - sold) * 1000) / 1000) } : p;
        });
        if (posProductsCacheKey) {
          try {
            localStorage.setItem(posProductsCacheKey, JSON.stringify(updated));
          } catch {
            // Ignore quota errors
          }
        }
        return updated;
      });

      // Build printable offline receipt so cashier can still print/share immediately
      const offlineInvoice: Invoice = {
        id: -Date.now(),
        business_id: bizId || business?.id || 0,
        invoice_number: `OFFLINE-${clientUuid.slice(-6).toUpperCase()}`,
        customer_id: matchedCustomer?.id,
        customer_name: customerName.trim() || "Walk-in Customer",
        customer_phone: customerPhone.trim() || undefined,
        subtotal,
        discount_amount: overallDiscount + promoDiscount + loyaltyDiscount,
        tax_amount: totalTax,
        cgst_amount: totalTax / 2,
        sgst_amount: totalTax / 2,
        igst_amount: 0,
        total_amount: grandTotal,
        total_cost: cart.reduce((sum, item) => sum + (item.product.purchase_cost || 0) * item.quantity, 0),
        paid_amount: paymentMethod === "CREDIT" ? parsedPaidNow : grandTotal,
        credit_amount: paymentMethod === "CREDIT" ? creditDue : 0,
        promo_code: appliedPromo?.code || undefined,
        promo_discount_amount: promoDiscount,
        loyalty_points_redeemed: loyaltyDiscount,
        loyalty_discount_amount: loyaltyDiscount,
        payment_method: paymentMethod,
        payment_status: paymentMethod === "CREDIT" ? (parsedPaidNow > 0 ? "PARTIAL" : "UNPAID") : "PAID",
        status: "COMPLETED",
        notes: [combinedNotes, "Queued offline — pending cloud sync"].filter(Boolean).join(" • "),
        created_at: new Date().toISOString(),
        items: cart.map((item) => {
          const lineNet = Math.max(0, item.unit_price * item.quantity - item.discount_amount);
          const rate = showTax ? item.product.tax_rate_percent || 0 : 0;
          const lineTax = (lineNet * rate) / 100;
          return {
            product_id: item.product.id,
            product_name: item.product.name,
            unit: item.product.unit,
            quantity: item.quantity,
            unit_price: item.unit_price,
            unit_cost: item.product.purchase_cost || 0,
            discount_amount: item.discount_amount,
            tax_rate_percent: rate,
            tax_amount: Math.round(lineTax * 100) / 100,
            total_amount: Math.round((lineNet + lineTax) * 100) / 100,
          };
        }),
      };

      setCompletedInvoice(offlineInvoice);
      setReceiptPhoneInput(customerPhone.trim());
      resetCurrentBill();
      setScannedToast("Offline mode: bill saved locally & receipt ready. Will auto-sync when online.");
      setTimeout(() => setScannedToast(null), 4500);
    };

    try {
      if (!isOnline || !navigator.onLine) {
        await queueOfflineBill();
        return;
      }

      const result = await api.createInvoice(invoiceData);
      setCompletedInvoice(result);
      setReceiptPhoneInput(result.customer_phone || customerPhone || "");
      if (result.payment_method === "CREDIT") {
        if (parsedPaidNow > 0) {
          announcePayment(parsedPaidNow, upfrontTender);
        }
      } else if (result.payment_method === "CASH" || result.payment_method === "UPI") {
        announcePayment(result.total_amount, result.payment_method);
      }
      resetCurrentBill();
      loadProducts(); // refresh on-hand stock
      loadCashShift(); // refresh cash register live balance
      loadCustomersAndPromos(); // refresh loyalty balances & promo usage counts
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : "";
      if (msg.includes("Network unavailable") || !navigator.onLine) {
        try {
          await queueOfflineBill();
          return;
        } catch (queueErr: unknown) {
          setErrorMessage(getErrorMessage(queueErr, "Failed to queue offline invoice."));
          return;
        }
      }
      setErrorMessage(getErrorMessage(err, "Checkout failed. Please verify stock availability."));
    } finally {
      setIsSubmitting(false);
    }
  };

  // Keep latest checkout handler wired to F9 / Ctrl+Enter shortcut
  checkoutRef.current = () => {
    if (
      cart.length > 0 &&
      !isSubmitting &&
      businessLoaded &&
      !completedInvoice &&
      !showDrawerModal &&
      !showOwnerUpiModal &&
      !showCameraScanner
    ) {
      handleCheckout();
    }
  };

  const getQuickWeights = (unit: string) => {
    const normalized = unit.toLowerCase();
    const isKg = normalized === "kg" || normalized === "kilogram" || normalized === "kilograms";
    const isLiter = ["l", "liter", "litre", "liters", "litres"].includes(normalized);
    if (isKg) return [["50g", 0.05], ["100g", 0.1], ["250g", 0.25], ["500g", 0.5], ["1 kg", 1], ["2 kg", 2], ["5 kg", 5]] as [string, number][];
    if (isLiter) return [["50 ml", 0.05], ["100 ml", 0.1], ["250 ml", 0.25], ["500 ml", 0.5], ["1 L", 1], ["2 L", 2], ["5 L", 5]] as [string, number][];
    return [];
  };

  const formatCartQty = (q: number) =>
    Number.isInteger(q) ? String(q) : q.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");

  const inStockCount = products.filter((p) => p.current_stock > 0).length;
  const lowStockCount = products.filter((p) => p.current_stock <= p.reorder_threshold).length;
  const catalogProducts = products.filter((p) => {
    if (catalogFilter === "IN_STOCK") return p.current_stock > 0;
    if (catalogFilter === "LOW_STOCK") return p.current_stock <= p.reorder_threshold;
    return true;
  });

  return (
    <div className="max-w-7xl mx-auto">
      {/* POS Billing Terminal */}
      <div className="rounded-2xl bg-[#0D121D]/90 border border-white/[0.08] shadow-sm relative overflow-hidden backdrop-blur-xl flex flex-col lg:h-[calc(100vh-9.5rem)] min-h-[540px]">
        {/* Terminal Top Architecture Bar */}
        <div className="relative z-10 flex flex-wrap items-center justify-between gap-3 px-5 sm:px-6 py-3 border-b border-white/[0.08] shrink-0">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-white/[0.04] border border-white/10 text-[#6EE7B7] flex items-center justify-center shrink-0">
              <Barcode className="w-4 h-4 text-[#6EE7B7]" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-xs font-semibold text-[#6EE7B7] tracking-wider uppercase">
                  {t("navPOS")}
                </span>
                <span className="hidden sm:inline-block text-[10px] font-mono px-1.5 py-0.5 rounded-md bg-white/[0.06] border border-white/[0.12] text-[#A1AEBB]">
                  F2 {isKn ? "ಹುಡುಕಿ" : "Search"} · F9 {isKn ? "ಪಾವತಿ" : "Pay"}
                </span>
              </div>
              <div className="text-[11px] text-[#A1AEBB] truncate max-w-[260px] sm:max-w-md">
                {business?.name || (isKn ? "ಬಿಲ್ಲಿಂಗ್ ಕೌಂಟರ್" : "Retail Billing Counter")}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            {scannedToast && (
              <div className="flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#6EE7B7]/12 border border-[#6EE7B7]/35 text-[#6EE7B7] text-xs font-semibold animate-liquid-enter">
                <CheckCircle className="w-3.5 h-3.5 shrink-0" />
                <span>{scannedToast}</span>
              </div>
            )}

            {errorMessage && (
              <div className="flex items-center gap-1.5 px-3 py-1 rounded-full bg-[#FB7185]/12 border border-[#FB7185]/35 text-[#FB7185] text-xs font-medium animate-liquid-enter">
                <AlertCircle className="w-3.5 h-3.5 shrink-0" />
                <span>{errorMessage}</span>
                <button
                  type="button"
                  onClick={() => setErrorMessage(null)}
                  className="ml-1 text-[#FB7185]/70 hover:text-[#FB7185]"
                  aria-label="Dismiss error"
                >
                  <X className="w-3 h-3" />
                </button>
              </div>
            )}

            <button
              type="button"
              onClick={() => {
                loadCashShift();
                setDrawerError(null);
                setShowDrawerModal(true);
              }}
              className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-full border text-xs font-semibold transition-all active:scale-[0.98] ${
                currentShift
                  ? "bg-[#6EE7B7]/12 border-[#5EEAD4]/40 text-[#6EE7B7] hover:bg-[#6EE7B7]/18 shadow-[0_0_14px_rgba(94,234,212,0.16)]"
                  : "bg-white/[0.05] border-white/[0.14] text-[#A1AEBB] hover:text-[#F8FAFC] hover:bg-white/[0.09]"
              }`}
            >
              <Layers className="w-3.5 h-3.5" />
              <span>
                {isKn ? "ಕ್ಯಾಶ್ ಡ್ರಾಯರ್:" : "Cash Drawer:"}{" "}
                {currentShift ? (isKn ? "ತೆರೆದಿದೆ" : "OPEN") : isKn ? "ಮುಚ್ಚಿದೆ" : "CLOSED"}
              </span>
              {currentShift && (
                <span className="text-[11px] font-mono text-[#F8FAFC]/85 pl-1.5 border-l border-white/[0.14] tabular-nums">
                  ₹{currentShift.expected_cash.toLocaleString("en-IN", { maximumFractionDigits: 0 })}
                </span>
              )}
              <span className={`w-2 h-2 rounded-full ${currentShift ? "bg-[#6EE7B7] animate-pulse shadow-[0_0_6px_#5EEAD4]" : "bg-[#A1AEBB]/50"}`} />
            </button>
          </div>
        </div>

        {/* Mobile View Switcher Tabs (<lg) */}
        <div className="lg:hidden flex items-center p-1 mx-3 sm:mx-6 my-2 bg-[#080B10]/80 rounded-xl border border-white/[0.08] shrink-0">
          <button
            type="button"
            onClick={() => setMobilePosTab("catalog")}
            className={`flex-1 py-2 px-3 rounded-lg text-xs font-semibold transition-all flex items-center justify-center gap-2 ${
              mobilePosTab === "catalog"
                ? "bg-white/[0.08] text-[#F8FAFC] border border-white/[0.12]"
                : "text-[#A1AEBB] hover:text-[#F8FAFC]"
            }`}
          >
            <Search className="w-3.5 h-3.5" />
            <span>Catalogue ({catalogProducts.length})</span>
          </button>
          <button
            type="button"
            onClick={() => setMobilePosTab("cart")}
            className={`flex-1 py-2 px-3 rounded-lg text-xs font-semibold transition-all flex items-center justify-center gap-2 relative ${
              mobilePosTab === "cart"
                ? "bg-white/[0.08] text-[#F8FAFC] border border-white/[0.12]"
                : "text-[#A1AEBB] hover:text-[#F8FAFC]"
            }`}
          >
            <ShoppingCart className="w-3.5 h-3.5" />
            <span>Cart ({cart.length}) • ₹{grandTotal.toFixed(0)}</span>
            {cart.length > 0 && (
              <span className="w-2 h-2 rounded-full bg-[#6EE7B7]" />
            )}
          </button>
        </div>

        {/* Main Cardless Split Terminal: Balanced 6/6 Architectural Columns */}
        <div className="relative z-10 grid grid-cols-1 lg:grid-cols-12 flex-1 min-h-0 divide-y lg:divide-y-0 lg:divide-x divide-white/[0.08]">
          <PosCatalogPanel
            mobilePosTab={mobilePosTab}
            setMobilePosTab={setMobilePosTab}
            searchInputRef={searchInputRef}
            searchQuery={searchQuery}
            setSearchQuery={setSearchQuery}
            filteredProducts={filteredProducts}
            products={products}
            catalogProducts={catalogProducts}
            catalogFilter={catalogFilter}
            setCatalogFilter={setCatalogFilter}
            inStockCount={inStockCount}
            lowStockCount={lowStockCount}
            cart={cart}
            grandTotal={grandTotal}
            language={language}
            tData={tData}
            formatMoney={formatMoney}
            formatCartQty={formatCartQty}
            onBarcodeScanSubmit={handleBarcodeScanSubmit}
            onOpenCameraScanner={() => setShowCameraScanner(true)}
            onAddToCart={addToCart}
          />

          {/* RIGHT PANE: Executive Order Cart & Settlement */}
          <div className={`lg:col-span-6 flex flex-col min-h-0 bg-[#080B10]/25 ${mobilePosTab === "cart" ? "flex" : "hidden lg:flex"}`}>
            {/* Clean Cart Header + 1-Click Hold / Resume */}
            <div className="px-5 py-2.5 border-b border-white/[0.08] flex items-center justify-between gap-2 shrink-0 relative">
              <div className="flex items-center gap-2 min-w-0">
                <button
                  type="button"
                  onClick={() => setMobilePosTab("catalog")}
                  className="lg:hidden text-xs text-[#5EEAD4] font-bold hover:underline flex items-center gap-1 shrink-0 mr-1"
                >
                  ← {isKn ? "ಪಟ್ಟಿ" : "Items"}
                </button>
                <span className="text-[11px] font-semibold uppercase tracking-[0.12em] text-[#A1AEBB] shrink-0">
                  {t("cart")}
                </span>
                <span className="text-white/20">•</span>
                <span className="text-xs font-semibold text-[#F8FAFC] tabular-nums truncate">
                  {cart.length === 0
                    ? isKn
                      ? "ಖಾಲಿ ಬಿಲ್"
                      : "Empty bill"
                    : isKn
                    ? `${cart.length} ವಸ್ತು (${formatCartQty(cart.reduce((s, i) => s + i.quantity, 0))})`
                    : `${cart.length} ${cart.length === 1 ? "item" : "items"} (${formatCartQty(
                        cart.reduce((s, i) => s + i.quantity, 0)
                      )} qty)`}
                </span>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                {/* Held Bills Pill + Popover */}
                {heldBills.length > 0 && (
                  <div className="relative">
                    <button
                      type="button"
                      onClick={() => setShowHeldMenu((v) => !v)}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-bold bg-[#FBBF24]/15 text-[#FBBF24] border border-[#FBBF24]/35 hover:bg-[#FBBF24]/25 transition-colors"
                    >
                      <PlayCircle className="w-3 h-3" />
                      <span>
                        {isKn ? "ತಡೆಹಿಡಿದ ಬಿಲ್" : "Held"} ({heldBills.length})
                      </span>
                    </button>

                    {showHeldMenu && (
                      <div className="absolute right-0 mt-1.5 w-72 rounded-2xl bg-[#111722] border border-white/[0.14] shadow-[0_18px_45px_rgba(0,0,0,0.85)] z-30 overflow-hidden">
                        <div className="px-3.5 py-2 border-b border-white/[0.08] flex items-center justify-between">
                          <span className="text-[11px] font-bold text-[#F8FAFC]">
                            {isKn ? "ತಡೆಹಿಡಿದ ಬಿಲ್‌ಗಳು" : "Held Bills"}
                          </span>
                          <button
                            type="button"
                            onClick={() => setShowHeldMenu(false)}
                            className="text-[#A1AEBB] hover:text-[#F8FAFC]"
                          >
                            <X className="w-3.5 h-3.5" />
                          </button>
                        </div>
                        <div className="divide-y divide-white/[0.06] max-h-60 overflow-y-auto">
                          {heldBills.map((hb) => {
                            const hbTotal = hb.cart.reduce(
                              (sum, item) => sum + Math.max(0, item.quantity * item.unit_price - item.discount_amount),
                              0
                            );
                            return (
                              <div key={hb.id} className="px-3.5 py-2.5 flex items-center justify-between gap-2 hover:bg-white/[0.03]">
                                <div className="min-w-0">
                                  <div className="text-xs font-semibold text-[#F8FAFC] truncate">
                                    {hb.customerName || (isKn ? "ವಾಕ್-ಇನ್ ಗ್ರಾಹಕ" : "Walk-in Customer")}
                                  </div>
                                  <div className="text-[10px] text-[#A1AEBB] tabular-nums">
                                    {hb.cart.length} {isKn ? "ವಸ್ತು" : "items"} · ₹{hbTotal.toFixed(0)} · {hb.heldAt}
                                  </div>
                                </div>
                                <div className="flex items-center gap-1 shrink-0">
                                  <button
                                    type="button"
                                    onClick={() => handleResumeHeldBill(hb.id)}
                                    className="px-2 py-1 rounded-md text-[10px] font-bold bg-[#5EEAD4]/18 text-[#6EE7B7] border border-[#5EEAD4]/35 hover:bg-[#5EEAD4]/28 transition-colors"
                                  >
                                    {isKn ? "ಮರುಸ್ಥಾಪಿಸಿ" : "Resume"}
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => handleDiscardHeldBill(hb.id)}
                                    className="p-1 text-[#A1AEBB] hover:text-[#FB7185] transition-colors"
                                    aria-label="Discard held bill"
                                  >
                                    <Trash2 className="w-3 h-3" />
                                  </button>
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}
                  </div>
                )}

                {cart.length > 0 && (
                  <>
                    <button
                      type="button"
                      onClick={handleHoldCurrentBill}
                      className="text-[11px] font-semibold text-[#A1AEBB] hover:text-[#FBBF24] flex items-center gap-1 px-2 py-1 rounded-lg hover:bg-white/[0.05] transition-colors"
                      title={isKn ? "ಈ ಬಿಲ್ ತಡೆಹಿಡಿದು ಮುಂದಿನ ಗ್ರಾಹಕರಿಗೆ ಬಿಲ್ ಮಾಡಿ" : "Park this bill and serve next customer"}
                    >
                      <PauseCircle className="w-3.5 h-3.5" />
                      <span>{isKn ? "ತಡೆಹಿಡಿ" : "Hold"}</span>
                    </button>
                    <button
                      type="button"
                      onClick={resetCurrentBill}
                      className="text-[11px] font-medium text-[#A1AEBB] hover:text-[#FB7185] flex items-center gap-1 pl-2 border-l border-white/[0.1] transition-colors"
                    >
                      <Trash2 className="w-3 h-3" />
                      <span>{isKn ? "ತೆರವು" : "Clear"}</span>
                    </button>
                  </>
                )}
              </div>
            </div>

            {/* Cart Line Items Ledger */}
            <div className="flex-1 overflow-y-auto divide-y divide-white/[0.06] min-h-[120px]">
              {cart.length === 0 ? (
                <div className="h-full flex flex-col items-center justify-center text-center p-6 text-[#A1AEBB] space-y-2.5">
                  <div className="w-10 h-10 rounded-full bg-white/[0.04] border border-white/[0.08] flex items-center justify-center text-[#5EEAD4]/60 shadow-[0_0_20px_rgba(94,234,212,0.08)]">
                    <Barcode className="w-4 h-4" />
                  </div>
                  <div className="space-y-1">
                    <div className="text-xs font-semibold text-[#F8FAFC]/90">
                      {isKn ? "ಮುಂದಿನ ಬಿಲ್‌ಗೆ ಸಿದ್ಧ" : "Ready for Next Sale"}
                    </div>
                    <div className="text-[11px] text-[#A1AEBB]/75 max-w-[260px] leading-relaxed">
                      {t("cartEmpty")}
                    </div>
                  </div>
                </div>
              ) : (
                cart.map((item, idx) => {
                  const presets = getQuickWeights(item.product.unit);
                  const lineAmount = Math.max(0, item.quantity * item.unit_price - item.discount_amount);
                  const isValueEditing = valueModeId === item.product.id;

                  return (
                    <div
                      key={item.product.id}
                      className="px-5 py-2.5 border-l-2 border-l-transparent hover:border-l-[#5EEAD4]/75 hover:bg-white/[0.025] transition-all group"
                    >
                      {/* Row 1: Line Index + Full Product Title + Tabular Line Total + Remove */}
                      <div className="flex items-start justify-between gap-3">
                        <div className="flex items-baseline gap-2.5 min-w-0 flex-1">
                          <span className="w-4 text-[10px] font-mono text-[#A1AEBB]/45 tabular-nums shrink-0">
                            {String(idx + 1).padStart(2, "0")}
                          </span>
                          <div className="text-[13px] font-semibold text-[#F8FAFC] leading-snug">
                            <KannadaText text={item.product.name} />
                          </div>
                        </div>

                        <div className="flex items-center gap-2 shrink-0">
                          <span className="text-[13px] font-bold text-[#F8FAFC] tabular-nums">
                            {formatMoney(lineAmount)}
                          </span>
                          <button
                            type="button"
                            onClick={() => removeFromCart(item.product.id)}
                            className="p-0.5 text-[#A1AEBB]/45 hover:text-[#FB7185] transition-colors"
                            aria-label="Remove item from cart"
                            title="Remove line item"
                          >
                            <X className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </div>

                      {/* Row 2: Unit Price / Tax Metadata + Value Toggle + Precision Stepper */}
                      <div className="mt-1.5 pl-[26px] flex items-center justify-between gap-2">
                        <div className="text-[11px] text-[#A1AEBB] tabular-nums flex flex-wrap items-center gap-1.5">
                          <span>
                            {formatMoney(item.unit_price)} / <KannadaText text={item.product.unit} />
                          </span>
                          {showTax && (
                            <span className="text-[10px] text-[#A1AEBB]/65 px-1.5 py-px rounded bg-white/[0.04]">
                              GST {item.product.tax_rate_percent}%
                            </span>
                          )}
                          {item.requested_value !== undefined && (
                            <span className="px-1.5 py-px rounded bg-[#6EE7B7]/14 text-[#6EE7B7] font-medium text-[10px]">
                              {t("valueSaleLabel").replace("{amount}", formatMoney(item.requested_value))}
                            </span>
                          )}
                          {presets.length === 0 && (
                            <button
                              type="button"
                              onClick={() => {
                                setValueModeId(isValueEditing ? null : item.product.id);
                                setValueAmount(item.requested_value?.toString() || "");
                              }}
                              className={`px-1.5 py-px text-[10px] font-medium rounded border transition-colors ${
                                isValueEditing
                                  ? "bg-[#7DD3FC]/15 border-[#7DD3FC]/40 text-[#7DD3FC]"
                                  : "bg-white/[0.03] border-white/[0.1] text-[#A1AEBB] hover:text-[#6EE7B7] hover:border-[#5EEAD4]/40"
                              }`}
                            >
                              {t("sellByValue")}
                            </button>
                          )}
                        </div>

                        {/* Precision Quantity Stepper Capsule */}
                        <div className="inline-flex items-center h-6 rounded-lg bg-[#080B10]/85 border border-white/[0.12] focus-within:border-[#5EEAD4] focus-within:ring-1 focus-within:ring-[#5EEAD4]/25 transition-all overflow-hidden shrink-0">
                          <button
                            type="button"
                            onClick={() => updateQuantity(item.product.id, -1)}
                            className="w-6 h-full flex items-center justify-center text-[#A1AEBB] hover:text-[#F8FAFC] hover:bg-white/[0.08] transition-colors"
                            aria-label="Decrease quantity"
                          >
                            <Minus className="w-3 h-3" />
                          </button>
                          <input
                            type="number"
                            min="0.001"
                            step="0.001"
                            value={quantityDrafts[item.product.id] ?? formatCartQty(item.quantity)}
                            onChange={(e) =>
                              setQuantityDrafts((prev) => ({ ...prev, [item.product.id]: e.target.value }))
                            }
                            onBlur={(e) => {
                              const value = Number(e.target.value);
                              if (value > 0) setExactQuantity(item.product.id, value);
                              setQuantityDrafts((prev) => {
                                if (!(item.product.id in prev)) return prev;
                                const next = { ...prev };
                                delete next[item.product.id];
                                return next;
                              });
                            }}
                            className="w-11 h-full text-center font-bold text-xs text-[#F8FAFC] bg-transparent focus:outline-none tabular-nums [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                            aria-label={`${item.product.name} quantity`}
                          />
                          <button
                            type="button"
                            onClick={() => updateQuantity(item.product.id, 1)}
                            className="w-6 h-full flex items-center justify-center text-[#A1AEBB] hover:text-[#F8FAFC] hover:bg-white/[0.08] transition-colors"
                            aria-label="Increase quantity"
                          >
                            <Plus className="w-3 h-3" />
                          </button>
                        </div>
                      </div>

                      {/* Weight Quick-Select Strip & Sell-by-Value Trigger (for Loose Weight/Volume Items) */}
                      {presets.length > 0 && (
                        <div
                          className="pl-[26px] mt-2 flex flex-wrap items-center gap-1"
                          aria-label={t("quantityPresets")}
                        >
                          {presets.map(([label, qty]) => {
                            const isSelectedPreset = Math.abs(item.quantity - qty) < 0.0005;
                            return (
                              <button
                                key={label}
                                type="button"
                                onClick={() => {
                                  setExactQuantity(item.product.id, qty);
                                  setQuantityDrafts((prev) => {
                                    if (!(item.product.id in prev)) return prev;
                                    const next = { ...prev };
                                    delete next[item.product.id];
                                    return next;
                                  });
                                }}
                                className={`px-2 py-0.5 text-[10px] font-medium rounded-md border transition-all tabular-nums ${
                                  isSelectedPreset
                                    ? "bg-[#5EEAD4]/16 text-[#6EE7B7] border-[#5EEAD4]/40"
                                    : "border-white/[0.08] bg-white/[0.03] text-[#A1AEBB] hover:text-[#F8FAFC] hover:border-white/[0.2]"
                                }`}
                              >
                                {label}
                              </button>
                            );
                          })}
                          <button
                            type="button"
                            onClick={() => {
                              setValueModeId(isValueEditing ? null : item.product.id);
                              setValueAmount(item.requested_value?.toString() || "");
                            }}
                            className={`ml-auto px-2 py-0.5 text-[10px] font-semibold rounded-md border transition-colors ${
                              isValueEditing
                                ? "bg-[#7DD3FC]/18 text-[#7DD3FC] border-[#7DD3FC]/40"
                                : "border-white/[0.1] bg-white/[0.03] text-[#A1AEBB] hover:text-[#6EE7B7] hover:border-[#5EEAD4]/40"
                            }`}
                          >
                            {t("sellByValue")}
                          </button>
                        </div>
                      )}

                      {/* Inline Sell-by-Value Calculator Input */}
                      {isValueEditing && (
                        <div className="pl-[26px] mt-2 flex items-center gap-1.5">
                          <div className="relative">
                            <span className="absolute left-2.5 top-1/2 -translate-y-1/2 text-[10px] font-bold text-[#A1AEBB]">
                              ₹
                            </span>
                            <input
                              type="number"
                              min="0.01"
                              step="0.01"
                              autoFocus
                              value={valueAmount}
                              onChange={(e) => setValueAmount(e.target.value)}
                              onKeyDown={(e) => {
                                if (e.key === "Enter") {
                                  e.preventDefault();
                                  applyValueAmount(item);
                                } else if (e.key === "Escape") {
                                  setValueModeId(null);
                                }
                              }}
                              placeholder={t("valueAmount")}
                              aria-label={t("valueAmount")}
                              className="w-36 pl-6 pr-2.5 py-1 text-[11px] font-semibold rounded-lg bg-[#080B10]/90 border border-[#5EEAD4]/40 text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:border-[#5EEAD4] focus:outline-none tabular-nums [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                            />
                          </div>
                          <button
                            type="button"
                            onClick={() => applyValueAmount(item)}
                            className="px-2.5 py-1 text-[10px] font-bold rounded-lg bg-[#5EEAD4] text-[#080B10] hover:bg-[#6EE7B7] transition-colors"
                          >
                            {t("applyValue")}
                          </button>
                          <button
                            type="button"
                            onClick={() => setValueModeId(null)}
                            className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-md"
                            aria-label="Cancel value mode"
                          >
                            <X className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      )}
                    </div>
                  );
                })
              )}
            </div>

            {/* Clean Settlement Footer (Always Pinned Bottom CTA + Totals) */}
            <div className="border-t border-white/[0.08] bg-[#080B10]/35 shrink-0">
              {/* Customer Strip with Instant Autocomplete Picker */}
              <div className="relative">
                {customerPickerOpen && customerSuggestions.length > 0 && (
                  <div className="absolute bottom-full left-3 right-3 mb-1 rounded-xl bg-[#111722] border border-[#5EEAD4]/35 shadow-[0_-14px_35px_rgba(0,0,0,0.85)] z-30 overflow-hidden">
                    <div className="px-3 py-1.5 border-b border-white/[0.08] flex items-center justify-between text-[10px] text-[#A1AEBB]">
                      <span>{isKn ? "ಗ್ರಾಹಕರನ್ನು ಆಯ್ಕೆಮಾಡಿ" : "Select Customer"}</span>
                      <button
                        type="button"
                        onMouseDown={(e) => e.preventDefault()}
                        onClick={() => setCustomerPickerOpen(false)}
                        className="hover:text-[#F8FAFC]"
                      >
                        <X className="w-3 h-3" />
                      </button>
                    </div>
                    <div className="divide-y divide-white/[0.06] max-h-44 overflow-y-auto">
                      {customerSuggestions.map((c) => (
                        <button
                          key={c.id}
                          type="button"
                          onMouseDown={(e) => e.preventDefault()}
                          onClick={() => {
                            setCustomerName(c.name);
                            setCustomerPhone(c.phone || "");
                            setCustomerPickerOpen(false);
                          }}
                          className="w-full px-3 py-2 text-left text-xs flex items-center justify-between gap-2 hover:bg-[#5EEAD4]/[0.08] transition-colors"
                        >
                          <div className="min-w-0">
                            <div className="font-semibold text-[#F8FAFC] truncate">{c.name}</div>
                            <div className="text-[10px] text-[#A1AEBB] tabular-nums">{c.phone || "—"}</div>
                          </div>
                          <div className="flex items-center gap-1.5 shrink-0">
                            {(c.outstanding_balance || 0) > 0 && (
                              <span className="px-1.5 py-0.5 rounded bg-[#FBBF24]/15 text-[#FBBF24] text-[10px] font-bold tabular-nums">
                                {isKn ? "ಬಾಕಿ" : "Due"} ₹{c.outstanding_balance.toFixed(0)}
                              </span>
                            )}
                            {(c.loyalty_points ?? 0) > 0 && (
                              <span className="px-1.5 py-0.5 rounded bg-[#A78BFA]/15 text-[#C4B5FD] text-[10px] font-semibold tabular-nums">
                                {(c.loyalty_points ?? 0).toFixed(0)} pts
                              </span>
                            )}
                          </div>
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                <div className="grid grid-cols-2 divide-x divide-white/[0.08] border-b border-white/[0.08]">
                  <div className="relative flex items-center px-5 focus-within:bg-[#5EEAD4]/[0.04] transition-colors">
                    <User className="w-3.5 h-3.5 text-[#A1AEBB]/65 shrink-0 mr-2.5" />
                    <input
                      type="text"
                      placeholder={isKn ? "ಗ್ರಾಹಕರ ಹೆಸರು" : "Customer Name"}
                      value={customerName}
                      onFocus={() => setCustomerPickerOpen(true)}
                      onBlur={() => setTimeout(() => setCustomerPickerOpen(false), 150)}
                      onChange={(e) => {
                        setCustomerName(e.target.value);
                        setCustomerPickerOpen(true);
                      }}
                      className="w-full py-2.5 text-xs bg-transparent text-[#F8FAFC] placeholder-[#A1AEBB]/55 focus:outline-none"
                    />
                  </div>
                  <div className="relative flex items-center px-5 focus-within:bg-[#5EEAD4]/[0.04] transition-colors">
                    <Phone className="w-3.5 h-3.5 text-[#A1AEBB]/65 shrink-0 mr-2.5" />
                    <input
                      type="text"
                      placeholder={isKn ? "ಮೊಬೈಲ್ ಸಂಖ್ಯೆ" : "Mobile Number"}
                      value={customerPhone}
                      onFocus={() => setCustomerPickerOpen(true)}
                      onBlur={() => setTimeout(() => setCustomerPickerOpen(false), 150)}
                      onChange={(e) => {
                        setCustomerPhone(e.target.value);
                        setCustomerPickerOpen(true);
                      }}
                      className="w-full py-2.5 text-xs bg-transparent text-[#F8FAFC] placeholder-[#A1AEBB]/55 focus:outline-none tabular-nums"
                    />
                  </div>
                </div>
              </div>

              {/* Payment Mode Selector */}
              <div className="px-5 py-2 border-b border-white/[0.08]">
                <div className="grid grid-cols-4 gap-1 p-0.5 rounded-xl bg-white/[0.04] border border-white/[0.08]">
                  {(["CASH", "UPI", "CARD", "CREDIT"] as PaymentMethod[]).map((mode) => {
                    const isActive = paymentMethod === mode;
                    const isKhata = mode === "CREDIT";
                    return (
                      <button
                        key={mode}
                        type="button"
                        onClick={() => {
                          setPaymentMethod(mode);
                          if (mode !== "CREDIT") setPaidNowAmount("0");
                          if (mode !== "CASH") setCashReceivedInput("");
                        }}
                        className={`py-1.5 text-[11px] font-bold rounded-lg transition-all flex items-center justify-center gap-1 ${
                          isActive
                            ? isKhata
                              ? "bg-[#FBBF24]/18 text-[#FBBF24] border border-[#FBBF24]/45 shadow-[0_0_10px_rgba(251,191,36,0.16)]"
                              : "bg-[#5EEAD4]/16 text-[#6EE7B7] border border-[#5EEAD4]/40 shadow-[0_0_10px_rgba(94,234,212,0.16)]"
                            : "text-[#A1AEBB] hover:text-[#F8FAFC] border border-transparent"
                        }`}
                      >
                        {mode === "CARD" && <CreditCard className="w-3 h-3 opacity-80 hidden sm:inline" />}
                        <span>
                          {isKn
                            ? tData(mode)
                            : mode === "UPI"
                            ? "UPI QR"
                            : mode === "CREDIT"
                            ? "KHATA"
                            : mode}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Contextual Strip 0: Cash Tender & Change Calculator */}
              {paymentMethod === "CASH" && grandTotal > 0 && (
                <div className="px-5 py-2 border-b border-white/[0.08] bg-[#6EE7B7]/[0.03] flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <Banknote className="w-3.5 h-3.5 text-[#6EE7B7] shrink-0" />
                    <div className="relative w-24">
                      <span className="absolute left-2 top-1/2 -translate-y-1/2 text-[10px] font-bold text-[#A1AEBB]">₹</span>
                      <input
                        type="number"
                        min="0"
                        step="any"
                        value={cashReceivedInput}
                        onChange={(e) => setCashReceivedInput(e.target.value)}
                        placeholder={isKn ? "ನಗದು" : "Cash given"}
                        aria-label={isKn ? "ಕೊಟ್ಟ ನಗದು" : "Cash received"}
                        className="w-full pl-5 pr-2 py-1 text-[11px] font-bold rounded-lg bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4] tabular-nums [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                      />
                    </div>
                    <button
                      type="button"
                      onClick={() => setCashReceivedInput(grandTotal.toFixed(0))}
                      className="px-2 py-1 text-[10px] font-semibold rounded-md bg-white/[0.05] border border-white/[0.12] text-[#A1AEBB] hover:text-[#F8FAFC] transition-colors"
                    >
                      {isKn ? "ಸರಿಯಾಗಿ" : "Exact"}
                    </button>
                    {cashQuickNotes.map((note) => (
                      <button
                        key={note}
                        type="button"
                        onClick={() => setCashReceivedInput(String(note))}
                        className={`px-2 py-1 text-[10px] font-semibold rounded-md border tabular-nums transition-colors ${
                          parsedCashReceived === note
                            ? "bg-[#5EEAD4]/18 text-[#6EE7B7] border-[#5EEAD4]/40"
                            : "bg-white/[0.04] border-white/[0.12] text-[#A1AEBB] hover:text-[#F8FAFC]"
                        }`}
                      >
                        ₹{note}
                      </button>
                    ))}
                  </div>

                  {parsedCashReceived > 0 && (
                    <span
                      className={`text-xs font-extrabold tabular-nums px-2.5 py-0.5 rounded-lg border ${
                        cashChangeDue >= 0
                          ? "bg-[#6EE7B7]/14 text-[#6EE7B7] border-[#6EE7B7]/35"
                          : "bg-[#FBBF24]/14 text-[#FBBF24] border-[#FBBF24]/35"
                      }`}
                    >
                      {cashChangeDue >= 0
                        ? `${isKn ? "ವಾಪಸ್" : "Return"} ₹${cashChangeDue.toFixed(cashChangeDue % 1 === 0 ? 0 : 2)}`
                        : `${isKn ? "ಕಡಿಮೆ" : "Short"} ₹${Math.abs(cashChangeDue).toFixed(2)}`}
                    </span>
                  )}
                </div>
              )}

              {/* Contextual Strip 1: Owner UPI Fast-Pay QR (Horizontal Cardless Band) */}
              {paymentMethod === "UPI" && grandTotal > 0 && (
                <div className="px-5 py-2.5 border-b border-[#7DD3FC]/20 bg-[#7DD3FC]/[0.05] flex items-center gap-3.5">
                  <div
                    className="p-1 rounded-lg shrink-0 shadow-sm"
                    style={{ backgroundColor: "#FFFFFF" }}
                  >
                    <img
                      src={qrCodeSvgDataUrl(
                        `upi://pay?pa=${encodeURIComponent(activeOwnerUpi)}&pn=${encodeURIComponent(
                          business?.name || "Store Owner"
                        )}&am=${grandTotal.toFixed(2)}&cu=INR&tn=SmartStock-Bill-${Math.floor(Date.now() / 1000)}`
                      )}
                      alt="Owner UPI Payment QR"
                      className="w-[64px] h-[64px] object-contain"
                    />
                  </div>
                  <div className="flex-1 min-w-0 space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] font-semibold text-[#F8FAFC] flex items-center gap-1.5">
                        <QrCode className="w-3.5 h-3.5 text-[#7DD3FC]" />
                        <span>Owner UPI Fast-Pay</span>
                        <span className="text-[9px] bg-[#6EE7B7]/15 text-[#6EE7B7] border border-[#6EE7B7]/30 px-1 py-px rounded font-bold uppercase">
                          NPCI
                        </span>
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          const digits = activeOwnerUpi.split("@")[0].replace(/\D/g, "");
                          setEditOwnerPhone(digits);
                          const handle = `@${activeOwnerUpi.split("@")[1] || "ybl"}`;
                          setEditOwnerHandle(handle);
                          setShowOwnerUpiModal(true);
                        }}
                        className="text-[10px] text-[#7DD3FC] hover:text-[#F8FAFC] px-2 py-0.5 rounded-md bg-white/[0.06] border border-white/[0.12] flex items-center gap-1 transition-colors shrink-0"
                        title="Edit Owner mobile number for this QR"
                      >
                        <Edit2 className="w-2.5 h-2.5" />
                        <span>Edit VPA</span>
                      </button>
                    </div>
                    <div className="flex items-baseline justify-between gap-2">
                      <span className="text-base font-extrabold text-[#7DD3FC] tabular-nums">
                        ₹{grandTotal.toFixed(2)}
                      </span>
                      <span className="text-[10px] font-mono text-[#F8FAFC]/85 truncate">
                        {activeOwnerUpi}
                      </span>
                    </div>
                    <div className="flex items-center justify-between text-[10px] text-[#A1AEBB]">
                      <span>Scan via PhonePe, GPay, Paytm</span>
                      <span className="text-[#6EE7B7] font-medium flex items-center gap-1">
                        <Sparkles className="w-2.5 h-2.5" />
                        <span>Exact ₹ locked</span>
                      </span>
                    </div>
                  </div>
                </div>
              )}

              {/* Contextual Strip 2: Khata Credit Split (Compact Cardless Band) */}
              {paymentMethod === "CREDIT" && (
                <div className="px-5 py-2.5 border-b border-[#FBBF24]/25 bg-[#FBBF24]/[0.05] space-y-2">
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="font-semibold text-[#FBBF24]">
                      Khata Credit Split
                    </span>
                    <span className="text-[#A1AEBB] tabular-nums">
                      Added to Ledger: <strong className="text-[#FBBF24]">₹{creditDue.toFixed(2)}</strong>
                    </span>
                  </div>

                  <div className="flex items-center gap-2">
                    <div className="relative flex-1 min-w-0">
                      <span className="absolute left-2.5 top-1/2 -translate-y-1/2 font-bold text-[#A1AEBB] text-xs">₹</span>
                      <input
                        type="number"
                        min="0"
                        max={grandTotal}
                        step="any"
                        value={paidNowAmount}
                        onChange={(e) => setPaidNowAmount(e.target.value)}
                        placeholder="Upfront 0.00"
                        className="w-full pl-6 pr-2.5 py-1 text-xs font-bold rounded-lg bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] focus:outline-none focus:border-[#FBBF24] tabular-nums [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                      />
                    </div>

                    <div className="flex items-center gap-1 shrink-0">
                      <button
                        type="button"
                        onClick={() => setPaidNowAmount("0")}
                        className={`px-2 py-1 text-[10px] rounded-md border transition-colors ${
                          parsedPaidNow === 0
                            ? "bg-[#FBBF24] text-[#080B10] font-bold border-[#FBBF24]"
                            : "bg-white/[0.05] text-[#A1AEBB] border-white/[0.12] hover:text-[#F8FAFC]"
                        }`}
                      >
                        ₹0
                      </button>
                      <button
                        type="button"
                        onClick={() => setPaidNowAmount((grandTotal * 0.5).toFixed(2))}
                        className="px-2 py-1 text-[10px] rounded-md border bg-white/[0.05] text-[#A1AEBB] border-white/[0.12] hover:text-[#F8FAFC] transition-colors"
                      >
                        50%
                      </button>
                      <button
                        type="button"
                        onClick={() => setPaidNowAmount(grandTotal.toFixed(2))}
                        className="px-2 py-1 text-[10px] rounded-md border bg-white/[0.05] text-[#A1AEBB] border-white/[0.12] hover:text-[#F8FAFC] transition-colors"
                      >
                        Full
                      </button>
                    </div>

                    {parsedPaidNow > 0 && (
                      <div className="flex items-center gap-0.5 pl-1.5 border-l border-white/[0.1] shrink-0">
                        {(["CASH", "UPI"] as const).map((tender) => (
                          <button
                            key={tender}
                            type="button"
                            onClick={() => setUpfrontTender(tender)}
                            className={`px-2 py-1 rounded-md text-[10px] font-bold transition-colors border ${
                              upfrontTender === tender
                                ? "bg-[#5EEAD4]/20 text-[#6EE7B7] border-[#5EEAD4]/40"
                                : "bg-white/[0.04] text-[#A1AEBB] border-white/[0.1]"
                            }`}
                          >
                            {tender}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* Collapsible Discount, Promo, Loyalty & Receipt Roll Drawer */}
              {cart.length > 0 && (
                <div className="border-b border-white/[0.08]">
                  <button
                    type="button"
                    onClick={() => setShowExtraOptions((v) => !v)}
                    className="w-full px-5 py-2 flex items-center justify-between gap-2 text-[11px] text-[#A1AEBB] hover:text-[#F8FAFC] hover:bg-white/[0.02] transition-colors"
                  >
                    <span className="flex items-center gap-2 min-w-0">
                      <SlidersHorizontal className="w-3.5 h-3.5 text-[#A78BFA] shrink-0" />
                      <span className="font-medium truncate">
                        {isKn ? "ರಿಯಾಯಿತಿ / ಪ್ರೋಮೋ / ಆಯ್ಕೆಗಳು" : "Discount, Promo & Options"}
                      </span>
                      {effectiveOverallDiscount > 0 && (
                        <span className="px-1.5 py-0.5 rounded bg-[#FB7185]/15 text-[#FB7185] text-[10px] font-bold tabular-nums">
                          -₹{effectiveOverallDiscount.toFixed(0)}
                        </span>
                      )}
                      {matchedCustomer && availableLoyaltyPoints > 0 && (
                        <span className="px-1.5 py-0.5 rounded bg-[#A78BFA]/15 text-[#C4B5FD] text-[10px] font-semibold tabular-nums">
                          {availableLoyaltyPoints.toFixed(0)} pts
                        </span>
                      )}
                    </span>
                    <span className="flex items-center gap-2 shrink-0 text-[10px] text-[#A1AEBB]/80">
                      <span className="font-mono">{receiptWidth}mm</span>
                      {showExtraOptions ? (
                        <ChevronUp className="w-3.5 h-3.5" />
                      ) : (
                        <ChevronDown className="w-3.5 h-3.5" />
                      )}
                    </span>
                  </button>

                  {showExtraOptions && (
                    <div className="px-5 pb-3 pt-1.5 space-y-2.5 bg-[#080B10]/45 border-t border-white/[0.06]">
                      {/* Manual Discount & Thermal Roll */}
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-1.5">
                          <span className="text-[10.5px] text-[#A1AEBB]">
                            {isKn ? "ಬಿಲ್ ರಿಯಾಯಿತಿ:" : "Bill Discount:"}
                          </span>
                          <div className="relative w-24">
                            <span className="absolute left-2 top-1/2 -translate-y-1/2 text-[10px] font-bold text-[#A1AEBB]">₹</span>
                            <input
                              type="number"
                              min="0"
                              step="any"
                              value={overallDiscount || ""}
                              onChange={(e) => setOverallDiscount(Math.max(0, parseFloat(e.target.value) || 0))}
                              placeholder="0"
                              className="w-full pl-5 pr-2 py-1 text-[11px] font-bold rounded-lg bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] focus:outline-none focus:border-[#5EEAD4] tabular-nums [appearance:textfield] [&::-webkit-outer-spin-button]:appearance-none [&::-webkit-inner-spin-button]:appearance-none"
                            />
                          </div>
                        </div>

                        <div className="inline-flex items-center gap-1.5" aria-label={t("receiptWidth")}>
                          <span className="text-[10px] text-[#A1AEBB]">{isKn ? "ರಶೀದಿ:" : "Roll:"}</span>
                          <div className="inline-flex p-0.5 rounded-lg bg-[#080B10]/70 border border-white/[0.1] gap-0.5">
                            {([58, 80] as const).map((width) => (
                              <button
                                key={width}
                                type="button"
                                onClick={() => setReceiptWidth(width)}
                                className={`px-2 py-0.5 rounded-md text-[10px] font-semibold transition-colors ${
                                  receiptWidth === width
                                    ? "bg-white/[0.14] text-[#F8FAFC]"
                                    : "text-[#A1AEBB] hover:text-[#F8FAFC]"
                                }`}
                              >
                                {width === 58 ? t("roll58") : t("roll80")}
                              </button>
                            ))}
                          </div>
                        </div>
                      </div>

                      {/* Promo Code */}
                      <div className="space-y-1.5">
                        <div className="flex items-center gap-1.5">
                          <Tag className="w-3.5 h-3.5 text-[#A78BFA] shrink-0" />
                          <input
                            type="text"
                            placeholder={isKn ? "ಪ್ರೋಮೋ ಕೋಡ್ (ಐಚ್ಛಿಕ)" : "Promo code (optional)"}
                            value={promoInput}
                            disabled={Boolean(appliedPromo)}
                            onChange={(e) => {
                              setPromoInput(e.target.value.toUpperCase());
                              if (promoError) setPromoError(null);
                            }}
                            onKeyDown={(e) => {
                              if (e.key === "Enter" && !appliedPromo) {
                                e.preventDefault();
                                handleApplyPromo();
                              }
                            }}
                            className="flex-1 min-w-0 px-2.5 py-1 text-[11px] font-mono rounded-lg bg-[#080B10]/70 border border-white/[0.12] text-[#F8FAFC] placeholder-[#A1AEBB]/55 focus:outline-none focus:border-[#A78BFA] disabled:opacity-65"
                          />
                          {appliedPromo ? (
                            <button
                              type="button"
                              onClick={() => {
                                setAppliedPromo(null);
                                setPromoInput("");
                                setPromoError(null);
                              }}
                              className="px-2.5 py-1 text-[10.5px] font-bold rounded-lg bg-[#FB7185]/15 text-[#FB7185] border border-[#FB7185]/35 hover:bg-[#FB7185]/25 transition-colors shrink-0"
                            >
                              {isKn ? "ತೆಗೆ" : "Remove"} (-₹{promoDiscount.toFixed(0)})
                            </button>
                          ) : (
                            <button
                              type="button"
                              disabled={applyingPromo || !promoInput.trim()}
                              onClick={() => handleApplyPromo()}
                              className="px-2.5 py-1 text-[10.5px] font-bold rounded-lg bg-[#A78BFA]/18 text-[#C4B5FD] border border-[#A78BFA]/35 hover:bg-[#A78BFA]/28 disabled:opacity-45 transition-colors shrink-0"
                            >
                              {applyingPromo ? "..." : isKn ? "ಅನ್ವಯಿಸಿ" : "Apply"}
                            </button>
                          )}
                        </div>

                        {!appliedPromo && availablePromos.length > 0 && (
                          <div className="flex flex-wrap items-center gap-1">
                            {availablePromos.slice(0, 3).map((p) => (
                              <button
                                key={p.id}
                                type="button"
                                onClick={() => handleApplyPromo(p.code)}
                                className="px-2 py-0.5 rounded-md bg-white/[0.04] border border-white/[0.1] text-[10px] font-mono text-[#A1AEBB] hover:text-[#6EE7B7] hover:border-[#5EEAD4]/40 transition-colors"
                              >
                                {p.code} (
                                {p.discount_type === "PERCENT"
                                  ? `${p.discount_value}%`
                                  : `₹${p.discount_value}`}
                                )
                              </button>
                            ))}
                          </div>
                        )}

                        {promoError && (
                          <div className="text-[10.5px] text-[#FB7185]">{promoError}</div>
                        )}
                      </div>

                      {/* Customer Loyalty Points */}
                      {matchedCustomer && (
                        <div className="flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-white/[0.06] text-[11px]">
                          <span className="inline-flex items-center gap-1 text-[#A78BFA] font-semibold tabular-nums">
                            <Award className="w-3 h-3" />
                            <span>{matchedCustomer.name}:</span>
                            <span>{availableLoyaltyPoints.toFixed(2)} pts</span>
                          </span>
                          {maxRedeemablePoints > 0 && (
                            <div className="flex items-center gap-1.5">
                              <label className="inline-flex items-center gap-1 text-[10.5px] text-[#A1AEBB] cursor-pointer">
                                <input
                                  type="checkbox"
                                  checked={redeemLoyaltyEnabled}
                                  onChange={(e) => {
                                    const checked = e.target.checked;
                                    setRedeemLoyaltyEnabled(checked);
                                    if (checked) {
                                      setRedeemLoyaltyInput(maxRedeemablePoints.toFixed(2));
                                    } else {
                                      setRedeemLoyaltyInput("");
                                    }
                                  }}
                                  className="rounded border-white/20 bg-transparent text-[#6EE7B7] focus:ring-0"
                                />
                                <span>{isKn ? "ಬಳಸಿ" : "Redeem"}</span>
                              </label>
                              {redeemLoyaltyEnabled && (
                                <input
                                  type="number"
                                  min="0"
                                  max={maxRedeemablePoints}
                                  step="0.01"
                                  value={redeemLoyaltyInput}
                                  onChange={(e) => setRedeemLoyaltyInput(e.target.value)}
                                  aria-label="Loyalty points to redeem"
                                  className="w-20 px-2 py-0.5 text-[11px] font-bold rounded-md bg-[#080B10]/85 border border-[#A78BFA]/45 text-[#F8FAFC] tabular-nums focus:outline-none"
                                />
                              )}
                            </div>
                          )}
                        </div>
                      )}

                      {/* Optional Bill Note */}
                      <input
                        type="text"
                        value={notes}
                        onChange={(e) => setNotes(e.target.value)}
                        placeholder={isKn ? "ಬಿಲ್ ಟಿಪ್ಪಣಿ (ಐಚ್ಛಿಕ)" : "Bill note (optional)"}
                        className="w-full px-2.5 py-1 text-[11px] rounded-lg bg-[#080B10]/70 border border-white/[0.1] text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4]"
                      />
                    </div>
                  )}
                </div>
              )}

              {/* Totals Breakdown & Primary Settlement Trigger */}
              <div className="px-5 py-3 space-y-2.5">
                <div className="space-y-1 text-[11px]">
                  <div className="flex items-center justify-between text-[#A1AEBB]">
                    <span>
                      {isKn ? "ಉಪಮೊತ್ತ" : "Subtotal"}{" "}
                      <strong className="text-[#F8FAFC] font-medium tabular-nums ml-1">
                        ₹{subtotal.toFixed(2)}
                      </strong>
                    </span>
                    {showTax && (
                      <span>
                        GST{" "}
                        <strong className="text-[#F8FAFC] font-medium tabular-nums ml-1">
                          ₹{totalTax.toFixed(2)}
                        </strong>
                      </span>
                    )}
                    {effectiveOverallDiscount + lineDiscounts > 0 && (
                      <span className="text-[#FB7185] tabular-nums">
                        {isKn ? "ರಿಯಾಯಿತಿ" : "Disc"} -₹{(effectiveOverallDiscount + lineDiscounts).toFixed(2)}
                      </span>
                    )}
                  </div>

                  <div className="flex justify-between items-baseline pt-1.5 border-t border-white/[0.08]">
                    <span className="text-xs font-bold uppercase tracking-wider text-[#F8FAFC]">
                      {isKn ? "ಒಟ್ಟು ಮೊತ್ತ" : "Grand Total"}
                    </span>
                    <span className="text-xl font-extrabold text-[#6EE7B7] tabular-nums tracking-tight">
                      ₹{grandTotal.toFixed(2)}
                    </span>
                  </div>
                </div>

                {/* Complete Sale Action */}
                <button
                  type="button"
                  disabled={cart.length === 0 || isSubmitting || !businessLoaded}
                  onClick={handleCheckout}
                  className={`w-full py-2.5 rounded-xl font-bold text-xs flex items-center justify-center gap-2 disabled:opacity-40 transition-all active:scale-[0.98] ${
                    paymentMethod === "CREDIT"
                      ? "bg-gradient-to-r from-[#FBBF24] to-[#F59E0B] text-[#080B10] shadow-[0_0_20px_rgba(251,191,36,0.3)] hover:brightness-105"
                      : "liquid-btn-primary"
                  }`}
                >
                  <CheckCircle className="w-4 h-4" />
                  <span>
                    {isSubmitting
                      ? isKn
                        ? "ಬಿಲ್ ಉಳಿಸಲಾಗುತ್ತಿದೆ..."
                        : "Recording Transaction..."
                      : paymentMethod === "CREDIT"
                      ? parsedPaidNow > 0
                        ? isKn
                          ? `ಬಿಲ್ ಪೂರ್ಣಗೊಳಿಸಿ (₹${parsedPaidNow.toFixed(0)} ಪಾವತಿ + ₹${creditDue.toFixed(0)} ಬಾಕಿ)`
                          : `Complete Sale (₹${parsedPaidNow.toFixed(2)} Paid + ₹${creditDue.toFixed(2)} Due)`
                        : isKn
                        ? `ಖಾತಾ ಬಿಲ್ ಪೂರ್ಣಗೊಳಿಸಿ (₹${creditDue.toFixed(0)} ಬಾಕಿ)`
                        : `Complete Sale (₹${creditDue.toFixed(2)} Due on Khata)`
                      : t("completeSale")}
                  </span>
                  {cart.length > 0 && !isSubmitting && (
                    <span className="hidden sm:inline-block text-[10px] font-mono px-1.5 py-0.5 rounded bg-black/20 opacity-80">
                      F9
                    </span>
                  )}
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>

      <PosReceiptModal
        completedInvoice={completedInvoice}
        business={business}
        receiptWidth={receiptWidth}
        receiptPhoneInput={receiptPhoneInput}
        setReceiptPhoneInput={setReceiptPhoneInput}
        whatsappBillUrl={whatsappBillUrl}
        language={language}
        fastPrintLabel={t("fastPrint")}
        newSaleLabel={t("newSale")}
        onClose={() => setCompletedInvoice(null)}
      />

      <PosCashDrawerModal
        isOpen={showDrawerModal}
        currentShift={currentShift}
        openingFloatInput={openingFloatInput}
        setOpeningFloatInput={setOpeningFloatInput}
        countedCashInput={countedCashInput}
        setCountedCashInput={setCountedCashInput}
        drawerLoading={drawerLoading}
        drawerError={drawerError}
        onOpenShift={handleOpenShift}
        onCloseShift={handleCloseShift}
        onClose={() => setShowDrawerModal(false)}
      />

      {/* Day-End Store Closing Summary (Z-Report) Modal */}
      {closedShiftReport && (
        <DayEndReportModal
          shift={closedShiftReport}
          business={business}
          onClose={() => setClosedShiftReport(null)}
        />
      )}

      {/* Live Camera Barcode & QR Scanner Modal */}
      {showCameraScanner && (
        <CameraBarcodeScannerModal
          products={products}
          onProductScanned={(p) => {
            addToCart(p);
            setScannedToast(`Added: ${p.name} (₹${p.selling_price.toFixed(2)})`);
            setTimeout(() => setScannedToast(null), 2500);
          }}
          onClose={() => setShowCameraScanner(false)}
        />
      )}

      <PosOwnerUpiModal
        isOpen={showOwnerUpiModal}
        editOwnerPhone={editOwnerPhone}
        setEditOwnerPhone={setEditOwnerPhone}
        editOwnerHandle={editOwnerHandle}
        setEditOwnerHandle={setEditOwnerHandle}
        savingUpi={savingUpi}
        onSubmit={handleSaveOwnerUpi}
        onClose={() => setShowOwnerUpiModal(false)}
      />
    </div>
  );
};
