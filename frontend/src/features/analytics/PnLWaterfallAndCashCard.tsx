import React from "react";
import { Wallet, Landmark, ArrowRightLeft, Clock } from "lucide-react";
import { FinancialIntelligence } from "../../types";

interface Props {
  intelligence: FinancialIntelligence;
  isKn: boolean;
  formatMoney: (amount: number) => string;
}

export const PnLWaterfallAndCashCard: React.FC<Props> = ({
  intelligence,
  isKn,
  formatMoney,
}) => {
  const maxAbs = Math.max(
    ...intelligence.waterfall.map((s) => Math.abs(s.amount)),
    1
  );
  const wc = intelligence.working_capital;

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 divide-y lg:divide-y-0 lg:divide-x divide-white/[0.08] border-b border-white/[0.08]">
      {/* Left 6 cols: Visual 7-Step P&L Waterfall Bridge */}
      <div className="lg:col-span-6 px-5 sm:px-7 py-5">
        <div className="flex items-center justify-between gap-2 pb-3 border-b border-white/[0.08]">
          <div>
            <h3 className="text-sm font-bold text-[#F8FAFC] tracking-tight flex items-center gap-2">
              <ArrowRightLeft className="w-4 h-4 text-[#5EEAD4]" />
              <span>
                {isKn ? "ಲಾಭದ ಹಂತ-ಹಂತದ ವಿವರ" : "Profit Breakdown"}
              </span>
            </h3>
            <p className="text-[11px] text-[#A1AEBB] mt-0.5">
              {isKn
                ? "ಒಟ್ಟು ಮಾರಾಟದಿಂದ ಪ್ರತಿ ವೆಚ್ಚ ಕಳೆದ ನಂತರ ಉಳಿಯುವ ನಿಜವಾದ ಲಾಭ"
                : "Where every rupee of sales goes — from billed sales to net profit"}
            </p>
          </div>
          <span className="text-[10.5px] font-mono text-[#A1AEBB] bg-[#080B10]/50 border border-white/[0.08] px-2 py-1 rounded-md">
            {intelligence.period_days}d
          </span>
        </div>

        <div className="mt-4 space-y-2.5">
          {intelligence.waterfall.map((step) => {
            const pctWidth = Math.max(2, Math.min(100, (Math.abs(step.amount) / maxAbs) * 100));
            const isDeduction = step.step_type === "DEDUCTION";
            const isTotal = step.step_type === "TOTAL";
            const isSubtotal = step.step_type === "SUBTOTAL";

            const barColor = isDeduction
              ? "bg-[#FB7185]/80"
              : isTotal
              ? step.amount >= 0
                ? "bg-[#6EE7B7]"
                : "bg-[#FB7185]"
              : isSubtotal
              ? "bg-[#7DD3FC]"
              : "bg-[#5EEAD4]";

            const valColor = isDeduction
              ? "text-[#FDA4AF]"
              : isTotal
              ? step.amount >= 0
                ? "text-[#6EE7B7]"
                : "text-[#FB7185]"
              : "text-[#F8FAFC]";

            return (
              <div key={step.key} className="space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span
                    className={`${
                      isTotal || isSubtotal ? "font-bold text-[#F8FAFC]" : "text-[#CBD5E1]"
                    }`}
                  >
                    {isKn ? step.label_kn : step.label_en}
                  </span>
                  <div className="flex items-center gap-2 tabular-nums">
                    <span className="text-[10.5px] text-[#A1AEBB]">
                      {step.share_of_gross_pct.toFixed(1)}%
                    </span>
                    <span className={`font-mono font-semibold ${valColor}`}>
                      {step.amount < 0 ? "-" : ""}
                      {formatMoney(Math.abs(step.amount))}
                    </span>
                  </div>
                </div>
                <div className="h-2 w-full rounded-full bg-white/[0.05] overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all duration-300 ${barColor}`}
                    style={{ width: `${pctWidth}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Right 6 cols: Profit vs. Cash Flow, GST Reserve, CCC & Khata Ageing */}
      <div className="lg:col-span-6 px-5 sm:px-7 py-5 space-y-4">
        <div className="flex items-center justify-between gap-2 pb-3 border-b border-white/[0.08]">
          <div>
            <h3 className="text-sm font-bold text-[#F8FAFC] tracking-tight flex items-center gap-2">
              <Wallet className="w-4 h-4 text-[#7DD3FC]" />
              <span>
                {isKn ? "ನಗದು ಹರಿವು, ಜಿಎಸ್‌ಟಿ ಮೀಸಲು ಮತ್ತು ಖಾತಾ" : "Cash Flow, GST Reserve & Khata"}
              </span>
            </h3>
            <p className="text-[11px] text-[#A1AEBB] mt-0.5">
              {isKn
                ? "ಕೈಗೆ ಬಂದ ನಗದು/UPI, ಬಾಕಿ ಖಾತಾ ಮತ್ತು ಜಿಎಸ್‌ಟಿ ಪಾವತಿಗೆ ಪಕ್ಕಕ್ಕೆ ಇಡಬೇಕಾದ ಮೊತ್ತ"
                : "Real cash collected vs. Khata credit, net GST set-aside, and cash cycle speed"}
            </p>
          </div>
          <span className="text-[10.5px] font-mono text-[#6EE7B7] bg-[#6EE7B7]/10 border border-[#6EE7B7]/25 px-2 py-1 rounded-md tabular-nums">
            {intelligence.cash_conversion_pct.toFixed(0)}% {isKn ? "ನಗದು" : "Cash/UPI"}
          </span>
        </div>

        {/* 3 Compact Cash Telemetry Tiles */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
          <div className="rounded-xl bg-[#080B10]/55 border border-white/[0.08] px-3 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-[#A1AEBB] font-semibold">
              {isKn ? "ಕೈಗೆ ಬಂದ ನಗದು/UPI" : "Cash/UPI Collected"}
            </div>
            <div className="text-sm font-bold text-[#6EE7B7] tabular-nums mt-1">
              {formatMoney(intelligence.cash_collected_from_sales)}
            </div>
            <div className="text-[10px] text-[#A1AEBB] mt-0.5 tabular-nums">
              +{formatMoney(intelligence.khata_collections_in_period)}{" "}
              {isKn ? "ಖಾತಾ ವಸೂಲಿ" : "Khata rec."}
            </div>
          </div>

          <div className="rounded-xl bg-[#080B10]/55 border border-white/[0.08] px-3 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-[#A1AEBB] font-semibold flex items-center gap-1">
              <Landmark className="w-3 h-3 text-[#FBBF24]" />
              <span>{isKn ? "GST ಪಕ್ಕಕ್ಕೆ ಇಡಿ" : "GST Set-Aside"}</span>
            </div>
            <div className="text-sm font-bold text-[#FBBF24] tabular-nums mt-1">
              {formatMoney(intelligence.gst_net_reserve)}
            </div>
            <div className="text-[10px] text-[#A1AEBB] mt-0.5 tabular-nums">
              {isKn ? "ಸಂಗ್ರಹ" : "Collected"} {formatMoney(intelligence.gst_collected_output)} −{" "}
              {isKn ? "ಪಾವತಿ" : "Paid"} {formatMoney(intelligence.gst_itc_input)}
            </div>
          </div>

          <div className="rounded-xl bg-[#080B10]/55 border border-white/[0.08] px-3 py-2.5">
            <div className="text-[10px] uppercase tracking-wider text-[#A1AEBB] font-semibold flex items-center gap-1">
              <Clock className="w-3 h-3 text-[#7DD3FC]" />
              <span>{isKn ? "ನಗದು ಚಕ್ರ" : "Cash Cycle"}</span>
            </div>
            <div
              className={`text-sm font-bold tabular-nums mt-1 ${
                wc.ccc_days > 45 ? "text-[#FB7185]" : "text-[#7DD3FC]"
              }`}
            >
              {wc.ccc_days.toFixed(0)} {isKn ? "ದಿನ" : "days"}
            </div>
            <div className="text-[10px] text-[#A1AEBB] mt-0.5 tabular-nums">
              {isKn ? "ಸ್ಟಾಕ್" : "Stock"} {wc.dio_days.toFixed(0)}d + {isKn ? "ಖಾತಾ" : "Khata"}{" "}
              {wc.dso_days.toFixed(0)}d − {isKn ? "ವಿತರಕ" : "Supplier"} {wc.dpo_days.toFixed(0)}d
            </div>
          </div>
        </div>

        {/* Payment Mode Mix Strip */}
        {intelligence.payment_modes.length > 0 && (
          <div className="space-y-1.5">
            <div className="text-[10.5px] font-semibold uppercase tracking-wider text-[#A1AEBB]">
              {isKn ? "ಪಾವತಿ ವಿಧಾನದ ಹಂಚಿಕೆ" : "Payment Mode Mix"}
            </div>
            <div className="flex flex-wrap gap-2">
              {intelligence.payment_modes.map((pm) => (
                <div
                  key={pm.method}
                  className="text-[11px] bg-white/[0.04] border border-white/[0.08] rounded-lg px-2.5 py-1 flex items-center gap-2 tabular-nums"
                >
                  <span className="font-mono font-semibold text-[#F8FAFC]">{pm.method}</span>
                  <span className="text-[#CBD5E1]">{formatMoney(pm.amount)}</span>
                  <span className="text-[10px] text-[#A1AEBB]">({pm.share_pct.toFixed(0)}%)</span>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Khata Due Age Strip */}
        <div className="space-y-1.5 pt-1">
          <div className="flex items-center justify-between text-[10.5px]">
            <span className="font-semibold uppercase tracking-wider text-[#A1AEBB]">
              {isKn ? "ಖಾತಾ ಬಾಕಿ ವಯಸ್ಸು" : "Khata Due Age"}
            </span>
            <span className="font-mono text-[#F8FAFC] tabular-nums">
              {isKn ? "ಒಟ್ಟು ಬಾಕಿ" : "Total Due"}: {formatMoney(wc.total_pending_khata)}
            </span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
            {wc.khata_ageing.map((b) => {
              const isOverdue = b.bucket !== "0-30d" && b.amount > 0;
              return (
                <div
                  key={b.bucket}
                  className={`rounded-lg border px-2.5 py-2 ${
                    isOverdue
                      ? "bg-[#FB7185]/10 border-[#FB7185]/25"
                      : "bg-[#080B10]/45 border-white/[0.08]"
                  }`}
                >
                  <div className="flex items-center justify-between text-[10px]">
                    <span className="font-mono font-semibold text-[#CBD5E1]">{b.bucket}</span>
                    <span className="text-[#A1AEBB]">{b.customer_count}c</span>
                  </div>
                  <div
                    className={`text-xs font-bold tabular-nums mt-0.5 ${
                      isOverdue ? "text-[#FDA4AF]" : "text-[#F8FAFC]"
                    }`}
                  >
                    {formatMoney(b.amount)}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
};
