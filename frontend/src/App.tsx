import React, { useState, useEffect, Suspense, lazy, Component, ReactNode } from "react";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { LanguageProvider } from "./context/LanguageContext";
import { ThemeProvider } from "./context/ThemeContext";
import { OfflineSyncProvider } from "./context/OfflineSyncContext";

import { Sidebar, NavItemKey } from "./components/Sidebar";
import { Header } from "./components/Header";
import { BottomNav } from "./components/common/BottomNav";
import { MobileMoreMenu } from "./components/common/MobileMoreMenu";
import { FloatingAiLauncher } from "./components/ai/FloatingAiLauncher";
import { AIModeType, InvitationPreview } from "./types";
import { api } from "./services/api";
import { getErrorMessage } from "./utils/errors";

// Route-level code splitting via React.lazy
const LandingPage = lazy(() => import("./pages/LandingPage").then((m) => ({ default: m.LandingPage })));
const DashboardPage = lazy(() => import("./pages/DashboardPage").then((m) => ({ default: m.DashboardPage })));
const POSPage = lazy(() => import("./pages/POSPage").then((m) => ({ default: m.POSPage })));
const ProductsPage = lazy(() => import("./pages/ProductsPage").then((m) => ({ default: m.ProductsPage })));
const InventoryPage = lazy(() => import("./pages/InventoryPage").then((m) => ({ default: m.InventoryPage })));
const PurchasesPage = lazy(() => import("./pages/PurchasesPage").then((m) => ({ default: m.PurchasesPage })));
const SuppliersPage = lazy(() => import("./pages/SuppliersPage").then((m) => ({ default: m.SuppliersPage })));
const SalesHistoryPage = lazy(() => import("./pages/SalesHistoryPage").then((m) => ({ default: m.SalesHistoryPage })));
const CustomersPage = lazy(() => import("./pages/CustomersPage").then((m) => ({ default: m.CustomersPage })));
const ExpensesPage = lazy(() => import("./pages/ExpensesPage").then((m) => ({ default: m.ExpensesPage })));
const AnalyticsPage = lazy(() => import("./pages/AnalyticsPage").then((m) => ({ default: m.AnalyticsPage })));
const ForecastingPage = lazy(() => import("./pages/ForecastingPage").then((m) => ({ default: m.ForecastingPage })));
const ReorderPage = lazy(() => import("./pages/ReorderPage").then((m) => ({ default: m.ReorderPage })));
const StockAgeingPage = lazy(() => import("./pages/StockAgeingPage").then((m) => ({ default: m.StockAgeingPage })));
const ReconciliationPage = lazy(() => import("./pages/ReconciliationPage").then((m) => ({ default: m.ReconciliationPage })));
const SimulatorPage = lazy(() => import("./pages/SimulatorPage").then((m) => ({ default: m.SimulatorPage })));
const AgentPage = lazy(() => import("./pages/AgentPage").then((m) => ({ default: m.AgentPage })));
const AnomaliesPage = lazy(() => import("./pages/AnomaliesPage").then((m) => ({ default: m.AnomaliesPage })));
const SyncStatusPage = lazy(() => import("./pages/SyncStatusPage").then((m) => ({ default: m.SyncStatusPage })));
const StaffPage = lazy(() => import("./pages/StaffPage").then((m) => ({ default: m.StaffPage })));
const AuditPage = lazy(() => import("./pages/AuditPage").then((m) => ({ default: m.AuditPage })));
const SettingsPage = lazy(() => import("./pages/SettingsPage").then((m) => ({ default: m.SettingsPage })));

const ALLOWED_ROLES_BY_TAB: Record<NavItemKey, string[]> = {
  overview: ["OWNER", "MANAGER", "CASHIER"],
  pos: ["OWNER", "MANAGER", "CASHIER"],
  products: ["OWNER", "MANAGER", "CASHIER"],
  categories: ["OWNER", "MANAGER", "CASHIER"],
  inventory: ["OWNER", "MANAGER"],
  purchases: ["OWNER", "MANAGER"],
  suppliers: ["OWNER", "MANAGER"],
  sales: ["OWNER", "MANAGER", "CASHIER"],
  customers: ["OWNER", "MANAGER", "CASHIER"],
  expenses: ["OWNER", "MANAGER"],
  analytics: ["OWNER", "MANAGER"],
  forecasting: ["OWNER", "MANAGER"],
  reorder: ["OWNER", "MANAGER"],
  "stock-ageing": ["OWNER", "MANAGER"],
  reconciliation: ["OWNER", "MANAGER"],
  simulator: ["OWNER", "MANAGER"],
  agent: ["OWNER", "MANAGER", "CASHIER"],
  anomalies: ["OWNER", "MANAGER"],
  sync: ["OWNER", "MANAGER", "CASHIER"],
  staff: ["OWNER"],
  audit: ["OWNER", "MANAGER"],
  settings: ["OWNER"],
};

class AppErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, { hasError: boolean; message: string }> {
  constructor(props: { children: ReactNode; resetKey?: string }) {
    super(props);
    this.state = { hasError: false, message: "" };
  }
  static getDerivedStateFromError(error: Error) {
    return { hasError: true, message: error?.message || "Unexpected rendering error" };
  }
  componentDidUpdate(prevProps: { resetKey?: string }) {
    if (prevProps.resetKey !== this.props.resetKey && this.state.hasError) {
      this.setState({ hasError: false, message: "" });
    }
  }
  render() {
    if (this.state.hasError) {
      return (
        <div className="p-6 rounded-2xl bg-slate-900/90 border border-rose-500/30 text-slate-100 space-y-3">
          <h2 className="text-base font-bold text-rose-300">Something went wrong displaying this view</h2>
          <p className="text-xs text-slate-300">{this.state.message}</p>
          <button
            type="button"
            onClick={() => this.setState({ hasError: false, message: "" })}
            className="px-4 py-2 rounded-xl bg-emerald-500 text-slate-950 font-bold text-xs"
          >
            Retry View
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

const PageLoaderFallback: React.FC = () => (
  <div className="min-h-[240px] flex items-center justify-center text-xs text-slate-400">
    Loading module...
  </div>
);

const MainLayout: React.FC = () => {
  const { isAuthenticated, isLoading, user, currentBusiness, acceptInvitation } = useAuth();
  const [currentTab, setCurrentTab] = useState<NavItemKey>("overview");
  const activeRole = currentBusiness?.role || "CASHIER";
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [aiPromptRequest, setAiPromptRequest] = useState<{
    text: string;
    mode?: AIModeType;
    nonce: number;
  } | null>(null);
  const [pendingInviteToken, setPendingInviteToken] = useState<string | null>(() => {
    return new URLSearchParams(window.location.search).get("invite");
  });
  const [pendingInvitePreview, setPendingInvitePreview] = useState<InvitationPreview | null>(null);
  const [acceptingInvite, setAcceptingInvite] = useState(false);
  const [inviteError, setInviteError] = useState<string | null>(null);

  useEffect(() => {
    if (!isAuthenticated || !pendingInviteToken) {
      setPendingInvitePreview(null);
      return;
    }
    let cancelled = false;
    api.previewInvitation(pendingInviteToken)
      .then((res) => {
        if (!cancelled) setPendingInvitePreview(res);
      })
      .catch((err: unknown) => {
        if (!cancelled) setInviteError(getErrorMessage(err, "Invitation invalid or expired."));
      });
    return () => {
      cancelled = true;
    };
  }, [isAuthenticated, pendingInviteToken]);

  const dismissPendingInvite = () => {
    setPendingInviteToken(null);
    setPendingInvitePreview(null);
    setInviteError(null);
    window.history.replaceState({}, "", window.location.pathname);
  };

  const handleAcceptAuthenticatedInvite = async () => {
    if (!pendingInviteToken) return;
    setAcceptingInvite(true);
    setInviteError(null);
    try {
      await acceptInvitation({ token: pendingInviteToken });
      dismissPendingInvite();
      setCurrentTab("overview");
    } catch (err: unknown) {
      setInviteError(getErrorMessage(err, "Could not accept invitation."));
    } finally {
      setAcceptingInvite(false);
    }
  };

  useEffect(() => {
    const allowedRoles = ALLOWED_ROLES_BY_TAB[currentTab] || ["OWNER"];
    if (currentBusiness?.role && !allowedRoles.includes(currentBusiness.role)) {
      setCurrentTab("overview");
    }
  }, [currentBusiness?.role, currentTab]);

  if (isLoading) {
    return (
      <div className="min-h-screen bg-slate-900 flex items-center justify-center text-white text-sm animate-pulse">
        Initializing SmartStock Retail Engine...
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <Suspense fallback={<PageLoaderFallback />}>
        <LandingPage />
      </Suspense>
    );
  }

  const renderContent = () => {
    const allowedRoles = ALLOWED_ROLES_BY_TAB[currentTab] || ["OWNER"];
    if (!allowedRoles.includes(activeRole)) {
      return (
        <div className="p-6 rounded-2xl bg-slate-900/80 border border-amber-500/30 text-slate-100 space-y-3">
          <h2 className="text-base font-bold text-amber-300">Access Restricted</h2>
          <p className="text-xs text-slate-300">
            Your role ({activeRole}) does not have permission to open this module.
          </p>
          <button
            type="button"
            onClick={() => setCurrentTab("overview")}
            className="px-4 py-2 rounded-xl bg-emerald-500 text-slate-950 font-bold text-xs"
          >
            Return to Dashboard
          </button>
        </div>
      );
    }

    switch (currentTab) {
      case "overview":
        return <DashboardPage onNavigate={setCurrentTab} />;
      case "pos":
        return <POSPage />;
      case "products":
        return <ProductsPage initialTab="CATALOGUE" />;
      case "categories":
        return <ProductsPage initialTab="CATEGORIES" />;
      case "inventory":
        return <InventoryPage />;
      case "purchases":
        return <PurchasesPage />;
      case "suppliers":
        return <SuppliersPage onNavigate={(tab) => setCurrentTab(tab as NavItemKey)} />;
      case "sales":
        return <SalesHistoryPage />;
      case "customers":
        return <CustomersPage />;
      case "expenses":
        return <ExpensesPage />;
      case "analytics":
        return <AnalyticsPage />;
      case "forecasting":
        return <ForecastingPage onNavigateTab={(tab) => setCurrentTab(tab as NavItemKey)} />;
      case "reorder":
        return <ReorderPage onNavigateTab={(tab) => setCurrentTab(tab as NavItemKey)} />;
      case "stock-ageing":
        return <StockAgeingPage />;
      case "reconciliation":
        return <ReconciliationPage />;
      case "simulator":
        return <SimulatorPage onNavigateTab={(tab) => setCurrentTab(tab as NavItemKey)} />;
      case "agent":
        return (
          <AgentPage
            onNavigateTab={(tab) => setCurrentTab(tab as NavItemKey)}
            externalPromptRequest={aiPromptRequest}
          />
        );
      case "anomalies":
        return <AnomaliesPage onNavigateTab={(tab) => setCurrentTab(tab as NavItemKey)} />;
      case "sync":
        return <SyncStatusPage />;
      case "staff":
        return <StaffPage />;
      case "audit":
        return <AuditPage />;
      case "settings":
        return <SettingsPage />;
      default:
        return <DashboardPage onNavigate={setCurrentTab} />;
    }
  };

  return (
    <div className="min-h-screen bg-[#080B10] text-[#F8FAFC] flex relative overflow-x-hidden selection:bg-[#5EEAD4]/20 selection:text-[#6EE7B7]">
      {/* Subtle Top-Down Vignette Depth (Static, High Performance) */}
      <div className="fixed top-0 inset-x-0 h-48 bg-gradient-to-b from-white/[0.02] to-transparent pointer-events-none z-0" />

      {/* Floating Sidebar Navigation (Apple visionOS/macOS Floating Dock for Desktop >=1024px) */}
      <Sidebar
        currentTab={currentTab}
        onSelectTab={setCurrentTab}
        isOpenMobile={false}
        onCloseMobile={() => setMobileMenuOpen(false)}
      />

      {/* Main Content Area (Detached Floating Island Offset on Desktop, Android Fluid on Mobile) */}
      <div className="flex-1 lg:pl-[17.5rem] flex flex-col min-w-0 z-10 relative pr-0 sm:pr-4 pb-[calc(4.5rem+env(safe-area-inset-bottom,0px))] lg:pb-6">
        <Header onToggleMobileMenu={() => setMobileMenuOpen(true)} onNavigate={setCurrentTab} />
        <main className="flex-1 p-2.5 sm:p-5 lg:p-6 max-w-7xl mx-auto w-full">
          <AppErrorBoundary resetKey={currentTab}>
            <Suspense fallback={<PageLoaderFallback />}>
              <div key={currentTab} className="animate-liquid-enter">
                {renderContent()}
              </div>
            </Suspense>
          </AppErrorBoundary>
        </main>
      </div>

      {/* Dedicated Android-style Fixed Bottom Navigation Bar (<1024px) */}
      <BottomNav
        currentTab={currentTab}
        onSelectTab={setCurrentTab}
        onOpenMoreMenu={() => setMobileMenuOpen(true)}
        isMoreMenuOpen={mobileMenuOpen}
      />

      {/* Mobile Categorized More Menu Bottom Sheet (<1024px) */}
      <MobileMoreMenu
        isOpen={mobileMenuOpen}
        onClose={() => setMobileMenuOpen(false)}
        currentTab={currentTab}
        onSelectTab={setCurrentTab}
      />

      {/* Pending Store Invitation Confirmation Modal for Logged-In Users */}
      {pendingInviteToken && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
          <div className="bg-slate-900 border border-emerald-500/30 rounded-2xl max-w-md w-full p-6 shadow-2xl space-y-4">
            <h3 className="text-lg font-bold text-white">Store Invitation Confirmation</h3>
            {pendingInvitePreview ? (
              <p className="text-xs text-slate-300 leading-relaxed">
                Signed in as <strong>{user?.email}</strong>. Accept invitation to join{" "}
                <strong>{pendingInvitePreview.business_name}</strong> as{" "}
                <strong>{pendingInvitePreview.role}</strong>?
              </p>
            ) : (
              <p className="text-xs text-slate-300">Verifying store invitation...</p>
            )}
            {inviteError && (
              <div className="p-2.5 rounded-lg bg-rose-500/15 border border-rose-500/30 text-rose-300 text-xs">
                {inviteError}
              </div>
            )}
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={dismissPendingInvite}
                className="px-4 py-2 rounded-lg border border-slate-700 text-xs text-slate-300 hover:bg-slate-800"
              >
                Dismiss
              </button>
              {pendingInvitePreview && pendingInvitePreview.status === "PENDING" && (
                <button
                  type="button"
                  disabled={acceptingInvite}
                  onClick={handleAcceptAuthenticatedInvite}
                  className="px-4 py-2 rounded-lg bg-emerald-500 hover:bg-emerald-600 text-slate-950 font-bold text-xs disabled:opacity-50"
                >
                  {acceptingInvite ? "Joining..." : "Accept & Join Store"}
                </button>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Persistent SmartStock AI Ultra Floating Launcher on non-AI tabs */}
      <FloatingAiLauncher
        visible={currentTab !== "agent"}
        onExpandWorkspace={(prompt, mode) => {
          if (prompt) {
            setAiPromptRequest({ text: prompt, mode, nonce: Date.now() });
          }
          setCurrentTab("agent");
        }}
      />
    </div>
  );
};

export default function App() {
  return (
    <AppErrorBoundary>
      <ThemeProvider>
        <LanguageProvider>
          <AuthProvider>
            <OfflineSyncProvider>
              <MainLayout />
            </OfflineSyncProvider>
          </AuthProvider>
        </LanguageProvider>
      </ThemeProvider>
    </AppErrorBoundary>
  );
}
