import React, { useState, useEffect } from "react";
import {
  Store, ShieldCheck, TrendingUp, BarChart2, Cpu, CheckCircle2,
  Lock, ArrowRight, Globe
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { useLanguage } from "../context/LanguageContext";
import { api } from "../services/api";
import { InvitationPreview } from "../types";
import { getErrorMessage } from "../utils/errors";

export const LandingPage: React.FC = () => {
  const { login, register, acceptInvitation } = useAuth();
  const { language, setLanguage, t } = useLanguage();

  const [inviteToken, setInviteToken] = useState<string | null>(() => {
    const params = new URLSearchParams(window.location.search);
    return params.get("invite");
  });
  const [invitePreview, setInvitePreview] = useState<InvitationPreview | null>(null);
  const [inviteExistingMode, setInviteExistingMode] = useState(false);

  const [isRegisterMode, setIsRegisterMode] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [businessName, setBusinessName] = useState("");
  const [city, setCity] = useState("Haveri");
  const [district, setDistrict] = useState("Haveri");
  const [gstin, setGstin] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!inviteToken) {
      setInvitePreview(null);
      return;
    }
    let cancelled = false;
    api.previewInvitation(inviteToken)
      .then((preview) => {
        if (!cancelled) {
          setInvitePreview(preview);
          setFullName(preview.full_name || "");
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(getErrorMessage(err, "Invalid or expired staff invitation link."));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [inviteToken]);

  const clearInviteQuery = () => {
    setInviteToken(null);
    setInvitePreview(null);
    window.history.replaceState({}, "", window.location.pathname);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);

    try {
      if (inviteToken) {
        if (inviteExistingMode) {
          await login(email, password);
          return;
        }
        await acceptInvitation({
          token: inviteToken,
          full_name: fullName || undefined,
          password,
        });
        clearInviteQuery();
      } else if (isRegisterMode) {
        await register({
          email,
          password,
          full_name: fullName,
          phone,
          business_name: businessName,
          city,
          district,
          state: "Karnataka",
          gstin: gstin || undefined,
        });
      } else {
        await login(email, password);
      }
    } catch (err: unknown) {
      setError(getErrorMessage(err, "Authentication failed. Please verify credentials."));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#080B10] text-[#F8FAFC] flex flex-col justify-between relative overflow-x-hidden selection:bg-[#5EEAD4]/30 selection:text-[#6EE7B7]">
      {/* Clean Subtle Top Vignette */}
      <div className="fixed top-0 left-0 right-0 h-48 bg-gradient-to-b from-white/[0.02] to-transparent pointer-events-none z-0" />

      {/* Top Bar */}
      <header className="max-w-7xl w-full mx-auto px-6 py-5 flex items-center justify-between relative z-10">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-white/[0.04] border border-white/10 text-[#6EE7B7] flex items-center justify-center font-black text-sm shrink-0">
            <svg viewBox="0 0 24 24" className="w-5 h-5 fill-current text-[#6EE7B7]">
              <circle cx="12" cy="12" r="9" fill="none" stroke="currentColor" strokeWidth="1.5" strokeOpacity="0.4" />
              <path d="M12 3v18M3 12h18" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
              <circle cx="12" cy="12" r="3" fill="currentColor" />
            </svg>
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-lg font-extrabold tracking-tight text-[#F8FAFC]">SmartStock</span>
              <span className="px-2 py-0.5 text-[10px] font-mono font-medium bg-white/[0.06] text-[#A1AEBB] border border-white/10 rounded-md">
                Production
              </span>
            </div>
            <div className="text-[11px] text-[#A1AEBB]">Karnataka Retail Platform</div>
          </div>
        </div>

        <div className="flex items-center gap-3">
          <button
            onClick={() => setLanguage(language === "en" ? "kn" : "en")}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-xl liquid-pill text-[#A1AEBB] hover:text-[#F8FAFC] transition-all active:scale-[0.98]"
          >
            <Globe className="w-3.5 h-3.5 text-[#5EEAD4]" />
            <span>{language === "en" ? "ಕನ್ನಡಕ್ಕೆ ಬದಲಿಸಿ" : "English"}</span>
          </button>
        </div>
      </header>

      {/* Main Split Hero & Login */}
      <main className="max-w-7xl w-full mx-auto px-6 py-8 grid grid-cols-1 lg:grid-cols-12 gap-12 items-center flex-1 relative z-10">
        {/* Left Column: Product Value Props */}
        <div className="lg:col-span-7 space-y-6">
          <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-[#6EE7B7]/10 border border-[#5EEAD4]/30 text-[#6EE7B7] text-xs font-semibold">
            <ShieldCheck className="w-4 h-4 text-[#5EEAD4]" />
            <span>Strict Tenant Isolation • Real Business Data Only</span>
          </div>

          <h1 className="text-3xl sm:text-5xl font-extrabold tracking-tight text-[#F8FAFC] leading-tight">
            Intelligent Inventory & Retail Decision Platform
          </h1>

          <p className="text-base text-[#A1AEBB] leading-relaxed max-w-2xl">
            Built specifically for independent shopkeepers in Haveri district and across Karnataka. 
            Replace guessing with deterministic stockout warnings, fast barcode billing, explainable reorder intelligence, 
            and auditable financial accounting.
          </p>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 pt-2">
            <div className="p-4 rounded-2xl liquid-glass-interactive flex items-start gap-3">
              <div className="w-8 h-8 rounded-xl bg-[#6EE7B7]/15 text-[#6EE7B7] border border-[#5EEAD4]/40 flex items-center justify-center shrink-0 mt-0.5">
                <Store className="w-4 h-4" />
              </div>
              <div>
                <h4 className="text-xs font-bold text-[#F8FAFC]">Strictly Private Dashboards</h4>
                <p className="text-[11px] text-[#A1AEBB] mt-0.5">Every shopkeeper gets an isolated, private workspace. Zero cross-shop data leakage.</p>
              </div>
            </div>

            <div className="p-4 rounded-2xl liquid-glass-interactive flex items-start gap-3">
              <div className="w-8 h-8 rounded-xl bg-[#7DD3FC]/15 text-[#7DD3FC] border border-[#7DD3FC]/40 flex items-center justify-center shrink-0 mt-0.5">
                <TrendingUp className="w-4 h-4" />
              </div>
              <div>
                <h4 className="text-xs font-bold text-[#F8FAFC]">Real Data & Honest ML</h4>
                <p className="text-[11px] text-[#A1AEBB] mt-0.5">Zero fabricated numbers. True demand forecasting only when 14+ days of sales records exist.</p>
              </div>
            </div>

            <div className="p-4 rounded-2xl liquid-glass-interactive flex items-start gap-3">
              <div className="w-8 h-8 rounded-xl bg-[#FBBF24]/15 text-[#FBBF24] border border-[#FBBF24]/40 flex items-center justify-center shrink-0 mt-0.5">
                <BarChart2 className="w-4 h-4" />
              </div>
              <div>
                <h4 className="text-xs font-bold text-[#F8FAFC]">Traceable Ledger Accounting</h4>
                <p className="text-[11px] text-[#A1AEBB] mt-0.5">Immutable stock movement logs. COGS and gross margins reconcile with real purchases.</p>
              </div>
            </div>

            <div className="p-4 rounded-2xl liquid-glass-interactive flex items-start gap-3">
              <div className="w-8 h-8 rounded-xl bg-[#A78BFA]/15 text-[#A78BFA] border border-[#A78BFA]/40 flex items-center justify-center shrink-0 mt-0.5">
                <Cpu className="w-4 h-4" />
              </div>
              <div>
                <h4 className="text-xs font-bold text-[#F8FAFC]">Offline Sync & PWA</h4>
                <p className="text-[11px] text-[#A1AEBB] mt-0.5">Continue billing during network outages. Local queue synchronizes idempotently.</p>
              </div>
            </div>
          </div>
        </div>

        {/* Right Column: Auth Card */}
        <div className="lg:col-span-5">
          <div className="liquid-glass-elevated p-6 sm:p-8 shadow-2xl relative">
            <div className="mb-6">
              <h2 className="text-xl font-bold text-[#F8FAFC]">
                {inviteToken
                  ? inviteExistingMode
                    ? "Sign In to Accept Invitation"
                    : "Accept Store Invitation"
                  : isRegisterMode
                  ? "Register Your Business"
                  : "Shopkeeper Login"}
              </h2>
              <p className="text-xs text-[#A1AEBB] mt-1">
                {inviteToken
                  ? invitePreview
                    ? `Joining ${invitePreview.business_name} as ${invitePreview.role} (${invitePreview.masked_email})`
                    : "Verify your store staff invitation below."
                  : isRegisterMode
                  ? "Create your private shop workspace and start managing inventory."
                  : "Enter your registered credentials to access your private store dashboard."}
              </p>
            </div>

            {inviteToken && invitePreview && (
              <div className="mb-4 p-3 rounded-xl bg-[#6EE7B7]/10 border border-[#5EEAD4]/30 text-xs space-y-1">
                <div className="font-semibold text-[#6EE7B7]">
                  Store: {invitePreview.business_name} • Role: {invitePreview.role}
                </div>
                <div className="text-[11px] text-[#A1AEBB]">
                  Status: {invitePreview.status} • Email: {invitePreview.masked_email}
                </div>
              </div>
            )}

            {error && (
              <div className="mb-4 p-3 rounded-xl bg-[#FB7185]/15 border border-[#FB7185]/40 text-[#FB7185] text-xs">
                {error}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-4">
              {inviteToken && !inviteExistingMode && (
                <div>
                  <label className="block text-xs font-semibold text-[#A1AEBB] mb-1">
                    Full Name *
                  </label>
                  <input
                    type="text"
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Confirm your full name"
                    className="w-full px-3 py-2 text-xs liquid-input text-[#F8FAFC]"
                  />
                </div>
              )}

              {!inviteToken && isRegisterMode && (
                <>
                  <div>
                    <label className="block text-xs font-semibold text-[#A1AEBB] mb-1">
                      Shop / Business Name *
                    </label>
                    <input
                      type="text"
                      required
                      value={businessName}
                      onChange={(e) => setBusinessName(e.target.value)}
                      placeholder="e.g. Haveri Kirana & General Store"
                      className="w-full px-3 py-2 text-xs liquid-input text-[#F8FAFC]"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-semibold text-[#A1AEBB] mb-1">
                        Owner Full Name *
                      </label>
                      <input
                        type="text"
                        required
                        value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                        placeholder="e.g. Manjunath Patil"
                        className="w-full px-3 py-2 text-xs liquid-input text-[#F8FAFC]"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-[#A1AEBB] mb-1">
                        Phone Number
                      </label>
                      <input
                        type="text"
                        value={phone}
                        onChange={(e) => setPhone(e.target.value)}
                        placeholder="9845012345"
                        className="w-full px-3 py-2 text-xs liquid-input text-[#F8FAFC]"
                      />
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-semibold text-[#A1AEBB] mb-1">
                        Town / City
                      </label>
                      <input
                        type="text"
                        value={city}
                        onChange={(e) => setCity(e.target.value)}
                        placeholder="Haveri"
                        className="w-full px-3 py-2 text-xs liquid-input text-[#F8FAFC]"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-[#A1AEBB] mb-1">
                        GSTIN (Optional)
                      </label>
                      <input
                        type="text"
                        value={gstin}
                        onChange={(e) => setGstin(e.target.value)}
                        placeholder="29ABCDE1234F1Z5"
                        className="w-full px-3 py-2 text-xs liquid-input text-[#F8FAFC]"
                      />
                    </div>
                  </div>
                </>
              )}

              {(!inviteToken || inviteExistingMode) && (
                <div>
                  <label className="block text-xs font-semibold text-[#A1AEBB] mb-1">
                    Email Address *
                  </label>
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="owner@yourstore.in"
                    className="w-full px-3 py-2 text-xs liquid-input text-[#F8FAFC]"
                  />
                </div>
              )}

              <div>
                <label className="block text-xs font-semibold text-[#A1AEBB] mb-1">
                  {inviteToken && !inviteExistingMode ? "Create Password (min 8 characters) *" : "Password *"}
                </label>
                <input
                  type="password"
                  required
                  minLength={inviteToken && !inviteExistingMode ? 8 : undefined}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••••••"
                  className="w-full px-3 py-2 text-xs liquid-input text-[#F8FAFC]"
                />
              </div>

              <button
                type="submit"
                disabled={loading}
                className="w-full py-2.5 px-4 rounded-xl liquid-btn-primary font-bold text-xs shadow-md transition-all flex items-center justify-center gap-2 mt-2 disabled:opacity-50 active:scale-[0.98]"
              >
                <span>
                  {loading
                    ? "Verifying..."
                    : inviteToken
                    ? inviteExistingMode
                      ? "Sign In & Review Invitation"
                      : "Create Password & Join Store"
                    : isRegisterMode
                    ? "Create Private Shop"
                    : "Sign In to Shop"}
                </span>
                <ArrowRight className="w-4 h-4 text-[#080B10]" />
              </button>
            </form>

            <div className="mt-5 pt-5 border-t border-white/10 text-center space-y-2">
              {inviteToken ? (
                <div className="flex flex-col gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setInviteExistingMode(!inviteExistingMode);
                      setError(null);
                    }}
                    className="text-xs text-[#6EE7B7] font-semibold hover:underline"
                  >
                    {inviteExistingMode
                      ? "New to SmartStock? Create a staff password instead"
                      : "Already have a SmartStock account? Sign In first"}
                  </button>
                  <button
                    type="button"
                    onClick={clearInviteQuery}
                    className="text-[11px] text-[#A1AEBB] hover:text-[#F8FAFC]"
                  >
                    Back to standard login
                  </button>
                </div>
              ) : (
                <button
                  onClick={() => {
                    setIsRegisterMode(!isRegisterMode);
                    setError(null);
                  }}
                  className="text-xs text-[#6EE7B7] font-semibold hover:underline"
                >
                  {isRegisterMode
                    ? "Already have an account? Sign In"
                    : "New retailer? Register your shop on SmartStock"}
                </button>
              )}
            </div>
          </div>
        </div>
      </main>

      {/* Footer */}
      <footer className="max-w-7xl w-full mx-auto px-6 py-6 border-t border-white/10 text-center text-xs text-[#A1AEBB] relative z-10">
        SmartStock Retail Platform • Haveri District, Karnataka • Strict Tenant Isolation • Real Data Only
      </footer>
    </div>
  );
};
