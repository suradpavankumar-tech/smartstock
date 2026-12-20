import React, { useMemo, useState } from "react";
import { Layers, Search, X } from "lucide-react";
import { FinancialIntelligence } from "../../types";
import { KannadaText } from "../../components/common/KannadaText";

interface Props {
  intelligence: FinancialIntelligence;
  isKn: boolean;
  formatMoney: (amount: number) => string;
}

type QuadrantFilter = "ALL" | "STAR" | "FAST_STAPLE" | "CASH_TRAP" | "MARGIN_LEAK";

export const GmroiQuadrantTable: React.FC<Props> = ({
  intelligence,
  isKn,
  formatMoney,
}) => {
  const [filter, setFilter] = useState<QuadrantFilter>("ALL");
  const [searchTerm, setSearchTerm] = useState("");

  const filteredSkus = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    return intelligence.gmroi_skus.filter((s) => {
      if (filter !== "ALL" && s.quadrant !== filter) return false;
      if (q) {
        const matchName = s.product_name.toLowerCase().includes(q);
        const matchCat = (s.category_name || "").toLowerCase().includes(q);
        if (!matchName && !matchCat) return false;
      }
      return true;
    });
  }, [intelligence.gmroi_skus, filter, searchTerm]);

  const badgeStyle = (q: string) => {
    switch (q) {
      case "STAR":
        return {
          cls: "bg-[#6EE7B7]/12 text-[#6EE7B7] border-[#6EE7B7]/30",
          label: isKn ? "ಅತ್ಯುತ್ತಮ" : "Top Earner",
        };
      case "FAST_STAPLE":
        return {
          cls: "bg-[#7DD3FC]/12 text-[#7DD3FC] border-[#7DD3FC]/30",
          label: isKn ? "ದೈನಂದಿನ ಅಗತ್ಯ" : "Daily Essential",
        };
      case "CASH_TRAP":
        return {
          cls: "bg-[#FBBF24]/12 text-[#FBBF24] border-[#FBBF24]/30",
          label: isKn ? "ನಿಧಾನ ನಗದು" : "Slow Cash",
        };
      case "MARGIN_LEAK":
        return {
          cls: "bg-[#FB7185]/12 text-[#FB7185] border-[#FB7185]/30",
          label: isKn ? "ಕಡಿಮೆ ಲಾಭ" : "Low Margin",
        };
      default:
        return {
          cls: "bg-white/10 text-[#CBD5E1] border-white/15",
          label: q,
        };
    }
  };

  const counts = intelligence.gmroi_quadrant_counts || {};

  return (
    <div className="px-5 sm:px-7 py-5 border-b border-white/[0.08]">
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 pb-3.5 border-b border-white/[0.08]">
        <div>
          <h3 className="text-sm font-bold text-[#F8FAFC] tracking-tight flex items-center gap-2">
            <Layers className="w-4 h-4 text-[#A78BFA]" />
            <span>
              {isKn
                ? "ವಸ್ತುಗಳ ಲಾಭ ಮತ್ತು ಸ್ಟಾಕ್ ಆದಾಯ"
                : "Product Profit & Stock Return"}
            </span>
          </h3>
          <p className="text-[11px] text-[#A1AEBB] mt-0.5">
            {isKn
              ? "ಪ್ರತಿ ₹1 ಸ್ಟಾಕ್‌ನಿಂದ ವಾರ್ಷಿಕವಾಗಿ ಎಷ್ಟು ಲಾಭ ಬರುತ್ತಿದೆ — ಅತ್ಯುತ್ತಮ ವಸ್ತುಗಳು vs ಕಡಿಮೆ ಲಾಭದ ವಸ್ತುಗಳು"
              : "Yearly profit earned for every ₹1 kept in shelf stock — spots Top Earners vs. Slow Cash & Low Margin items"}
          </p>
        </div>

        {/* Search + Filter Pills */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-full sm:w-48">
            <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-[#A1AEBB]" />
            <input
              type="text"
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              placeholder={isKn ? "ವಸ್ತು ಹುಡುಕಿ..." : "Search product..."}
              className="w-full pl-8 pr-7 py-1 rounded-lg bg-[#080B10]/70 border border-white/[0.12] text-[11.5px] text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:border-[#5EEAD4] focus:outline-none"
            />
            {searchTerm && (
              <button
                type="button"
                onClick={() => setSearchTerm("")}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-[#A1AEBB] hover:text-[#F8FAFC]"
                aria-label="Clear product search"
              >
                <X className="w-3 h-3" />
              </button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
            {(
              [
                { id: "ALL", label: isKn ? "ಎಲ್ಲಾ" : "All", count: intelligence.gmroi_skus.length },
                { id: "MARGIN_LEAK", label: isKn ? "ಕಡಿಮೆ ಲಾಭ" : "Low Margin", count: counts.MARGIN_LEAK || 0 },
                { id: "CASH_TRAP", label: isKn ? "ನಿಧಾನ ನಗದು" : "Slow Cash", count: counts.CASH_TRAP || 0 },
                { id: "STAR", label: isKn ? "ಅತ್ಯುತ್ತಮ" : "Top Earner", count: counts.STAR || 0 },
                { id: "FAST_STAPLE", label: isKn ? "ದೈನಂದಿನ" : "Essential", count: counts.FAST_STAPLE || 0 },
              ] as const
            ).map((tab) => {
              const active = filter === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setFilter(tab.id)}
                  className={`px-2.5 py-1 rounded-lg border font-medium transition-all ${
                    active
                      ? "bg-[#5EEAD4]/15 border-[#5EEAD4]/40 text-[#F8FAFC]"
                      : "bg-white/[0.03] border-white/[0.08] text-[#A1AEBB] hover:text-[#F8FAFC]"
                  }`}
                >
                  {tab.label} <span className="font-mono opacity-75">({tab.count})</span>
                </button>
              );
            })}
          </div>
        </div>
      </div>

      {filteredSkus.length === 0 ? (
        <div className="py-8 text-center text-xs text-[#A1AEBB]">
          {isKn ? "ಈ ವರ್ಗದಲ್ಲಿ ಯಾವುದೇ ವಸ್ತುಗಳಿಲ್ಲ." : "No matching products for this filter."}
        </div>
      ) : (
        <div className="overflow-x-auto mt-3">
          <table className="w-full text-left border-collapse text-xs">
            <thead>
              <tr className="border-b border-white/[0.08] text-[10.5px] uppercase tracking-wider text-[#A1AEBB]">
                <th className="py-2 pr-4 font-semibold">{isKn ? "ವಸ್ತು" : "Product"}</th>
                <th className="py-2 px-3 text-right font-semibold">{isKn ? "ಮಾರಾಟ ಮತ್ತು ಲಾಭ" : "Sales & Profit"}</th>
                <th className="py-2 px-3 text-right font-semibold">{isKn ? "ಸ್ಟಾಕ್ ಮೌಲ್ಯ" : "Stock Value"}</th>
                <th className="py-2 px-3 text-right font-semibold">{isKn ? "₹1 ಕ್ಕೆ ಆದಾಯ" : "Return / ₹1"}</th>
                <th className="py-2 pl-3 text-right font-semibold">{isKn ? "ವಿಧ" : "Type"}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06]">
              {filteredSkus.map((sku) => {
                const b = badgeStyle(sku.quadrant);
                return (
                  <tr key={sku.product_id} className="hover:bg-white/[0.02] transition-colors">
                    <td className="py-2.5 pr-4">
                      <div className="font-semibold text-[#F8FAFC]">
                        <KannadaText text={sku.product_name} />
                      </div>
                      <div className="text-[10.5px] text-[#A1AEBB]">
                        {sku.category_name || (isKn ? "ಸಾಮಾನ್ಯ" : "General")} · {sku.units_sold}{" "}
                        {isKn ? "ಮಾರಾಟ" : "sold"}
                      </div>
                    </td>
                    <td className="py-2.5 px-3 text-right tabular-nums">
                      <div className="font-semibold text-[#F8FAFC]">{formatMoney(sku.revenue)}</div>
                      <div
                        className={`text-[10.5px] ${
                          sku.gross_profit >= 0 ? "text-[#6EE7B7]" : "text-[#FB7185]"
                        }`}
                      >
                        {isKn ? "ಲಾಭ" : "Profit"} {formatMoney(sku.gross_profit)} ({sku.margin_percent.toFixed(1)}%)
                      </div>
                    </td>
                    <td className="py-2.5 px-3 text-right font-mono text-[#CBD5E1] tabular-nums">
                      {formatMoney(sku.stock_value)}
                    </td>
                    <td className="py-2.5 px-3 text-right font-mono font-bold tabular-nums">
                      <span
                        className={
                          sku.gmroi >= 3
                            ? "text-[#6EE7B7]"
                            : sku.gmroi >= 1.5
                            ? "text-[#7DD3FC]"
                            : "text-[#FBBF24]"
                        }
                      >
                        {sku.gmroi.toFixed(1)}×
                      </span>
                    </td>
                    <td className="py-2.5 pl-3 text-right">
                      <span
                        className={`inline-flex items-center px-2 py-0.5 rounded-md text-[10.5px] font-semibold border whitespace-nowrap ${b.cls}`}
                      >
                        {b.label}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
};
