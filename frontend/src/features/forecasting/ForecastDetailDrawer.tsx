import React, { useState, useEffect } from "react";
import { ForecastItemDetail } from "../../types";
import {
  X,
  ShoppingCart,
  AlertTriangle,
  Sparkles,
  ChevronDown,
  ChevronUp,
  Truck,
  Calendar,
  TrendingUp,
  TrendingDown,
  Minus,
  CheckCircle2,
  Cpu,
} from "lucide-react";

interface ForecastDetailDrawerProps {
  detail: ForecastItemDetail;
  horizon: number;
  isKn: boolean;
  onSwitchHorizon: (horizon: number) => void;
  onClose: () => void;
  onGoToReorder?: () => void;
}

const OVERRIDE_REASONS = [
  { id: "festival", en: "Festival coming", kn: "ಹಬ್ಬ ಬರುತ್ತಿದೆ" },
  { id: "bulk", en: "Bulk discount", kn: "ಬಲ್ಕ್ ಡಿಸ್ಕೌಂಟ್" },
  { id: "delay", en: "Supplier delay", kn: "ಸಪ್ಲೈಯರ್ ವಿಳಂಬ" },
  { id: "slow", en: "Expecting slower week", kn: "ಕಡಿಮೆ ಮಾರಾಟ" },
];

export const ForecastDetailDrawer: React.FC<ForecastDetailDrawerProps> = ({
  detail,
  horizon,
  isKn,
  onSwitchHorizon,
  onClose,
  onGoToReorder,
}) => {
  const [showTech, setShowTech] = useState(false);
  const [orderQty, setOrderQty] = useState<number>(detail.suggested_order_qty ?? 0);
  const [selectedReason, setSelectedReason] = useState<string | null>(null);

  useEffect(() => {
    setOrderQty(detail.suggested_order_qty ?? 0);
    setSelectedReason(null);
  }, [detail.product_id, detail.suggested_order_qty]);

  const unit = detail.unit || "units";
  const dailyList = detail.daily_projections.slice(0, Math.min(14, detail.daily_projections.length));
  const maxDaily = Math.max(1, ...dailyList.map((d) => d.projected_demand));

  const actionMeta: Record<string, { label: string; cls: string }> = {
    ORDER_TODAY: {
      label: isKn ? "ಇಂದೇ ಆರ್ಡರ್ ಮಾಡಿ" : "Order Today",
      cls: "bg-rose-500/15 text-rose-600 dark:text-rose-400 border-rose-500/30",
    },
    ORDER_SOON: {
      label: isKn ? "ಈ ವಾರ ಆರ್ಡರ್ ಮಾಡಿ" : "Order Soon",
      cls: "bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30",
    },
    EXPIRY_RISK: {
      label: isKn ? "ಅವಧಿ ಮುಗಿಯುವ ಅಪಾಯ" : "Clear Before Expiry",
      cls: "bg-purple-500/15 text-purple-700 dark:text-purple-300 border-purple-500/30",
    },
    HEALTHY: {
      label: isKn ? "ಸ್ಟಾಕ್ ಉತ್ತಮವಾಗಿದೆ" : "Stock Healthy",
      cls: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300 border-emerald-500/30",
    },
    NO_DATA: {
      label: isKn ? "ಮಾರಾಟ ಆರಂಭವಾಗಿಲ್ಲ" : "Waiting for Sales",
      cls: "bg-slate-500/15 text-slate-600 dark:text-slate-300 border-slate-500/30",
    },
  };

  const badge = actionMeta[detail.action_status || "HEALTHY"] || actionMeta.HEALTHY;

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/60 backdrop-blur-sm p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4 overflow-y-auto">
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-t-[28px] sm:rounded-2xl max-w-2xl w-full p-5 sm:p-6 shadow-2xl relative max-h-[92vh] overflow-y-auto space-y-5">
        {/* Close */}
        <button
          onClick={onClose}
          aria-label="Close"
          className="absolute right-4 top-4 p-1.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
        >
          <X className="w-5 h-5" />
        </button>

        {/* Header */}
        <div className="pr-8">
          <div className="flex flex-wrap items-center gap-2 mb-1">
            <span className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full border ${badge.cls}`}>
              {badge.label}
            </span>
            {detail.pattern_label && (
              <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                {detail.pattern_label}
              </span>
            )}
            {detail.reliability_label && (
              <span className="text-[11px] text-slate-400">
                • {isKn ? "ವಿಶ್ವಾಸಾರ್ಹತೆ" : "Reliability"}: <strong className="text-slate-700 dark:text-slate-200">{detail.reliability_label}</strong>
              </span>
            )}
          </div>
          <h3 className="font-bold text-xl text-slate-900 dark:text-white tracking-tight">
            {detail.product_name}
          </h3>
        </div>

        {/* Plain-English Summary Card */}
        <div className="rounded-xl p-4 bg-gradient-to-br from-slate-50 to-indigo-50/40 dark:from-slate-800/80 dark:to-indigo-950/30 border border-slate-200/80 dark:border-slate-700/70 space-y-2.5">
          <div className="flex items-start gap-2.5">
            {detail.action_status === "EXPIRY_RISK" ? (
              <AlertTriangle className="w-5 h-5 text-purple-500 shrink-0 mt-0.5" />
            ) : detail.action_status === "HEALTHY" ? (
              <CheckCircle2 className="w-5 h-5 text-emerald-500 shrink-0 mt-0.5" />
            ) : (
              <Sparkles className="w-5 h-5 text-brand-500 shrink-0 mt-0.5" />
            )}
            <p className="text-sm font-medium text-slate-800 dark:text-slate-100 leading-relaxed">
              {detail.plain_summary || detail.explanation}
            </p>
          </div>

          {detail.drivers && detail.drivers.length > 0 && (
            <div className="flex flex-wrap gap-1.5 pt-1">
              {detail.drivers.map((drv, idx) => (
                <span
                  key={idx}
                  className="text-[11px] px-2.5 py-0.5 rounded-full bg-white/80 dark:bg-slate-900/80 border border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 font-medium"
                >
                  {drv}
                </span>
              ))}
            </div>
          )}
        </div>

        {/* 4 Simple Shopkeeper Numbers */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/70 dark:border-slate-700/60">
            <div className="text-[11px] text-slate-500 dark:text-slate-400">
              {isKn ? "ಲಭ್ಯವಿರುವ ಸ್ಟಾಕ್" : "Available Stock"}
            </div>
            <div className="text-lg font-bold font-mono text-slate-900 dark:text-white mt-0.5">
              {detail.current_stock ?? 0} <span className="text-xs font-normal text-slate-400">{unit}</span>
            </div>
            {(detail.incoming_po_stock ?? 0) > 0 && (
              <div className="text-[10px] text-emerald-600 dark:text-emerald-400 font-medium flex items-center gap-1 mt-0.5">
                <Truck className="w-3 h-3" /> +{detail.incoming_po_stock} {isKn ? "ಬರುತ್ತಿದೆ" : "incoming"}
              </div>
            )}
          </div>

          <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/70 dark:border-slate-700/60">
            <div className="text-[11px] text-slate-500 dark:text-slate-400">
              {isKn ? "ಎಷ್ಟು ದಿನ ಸಾಕು" : "Will Last"}
            </div>
            <div className="text-lg font-bold font-mono text-slate-900 dark:text-white mt-0.5">
              {detail.stockout_risk_days !== undefined && detail.stockout_risk_days < 90
                ? `~${Math.round(detail.stockout_risk_days)}d`
                : "90+ d"}
            </div>
            {detail.nearest_expiry_days !== undefined && detail.nearest_expiry_days !== null && (
              <div className="text-[10px] text-purple-600 dark:text-purple-400 font-medium mt-0.5">
                {isKn ? "ಅವಧಿ" : "Expires"}: {detail.nearest_expiry_days}d
              </div>
            )}
          </div>

          <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/70 dark:border-slate-700/60">
            <div className="text-[11px] text-slate-500 dark:text-slate-400">
              {isKn ? `ಮುಂದಿನ ${horizon} ದಿನ` : `Next ${horizon}d Sales`}
            </div>
            <div className="text-lg font-bold font-mono text-brand-600 dark:text-brand-400 mt-0.5">
              {detail.forecast_quantity} <span className="text-xs font-normal text-slate-400">{unit}</span>
            </div>
            <div className="text-[10px] text-slate-500 dark:text-slate-400 flex items-center gap-1 mt-0.5">
              {detail.trend_direction === "UP" ? (
                <TrendingUp className="w-3 h-3 text-emerald-500" />
              ) : detail.trend_direction === "DOWN" ? (
                <TrendingDown className="w-3 h-3 text-rose-500" />
              ) : (
                <Minus className="w-3 h-3 text-slate-400" />
              )}
              <span>~{detail.daily_run_rate.toFixed(1)}/day</span>
            </div>
          </div>

          <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/70 dark:border-slate-700/60">
            <div className="text-[11px] text-slate-500 dark:text-slate-400">
              {isKn ? "ಸಪ್ಲೈಯರ್ ಸಮಯ" : "Supplier Lead"}
            </div>
            <div className="text-lg font-bold font-mono text-slate-900 dark:text-white mt-0.5">
              {detail.supplier_lead_time_days ?? 3} <span className="text-xs font-normal text-slate-400">days</span>
            </div>
            <div className="text-[10px] text-slate-400 truncate mt-0.5">
              {detail.supplier_name || (isKn ? "ಸಾಮಾನ್ಯ" : "Default")}
            </div>
          </div>
        </div>

        {/* Visual Day-by-Day Demand Bar Strip */}
        <div className="border border-slate-200 dark:border-slate-800 rounded-xl p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-800 dark:text-slate-200">
              <Calendar className="w-4 h-4 text-brand-500" />
              <span>{isKn ? "ದಿನನಿತ್ಯದ ಅಂದಾಜು ಮಾರಾಟ" : "Expected Daily Sales"}</span>
            </div>
            <div className="flex items-center gap-1 bg-slate-100 dark:bg-slate-800 p-0.5 rounded-lg">
              {[7, 14, 30].map((h) => (
                <button
                  key={h}
                  onClick={() => onSwitchHorizon(h)}
                  className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition-all ${
                    horizon === h
                      ? "bg-white dark:bg-slate-900 text-brand-600 dark:text-brand-400 shadow-sm"
                      : "text-slate-500 hover:text-slate-900 dark:hover:text-white"
                  }`}
                >
                  {h}d
                </button>
              ))}
            </div>
          </div>

          {dailyList.length > 0 ? (
            <div className="grid grid-cols-7 gap-2 items-end pt-2">
              {dailyList.slice(0, 7).map((dp) => {
                const heightPct = Math.max(14, Math.round((dp.projected_demand / maxDaily) * 100));
                return (
                  <div key={dp.day_offset} className="flex flex-col items-center gap-1">
                    <span className="text-[11px] font-mono font-bold text-slate-700 dark:text-slate-200">
                      {dp.projected_demand}
                    </span>
                    <div className="w-full h-20 flex items-end justify-center bg-slate-100/70 dark:bg-slate-800/60 rounded-lg p-1 overflow-hidden">
                      <div
                        style={{ height: `${heightPct}%` }}
                        className={`w-full rounded-md transition-all ${
                          dp.event_tag
                            ? "bg-amber-500 dark:bg-amber-400"
                            : dp.is_weekend
                            ? "bg-brand-500 dark:bg-brand-400"
                            : "bg-slate-400 dark:bg-slate-500"
                        }`}
                        title={dp.event_tag ? `${dp.date}: ${dp.event_tag}` : dp.date}
                      />
                    </div>
                    <span className={`text-[10px] font-bold uppercase ${dp.is_weekend ? "text-brand-600 dark:text-brand-400" : "text-slate-500"}`}>
                      {dp.day_name}
                    </span>
                    {dp.event_tag && (
                      <span className="text-[9px] text-amber-600 dark:text-amber-400 font-semibold truncate max-w-full" title={dp.event_tag}>
                        ★
                      </span>
                    )}
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="text-xs text-slate-400 py-4 text-center">
              {isKn ? "ಇನ್ನೂ ದೈನಂದಿನ ಮಾರಾಟ ದಾಖಲಾಗಿಲ್ಲ." : "Record POS sales to see daily demand bars."}
            </div>
          )}
        </div>

        {/* Editable Shopkeeper Order Box (Human-in-the-Loop) */}
        {detail.action_status !== "EXPIRY_RISK" && detail.action_status !== "NO_DATA" && (
          <div className="border border-emerald-200/80 dark:border-emerald-900/60 bg-emerald-50/40 dark:bg-emerald-950/20 rounded-xl p-4 space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <div className="text-xs font-bold text-emerald-900 dark:text-emerald-200">
                  {isKn ? "ಶಿಫಾರಸು ಮಾಡಿದ ಆರ್ಡರ್ ಪ್ರಮಾಣ (ನೀವು ಬದಲಿಸಬಹುದು)" : "Suggested Order Quantity (Editable)"}
                </div>
                <div className="text-[11px] text-emerald-700 dark:text-emerald-400">
                  {isKn
                    ? "ನಿಮ್ಮ ಅಂಗಡಿಯ ಅನುಭವದಂತೆ ಸಂಖ್ಯೆಯನ್ನು ಹೊಂದಿಸಿ"
                    : "Adjust freely based on local demand — we handle lead time & safety buffer."}
                </div>
              </div>
              <div className="flex items-center gap-2">
                <input
                  type="number"
                  min={0}
                  step="any"
                  value={orderQty}
                  onChange={(e) => setOrderQty(Math.max(0, Number(e.target.value) || 0))}
                  className="w-24 px-3 py-1.5 rounded-lg border border-emerald-300 dark:border-emerald-700 bg-white dark:bg-slate-900 font-mono font-bold text-sm text-slate-900 dark:text-white text-right focus:outline-none focus:ring-2 focus:ring-emerald-500"
                />
                <span className="text-xs font-semibold text-slate-600 dark:text-slate-300">{unit}</span>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] text-slate-500 dark:text-slate-400 mr-1">
                {isKn ? "ಕಾರಣ:" : "Quick note:"}
              </span>
              {OVERRIDE_REASONS.map((r) => (
                <button
                  key={r.id}
                  type="button"
                  onClick={() => setSelectedReason(selectedReason === r.id ? null : r.id)}
                  className={`text-[11px] px-2.5 py-1 rounded-full border transition-all ${
                    selectedReason === r.id
                      ? "bg-emerald-600 text-white border-emerald-600 font-semibold"
                      : "bg-white dark:bg-slate-900 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:border-emerald-400"
                  }`}
                >
                  {isKn ? r.kn : r.en}
                </button>
              ))}
            </div>

            {onGoToReorder && (
              <div className="flex justify-end pt-1">
                <button
                  onClick={() => {
                    onClose();
                    onGoToReorder();
                  }}
                  className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold shadow-sm transition-colors"
                >
                  <ShoppingCart className="w-3.5 h-3.5" />
                  <span>
                    {isKn ? "ಆಟೋ-ರಿಆರ್ಡರ್ ತೆರೆಯಿರಿ" : `Proceed to Reorder (${orderQty} ${unit})`}
                  </span>
                </button>
              </div>
            )}
          </div>
        )}

        {/* Collapsed Technical Model Details (For Analysts / Project Judges) */}
        <div className="border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden">
          <button
            type="button"
            onClick={() => setShowTech((v) => !v)}
            className="w-full px-4 py-2.5 flex items-center justify-between text-xs font-semibold text-slate-600 dark:text-slate-300 bg-slate-50 dark:bg-slate-800/50 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
          >
            <span className="flex items-center gap-2">
              <Cpu className="w-3.5 h-3.5 text-indigo-500" />
              {isKn ? "ತಾಂತ್ರಿಕ AI/ML ವಿವರಗಳು (ವಿಶ್ಲೇಷಕರಿಗೆ)" : "Technical Model Details (SBC / Ridge / TSB Diagnostics)"}
            </span>
            {showTech ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
          </button>

          {showTech && (
            <div className="p-4 space-y-3 text-xs bg-white dark:bg-slate-900 border-t border-slate-200 dark:border-slate-800">
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 font-mono">
                <div className="p-2 rounded-lg bg-slate-50 dark:bg-slate-800/60">
                  <div className="text-[10px] font-sans text-slate-400">Selected Model</div>
                  <div className="font-bold text-slate-800 dark:text-slate-100 mt-0.5 text-[11px]">{detail.selected_model}</div>
                </div>
                <div className="p-2 rounded-lg bg-slate-50 dark:bg-slate-800/60">
                  <div className="text-[10px] font-sans text-slate-400">SBC (ADI / CV²)</div>
                  <div className="font-bold text-slate-800 dark:text-slate-100 mt-0.5">
                    {detail.adi !== undefined && detail.adi !== null ? `${detail.adi} / ${detail.cv_squared ?? 0}` : "N/A"}
                  </div>
                </div>
                <div className="p-2 rounded-lg bg-slate-50 dark:bg-slate-800/60">
                  <div className="text-[10px] font-sans text-slate-400">WAPE / MAE</div>
                  <div className="font-bold text-slate-800 dark:text-slate-100 mt-0.5">
                    {detail.wape !== undefined && detail.wape !== null ? `${detail.wape.toFixed(1)}%` : "—"} /{" "}
                    {detail.mae !== undefined && detail.mae !== null ? detail.mae.toFixed(2) : "—"}
                  </div>
                </div>
                <div className="p-2 rounded-lg bg-slate-50 dark:bg-slate-800/60">
                  <div className="text-[10px] font-sans text-slate-400">95% Range ({horizon}d)</div>
                  <div className="font-bold text-slate-800 dark:text-slate-100 mt-0.5">
                    {detail.lower_bound} – {detail.upper_bound}
                  </div>
                </div>
              </div>

              <div className="text-[11px] text-slate-500 dark:text-slate-400 flex flex-wrap gap-3">
                <span>Engine: <strong className="font-mono text-slate-700 dark:text-slate-300">{detail.model_version}</strong></span>
                <span>Safety Buffer: <strong className="font-mono text-slate-700 dark:text-slate-300">{detail.safety_stock ?? 0} {unit}</strong></span>
                <span>Censored Stockout Days: <strong className="font-mono text-slate-700 dark:text-slate-300">{detail.censored_stockout_days ?? 0}</strong></span>
              </div>

              <p className="text-[11px] text-slate-600 dark:text-slate-400 leading-relaxed bg-slate-50 dark:bg-slate-800/40 p-2.5 rounded-lg">
                {detail.explanation}
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
