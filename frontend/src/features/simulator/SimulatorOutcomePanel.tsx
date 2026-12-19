import React, { useState } from "react";
import { UnifiedSimulationResult } from "../../types";
import {
  CheckCircle2,
  AlertTriangle,
  ShieldAlert,
  IndianRupee,
  Wallet,
  PackageX,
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
          wrap: "bg-emerald-50/80 dark:bg-emerald-950/30 border-emerald-300 dark:border-emerald-800",
          badge: "bg-emerald-600 text-white",
          icon: <CheckCircle2 className="w-6 h-6 text-emerald-600 dark:text-emerald-400 shrink-0" />,
          label: isKn ? "ಸುರಕ್ಷಿತ (SAFE)" : "SAFE TO GO",
        }
      : result.verdict === "CAREFUL"
      ? {
          wrap: "bg-amber-50/80 dark:bg-amber-950/30 border-amber-300 dark:border-amber-800",
          badge: "bg-amber-500 text-white",
          icon: <AlertTriangle className="w-6 h-6 text-amber-600 dark:text-amber-400 shrink-0" />,
          label: isKn ? "ಎಚ್ಚರಿಕೆ (CAREFUL)" : "BE CAREFUL",
        }
      : {
          wrap: "bg-rose-50/80 dark:bg-rose-950/30 border-rose-300 dark:border-rose-800",
          badge: "bg-rose-600 text-white",
          icon: <ShieldAlert className="w-6 h-6 text-rose-600 dark:text-rose-400 shrink-0" />,
          label: isKn ? "ಅಪಾಯ (RISKY)" : "HIGH RISK",
        };

  const profitDelta = result.profit.delta_expected;
  const topImpacted = result.impacted_products.slice(0, 12);

  return (
    <div className="space-y-5">
      {/* 1. Traffic-Light Verdict Banner */}
      <div className={`rounded-2xl border p-5 space-y-3 ${verdictStyle.wrap}`}>
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-start gap-3">
            {verdictStyle.icon}
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <span className={`text-[10px] font-bold px-2.5 py-0.5 rounded-full tracking-wider ${verdictStyle.badge}`}>
                  {verdictStyle.label}
                </span>
                <h2 className="text-base sm:text-lg font-bold text-slate-900 dark:text-white">
                  {result.verdict_title}
                </h2>
              </div>
              <p className="text-xs sm:text-sm text-slate-700 dark:text-slate-200 mt-1 leading-relaxed">
                {result.verdict_summary}
              </p>
            </div>
          </div>

          {onNavigateTab && result.stockout_items_count > 0 && (
            <button
              onClick={() => onNavigateTab("reorder")}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold shadow-sm shrink-0 transition-colors self-start sm:self-center"
            >
              <ShoppingCart className="w-3.5 h-3.5" />
              <span>{isKn ? "ಮುಂಗಡ ಆರ್ಡರ್ ಮಾಡಿ" : "Prepare Reorder"}</span>
              <ArrowRight className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        {/* Break-Even Discount Trap Warning */}
        {result.break_even_warning && (
          <div className="rounded-xl bg-rose-100/80 dark:bg-rose-950/60 border border-rose-300 dark:border-rose-800 px-3.5 py-2.5 text-xs font-medium text-rose-800 dark:text-rose-200 flex items-start gap-2">
            <AlertTriangle className="w-4 h-4 text-rose-600 dark:text-rose-400 shrink-0 mt-0.5" />
            <span>{result.break_even_warning}</span>
          </div>
        )}

        {/* Action Tips */}
        {result.action_tips.length > 0 && (
          <div className="flex flex-wrap gap-2 pt-0.5">
            {result.action_tips.map((tip, idx) => (
              <div
                key={idx}
                className="text-xs bg-white/80 dark:bg-slate-900/70 border border-slate-200/80 dark:border-slate-700/70 rounded-xl px-3 py-1.5 text-slate-700 dark:text-slate-200"
              >
                • {tip}
              </div>
            ))}
          </div>
        )}

        {/* Explicit Assumption Note (anti Visual Authority Bias) */}
        <div className="flex items-center gap-1.5 text-[11px] text-slate-500 dark:text-slate-400 pt-1">
          <Info className="w-3.5 h-3.5 shrink-0" />
          <span>{result.assumptions_note}</span>
        </div>
      </div>

      {/* 2. Three Clear Shopkeeper Outcome Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {/* Card A: Expected Profit + Worst/Expected/Best Range */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 space-y-3 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 dark:text-slate-400">
              {isKn ? "ಅಂದಾಜು ಲಾಭ ಬದಲಾವಣೆ" : "Expected Profit Impact"}
            </span>
            <IndianRupee className="w-4 h-4 text-brand-500" />
          </div>
          <div
            className={`text-2xl font-bold font-mono ${
              Math.round(profitDelta) > 0
                ? "text-emerald-600 dark:text-emerald-400"
                : Math.round(profitDelta) < 0
                ? "text-rose-600 dark:text-rose-400"
                : "text-slate-700 dark:text-slate-200"
            }`}
          >
            {fmtInr(profitDelta, true)}
            <span className="text-xs font-sans font-semibold ml-1.5 opacity-80">
              ({result.profit.delta_percent > 0 ? "+" : ""}
              {Math.abs(result.profit.delta_percent) < 0.05 ? "0" : result.profit.delta_percent}%)
            </span>
          </div>

          {/* Visual Worst / Expected / Best Strip */}
          <div className="grid grid-cols-3 gap-1.5 pt-1 text-center bg-slate-50 dark:bg-slate-800/60 rounded-xl p-2">
            <div>
              <div className="text-[10px] text-slate-400">Worst (P10)</div>
              <div className="text-xs font-mono font-bold text-slate-700 dark:text-slate-200">
                {fmtInr(result.profit.p10_worst)}
              </div>
            </div>
            <div className="border-x border-slate-200 dark:border-slate-700">
              <div className="text-[10px] text-brand-600 dark:text-brand-400 font-semibold">Expected</div>
              <div className="text-xs font-mono font-bold text-slate-900 dark:text-white">
                {fmtInr(result.profit.p50_expected)}
              </div>
            </div>
            <div>
              <div className="text-[10px] text-slate-400">Best (P90)</div>
              <div className="text-xs font-mono font-bold text-emerald-600 dark:text-emerald-400">
                {fmtInr(result.profit.p90_best)}
              </div>
            </div>
          </div>
        </div>

        {/* Card B: Cash Needed & Khata Stress */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 space-y-3 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 dark:text-slate-400">
              {isKn ? "ಬೇಕಾಗುವ ಮುಂಗಡ ಹಣ" : "Cash Needed Upfront"}
            </span>
            <Wallet className="w-4 h-4 text-amber-500" />
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <div className="text-2xl font-bold font-mono text-slate-900 dark:text-white">
              {fmtInr(result.cash_flow.upfront_cash_needed)}
            </div>
            <span
              className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                result.cash_flow.cash_status === "SAFE"
                  ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/50 dark:text-emerald-300"
                  : result.cash_flow.cash_status === "TIGHT"
                  ? "bg-amber-50 text-amber-700 dark:bg-amber-950/50 dark:text-amber-300"
                  : "bg-rose-50 text-rose-700 dark:bg-rose-950/50 dark:text-rose-300"
              }`}
            >
              {result.cash_flow.cash_tight_out_of_10}/10 runs tight
            </span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-relaxed">
            {result.cash_flow.cash_note}
          </p>
        </div>

        {/* Card C: Stockout & Spoilage Risk */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 space-y-3 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 dark:text-slate-400">
              {isKn ? "ಸ್ಟಾಕ್ ಖಾಲಿಯಾಗುವ ಅಪಾಯ" : "Items at Stockout Risk"}
            </span>
            <PackageX className="w-4 h-4 text-rose-500" />
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <div className="text-2xl font-bold font-mono text-slate-900 dark:text-white">
              {result.stockout_items_count}{" "}
              <span className="text-xs font-sans font-normal text-slate-400">
                / {result.total_products_simulated} items
              </span>
            </div>
            <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
              {result.stockout_out_of_10}/10 runs
            </span>
          </div>
          <div className="text-[11px] text-slate-500 dark:text-slate-400 space-y-0.5">
            <div>
              {isKn ? "ತಪ್ಪಿಹೋಗುವ ಮಾರಾಟ" : "Lost sales if not restocked"}:{" "}
              <strong className="font-mono text-rose-600 dark:text-rose-400">
                {fmtInr(result.lost_sales_from_stockouts)}
              </strong>
            </div>
            {result.spoilage_loss > 0 && (
              <div>
                {isKn ? "ಅವಧಿ ನಷ್ಟ" : "Expiry spoilage risk"}:{" "}
                <strong className="font-mono text-purple-600 dark:text-purple-400">
                  {fmtInr(result.spoilage_loss)}
                </strong>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* 3. Clean 4-Column Top Impacted Products Table */}
      {topImpacted.length > 0 && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl overflow-hidden shadow-sm">
          <div className="px-5 py-3.5 border-b border-slate-100 dark:border-slate-800 flex items-center justify-between">
            <h3 className="text-sm font-bold text-slate-900 dark:text-white">
              {isKn ? "ಹೆಚ್ಚು ಪ್ರಭಾವಿತ ಉತ್ಪನ್ನಗಳು" : "Most Impacted Products"}
            </h3>
            <span className="text-[11px] text-slate-400">
              Showing top {topImpacted.length} of {result.total_products_simulated}
            </span>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs sm:text-sm">
              <thead className="bg-slate-50 dark:bg-slate-800/60 text-[11px] text-slate-500 dark:text-slate-400 uppercase font-semibold">
                <tr>
                  <th className="px-5 py-2.5">Product</th>
                  <th className="px-5 py-2.5 text-right">Stock vs. Demand</th>
                  <th className="px-5 py-2.5 text-right">Profit Change</th>
                  <th className="px-5 py-2.5 text-right">Risk / Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {topImpacted.map((item) => (
                  <tr key={item.product_id} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/30">
                    <td className="px-5 py-3">
                      <div className="font-semibold text-slate-900 dark:text-white">{item.product_name}</div>
                      <div className="text-[11px] text-slate-400">{item.category_name}</div>
                    </td>
                    <td className="px-5 py-3 text-right font-mono text-xs">
                      <div className="text-slate-900 dark:text-white font-bold">
                        {item.current_stock} {item.unit}
                        <span className="text-slate-400 font-normal"> / {item.expected_demand}</span>
                      </div>
                      {item.incoming_po_stock > 0 && (
                        <div className="text-[10px] font-sans text-emerald-600 dark:text-emerald-400 inline-flex items-center gap-1 justify-end">
                          <Truck className="w-3 h-3" /> +{item.incoming_po_stock} incoming
                        </div>
                      )}
                    </td>
                    <td className="px-5 py-3 text-right font-mono font-bold text-xs">
                      <span
                        className={
                          Math.round(item.profit_delta_p50) > 0
                            ? "text-emerald-600 dark:text-emerald-400"
                            : Math.round(item.profit_delta_p50) < 0
                            ? "text-rose-600 dark:text-rose-400"
                            : "text-slate-500 dark:text-slate-400"
                        }
                      >
                        {fmtInr(item.profit_delta_p50, true)}
                      </span>
                    </td>
                    <td className="px-5 py-3 text-right">
                      {item.status === "CRITICAL" ? (
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-rose-50 dark:bg-rose-950/40 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800">
                          Order {item.reorder_qty_needed} ({item.stockout_out_of_10}/10 risk)
                        </span>
                      ) : item.status === "EXPIRY_RISK" ? (
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-purple-50 dark:bg-purple-950/40 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-800">
                          ~{item.spoilage_units} {item.unit} may expire
                        </span>
                      ) : item.status === "WARNING" ? (
                        <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-amber-50 dark:bg-amber-950/40 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                          Watch ({item.stockout_out_of_10}/10 risk)
                        </span>
                      ) : (
                        <span className="text-xs font-medium text-emerald-600 dark:text-emerald-400">
                          Safe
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

      {/* 4. Collapsed Technical Diagnostics Accordion (For Judges / Analysts) */}
      <div className="border border-slate-200 dark:border-slate-800 rounded-2xl overflow-hidden bg-white dark:bg-slate-900">
        <button
          type="button"
          onClick={() => setShowTech((v) => !v)}
          className="w-full px-5 py-3 flex items-center justify-between text-xs font-semibold text-slate-600 dark:text-slate-300 bg-slate-50 dark:bg-slate-800/50 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
        >
          <span className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-indigo-500" />
            Technical Simulation Details ({result.diagnostics.monte_carlo_trials} Monte Carlo Trials · {result.diagnostics.runtime_ms} ms)
          </span>
          {showTech ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
        </button>

        {showTech && (
          <div className="p-4 grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs border-t border-slate-200 dark:border-slate-800 font-mono">
            <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60">
              <div className="text-[10px] font-sans text-slate-400">Auto Avg Elasticity</div>
              <div className="font-bold text-slate-900 dark:text-white mt-0.5">
                {result.diagnostics.avg_elasticity_applied}
              </div>
            </div>
            <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60">
              <div className="text-[10px] font-sans text-slate-400">Promo Cannibalization</div>
              <div className="font-bold text-slate-900 dark:text-white mt-0.5">
                {result.diagnostics.cannibalization_haircut_pct}% haircut
              </div>
            </div>
            <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60">
              <div className="text-[10px] font-sans text-slate-400">Cash Conversion Cycle</div>
              <div className="font-bold text-slate-900 dark:text-white mt-0.5">
                {result.cash_flow.baseline_ccc_days}d → {result.cash_flow.simulated_ccc_days}d
              </div>
            </div>
            <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60">
              <div className="text-[10px] font-sans text-slate-400">Flaw-of-Averages Gap</div>
              <div className="font-bold text-slate-900 dark:text-white mt-0.5">
                {fmtInr(result.diagnostics.deterministic_vs_mc_gap, true)}
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
