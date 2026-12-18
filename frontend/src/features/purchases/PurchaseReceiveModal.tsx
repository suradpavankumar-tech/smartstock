import React from "react";
import { createPortal } from "react-dom";
import { AlertCircle, PackageCheck, X } from "lucide-react";
import { PurchaseOrder } from "../../types";
import { ReceiveInputEntry } from "./poHelpers";

interface PurchaseReceiveModalProps {
  receivingPO: PurchaseOrder | null;
  receiveInputs: Record<number, ReceiveInputEntry>;
  setReceiveInputs: (next: Record<number, ReceiveInputEntry>) => void;
  receiveNotes: string;
  setReceiveNotes: (val: string) => void;
  receiveSubmitting: boolean;
  receiveError: string | null;
  onFillAllPending: () => void;
  onSubmit: (e: React.FormEvent) => void;
  onClose: () => void;
}

export const PurchaseReceiveModal: React.FC<PurchaseReceiveModalProps> = ({
  receivingPO,
  receiveInputs,
  setReceiveInputs,
  receiveNotes,
  setReceiveNotes,
  receiveSubmitting,
  receiveError,
  onFillAllPending,
  onSubmit,
  onClose,
}) => {
  if (!receivingPO) return null;

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-[#080B10]/80 backdrop-blur-md p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4 overflow-y-auto">
      <div className="liquid-modal max-w-2xl w-full p-5 sm:p-6 text-[#F8FAFC] space-y-4 rounded-t-[28px] sm:rounded-2xl max-h-[90vh] overflow-y-auto">
        <div className="flex items-start justify-between pb-3 border-b border-white/[0.08]">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-full bg-[#080B10] border border-[#7DD3FC]/40 text-[#7DD3FC] flex items-center justify-center shrink-0">
              <PackageCheck className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-[#F8FAFC]">
                Receive Goods (GRN): {receivingPO.po_number}
              </h3>
              <p className="text-[11px] text-[#A1AEBB] mt-0.5">
                Supplier: <strong className="text-[#F8FAFC]">{receivingPO.supplier_name}</strong>
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onFillAllPending}
              className="px-2.5 py-1 rounded-lg text-[10.5px] font-semibold bg-[#6EE7B7]/12 text-[#6EE7B7] border border-[#6EE7B7]/30 hover:bg-[#6EE7B7]/20"
            >
              Fill All Pending
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg"
              aria-label="Close receive PO modal"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {receiveError && (
          <div className="p-2.5 rounded-xl bg-[#FB7185]/15 border border-[#FB7185]/35 text-[#FB7185] text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{receiveError}</span>
          </div>
        )}

        <form onSubmit={onSubmit} className="space-y-4 text-xs">
          <div className="space-y-2.5 max-h-72 overflow-y-auto pr-1">
            {receivingPO.items.map((item) => {
              const pending = Math.max(
                0,
                Number((item.quantity_ordered - item.quantity_received).toFixed(4))
              );
              const isItemComplete = pending <= 0;
              return (
                <div
                  key={item.id}
                  className="p-3.5 rounded-xl border border-white/[0.1] bg-[#080B10]/55 space-y-2.5"
                >
                  <div className="flex flex-wrap justify-between items-center gap-2">
                    <span className="font-bold text-[#F8FAFC]">{item.product_name}</span>
                    <span className="text-[11px] text-[#A1AEBB] font-mono tabular-nums">
                      Ord: {item.quantity_ordered} • Rec: {item.quantity_received} •{" "}
                      <strong className={isItemComplete ? "text-[#6EE7B7]" : "text-[#FBBF24]"}>
                        {isItemComplete ? "Fulfilled (0 pending)" : `Pending: ${pending}`}
                      </strong>
                    </span>
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                    <div>
                      <label className="block text-[10px] uppercase tracking-wider text-[#A1AEBB] mb-1">
                        Receive Qty Now
                      </label>
                      <input
                        type="number"
                        step="any"
                        min="0"
                        max={pending}
                        disabled={isItemComplete}
                        value={receiveInputs[item.id]?.qty ?? 0}
                        onChange={(e) => {
                          const parsed = e.target.value === "" ? 0 : Number(e.target.value);
                          setReceiveInputs({
                            ...receiveInputs,
                            [item.id]: {
                              ...receiveInputs[item.id],
                              qty: Number.isFinite(parsed) ? parsed : 0,
                            },
                          });
                        }}
                        className="w-full px-2.5 py-1.5 rounded-lg border border-white/[0.14] bg-[#080B10]/90 text-[#F8FAFC] text-right font-mono font-bold tabular-nums focus:outline-none focus:border-[#5EEAD4] disabled:opacity-50"
                      />
                    </div>
                    <div>
                      <label className="block text-[10px] uppercase tracking-wider text-[#A1AEBB] mb-1">
                        Batch / Lot No.
                      </label>
                      <input
                        type="text"
                        placeholder="Optional batch #"
                        value={receiveInputs[item.id]?.batch || ""}
                        onChange={(e) => {
                          setReceiveInputs({
                            ...receiveInputs,
                            [item.id]: {
                              ...receiveInputs[item.id],
                              batch: e.target.value,
                            },
                          });
                        }}
                        className="w-full px-2.5 py-1.5 rounded-lg border border-white/[0.14] bg-[#080B10]/90 text-[#F8FAFC] placeholder-[#A1AEBB]/50 font-mono focus:outline-none focus:border-[#5EEAD4]"
                      />
                    </div>
                    <div>
                      <label className="block text-[10px] uppercase tracking-wider text-[#A1AEBB] mb-1">
                        Expiry Date
                      </label>
                      <input
                        type="date"
                        value={receiveInputs[item.id]?.expiry || ""}
                        onChange={(e) => {
                          setReceiveInputs({
                            ...receiveInputs,
                            [item.id]: {
                              ...receiveInputs[item.id],
                              expiry: e.target.value,
                            },
                          });
                        }}
                        className="w-full px-2.5 py-1.5 rounded-lg border border-white/[0.14] bg-[#080B10]/90 text-[#F8FAFC] tabular-nums [color-scheme:dark] focus:outline-none focus:border-[#5EEAD4]"
                      />
                    </div>
                  </div>
                </div>
              );
            })}
          </div>

          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1">
              Receiving Receipt Notes / Challan Reference
            </label>
            <input
              type="text"
              placeholder="e.g. Delivery challan #9983, verified sealed packaging"
              value={receiveNotes}
              onChange={(e) => setReceiveNotes(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-white/[0.14] bg-[#080B10]/85 text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4]"
            />
          </div>

          <div className="pt-3 flex justify-end gap-2.5 border-t border-white/[0.08]">
            <button
              type="button"
              onClick={onClose}
              className="liquid-btn-secondary px-4 py-2 rounded-xl text-xs font-semibold"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={receiveSubmitting}
              className="liquid-btn-primary px-5 py-2 rounded-xl text-xs font-bold disabled:opacity-50"
            >
              {receiveSubmitting ? "Posting GRN..." : "Confirm & Update Stock"}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body
  );
};
