import React from "react";
import { CheckCircle2, AlertTriangle, ShieldAlert, Sparkles } from "lucide-react";
import { FinancialIntelligence } from "../../types";

interface Props {
  intelligence: FinancialIntelligence;
  isKn: boolean;
}

export const FinancialHealthBanner: React.FC<Props> = ({ intelligence, isKn }) => {
  const status = intelligence.health_status;

  const styleMap = {
    HEALTHY: {
      wrap: "bg-[#6EE7B7]/[0.07] border-[#6EE7B7]/25",
      badge: "bg-[#6EE7B7]/15 text-[#6EE7B7] border-[#6EE7B7]/30",
      icon: <CheckCircle2 className="w-4 h-4 text-[#6EE7B7] shrink-0" />,
      label: isKn ? "ಆರೋಗ್ಯಕರ" : "HEALTHY",
    },
    WATCH: {
      wrap: "bg-[#FBBF24]/[0.07] border-[#FBBF24]/25",
      badge: "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/30",
      icon: <AlertTriangle className="w-4 h-4 text-[#FBBF24] shrink-0" />,
      label: isKn ? "ಗಮನಿಸಿ" : "WATCH",
    },
    TIGHT: {
      wrap: "bg-[#FB7185]/[0.08] border-[#FB7185]/30",
      badge: "bg-[#FB7185]/15 text-[#FB7185] border-[#FB7185]/35",
      icon: <ShieldAlert className="w-4 h-4 text-[#FB7185] shrink-0" />,
      label: isKn ? "ಎಚ್ಚರಿಕೆ" : "NEEDS ACTION",
    },
  } as const;

  const cfg = styleMap[status as keyof typeof styleMap] || styleMap.WATCH;
  const headline = isKn ? intelligence.headline_kn : intelligence.headline_en;
  const summary = isKn ? intelligence.summary_kn : intelligence.summary_en;
  const tips = isKn ? intelligence.action_tips_kn : intelligence.action_tips_en;

  return (
    <div className="px-5 sm:px-7 py-4 border-b border-white/[0.08]">
      <div className={`rounded-xl border px-4 py-3.5 ${cfg.wrap}`}>
        <div className="flex flex-col md:flex-row md:items-start justify-between gap-3">
          <div className="flex items-start gap-3 min-w-0">
            <div className="mt-0.5">{cfg.icon}</div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`text-[10px] font-bold uppercase tracking-wider px-2 py-0.5 rounded-md border ${cfg.badge}`}
                >
                  {cfg.label}
                </span>
                <h3 className="text-sm font-bold text-[#F8FAFC] tracking-tight">{headline}</h3>
              </div>
              <p className="text-xs text-[#CBD5E1] mt-1 leading-relaxed">{summary}</p>
            </div>
          </div>

          <div className="shrink-0 flex items-center gap-2 text-[10.5px] font-mono text-[#A1AEBB] bg-[#080B10]/50 border border-white/[0.08] rounded-lg px-2.5 py-1.5 self-start">
            <Sparkles className="w-3.5 h-3.5 text-[#5EEAD4]" />
            <span>
              {isKn ? "ದಾಸ್ತಾನು ಲಾಭ (GMROI)" : "Store GMROI"}:{" "}
              <strong className="text-[#F8FAFC]">{intelligence.store_gmroi.toFixed(1)}×</strong>
            </span>
          </div>
        </div>

        {/* Leakage Alerts */}
        {intelligence.alerts.length > 0 && (
          <div className="mt-3 pt-2.5 border-t border-white/[0.08] flex flex-wrap gap-2">
            {intelligence.alerts.map((alert) => {
              const isCrit = alert.severity === "CRITICAL";
              return (
                <div
                  key={alert.code}
                  title={isKn ? alert.detail_kn : alert.detail_en}
                  className={`text-[11px] px-2.5 py-1 rounded-lg border flex items-center gap-1.5 ${
                    isCrit
                      ? "bg-[#FB7185]/12 border-[#FB7185]/30 text-[#FDA4AF]"
                      : "bg-[#FBBF24]/10 border-[#FBBF24]/25 text-[#FDE68A]"
                  }`}
                >
                  <span
                    className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                      isCrit ? "bg-[#FB7185]" : "bg-[#FBBF24]"
                    }`}
                  />
                  <span className="font-medium">{isKn ? alert.title_kn : alert.title_en}</span>
                </div>
              );
            })}
          </div>
        )}

        {/* Practical Shop Action Tips */}
        {tips.length > 0 && (
          <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-[11px] text-[#A1AEBB]">
            {tips.map((tip, idx) => (
              <span key={idx} className="inline-flex items-center gap-1.5">
                <span className="text-[#5EEAD4] font-bold">•</span>
                <span>{tip}</span>
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
