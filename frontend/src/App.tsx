import React, { useState, useEffect } from "react";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { LanguageProvider, useLanguage } from "./context/LanguageContext";
import { ThemeProvider } from "./context/ThemeContext";
import { OfflineSyncProvider } from "./context/OfflineSyncContext";

import { Sidebar, NavItemKey } from "./components/Sidebar";
import { Header } from "./components/Header";
import { BottomNav } from "./components/common/BottomNav";
import { MobileMoreMenu } from "./components/common/MobileMoreMenu";
import { FloatingAiLauncher } from "./components/ai/FloatingAiLauncher";
import { AIModeType, InvitationPreview } from "./types";
import { api } from "./services/api";

// Pages
import { LandingPage } from "./pages/LandingPage";
import { DashboardPage } from "./pages/DashboardPage";
import { POSPage } from "./pages/POSPage";
import { ProductsPage } from "./pages/ProductsPage";
import { InventoryPage } from "./pages/InventoryPage";
import { PurchasesPage } from "./pages/PurchasesPage";
import { SuppliersPage } from "./pages/SuppliersPage";
import { SalesHistoryPage } from "./pages/SalesHistoryPage";
import { CustomersPage } from "./pages/CustomersPage";
import { ExpensesPage } from "./pages/ExpensesPage";
import { AnalyticsPage } from "./pages/AnalyticsPage";
import { ForecastingPage } from "./pages/ForecastingPage";
import { ReorderPage } from "./pages/ReorderPage";
import { StockAgeingPage } from "./pages/StockAgeingPage";
import { ReconciliationPage } from "./pages/ReconciliationPage";
import { SimulatorPage } from "./pages/SimulatorPage";
import { AgentPage } from "./pages/AgentPage";
import { AnomaliesPage } from "./pages/AnomaliesPage";
import { SyncStatusPage } from "./pages/SyncStatusPage";
import { StaffPage } from "./pages/StaffPage";
import { AuditPage } from "./pages/AuditPage";
import { SettingsPage } from "./pages/SettingsPage";

const MainLayout: React.FC = () => {
  const { isAuthenticated, isLoading, user, acceptInvitation } = useAuth();
  const [currentTab, setCurrentTab] = useState<NavItemKey>("overview");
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
      .catch((err: any) => {
        if (!cancelled) setInviteError(err.message || "Invitation invalid or expired.");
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
    } catch (err: any) {
      setInviteError(err.message || "Could not accept invitation.");
    } finally {
      setAcceptingInvite(false);
    }
  };

  if (isLoading) {
    return (
      <div className="min-h-screen bg-slate-900 flex items-center justify-center text-white text-sm animate-pulse">
        Initializing SmartStock Retail Engine...
      </div>
    );
  }

  if (!isAuthenticated) {
    return <LandingPage />;
  }

  const renderContent = () => {
    switch (currentTab) {
      case "overview":
        return <DashboardPage onNavigate={setCurrentTab} />;
      case "pos":
        return <POSPage />;
      case "products":
        return <ProductsPage />;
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
          <div key={currentTab} className="animate-liquid-enter">
            {renderContent()}
          </div>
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
    <ThemeProvider>
      <LanguageProvider>
        <AuthProvider>
          <OfflineSyncProvider>
            <MainLayout />
          </OfflineSyncProvider>
        </AuthProvider>
      </LanguageProvider>
    </ThemeProvider>
  );
}
