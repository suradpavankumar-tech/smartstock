import React, { useState, useEffect, useMemo, useCallback } from "react";
import {
  ShoppingCart,
  RefreshCw,
  BarChart2,
  Clock,
  Printer,
  AlertCircle,
  Receipt,
  ChevronRight,
  Zap,
  Banknote,
  QrCode,
  CreditCard,
  Wallet,
  Bot,
  CheckCircle2,
  Package,
} from "lucide-react";
import { api } from "../services/api";
import {
  FinancialSummary,
  FinancialIntelligence,
  PeriodDelta,
  DailySalesPoint,
  ProductPerformancePoint,
  Invoice,
  Customer,
  CashShift,
  Business,
} from "../types";
import { useLanguage } from "../context/LanguageContext";
import { useAuth } from "../context/AuthContext";
import { getErrorMessage } from "../utils/errors";
import { NavItemKey } from "../components/Sidebar";
import { CashTillWidget } from "../components/common/CashTillWidget";
import { PrintableReceipt } from "../components/common/PrintableReceipt";
import { KannadaText } from "../components/common/KannadaText";

interface DashboardPageProps {
  onNavigate: (tab: NavItemKey) => void;
}

type SimplePeriod = "today" | "week" | "month";

const toLocalISODate = (dateObj: Date): string => {
  const y = dateObj.getFullYear();
  const m = String(dateObj.getMonth() + 1).padStart(2, "0");
  const d = String(dateObj.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
};

export const DashboardPage: React.FC<DashboardPageProps> = ({ onNavigate }) => {
  const { t, language, formatMoney } = useLanguage();
  const isKn = language === "kn";
  const { currentBusiness } = useAuth();

  const [summary, setSummary] = useState<FinancialSummary | null>(null);
  const [intelligence, setIntelligence] = useState<FinancialIntelligence | null>(null);
  const [dailySales, setDailySales] = useState<DailySalesPoint[]>([]);
  const [topProducts, setTopProducts] = useState<ProductPerformancePoint[]>([]);
  const [recentInvoices, setRecentInvoices] = useState<Invoice[]>([]);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [expiringBatchesCount, setExpiringBatchesCount] = useState<number>(0);
  const [, setCashShift] = useState<CashShift | null>(null);
  const [business, setBusiness] = useState<Business | null>(null);
  const [selectedReceipt, setSelectedReceipt] = useState<Invoice | null>(null);
  const [lastUpdatedLabel, setLastUpdatedLabel] = useState<string>("");

  const [activeTab, setActiveTab] = useState<SimplePeriod>("month");
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const periodRange = useMemo(() => {
    const today = new Date();
    const endDate = toLocalISODate(today);
    if (activeTab === "today") {
      return { startDate: endDate, endDate, days: 7 };
    }
    if (activeTab === "week") {
      const start = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 6);
      return { startDate: toLocalISODate(start), endDate, days: 7 };
    }
    const start = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 29);
    return { startDate: toLocalISODate(start), endDate, days: 14 };
  }, [activeTab]);

  const loadData = useCallback(
    async (isRefresh = false) => {
      if (isRefresh) setRefreshing(true);
      else setLoading(true);
      setError(null);

      try {
        const [
          sumData,
          intelData,
          dailyData,
          topData,
          invData,
          custData,
          expBatches,
          currentShift,
          bizProfile,
        ] = await Promise.all([
          api.getFinancialSummary(periodRange.startDate, periodRange.endDate),
          api.getFinancialIntelligence(periodRange.startDate, periodRange.endDate).catch(() => null),
          api.getDailySales(periodRange.days),
          api.getTopProducts(5),
          api.getInvoices(undefined, 25),
          api.getCustomers(),
          api.getExpiringBatches(30).catch(() => []),
          api.getCurrentCashShift().catch(() => null),
          api.getBusinessProfile().catch(() => null),
        ]);

        setSummary(sumData);
        setIntelligence(intelData);
        setDailySales(dailyData);
        setTopProducts(topData);
        setRecentInvoices(invData.filter((inv) => inv.status !== "CANCELLED").slice(0, 5));
        setCustomers(custData);
        setExpiringBatchesCount(expBatches.length);
        setCashShift(currentShift);
        if (bizProfile) setBusiness(bizProfile);
        setLastUpdatedLabel(
          new Date().toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })
        );
      } catch (err: unknown) {
        setError(getErrorMessage(err, "Failed to load dashboard"));
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [periodRange]
  );

  useEffect(() => {
    void loadData();
  }, [loadData]);

  // Payment breakdown directly from Financial Intelligence v3 (never truncated at 200 bills)
  const paymentMix = useMemo(() => {
    const map: Record<string, number> = { UPI: 0, CASH: 0, CREDIT: 0 };
    let total = 0;
    if (intelligence && intelligence.payment_modes.length > 0) {
      intelligence.payment_modes.forEach((pm) => {
        const key = pm.method === "UPI" ? "UPI" : pm.method === "CREDIT" ? "CREDIT" : "CASH";
        map[key] = (map[key] || 0) + pm.amount;
        total += pm.amount;
      });
    } else {
      recentInvoices.forEach((inv) => {
        const key =
          inv.payment_method === "UPI"
            ? "UPI"
            : inv.payment_method === "CREDIT"
            ? "CREDIT"
            : "CASH";
        map[key] = (map[key] || 0) + (inv.total_amount || 0);
        total += inv.total_amount || 0;
      });
    }
    return { map, total };
  }, [intelligence, recentInvoices]);

  const totalKhataOutstanding = useMemo(
    () =>
      intelligence?.working_capital.total_pending_khata ??
      customers.reduce((acc, c) => acc + (c.outstanding_balance || 0), 0),
    [intelligence, customers]
  );

  const creditAccountsDue = useMemo(
    () => customers.filter((c) => (c.outstanding_balance || 0) > 0).length,
    [customers]
  );

  const overdueKhata30d = intelligence?.working_capital.khata_overdue_30d ?? 0;
  const lowStockCount = summary?.low_stock_products_count ?? 0;

  const renderDeltaBadge = (delta?: PeriodDelta | null) => {
    if (!delta || delta.change_pct === null || delta.change_pct === undefined) return null;
    const isUp = delta.change_pct > 0;
    const isDown = delta.change_pct < 0;
    const cls = isUp
      ? "text-[#6EE7B7] bg-[#6EE7B7]/10 border-[#6EE7B7]/25"
      : isDown
      ? "text-[#FB7185] bg-[#FB7185]/10 border-[#FB7185]/25"
      : "text-[#A1AEBB] bg-white/[0.04] border-white/[0.08]";
    return (
      <span
        className={`text-[10px] font-mono font-semibold px-1.5 py-0.5 rounded border tabular-nums whitespace-nowrap ${cls}`}
      >
        {isUp ? "+" : ""}
        {delta.change_pct.toFixed(0)}%
      </span>
    );
  };

  if (loading && !summary) {
    return (
      <div className="min-h-[65vh] flex flex-col items-center justify-center p-8 space-y-3">
        <div className="w-10 h-10 rounded-full border-3 border-[#5EEAD4]/20 border-t-[#5EEAD4] animate-spin" />
        <div className="text-sm font-semibold text-[#F8FAFC]">
          {isKn ? "ನಿಮ್ಮ ಅಂಗಡಿಯ ವಿವರ ಲೋಡ್ ಆಗುತ್ತಿದೆ..." : "Loading your shop overview..."}
        </div>
      </div>
    );
  }

  const netSales = summary?.net_sales ?? 0;
  const netProfit = summary?.operating_profit ?? 0;
  const cashReceived =
    intelligence?.cash_collected_from_sales ??
    Math.max(0, netSales - (intelligence?.khata_sales_in_period ?? 0));
  const khataSalesInPeriod = intelligence?.khata_sales_in_period ?? 0;
  const maxDailySales = Math.max(...dailySales.map((d) => d.sales), 10);
  const xLabelStep = dailySales.length > 10 ? 2 : 1;

  // Simple plain-language attention items (only shown if > 0)
  const attentionItems: Array<{
    id: string;
    label: string;
    cta: string;
    tone: "amber" | "rose";
    target: NavItemKey;
    icon: React.ReactNode;
  }> = [];

  if (lowStockCount > 0) {
    attentionItems.push({
      id: "low-stock",
      label: isKn
        ? `${lowStockCount} ವಸ್ತುಗಳ ಸ್ಟಾಕ್ ಕಡಿಮೆ ಇದೆ`
        : `${lowStockCount} ${lowStockCount === 1 ? "item is" : "items are"} low on stock`,
      cta: isKn ? "ಆರ್ಡರ್ ಮಾಡಿ" : "Order Now",
      tone: "rose",
      target: "reorder",
      icon: <Package className="w-3.5 h-3.5 shrink-0" />,
    });
  }
  if (expiringBatchesCount > 0) {
    attentionItems.push({
      id: "expiring",
      label: isKn
        ? `${expiringBatchesCount} ಬ್ಯಾಚ್‌ಗಳ ಅವಧಿ 30 ದಿನದಲ್ಲಿ ಮುಗಿಯುತ್ತದೆ`
        : `${expiringBatchesCount} ${expiringBatchesCount === 1 ? "batch" : "batches"} expiring within 30 days`,
      cta: isKn ? "ಪರಿಶೀಲಿಸಿ" : "Check",
      tone: "amber",
      target: "stock-ageing",
      icon: <Clock className="w-3.5 h-3.5 shrink-0" />,
    });
  }
  if (overdueKhata30d > 0) {
    attentionItems.push({
      id: "khata-overdue",
      label: isKn
        ? `${formatMoney(overdueKhata30d)} ಖಾತಾ 30+ ದಿನಗಳಿಂದ ಬಾಕಿಯಿದೆ`
        : `${formatMoney(overdueKhata30d)} Khata overdue 30+ days`,
      cta: isKn ? "ವಸೂಲಿ ಮಾಡಿ" : "Collect",
      tone: "amber",
      target: "customers",
      icon: <Wallet className="w-3.5 h-3.5 shrink-0" />,
    });
  }

  return (
    <div className="max-w-7xl mx-auto pb-2">
      <div className="rounded-2xl bg-[#0D121D]/90 border border-white/[0.08] shadow-sm relative overflow-hidden backdrop-blur-xl">
        {/* 1. Clean Top Header */}
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 px-5 sm:px-7 py-4 border-b border-white/[0.08]">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-9 h-9 rounded-xl bg-[#6EE7B7]/10 border border-[#6EE7B7]/25 text-[#6EE7B7] flex items-center justify-center shrink-0">
              <BarChart2 className="w-4 h-4" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-sm font-bold text-[#F8FAFC] truncate">
                  {currentBusiness?.name || "SmartStock Store"}
                </h1>
                {lastUpdatedLabel && (
                  <span className="text-[10.5px] font-mono px-2 py-0.5 rounded-md bg-white/[0.05] border border-white/[0.08] text-[#A1AEBB]">
                    {isKn ? `ಅಪ್‌ಡೇಟ್ ${lastUpdatedLabel}` : `Updated ${lastUpdatedLabel}`}
                  </span>
                )}
              </div>
              <p className="text-xs text-[#A1AEBB] mt-0.5 truncate">
                {isKn
                  ? "ನಿಮ್ಮ ಅಂಗಡಿಯ ಮಾರಾಟ, ಲಾಭ, ನಗದು ಮತ್ತು ಬಾಕಿ ಖಾತಾ ಒಂದೇ ನೋಟದಲ್ಲಿ"
                  : "Your daily sales, profit, cash collected & pending Khata at a glance"}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between lg:justify-end gap-3 shrink-0">
            {/* Simple 3-Period Tabs */}
            <div className="flex items-center gap-1 p-1 rounded-xl bg-[#080B10]/60 border border-white/[0.08] text-xs font-semibold">
              {(
                [
                  { key: "today", label: isKn ? "ಇಂದು" : "Today" },
                  { key: "week", label: isKn ? "7 ದಿನ" : "7 Days" },
                  { key: "month", label: isKn ? "30 ದಿನ" : "30 Days" },
                ] as const
              ).map((tab) => {
                const isActive = activeTab === tab.key;
                return (
                  <button
                    key={tab.key}
                    type="button"
                    onClick={() => setActiveTab(tab.key)}
                    className={`px-3 py-1.5 rounded-lg transition-all whitespace-nowrap ${
                      isActive
                        ? "bg-[#6EE7B7]/15 text-[#6EE7B7] border border-[#6EE7B7]/30"
                        : "text-[#A1AEBB] hover:text-[#F8FAFC] border border-transparent"
                    }`}
                  >
                    {tab.label}
                  </button>
                );
              })}
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => loadData(true)}
                disabled={refreshing}
                className="liquid-btn-secondary p-2 rounded-lg text-[#A1AEBB] hover:text-[#F8FAFC] shrink-0"
                title={t("refresh")}
                aria-label="Refresh overview"
              >
                <RefreshCw className={`w-4 h-4 ${refreshing ? "animate-spin text-[#5EEAD4]" : ""}`} />
              </button>

              <button
                type="button"
                onClick={() => onNavigate("agent")}
                className="liquid-btn-secondary px-3 py-2 rounded-lg text-xs font-semibold flex items-center gap-1.5 text-[#7DD3FC] hover:text-[#F8FAFC] whitespace-nowrap shrink-0"
              >
                <Bot className="w-3.5 h-3.5" />
                <span>{isKn ? "AI ಕೇಳಿ" : "Ask AI"}</span>
              </button>

              <button
                type="button"
                onClick={() => onNavigate("pos")}
                className="liquid-btn-primary px-3.5 py-2 rounded-lg text-xs font-semibold flex items-center gap-1.5 whitespace-nowrap shrink-0"
              >
                <ShoppingCart className="w-3.5 h-3.5 text-[#080B10]" />
                <span>{isKn ? "POS ತೆರೆಯಿರಿ" : "Open POS"}</span>
                <span className="bg-[#080B10]/20 text-[#080B10] px-1.5 py-0.5 rounded text-[10px] font-mono font-bold">
                  F2
                </span>
              </button>
            </div>
          </div>
        </div>

        {/* Inline Error */}
        {error && (
          <div className="px-5 sm:px-7 py-2.5 bg-[#FB7185]/12 border-b border-[#FB7185]/30 text-[#FB7185] text-xs flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{error}</span>
            </div>
            <button
              type="button"
              onClick={() => loadData(true)}
              className="underline font-semibold hover:text-[#F8FAFC]"
            >
              {isKn ? "ಮತ್ತೆ ಪ್ರಯತ್ನಿಸಿ" : "Retry"}
            </button>
          </div>
        )}

        {/* 2. Four Simple, Plain-Language KPI Cards */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 divide-y sm:divide-y-0 sm:divide-x divide-white/[0.08] border-b border-white/[0.08]">
          {/* Card 1: Total Sales */}
          <div className="px-5 sm:px-6 py-5 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-[#A1AEBB]">
                {isKn ? "ಒಟ್ಟು ಮಾರಾಟ" : "Total Sales"}
              </span>
              {renderDeltaBadge(intelligence?.revenue_delta)}
            </div>
            <div className="text-2xl sm:text-[28px] font-extrabold text-[#F8FAFC] tracking-tight tabular-nums mt-2">
              {formatMoney(netSales)}
            </div>
            <div className="mt-2 text-xs text-[#A1AEBB] tabular-nums">
              {summary?.total_invoices_count || 0}{" "}
              {isKn ? "ಬಿಲ್‌ಗಳು" : (summary?.total_invoices_count || 0) === 1 ? "bill" : "bills"}
            </div>
          </div>

          {/* Card 2: Net Profit */}
          <div className="px-5 sm:px-6 py-5 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-[#A1AEBB]">
                {isKn ? "ನಿವ್ವಳ ಲಾಭ" : "Net Profit"}
              </span>
              {renderDeltaBadge(intelligence?.operating_profit_delta)}
            </div>
            <div
              className={`text-2xl sm:text-[28px] font-extrabold tracking-tight tabular-nums mt-2 ${
                netProfit >= 0 ? "text-[#6EE7B7]" : "text-[#FB7185]"
              }`}
            >
              {netProfit >= 0 ? "+" : ""}
              {formatMoney(netProfit)}
            </div>
            <div className="mt-2 flex items-center justify-between text-xs text-[#A1AEBB]">
              <span>{isKn ? "ಖರೀದಿ & ಖರ್ಚು ಕಳೆದು" : "After stock & shop costs"}</span>
              <button
                type="button"
                onClick={() => onNavigate("analytics")}
                className="text-[#6EE7B7] font-semibold hover:underline"
              >
                {isKn ? "ವಿವರ →" : "Details →"}
              </button>
            </div>
          </div>

          {/* Card 3: Cash & UPI Received */}
          <div className="px-5 sm:px-6 py-5 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-[#A1AEBB]">
                {isKn ? "ಕೈಗೆ ಬಂದ ನಗದು / UPI" : "Cash / UPI Received"}
              </span>
              <span className="text-[11px] font-semibold text-[#7DD3FC]">
                {isKn ? "ಕೈಯಲ್ಲಿ ಹಣ" : "In Hand"}
              </span>
            </div>
            <div className="text-2xl sm:text-[28px] font-extrabold text-[#7DD3FC] tracking-tight tabular-nums mt-2">
              {formatMoney(cashReceived)}
            </div>
            <div className="mt-2 text-xs text-[#A1AEBB] tabular-nums">
              {khataSalesInPeriod > 0
                ? isKn
                  ? `+ ${formatMoney(khataSalesInPeriod)} ಖಾತಾದಲ್ಲಿ`
                  : `+ ${formatMoney(khataSalesInPeriod)} on Khata`
                : isKn
                ? "ಎಲ್ಲಾ ಮಾರಾಟ ನಗದು / UPI"
                : "All sales paid upfront"}
            </div>
          </div>

          {/* Card 4: Pending Khata */}
          <div className="px-5 sm:px-6 py-5 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold text-[#A1AEBB]">
                {isKn ? "ಬಾಕಿ ಖಾತಾ" : "Pending Khata"}
              </span>
              <button
                type="button"
                onClick={() => onNavigate("customers")}
                className="text-xs font-semibold text-[#FBBF24] hover:underline"
              >
                {creditAccountsDue > 0
                  ? isKn
                    ? "ವಸೂಲಿ →"
                    : "Collect →"
                  : isKn
                  ? "ಪಟ್ಟಿ →"
                  : "View →"}
              </button>
            </div>
            <div
              className={`text-2xl sm:text-[28px] font-extrabold tracking-tight tabular-nums mt-2 ${
                totalKhataOutstanding > 0 ? "text-[#FBBF24]" : "text-[#F8FAFC]"
              }`}
            >
              {formatMoney(totalKhataOutstanding)}
            </div>
            <div className="mt-2 text-xs text-[#A1AEBB] tabular-nums">
              {creditAccountsDue > 0
                ? isKn
                  ? `${creditAccountsDue} ಗ್ರಾಹಕರಿಂದ ಬಾಕಿ`
                  : `${creditAccountsDue} ${creditAccountsDue === 1 ? "customer" : "customers"} to collect`
                : isKn
                ? "ಯಾವುದೇ ಬಾಕಿ ಇಲ್ಲ"
                : "All settled"}
            </div>
          </div>
        </div>

        {/* 3. Simple "Needs Attention" Bar (Calm & Clickable) */}
        <div className="px-5 sm:px-7 py-3 border-b border-white/[0.08] bg-[#080B10]/35">
          {attentionItems.length === 0 ? (
            <div className="flex items-center gap-2 text-xs text-[#6EE7B7]">
              <CheckCircle2 className="w-4 h-4 shrink-0" />
              <span>
                {isKn
                  ? "ಎಲ್ಲವೂ ಸರಿಯಾಗಿದೆ — ಸ್ಟಾಕ್ ಮತ್ತು ಖಾತಾ ಇಂದು ಆರೋಗ್ಯಕರವಾಗಿವೆ."
                  : "All good — stock levels and Khata dues look healthy today."}
              </span>
            </div>
          ) : (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-[11px] font-bold uppercase tracking-wider text-[#A1AEBB] mr-1">
                {isKn ? "ಇಂದು ಗಮನಿಸಿ:" : "Needs Attention:"}
              </span>
              {attentionItems.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onNavigate(item.target)}
                  className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border text-xs font-medium transition-colors ${
                    item.tone === "rose"
                      ? "bg-[#FB7185]/10 border-[#FB7185]/30 text-[#FDA4AF] hover:bg-[#FB7185]/18"
                      : "bg-[#FBBF24]/10 border-[#FBBF24]/30 text-[#FDE68A] hover:bg-[#FBBF24]/18"
                  }`}
                >
                  {item.icon}
                  <span>{item.label}</span>
                  <span className="font-bold underline ml-0.5">{item.cta} →</span>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* 4. Cash Register Shift Strip */}
        <div>
          <CashTillWidget embedded={true} onShiftChange={setCashShift} />
        </div>

        {/* 5. Daily Sales Chart (2/3) & How Customers Paid (1/3) */}
        <div className="grid grid-cols-1 lg:grid-cols-3 divide-y lg:divide-y-0 lg:divide-x divide-white/[0.08] border-b border-white/[0.08]">
          {/* Daily Sales */}
          <div className="lg:col-span-2 p-5 sm:p-6 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2 mb-5">
              <div>
                <h2 className="text-sm font-bold text-[#F8FAFC]">
                  {isKn ? "ದೈನಂದಿನ ಮಾರಾಟ" : "Daily Sales"}
                </h2>
                <p className="text-xs text-[#A1AEBB] mt-0.5">
                  {isKn
                    ? `ಕಳೆದ ${dailySales.length} ದಿನಗಳ ಮಾರಾಟ (ಲಾಭ ನೋಡಲು ಬಾರ್ ಮೇಲೆ ಇರಿಸಿ)`
                    : `Last ${dailySales.length} days — hover any bar to see profit`}
                </p>
              </div>
              <button
                type="button"
                onClick={() => onNavigate("analytics")}
                className="text-xs font-semibold text-[#6EE7B7] hover:underline inline-flex items-center gap-0.5"
              >
                <span>{isKn ? "ಪೂರ್ಣ ವರದಿ" : "Full Report"}</span>
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>

            <div className="h-48 flex items-end gap-2 pb-2 border-b border-white/[0.08]">
              {dailySales.length === 0 ? (
                <div className="w-full h-full flex items-center justify-center text-xs text-[#A1AEBB]">
                  {isKn ? "ಇನ್ನೂ ಯಾವುದೇ ಮಾರಾಟ ದಾಖಲಾಗಿಲ್ಲ." : "No sales recorded in this period yet."}
                </div>
              ) : (
                dailySales.map((pt, i) => {
                  const barHeight =
                    pt.sales > 0 ? Math.max(8, (pt.sales / maxDailySales) * 100) : 3;
                  const showLabel = i % xLabelStep === 0 || i === dailySales.length - 1;
                  return (
                    <div
                      key={pt.date}
                      className="flex-1 min-w-0 flex flex-col items-center gap-1.5 group relative"
                    >
                      <div className="absolute bottom-full mb-2 hidden group-hover:flex flex-col z-30 bg-[#080B10] text-[#F8FAFC] text-[11px] p-2.5 rounded-xl shadow-2xl pointer-events-none min-w-[125px] border border-white/20 tabular-nums">
                        <div className="font-mono font-bold border-b border-white/10 pb-1 mb-1">
                          {pt.date}
                        </div>
                        <div className="flex justify-between text-[#6EE7B7]">
                          <span>{isKn ? "ಮಾರಾಟ:" : "Sales:"}</span>
                          <span className="font-mono font-bold">{formatMoney(pt.sales)}</span>
                        </div>
                        <div className="flex justify-between text-[#7DD3FC] mt-0.5">
                          <span>{isKn ? "ಲಾಭ:" : "Profit:"}</span>
                          <span className="font-mono font-bold">{formatMoney(pt.profit)}</span>
                        </div>
                      </div>

                      <div className="w-full flex items-end justify-center h-36">
                        <div
                          style={{ height: `${barHeight}%` }}
                          className={`w-full max-w-[20px] rounded-t-md transition-all ${
                            pt.sales > 0
                              ? "bg-[#6EE7B7]/85 group-hover:bg-[#6EE7B7]"
                              : "bg-white/[0.07]"
                          }`}
                        />
                      </div>

                      <span className="text-[10px] text-[#A1AEBB] font-mono h-3.5 tabular-nums whitespace-nowrap">
                        {showLabel ? pt.date.split("-").slice(1).join("/") : ""}
                      </span>
                    </div>
                  );
                })
              )}
            </div>
          </div>

          {/* How Customers Paid */}
          <div className="p-5 sm:p-6 flex flex-col justify-between">
            <div>
              <h2 className="text-sm font-bold text-[#F8FAFC]">
                {isKn ? "ಗ್ರಾಹಕರು ಹೇಗೆ ಪಾವತಿಸಿದರು" : "How Customers Paid"}
              </h2>
              <p className="text-xs text-[#A1AEBB] mt-0.5 mb-5">
                {isKn ? "UPI, ನಗದು ಮತ್ತು ಖಾತಾ ಹಂಚಿಕೆ" : "UPI, Cash & Khata split"}
              </p>

              <div className="space-y-4 text-xs tabular-nums">
                {[
                  {
                    key: "UPI",
                    label: isKn ? "UPI ಪಾವತಿ" : "UPI",
                    icon: QrCode,
                    color: "text-[#7DD3FC]",
                    bar: "bg-[#7DD3FC]",
                    amount: paymentMix.map.UPI || 0,
                  },
                  {
                    key: "CASH",
                    label: isKn ? "ನಗದು (Cash)" : "Cash",
                    icon: Banknote,
                    color: "text-[#6EE7B7]",
                    bar: "bg-[#6EE7B7]",
                    amount: paymentMix.map.CASH || 0,
                  },
                  {
                    key: "CREDIT",
                    label: isKn ? "ಖಾತಾ (Credit)" : "Khata",
                    icon: CreditCard,
                    color: "text-[#FBBF24]",
                    bar: "bg-[#FBBF24]",
                    amount: paymentMix.map.CREDIT || 0,
                  },
                ].map((row) => {
                  const pct =
                    paymentMix.total > 0 ? Math.round((row.amount / paymentMix.total) * 100) : 0;
                  const Icon = row.icon;
                  return (
                    <div key={row.key}>
                      <div className="flex items-center justify-between mb-1.5">
                        <span className="flex items-center gap-2 font-medium text-[#F8FAFC]">
                          <Icon className={`w-3.5 h-3.5 ${row.color}`} />
                          <span>{row.label}</span>
                        </span>
                        <span className="font-mono font-bold text-[#F8FAFC]">
                          {formatMoney(row.amount)}{" "}
                          <span className="text-[11px] font-normal text-[#A1AEBB]">({pct}%)</span>
                        </span>
                      </div>
                      <div className="w-full bg-white/[0.06] h-2 rounded-full overflow-hidden">
                        <div
                          style={{ width: `${pct}%` }}
                          className={`h-full rounded-full transition-all duration-500 ${row.bar}`}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div className="pt-4 mt-5 border-t border-white/[0.08] flex items-center justify-between text-xs">
              <span className="text-[#A1AEBB] font-mono tabular-nums">
                {isKn ? "ಒಟ್ಟು:" : "Total:"} {formatMoney(paymentMix.total)}
              </span>
              <button
                type="button"
                onClick={() => onNavigate("sales")}
                className="text-[#7DD3FC] font-semibold hover:underline"
              >
                {isKn ? "ಎಲ್ಲಾ ಬಿಲ್‌ಗಳು →" : "All Bills →"}
              </button>
            </div>
          </div>
        </div>

        {/* 6. Top Selling Items (1/2) & Recent Bills (1/2) */}
        <div className="grid grid-cols-1 lg:grid-cols-2 divide-y lg:divide-y-0 lg:divide-x divide-white/[0.08]">
          {/* Top Selling Items */}
          <div className="p-5 sm:p-6">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
                <Zap className="w-4 h-4 text-[#6EE7B7]" />
                <span>{isKn ? "ಹೆಚ್ಚು ಮಾರಾಟವಾದ ವಸ್ತುಗಳು" : "Top Selling Items"}</span>
              </h2>
              <button
                type="button"
                onClick={() => onNavigate("products")}
                className="text-xs text-[#6EE7B7] font-semibold hover:underline"
              >
                {isKn ? "ಎಲ್ಲಾ ವಸ್ತುಗಳು →" : "All Products →"}
              </button>
            </div>

            {topProducts.length === 0 ? (
              <div className="py-10 text-center text-xs text-[#A1AEBB]">
                {isKn ? "ಇನ್ನೂ ಯಾವುದೇ ವಸ್ತು ಮಾರಾಟವಾಗಿಲ್ಲ." : "No product sales recorded yet."}
              </div>
            ) : (
              <div className="divide-y divide-white/[0.06]">
                {topProducts.map((p, idx) => (
                  <div
                    key={p.product_id}
                    className="py-2.5 flex items-center justify-between gap-3 hover:bg-white/[0.02] px-1.5 -mx-1.5 rounded-lg transition-colors"
                  >
                    <div className="flex items-center gap-3 min-w-0">
                      <span className="w-6 h-6 rounded-full bg-white/[0.05] border border-white/[0.1] text-[#6EE7B7] font-mono font-bold text-[11px] flex items-center justify-center shrink-0">
                        {idx + 1}
                      </span>
                      <div className="min-w-0">
                        <div className="font-semibold text-xs text-[#F8FAFC] truncate">
                          <KannadaText text={p.product_name} />
                        </div>
                        <div className="text-[11px] text-[#A1AEBB] tabular-nums mt-0.5">
                          {p.units_sold} {isKn ? "ಮಾರಾಟವಾಗಿದೆ" : "sold"}
                        </div>
                      </div>
                    </div>

                    <div className="text-right shrink-0 tabular-nums">
                      <div className="font-mono font-bold text-xs text-[#F8FAFC]">
                        {formatMoney(p.revenue)}
                      </div>
                      <div className="text-[11px] font-mono text-[#6EE7B7]">
                        +{formatMoney(p.gross_profit)}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Recent Bills */}
          <div className="p-5 sm:p-6">
            <div className="flex items-center justify-between mb-4">
              <h2 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
                <Receipt className="w-4 h-4 text-[#7DD3FC]" />
                <span>{isKn ? "ಇತ್ತೀಚಿನ ಬಿಲ್‌ಗಳು" : "Recent Bills"}</span>
              </h2>
              <button
                type="button"
                onClick={() => onNavigate("sales")}
                className="text-xs text-[#6EE7B7] font-semibold hover:underline"
              >
                {isKn ? "ಎಲ್ಲಾ ನೋಡಿ →" : "View All →"}
              </button>
            </div>

            {recentInvoices.length === 0 ? (
              <div className="py-10 text-center text-xs text-[#A1AEBB]">
                {isKn
                  ? "ಇನ್ನೂ ಯಾವುದೇ ಬಿಲ್ ಇಲ್ಲ. POS ತೆರೆದು ಬಿಲ್ ಮಾಡಿ."
                  : "No bills yet. Open POS to ring up your first sale."}
              </div>
            ) : (
              <div className="divide-y divide-white/[0.06]">
                {recentInvoices.map((inv) => (
                  <div
                    key={inv.id}
                    className="py-2.5 flex items-center justify-between gap-3 hover:bg-white/[0.02] px-1.5 -mx-1.5 rounded-lg transition-colors"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="font-mono font-bold text-xs text-[#F8FAFC]">
                          {inv.invoice_number}
                        </span>
                        <span
                          className={`px-1.5 py-0.5 rounded text-[10px] font-bold border ${
                            inv.payment_method === "UPI"
                              ? "bg-[#7DD3FC]/15 text-[#7DD3FC] border-[#7DD3FC]/30"
                              : inv.payment_method === "CREDIT"
                              ? "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/30"
                              : "bg-[#6EE7B7]/15 text-[#6EE7B7] border-[#5EEAD4]/30"
                          }`}
                        >
                          {inv.payment_method}
                        </span>
                      </div>
                      <div className="text-[11px] text-[#A1AEBB] mt-0.5 truncate">
                        <span className="text-[#F8FAFC]/85 font-medium">
                          {inv.customer_name || (isKn ? "ನಗದು ಗ್ರಾಹಕ" : "Walk-in Customer")}
                        </span>{" "}
                        •{" "}
                        {new Date(inv.created_at).toLocaleTimeString([], {
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                      </div>
                    </div>

                    <div className="flex items-center gap-2.5 shrink-0">
                      <div className="text-right tabular-nums">
                        <div className="font-mono font-bold text-xs text-[#F8FAFC]">
                          {formatMoney(inv.total_amount)}
                        </div>
                        <div
                          className={`text-[10px] font-semibold ${
                            inv.payment_status === "DUE" ? "text-[#FBBF24]" : "text-[#6EE7B7]"
                          }`}
                        >
                          {inv.payment_status}
                        </div>
                      </div>

                      <button
                        type="button"
                        onClick={() => setSelectedReceipt(inv)}
                        title={isKn ? "ರಶೀದಿ ಮುದ್ರಿಸಿ" : "Print Receipt"}
                        aria-label={`Reprint ${inv.invoice_number}`}
                        className="p-1.5 rounded-lg border border-white/[0.1] text-[#A1AEBB] hover:text-[#6EE7B7] hover:border-[#5EEAD4]/40 hover:bg-white/[0.06] transition-colors"
                      >
                        <Printer className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Thermal Receipt Print Preview */}
      {selectedReceipt && (
        <PrintableReceipt
          invoice={selectedReceipt}
          business={business}
          businessName={currentBusiness?.name}
          onClose={() => setSelectedReceipt(null)}
        />
      )}
    </div>
  );
};
