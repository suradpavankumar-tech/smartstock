import React from "react";
import { AlertCircle, Layers, X } from "lucide-react";
import { CashShift } from "../../types";

interface PosCashDrawerModalProps {
  isOpen: boolean;
  currentShift: CashShift | null;
  openingFloatInput: string;
  setOpeningFloatInput: (val: string) => void;
  countedCashInput: string;
  setCountedCashInput: (val: string) => void;
  drawerLoading: boolean;
  drawerError: string | null;
  onOpenShift: (e: React.FormEvent) => void;
  onCloseShift: (e: React.FormEvent) => void;
  onClose: () => void;
}

export const PosCashDrawerModal: React.FC<PosCashDrawerModalProps> = ({
  isOpen,
  currentShift,
  openingFloatInput,
  setOpeningFloatInput,
  countedCashInput,
  setCountedCashInput,
  drawerLoading,
  drawerError,
  onOpenShift,
  onCloseShift,
  onClose,
}) => {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 bg-[#080B10]/80 backdrop-blur-md flex items-center justify-center p-4">
      <div className="liquid-modal max-w-md w-full p-6 text-[#F8FAFC] relative">
        <button
          type="button"
          onClick={onClose}
          className="absolute right-4 top-4 text-[#A1AEBB] hover:text-[#F8FAFC] p-1 rounded-lg transition-colors"
          aria-label="Close drawer modal"
        >
          <X className="w-5 h-5" />
        </button>

        <div className="flex items-center gap-2.5 mb-4 pb-3 border-b border-white/[0.08]">
          <div className="p-2 rounded-xl bg-[#5EEAD4]/15 text-[#6EE7B7] border border-[#5EEAD4]/35">
            <Layers className="w-4 h-4" />
          </div>
          <h3 className="font-bold text-base text-[#F8FAFC]">Cash Drawer Shift Control</h3>
        </div>

        {drawerError && (
          <div className="mb-4 p-2.5 bg-[#FB7185]/12 border border-[#FB7185]/35 rounded-xl text-[#FB7185] text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{drawerError}</span>
          </div>
        )}

        {currentShift ? (
          <div className="space-y-4">
            <div className="bg-white/[0.04] rounded-2xl border border-white/[0.1] overflow-hidden">
              <div className="px-4 py-3 border-b border-white/[0.08] flex items-center justify-between">
                <div>
                  <div className="font-bold text-xs text-[#F8FAFC]">
                    Active Shift #{currentShift.id}
                  </div>
                  <div className="text-[11px] text-[#A1AEBB] mt-0.5">
                    Opened at{" "}
                    {new Date(currentShift.opened_at).toLocaleTimeString("en-IN", {
                      hour: "2-digit",
                      minute: "2-digit",
                      second: "2-digit",
                    })}
                  </div>
                </div>
                <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[10px] font-bold bg-[#6EE7B7]/15 text-[#6EE7B7] border border-[#5EEAD4]/35">
                  <span className="w-1.5 h-1.5 rounded-full bg-[#6EE7B7] animate-pulse" />
                  OPEN
                </span>
              </div>

              <div className="grid grid-cols-2 gap-px bg-white/[0.08] text-xs">
                <div className="p-3 bg-[#111722]/90">
                  <div className="text-[#A1AEBB] text-[10px]">Opening Cash Float</div>
                  <div className="font-bold text-[#F8FAFC] font-mono tabular-nums mt-0.5">
                    ₹{currentShift.opening_float.toFixed(2)}
                  </div>
                </div>
                <div className="p-3 bg-[#111722]/90">
                  <div className="text-[#A1AEBB] text-[10px]">Cash Sales (+POS)</div>
                  <div className="font-bold text-[#6EE7B7] font-mono tabular-nums mt-0.5">
                    +₹{currentShift.cash_sales.toFixed(2)}
                  </div>
                </div>
                <div className="p-3 bg-[#111722]/90">
                  <div className="text-[#A1AEBB] text-[10px]">Cash Khata (+Due)</div>
                  <div className="font-bold text-[#5EEAD4] font-mono tabular-nums mt-0.5">
                    +₹{(currentShift.cash_khata_collections ?? 0).toFixed(2)}
                  </div>
                </div>
                <div className="p-3 bg-[#111722]/90">
                  <div className="text-[#A1AEBB] text-[10px]">Cash Expenses (-Out)</div>
                  <div className="font-bold text-[#FB7185] font-mono tabular-nums mt-0.5">
                    -₹{currentShift.cash_expenses.toFixed(2)}
                  </div>
                </div>
                <div className="p-3 bg-[#111722]/90">
                  <div className="text-[#A1AEBB] text-[10px]">Cash Refunds (-Ret)</div>
                  <div className="font-bold text-[#FBBF24] font-mono tabular-nums mt-0.5">
                    -₹{(currentShift.cash_refunds ?? 0).toFixed(2)}
                  </div>
                </div>
                <div className="p-3 bg-[#111722]/90">
                  <div className="text-[#A1AEBB] text-[10px]">Expected in Register</div>
                  <div className="font-extrabold text-[#5EEAD4] font-mono text-sm tabular-nums mt-0.5">
                    ₹{currentShift.expected_cash.toFixed(2)}
                  </div>
                </div>
              </div>
            </div>

            <form onSubmit={onCloseShift} className="space-y-3 pt-1">
              <div>
                <label className="block text-xs font-semibold text-[#F8FAFC] mb-1.5">
                  Physical Cash Counted in Drawer (₹) *
                </label>
                <input
                  type="number"
                  step="any"
                  min="0"
                  required
                  placeholder="Enter counted notes + coins..."
                  value={countedCashInput}
                  onChange={(e) => setCountedCashInput(e.target.value)}
                  className="w-full px-3.5 py-2 text-sm font-bold font-mono rounded-xl bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:outline-none focus:border-[#5EEAD4] tabular-nums"
                />
              </div>

              {countedCashInput && !isNaN(parseFloat(countedCashInput)) && (
                <div className="p-3 rounded-xl bg-white/[0.04] border border-white/[0.08] text-xs space-y-1">
                  <div className="flex justify-between items-center">
                    <span className="text-[#A1AEBB]">Calculated Variance:</span>
                    <span
                      className={`font-mono font-bold tabular-nums ${
                        parseFloat(countedCashInput) - currentShift.expected_cash >= 0
                          ? "text-[#6EE7B7]"
                          : "text-[#FB7185]"
                      }`}
                    >
                      {parseFloat(countedCashInput) - currentShift.expected_cash >= 0 ? "+" : ""}
                      ₹{(parseFloat(countedCashInput) - currentShift.expected_cash).toFixed(2)}
                    </span>
                  </div>
                  {Math.abs(parseFloat(countedCashInput) - currentShift.expected_cash) >= 500 && (
                    <div className="text-[10px] text-[#FB7185] font-semibold flex items-center gap-1 pt-0.5">
                      <AlertCircle className="w-3 h-3 shrink-0" />
                      <span>Variance ≥ ₹500 triggers an automated audit anomaly alert.</span>
                    </div>
                  )}
                </div>
              )}

              <div className="flex gap-2.5 pt-2">
                <button
                  type="button"
                  onClick={onClose}
                  className="liquid-btn-secondary flex-1 py-2.5 rounded-xl text-xs font-semibold"
                >
                  Keep Open
                </button>
                <button
                  type="submit"
                  disabled={drawerLoading || !countedCashInput}
                  className="flex-1 py-2.5 bg-[#FB7185]/90 hover:bg-[#FB7185] text-[#080B10] rounded-xl text-xs font-bold disabled:opacity-50 transition-all shadow-[0_0_16px_rgba(251,113,133,0.3)]"
                >
                  {drawerLoading ? "Closing..." : "Close Cash Shift"}
                </button>
              </div>
            </form>
          </div>
        ) : (
          <form onSubmit={onOpenShift} className="space-y-4">
            <div className="p-3.5 bg-[#FBBF24]/10 border border-[#FBBF24]/30 rounded-xl text-xs text-[#FBBF24]">
              No active cash shift. Open a register shift to track cash collections, expenses, and physical reconciliation.
            </div>

            <div>
              <label className="block text-xs font-semibold text-[#F8FAFC] mb-1.5">
                Opening Cash Float (₹)
              </label>
              <input
                type="number"
                step="any"
                min="0"
                required
                placeholder="2000.00"
                value={openingFloatInput}
                onChange={(e) => setOpeningFloatInput(e.target.value)}
                className="w-full px-3.5 py-2 text-sm font-bold font-mono rounded-xl bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:outline-none focus:border-[#5EEAD4] tabular-nums"
              />
              <div className="text-[11px] text-[#A1AEBB] mt-1.5">
                Initial change placed in the cash drawer at start of shift.
              </div>
            </div>

            <div className="flex gap-2.5 pt-2">
              <button
                type="button"
                onClick={onClose}
                className="liquid-btn-secondary flex-1 py-2.5 rounded-xl text-xs font-semibold"
              >
                Cancel
              </button>
              <button
                type="submit"
                disabled={drawerLoading}
                className="liquid-btn-primary flex-1 py-2.5 rounded-xl text-xs font-bold disabled:opacity-50"
              >
                {drawerLoading ? "Opening..." : "Open Cash Shift"}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
};
