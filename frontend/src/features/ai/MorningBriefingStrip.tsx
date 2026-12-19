import React from "react";
import {
  TrendingUp,
  ShoppingCart,
  Wallet,
  Percent,
  Clock,
  Sparkles,
  ArrowRight,
  Loader2,
} from "lucide-react";
import { AIBriefing, AIModeType } from "../../types";

interface MorningBriefingStripProps {
  briefing: AIBriefing | null;
  loading: boolean;
  isKn: boolean;
  onQuickAsk: (prompt: string, mode?: AIModeType) => void;
}

export const MorningBriefingStrip: React.FC<MorningBriefingStripProps> = ({
  briefing,
  loading,
  isKn,
  onQuickAsk,
}) => {
  const quickActions: Array<{
    id: string;
    label: string;
    sub: string;
    prompt: string;
    mode: AIModeType;
    icon: React.ReactNode;
    accent: string;
  }> = [
    {
      id: "profit",
      label: isKn ? "ಈ ತಿಂಗಳ ಲಾಭ" : "This Month's Profit",
      sub: isKn ? "ಮಾರಾಟ & ನಿವ್ವಳ ಲಾಭ" : "Sales, margin & net profit",
      prompt: isKn ? "ಈ ತಿಂಗಳ ಲಾಭ ಎಷ್ಟು?" : "How much profit did I make this month?",
      mode: "QUICK_ASSIST",
      icon: <TrendingUp className="w-4 h-4 text-emerald-400" />,
      accent: "hover:border-emerald-500/40",
    },
    {
      id: "order",
      label: isKn ? "ಇಂದು ಏನು ಆರ್ಡರ್ ಮಾಡಬೇಕು?" : "What to Order Today",
      sub: isKn ? "ಮುನ್ಸೂಚನೆ + PO ಡ್ರಾಫ್ಟ್" : "Forecast v3 + PO draft",
      prompt: isKn
        ? "ಕಡಿಮೆ ಸ್ಟಾಕ್ ನೋಡಿ ಖರೀದಿ ಆರ್ಡರ್ ಡ್ರಾಫ್ಟ್ ಮಾಡಿ"
        : "Check low stock & prepare a PO draft",
      mode: "AGENT",
      icon: <ShoppingCart className="w-4 h-4 text-sky-400" />,
      accent: "hover:border-sky-500/40",
    },
    {
      id: "khata",
      label: isKn ? "ಖಾತಾ ಬಾಕಿ ಯಾರದು?" : "Who Owes Khata",
      sub: isKn ? "ಬಾಕಿ ಗ್ರಾಹಕರ ಪಟ್ಟಿ" : "Overdue customer dues",
      prompt: isKn ? "ಗ್ರಾಹಕರ ಖಾತಾ ಬಾಕಿ ಎಷ್ಟು ಇದೆ?" : "Show pending customer Khata balances",
      mode: "QUICK_ASSIST",
      icon: <Wallet className="w-4 h-4 text-amber-400" />,
      accent: "hover:border-amber-500/40",
    },
    {
      id: "discount",
      label: isKn ? "10% ಡಿಸ್ಕೌಂಟ್ ಪರೀಕ್ಷಿಸಿ" : "Test 10% Discount",
      sub: isKn ? "500-ರನ್ ಲಾಭ & ಕ್ಯಾಶ್ ಚೆಕ್" : "500-run profit & cash check",
      prompt: isKn
        ? "ನಾನು 10% ಡಿಸ್ಕೌಂಟ್ ಕೊಟ್ಟರೆ ಲಾಭ ಏನಾಗುತ್ತದೆ?"
        : "What if I give a 10% discount on my store?",
      mode: "DEEP_ANALYSIS",
      icon: <Percent className="w-4 h-4 text-purple-400" />,
      accent: "hover:border-purple-500/40",
    },
    {
      id: "expiry",
      label: isKn ? "ಅವಧಿ ಮುಗಿಯುವ ಸ್ಟಾಕ್" : "Expiring Stock",
      sub: isKn ? "ಮುಂದಿನ 30 ದಿನಗಳ ಬ್ಯಾಚ್" : "Batches expiring in 30d",
      prompt: isKn
        ? "ಮುಂದಿನ 30 ದಿನಗಳಲ್ಲಿ ಅವಧಿ ಮುಗಿಯುವ ವಸ್ತುಗಳು ಯಾವುವು?"
        : "Which product batches are expiring in the next 30 days?",
      mode: "QUICK_ASSIST",
      icon: <Clock className="w-4 h-4 text-rose-400" />,
      accent: "hover:border-rose-500/40",
    },
  ];

  const cardPrompts: Record<number, { prompt: string; mode: AIModeType }> = {
    0: {
      prompt: isKn ? "ಇಂದಿನ ಮಾರಾಟ ಮತ್ತು ಲಾಭ ತೋರಿಸಿ" : "Summarize today's sales vs yesterday",
      mode: "QUICK_ASSIST",
    },
    1: {
      prompt: isKn ? "ಈ ತಿಂಗಳ ಲಾಭ ಎಷ್ಟು?" : "How much profit did I make this month?",
      mode: "DEEP_ANALYSIS",
    },
    2: {
      prompt: isKn
        ? "ಕಡಿಮೆ ಸ್ಟಾಕ್ ನೋಡಿ ಖರೀದಿ ಆರ್ಡರ್ ಡ್ರಾಫ್ಟ್ ಮಾಡಿ"
        : "Check low stock & prepare a PO draft",
      mode: "AGENT",
    },
    3: {
      prompt: isKn ? "ಗ್ರಾಹಕರ ಖಾತಾ ಬಾಕಿ ಎಷ್ಟು ಇದೆ?" : "Show pending customer Khata balances",
      mode: "QUICK_ASSIST",
    },
  };

  return (
    <div className="w-full max-w-3xl mx-auto space-y-4">
      {/* Live Proactive Shop Pulse Strip */}
      <div className="rounded-2xl border border-white/[0.08] bg-white/[0.03] p-4 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-emerald-400" />
            <span className="text-xs font-bold uppercase tracking-wider text-emerald-300">
              {isKn ? "ಇಂದಿನ ಅಂಗಡಿ ಸಾರಾಂಶ (Live)" : "Today's Shop Pulse (Live)"}
            </span>
          </div>
          {loading && <Loader2 className="w-3.5 h-3.5 animate-spin text-slate-400" />}
        </div>

        {briefing && briefing.kpis.length > 0 ? (
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
            {briefing.kpis.slice(0, 4).map((kpi, idx) => {
              const target = cardPrompts[idx] || cardPrompts[0];
              return (
                <button
                  key={kpi.label}
                  type="button"
                  onClick={() => onQuickAsk(target.prompt, target.mode)}
                  className="text-left rounded-xl border border-white/[0.07] bg-slate-900/70 hover:bg-slate-800/80 hover:border-emerald-500/35 p-3 transition-all group"
                >
                  <div className="text-[10px] font-medium text-slate-400 truncate">
                    {kpi.label}
                  </div>
                  <div className="text-sm sm:text-base font-bold font-mono text-white mt-0.5 truncate">
                    {kpi.value}
                  </div>
                  {kpi.delta && (
                    <div className="text-[10px] text-slate-400 mt-0.5 truncate flex items-center justify-between">
                      <span className="truncate">{kpi.delta}</span>
                      <ArrowRight className="w-3 h-3 opacity-0 group-hover:opacity-100 text-emerald-400 shrink-0 transition-opacity" />
                    </div>
                  )}
                </button>
              );
            })}
          </div>
        ) : !loading ? (
          <p className="text-xs text-slate-400">
            {isKn
              ? "ನಿಮ್ಮ ಅಂಗಡಿಯ ಲೈವ್ ಡೇಟಾ ಸಿದ್ಧವಾಗಿದೆ — ಕೆಳಗಿನ ಒಂದು ಬಟನ್ ಒತ್ತಿ ಪ್ರಾರಂಭಿಸಿ."
              : "Your live shop data is connected — tap any quick action below to start."}
          </p>
        ) : null}
      </div>

      {/* 5 Bilingual 1-Tap Kirana Quick-Action Buttons */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
        {quickActions.map((act) => (
          <button
            key={act.id}
            type="button"
            onClick={() => onQuickAsk(act.prompt, act.mode)}
            className={`flex items-start gap-3 text-left p-3 rounded-xl border border-white/[0.08] bg-white/[0.02] hover:bg-white/[0.06] transition-all ${act.accent}`}
          >
            <div className="p-2 rounded-lg bg-slate-900/80 border border-white/[0.06] shrink-0">
              {act.icon}
            </div>
            <div className="min-w-0">
              <div className="text-xs font-bold text-slate-100 truncate">{act.label}</div>
              <div className="text-[11px] text-slate-400 truncate mt-0.5">{act.sub}</div>
            </div>
          </button>
        ))}
      </div>
    </div>
  );
};
