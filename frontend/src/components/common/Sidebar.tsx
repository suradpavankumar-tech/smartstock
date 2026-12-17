import React from "react";
import {
  LayoutDashboard, ShoppingCart, Package, Layers, ClipboardList,
  Truck, Users, Receipt, BookOpen, Wallet, BarChart3,
  TrendingUp, Clock, CheckSquare, Sliders, ShieldAlert,
  AlertCircle, Bot, UserCheck, Shield, RefreshCw, Settings, LogOut
} from "lucide-react";
import { useLanguage } from "../../context/LanguageContext";
import { useAuth } from "../../context/AuthContext";

export type NavItemKey =
  | "overview"
  | "pos"
  | "products"
  | "categories"
  | "inventory"
  | "purchases"
  | "suppliers"
  | "sales"
  | "customers"
  | "expenses"
  | "analytics"
  | "forecasting"
  | "reorder"
  | "stock-ageing"
  | "reconciliation"
  | "simulator"
  | "agent"
  | "anomalies"
  | "sync"
  | "staff"
  | "audit"
  | "settings";

interface SidebarProps {
  currentTab: NavItemKey;
  onSelectTab: (tab: NavItemKey) => void;
  isOpenMobile: boolean;
  onCloseMobile: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  currentTab,
  onSelectTab,
  isOpenMobile,
  onCloseMobile,
}) => {
  const { t } = useLanguage();
  const { currentBusiness, user, logout } = useAuth();
  const role = currentBusiness?.role || "OWNER";

  const navSections = [
    {
      title: "Core Operations",
      items: [
        { key: "overview" as NavItemKey, label: t("navOverview"), icon: LayoutDashboard, roles: ["OWNER", "MANAGER", "CASHIER"] },
        { key: "pos" as NavItemKey, label: t("navPOS"), icon: ShoppingCart, roles: ["OWNER", "MANAGER", "CASHIER"], badge: "F2" },
        { key: "products" as NavItemKey, label: t("navProducts"), icon: Package, roles: ["OWNER", "MANAGER", "CASHIER"] },
        { key: "categories" as NavItemKey, label: t("navCategories") || "Categories", icon: Layers, roles: ["OWNER", "MANAGER", "CASHIER"] },
        { key: "inventory" as NavItemKey, label: t("navInventory"), icon: ClipboardList, roles: ["OWNER", "MANAGER"] },
        { key: "sales" as NavItemKey, label: t("navSales"), icon: Receipt, roles: ["OWNER", "MANAGER", "CASHIER"] },
        { key: "customers" as NavItemKey, label: t("navCustomers"), icon: BookOpen, roles: ["OWNER", "MANAGER", "CASHIER"] },
      ],
    },
    {
      title: "Procurement & Costs",
      items: [
        { key: "purchases" as NavItemKey, label: t("navPurchases"), icon: Truck, roles: ["OWNER", "MANAGER"] },
        { key: "suppliers" as NavItemKey, label: t("navSuppliers"), icon: Users, roles: ["OWNER", "MANAGER"] },
        { key: "expenses" as NavItemKey, label: t("navExpenses"), icon: Wallet, roles: ["OWNER", "MANAGER"] },
      ],
    },
    {
      title: "Intelligence & Decisions",
      items: [
        { key: "analytics" as NavItemKey, label: t("navAnalytics"), icon: BarChart3, roles: ["OWNER", "MANAGER"] },
        { key: "forecasting" as NavItemKey, label: t("navForecasting") || "Demand Forecast", icon: TrendingUp, roles: ["OWNER", "MANAGER"] },
        { key: "reorder" as NavItemKey, label: t("navReorder"), icon: AlertCircle, roles: ["OWNER", "MANAGER"] },
        { key: "stock-ageing" as NavItemKey, label: t("navStockAgeing") || "Stock Ageing", icon: Clock, roles: ["OWNER", "MANAGER"] },
        { key: "reconciliation" as NavItemKey, label: t("navReconciliation") || "Stock Audit", icon: CheckSquare, roles: ["OWNER", "MANAGER"] },
        { key: "simulator" as NavItemKey, label: t("navSimulator") || "Price Simulator", icon: Sliders, roles: ["OWNER", "MANAGER"] },
        { key: "anomalies" as NavItemKey, label: t("navAnomalies") || "Risk & Anomalies", icon: ShieldAlert, roles: ["OWNER", "MANAGER"] },
        { key: "agent" as NavItemKey, label: t("navAgent"), icon: Bot, roles: ["OWNER", "MANAGER", "CASHIER"], badge: "AI" },
      ],
    },
    {
      title: "Administration",
      items: [
        { key: "sync" as NavItemKey, label: t("navSync") || "Offline Sync", icon: RefreshCw, roles: ["OWNER", "MANAGER", "CASHIER"] },
        { key: "settings" as NavItemKey, label: t("navSettings"), icon: Settings, roles: ["OWNER"] },
        { key: "staff" as NavItemKey, label: t("navStaff"), icon: UserCheck, roles: ["OWNER"] },
        { key: "audit" as NavItemKey, label: t("navAudit"), icon: Shield, roles: ["OWNER", "MANAGER"] },
      ],
    },
  ];

  return (
    <>
      {/* Mobile backdrop with liquid glass blur */}
      {isOpenMobile && (
        <div
          className="fixed inset-0 bg-[#080B10]/80 backdrop-blur-md z-40 lg:hidden transition-opacity"
          onClick={onCloseMobile}
        />
      )}

      {/* Floating Apple/Linear-inspired Sidebar Island */}
      <aside
        className={`fixed top-3.5 bottom-3.5 left-3.5 z-50 w-64 floating-sidebar rounded-2xl flex flex-col transition-all duration-200 ease-in-out lg:translate-x-0 ${
          isOpenMobile ? "translate-x-0" : "-translate-x-[calc(100%+1.5rem)]"
        }`}
      >
        {/* Brand Header */}
        <div className="h-16 flex items-center px-4 border-b border-white/[0.08] gap-3">
          <div className="w-9 h-9 rounded-lg bg-[#080B10] border border-[#5EEAD4]/30 text-[#6EE7B7] flex items-center justify-center font-bold text-sm shrink-0 relative overflow-hidden">
            <svg viewBox="0 0 24 24" className="w-5 h-5 fill-current text-[#6EE7B7]">
              <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeWidth="1.5" strokeOpacity="0.4" />
              <path d="M12 3v18M3 12h18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
              <circle cx="12" cy="12" r="3" fill="currentColor" />
            </svg>
          </div>

          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-1.5">
              <h1 className="text-sm font-bold text-[#F8FAFC] tracking-tight truncate">
                SmartStock
              </h1>
              <span className="px-1.5 py-0.2 text-[9px] font-semibold rounded bg-[#6EE7B7]/15 text-[#6EE7B7] border border-[#5EEAD4]/30">
                RETAIL
              </span>
            </div>
            <p className="text-[11px] text-[#A1AEBB] font-medium truncate flex items-center gap-1.5 mt-0.5">
              <span className="w-1.5 h-1.5 rounded-full bg-[#6EE7B7]" />
              {currentBusiness?.name || "Retail Workspace"}
            </p>
          </div>
        </div>

        {/* Navigation list */}
        <div className="flex-1 overflow-y-auto py-3 px-3 space-y-4">
          {navSections.map((section, idx) => {
            const filteredItems = section.items.filter((item) => item.roles.includes(role));
            if (filteredItems.length === 0) return null;

            return (
              <div key={idx}>
                <div className="px-3 mb-1.5 flex items-center justify-between">
                  <span className="text-[10px] font-semibold text-[#A1AEBB]/70 uppercase tracking-wider">
                    {section.title}
                  </span>
                </div>
                <div className="space-y-0.5">
                  {filteredItems.map((item) => {
                    const Icon = item.icon;
                    const isActive = currentTab === item.key;
                    return (
                      <button
                        key={item.key}
                        onClick={() => {
                          onSelectTab(item.key);
                          onCloseMobile();
                        }}
                        className={`w-full group flex items-center gap-2.5 px-3 py-2 rounded-lg text-xs transition-colors duration-150 relative active:scale-[0.99] ${
                          isActive
                            ? "bg-white/[0.08] text-[#F8FAFC] font-semibold border border-white/[0.12]"
                            : "text-[#A1AEBB] hover:text-[#F8FAFC] hover:bg-white/[0.04] border border-transparent font-medium"
                        }`}
                      >
                        {isActive && (
                          <span className="absolute left-0 top-1/2 -translate-y-1/2 w-1 h-4 rounded-r-full bg-[#6EE7B7]" />
                        )}
                        <Icon
                          className={`w-4 h-4 shrink-0 transition-colors ${
                            isActive
                              ? "text-[#6EE7B7]"
                              : "text-[#A1AEBB] group-hover:text-[#F8FAFC]"
                          }`}
                        />
                        <span className="truncate flex-1 text-left">{item.label}</span>
                        {item.badge && (
                          <span
                            className={`px-1.5 py-0.2 text-[9px] font-semibold rounded ${
                              isActive
                                ? "bg-[#6EE7B7]/20 text-[#6EE7B7] border border-[#5EEAD4]/40"
                                : "bg-white/[0.06] text-[#A1AEBB] border border-white/10"
                            }`}
                          >
                            {item.badge}
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>

        {/* User Footer */}
        <div className="p-3 border-t border-white/[0.08]">
          <div className="flex items-center gap-2.5 p-2 rounded-xl bg-white/[0.03] border border-white/[0.08]">
            <div className="w-7 h-7 rounded-lg bg-white/[0.08] border border-white/15 text-[#6EE7B7] flex items-center justify-center font-bold text-xs shrink-0">
              {user?.full_name?.charAt(0) || "U"}
            </div>
            <div className="flex-1 min-w-0">
              <div className="text-xs font-bold text-[#F8FAFC] truncate">
                {user?.full_name}
              </div>
              <div className="flex items-center gap-1.5 mt-0.5">
                <span className="px-1.5 py-0.2 text-[9px] font-medium rounded bg-white/[0.06] text-[#A1AEBB] border border-white/10">
                  {role}
                </span>
              </div>
            </div>
            <button
              onClick={logout}
              title={t("logout")}
              className="p-1.5 text-[#A1AEBB] hover:text-[#FB7185] rounded-lg hover:bg-[#FB7185]/10 transition-colors"
            >
              <LogOut className="w-4 h-4" />
            </button>
          </div>
        </div>
      </aside>
    </>
  );
};
