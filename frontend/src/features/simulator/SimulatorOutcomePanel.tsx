import React, { useState } from "react";
import { UnifiedSimulationResult } from "../../types";
import { KannadaText } from "../../components/common/KannadaText";
import {
  CheckCircle2,
  AlertTriangle,
  ShieldAlert,
  ShoppingCart,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  Cpu,
  Info,
  Truck,
} from "lucide-react";

interface SimulatorOutcomePanelProps {
  result: UnifiedSimulationResult;
  isKn: boolean;
  onNavigateTab?: (tab: string) => void;
}

const fmtInr = (val: number, signed = false) => {
  const rounded = Math.round(val);
  if (rounded === 0) return "₹0";
  const abs = Math.abs(rounded).toLocaleString("en-IN");
  if (rounded < 0) return `-₹${abs}`;
  if (signed && rounded > 0) return `+₹${abs}`;
  return `₹${abs}`;
};

export const SimulatorOutcomePanel: React.FC<SimulatorOutcomePanelProps> = ({
  result,
  isKn,
  onNavigateTab,
}) => {
  const [showTech, setShowTech] = useState(false);

  const verdictStyle =
    result.verdict === "SAFE"
      ? {
          wrap: "bg-[#6EE7B7]/[0.07] border-[#6EE7B7]/25",
          badge: "bg-[#6EE7B7]/15 text-[#6EE7B7] border-[#6EE7B7]/35",
          icon: <CheckCircle2 className="w-5 h-5 text-[#6EE7B7] shrink-0 mt-0.5" />,
          label: isKn ? "ಸುರಕ್ಷಿತ" : "SAFE TO GO",
        }
      : result.verdict === "CAREFUL"
      ? {
          wrap: "bg-[#FBBF24]/[0.07] border-[#FBBF24]/25",
          badge: "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/35",
          icon: <AlertTriangle className="w-5 h-5 text-[#FBBF24] shrink-0 mt-0.5" />,
          label: isKn ? "ಎಚ್ಚರಿಕೆ" : "BE CAREFUL",
        }
      : {
          wrap: "bg-[#FB7185]/[0.08] border-[#FB7185]/30",
          badge: "bg-[#FB7185]/15 text-[#FB7185] border-[#FB7185]/35",
          icon: <ShieldAlert className="w-5 h-5 text-[#FB7185] shrink-0 mt-0.5" />,
          label: isKn ? "ಹೆಚ್ಚಿನ ಅಪಾಯ" : "HIGH RISK",
        };

  const profitDelta = result.profit.delta_expected;
  const topImpacted = result.impacted_products.slice(0, 12);

  return (
    <div>
      {/* 1. Traffic-Light Verdict Banner */}
      <div className="px-5 sm:px-7 py-4 border-b border-white/[0.08]">
        <div className={`rounded-xl border p-4 space-y-3 ${verdictStyle.wrap}`}>
          <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
            <div className="flex items-start gap-3 min-w-0">
              {verdictStyle.icon}
              <div className="min-w-0">
                <div className="flex items-center gap-2 flex-wrap">
                  <span
                    className={`text-[10px] font-bold px-2 py-0.5 rounded-md border tracking-wider uppercase ${verdictStyle.badge}`}
                  >
                    {verdictStyle.label}
                  </span>
                  <h2 className="text-sm sm:text-base font-bold text-[#F8FAFC] tracking-tight">
                    {result.verdict_title}
                  </h2>
                </div>
                <p className="text-xs text-[#CBD5E1] mt-1 leading-relaxed">
                  {result.verdict_summary}
                </p>
              </div>
            </div>

            {onNavigateTab && result.stockout_items_count > 0 && (
              <button
                type="button"
                onClick={() => onNavigateTab("reorder")}
                className="liquid-btn-primary inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs font-bold shrink-0 self-start"
              >
                <ShoppingCart className="w-3.5 h-3.5" />
                <span>{isKn ? "ಮುಂಗಡ ಆರ್ಡರ್ ಮಾಡಿ" : "Prepare Reorder"}</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          {result.break_even_warning && (
            <div className="rounded-lg bg-[#FB7185]/12 border border-[#FB7185]/30 px-3 py-2 text-xs font-medium text-[#FDA4AF] flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 text-[#FB7185] shrink-0 mt-0.5" />
              <span>{result.break_even_warning}</span>
            </div>
          )}

          {result.action_tips.length > 0 && (
            <div className="flex flex-wrap gap-x-4 gap-y-1.5 pt-1 border-t border-white/[0.08] text-[11px] text-[#CBD5E1]">
              {result.action_tips.map((tip, idx) => (
                <span key={idx} className="inline-flex items-center gap-1.5">
                  <span className="text-[#5EEAD4] font-bold">•</span>
                  <span>{tip}</span>
                </span>
              ))}
            </div>
          )}

          <div className="flex items-center gap-1.5 text-[10.5px] text-[#A1AEBB]/80">
            <Info className="w-3.5 h-3.5 shrink-0" />
            <span>{result.assumptions_note}</span>
          </div>
        </div>
      </div>

      {/* 2. Calm 3-Number Outcome Strip */}
      <div className="grid grid-cols-1 sm:grid-cols-3 divide-y sm:divide-y-0 sm:divide-x divide-white/[0.08] border-b border-white/[0.08]">
        {/* Col 1: Expected Profit Impact */}
        <div className="px-5 sm:px-6 py-4 flex flex-col justify-between min-w-0">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[#A1AEBB]">
              {isKn ? "ಅಂದಾಜು ಲಾಭ ಬದಲಾವಣೆ" : "Expected Profit Impact"}
            </span>
            <span
              className={`text-[11px] font-mono font-semibold tabular-nums ${
                Math.round(profitDelta) > 0
                  ? "text-[#6EE7B7]"
                  : Math.round(profitDelta) < 0
                  ? "text-[#FB7185]"
                  : "text-[#A1AEBB]"
              }`}
            >
              {result.profit.delta_percent > 0 ? "+" : ""}
              {Math.abs(result.profit.delta_percent) < 0.05 ? "0" : result.profit.delta_percent}%
            </span>
          </div>
          <div
            className={`text-2xl sm:text-[28px] font-extrabold font-mono tracking-tight tabular-nums mt-1.5 ${
              Math.round(profitDelta) > 0
                ? "text-[#6EE7B7]"
                : Math.round(profitDelta) < 0
                ? "text-[#FB7185]"
                : "text-[#F8FAFC]"
            }`}
          >
            {fmtInr(profitDelta, true)}
          </div>
          <div className="mt-2.5 grid grid-cols-3 gap-1.5 text-center rounded-lg bg-[#080B10]/55 border border-white/[0.06] py-1.5 px-2 tabular-nums">
            <div>
              <div className="text-[9.5px] text-[#A1AEBB]">{isKn ? "ಕನಿಷ್ಠ" : "Worst"}</div>
              <div className="text-[11px] font-mono font-semibold text-[#CBD5E1]">
                {fmtInr(result.profit.p10_worst)}
              </div>
            </div>
            <div className="border-x border-white/[0.08]">
              <div className="text-[9.5px] text-[#7DD3FC] font-semibold">
                {isKn ? "ಸಾಧ್ಯ" : "Expected"}
              </div>
              <div className="text-[11px] font-mono font-bold text-[#F8FAFC]">
                {fmtInr(result.profit.p50_expected)}
              </div>
            </div>
            <div>
              <div className="text-[9.5px] text-[#A1AEBB]">{isKn ? "ಗರಿಷ್ಠ" : "Best"}</div>
              <div className="text-[11px] font-mono font-semibold text-[#6EE7B7]">
                {fmtInr(result.profit.p90_best)}
              </div>
            </div>
          </div>
        </div>

        {/* Col 2: Cash Needed Upfront */}
        <div className="px-5 sm:px-6 py-4 flex flex-col justify-between min-w-0">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[#A1AEBB]">
              {isKn ? "ಬೇಕಾಗುವ ಮುಂಗಡ ಹಣ" : "Cash Needed Upfront"}
            </span>
            <span
              className={`text-[10.5px] font-semibold px-2 py-0.5 rounded-md border tabular-nums whitespace-nowrap ${
                result.cash_flow.cash_status === "SAFE"
                  ? "bg-[#6EE7B7]/12 text-[#6EE7B7] border-[#6EE7B7]/30"
                  : result.cash_flow.cash_status === "TIGHT"
                  ? "bg-[#FBBF24]/12 text-[#FBBF24] border-[#FBBF24]/30"
                  : "bg-[#FB7185]/12 text-[#FB7185] border-[#FB7185]/30"
              }`}
            >
              {result.cash_flow.cash_tight_out_of_10}/10 {isKn ? "ಬಿಗಿ" : "tight"}
            </span>
          </div>
          <div className="text-2xl sm:text-[28px] font-extrabold font-mono text-[#F8FAFC] tracking-tight tabular-nums mt-1.5">
            {fmtInr(result.cash_flow.upfront_cash_needed)}
          </div>
          <p className="mt-2 text-[11px] text-[#A1AEBB] leading-relaxed">
            {result.cash_flow.cash_note}
          </p>
        </div>

        {/* Col 3: Items at Stockout Risk */}
        <div className="px-5 sm:px-6 py-4 flex flex-col justify-between min-w-0">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[10.5px] font-semibold uppercase tracking-[0.06em] text-[#A1AEBB]">
              {isKn ? "ಸ್ಟಾಕ್ ಖಾಲಿಯಾಗುವ ಅಪಾಯ" : "Items at Stockout Risk"}
            </span>
            <span className="text-[10.5px] font-mono text-[#A1AEBB] bg-white/[0.04] border border-white/[0.08] px-2 py-0.5 rounded-md tabular-nums">
              {result.stockout_out_of_10}/10 {isKn ? "ಬಾರಿ" : "runs"}
            </span>
          </div>
          <div className="text-2xl sm:text-[28px] font-extrabold font-mono text-[#F8FAFC] tracking-tight tabular-nums mt-1.5">
            <span
              className={
                result.stockout_items_count > 0 ? "text-[#FBBF24]" : "text-[#6EE7B7]"
              }
            >
              {result.stockout_items_count}
            </span>{" "}
            <span className="text-xs font-sans font-normal text-[#A1AEBB]">
              / {result.total_products_simulated} {isKn ? "ವಸ್ತುಗಳು" : "items"}
            </span>
          </div>
          <div className="mt-2 text-[11px] text-[#A1AEBB] space-y-0.5 tabular-nums">
            <div>
              {isKn ? "ತಪ್ಪಿಹೋಗುವ ಮಾರಾಟ:" : "Lost sales risk:"}{" "}
              <strong className="font-mono text-[#FB7185]">
                {fmtInr(result.lost_sales_from_stockouts)}
              </strong>
            </div>
            {result.spoilage_loss > 0 && (
              <div>
                {isKn ? "ಅವಧಿ ನಷ್ಟ:" : "Expiry risk:"}{" "}
                <strong className="font-mono text-[#A78BFA]">
                  {fmtInr(result.spoilage_loss)}
                </strong>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* 3. Clean 4-Column Most Impacted Products Table */}
      {topImpacted.length > 0 && (
        <div className="border-b border-white/[0.08]">
          <div className="px-5 sm:px-7 py-3.5 border-b border-white/[0.08] flex items-center justify-between gap-2">
            <h3 className="text-sm font-bold text-[#F8FAFC] tracking-tight">
              {isKn ? "ಹೆಚ್ಚು ಪ್ರಭಾವಿತ ವಸ್ತುಗಳು" : "Most Impacted Products"}
            </h3>
            <span className="text-[11px] font-mono text-[#A1AEBB] tabular-nums">
              {isKn
                ? `ಅಗ್ರ ${topImpacted.length} / ${result.total_products_simulated}`
                : `Top ${topImpacted.length} of ${result.total_products_simulated}`}
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-[#080B10]/35 border-b border-white/[0.08] text-[10.5px] text-[#A1AEBB] font-semibold uppercase tracking-[0.08em]">
                <tr>
                  <th className="px-5 sm:px-7 py-2.5">{isKn ? "ವಸ್ತು" : "Product"}</th>
                  <th className="px-3 py-2.5 text-right whitespace-nowrap">
                    {isKn ? "ಸ್ಟಾಕ್ vs ಬೇಡಿಕೆ" : "Stock vs. Demand"}
                  </th>
                  <th className="px-3 py-2.5 text-right whitespace-nowrap">
                    {isKn ? "ಲಾಭ ಬದಲಾವಣೆ" : "Profit Change"}
                  </th>
                  <th className="px-5 sm:px-7 py-2.5 text-right whitespace-nowrap">
                    {isKn ? "ಅಪಾಯ / ಕ್ರಿಯೆ" : "Risk / Action"}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06]">
                {topImpacted.map((item) => (
                  <tr
                    key={item.product_id}
                    className="border-l-2 border-l-transparent hover:border-l-[#5EEAD4]/60 hover:bg-white/[0.025] transition-all"
                  >
                    <td className="px-5 sm:px-7 py-3">
                      <div className="font-semibold text-[#F8FAFC]">
                        <KannadaText text={item.product_name} />
                      </div>
                      <div className="text-[10.5px] text-[#A1AEBB]">{item.category_name}</div>
                    </td>
                    <td className="px-3 py-3 text-right font-mono tabular-nums whitespace-nowrap">
                      <div className="text-[#F8FAFC] font-bold">
                        {item.current_stock} {item.unit}
                        <span className="text-[#A1AEBB] font-normal">
                          {" "}
                          / {item.expected_demand}
                        </span>
                      </div>
                      {item.incoming_po_stock > 0 && (
                        <div className="text-[10px] font-sans text-[#6EE7B7] inline-flex items-center gap-1 justify-end">
                          <Truck className="w-3 h-3" /> +{item.incoming_po_stock}{" "}
                          {isKn ? "ಬರುತ್ತಿದೆ" : "incoming"}
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-3 text-right font-mono font-bold tabular-nums whitespace-nowrap">
                      <span
                        className={
                          Math.round(item.profit_delta_p50) > 0
                            ? "text-[#6EE7B7]"
                            : Math.round(item.profit_delta_p50) < 0
                            ? "text-[#FB7185]"
                            : "text-[#A1AEBB]"
                        }
                      >
                        {fmtInr(item.profit_delta_p50, true)}
                      </span>
                    </td>
                    <td className="px-5 sm:px-7 py-3 text-right whitespace-nowrap">
                      {item.status === "CRITICAL" ? (
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-lg text-[10.5px] font-bold bg-[#FB7185]/14 text-[#FB7185] border border-[#FB7185]/35">
                          {isKn
                            ? `ಆರ್ಡರ್ ${item.reorder_qty_needed} (${item.stockout_out_of_10}/10)`
                            : `Order ${item.reorder_qty_needed} (${item.stockout_out_of_10}/10 risk)`}
                        </span>
                      ) : item.status === "EXPIRY_RISK" ? (
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-lg text-[10.5px] font-bold bg-[#A78BFA]/14 text-[#A78BFA] border border-[#A78BFA]/35">
                          {isKn
                            ? `~${item.spoilage_units} ${item.unit} ಅವಧಿ ಅಪಾಯ`
                            : `~${item.spoilage_units} ${item.unit} may expire`}
                        </span>
                      ) : item.status === "WARNING" ? (
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-lg text-[10.5px] font-bold bg-[#FBBF24]/14 text-[#FBBF24] border border-[#FBBF24]/35">
                          {isKn
                            ? `ಗಮನಿಸಿ (${item.stockout_out_of_10}/10)`
                            : `Watch (${item.stockout_out_of_10}/10 risk)`}
                        </span>
                      ) : (
                        <span className="text-[11px] font-semibold text-[#6EE7B7]">
                          {isKn ? "ಸುರಕ್ಷಿತ" : "Safe"}
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* 4. Collapsed Technical Diagnostics Accordion */}
      <div className="bg-[#080B10]/25">
        <button
          type="button"
          onClick={() => setShowTech((v) => !v)}
          className="w-full px-5 sm:px-7 py-3 flex items-center justify-between text-xs font-semibold text-[#A1AEBB] hover:text-[#F8FAFC] transition-colors"
        >
          <span className="flex items-center gap-2">
            <Cpu className="w-3.5 h-3.5 text-[#A78BFA]" />
            <span>
              {isKn ? "ತಾಂತ್ರಿಕ ವಿವರಗಳು" : "Technical Simulation Details"} (
              {result.diagnostics.monte_carlo_trials} Monte Carlo ·{" "}
              {result.diagnostics.runtime_ms} ms)
            </span>
          </span>
          {showTech ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
        </button>

        {showTech && (
          <div className="px-5 sm:px-7 pb-4 pt-1 grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs font-mono">
            <div className="p-2.5 rounded-xl bg-[#080B10]/60 border border-white/[0.08]">
              <div className="text-[10px] font-sans text-[#A1AEBB]">Auto Avg Elasticity</div>
              <div className="font-bold text-[#F8FAFC] mt-0.5">
                {result.diagnostics.avg_elasticity_applied}
              </div>
            </div>
            <div className="p-2.5 rounded-xl bg-[#080B10]/60 border border-white/[0.08]">
              <div className="text-[10px] font-sans text-[#A1AEBB]">Promo Cannibalization</div>
              <div className="font-bold text-[#F8FAFC] mt-0.5">
                {result.diagnostics.cannibalization_haircut_pct}% haircut
              </div>
            </div>
            <div className="p-2.5 rounded-xl bg-[#080B10]/60 border border-white/[0.08]">
              <div className="text-[10px] font-sans text-[#A1AEBB]">Cash Cycle Shift</div>
              <div className="font-bold text-[#F8FAFC] mt-0.5">
                {result.cash_flow.baseline_ccc_days}d → {result.cash_flow.simulated_ccc_days}d
              </div>
            </div>
            <div className="p-2.5 rounded-xl bg-[#080B10]/60 border border-white/[0.08]">
              <div className="text-[10px] font-sans text-[#A1AEBB]">Flaw-of-Averages Gap</div>
              <div className="font-bold text-[#F8FAFC] mt-0.5">
                {fmtInr(result.diagnostics.deterministic_vs_mc_gap, true)}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
