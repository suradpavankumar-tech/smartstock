import React from "react";
import { createPortal } from "react-dom";
import { AlertCircle, IndianRupee, X } from "lucide-react";
import { Customer, Invoice } from "../../types";

interface AllocationPreviewSummary {
  lines: Array<{ label: string; amount: number; resultingStatus: string }>;
  legacyAmount: number;
}

interface CustomerPaymentModalProps {
  paymentCustomer: Customer | null;
  customerOpenInvoices: Invoice[];
  loadingOpenInvoices: boolean;
  selectedInvoiceId: number | "FIFO";
  setSelectedInvoiceId: (val: number | "FIFO") => void;
  paymentAmount: string;
  setPaymentAmount: (val: string) => void;
  paymentMethod: string;
  setPaymentMethod: (val: string) => void;
  paymentNote: string;
  setPaymentNote: (val: string) => void;
  paymentError: string | null;
  paymentTargetMax: number;
  allocationPreview: AllocationPreviewSummary;
  submitting: boolean;
  cancelLabel: string;
  formatMoney: (amount: number) => string;
  getInvoiceOpenDue: (inv: Invoice) => number;
  onSubmit: (e: React.FormEvent) => void;
  onClose: () => void;
}

export const CustomerPaymentModal: React.FC<CustomerPaymentModalProps> = ({
  paymentCustomer,
  customerOpenInvoices,
  loadingOpenInvoices,
  selectedInvoiceId,
  setSelectedInvoiceId,
  paymentAmount,
  setPaymentAmount,
  paymentMethod,
  setPaymentMethod,
  paymentNote,
  setPaymentNote,
  paymentError,
  paymentTargetMax,
  allocationPreview,
  submitting,
  cancelLabel,
  formatMoney,
  getInvoiceOpenDue,
  onSubmit,
  onClose,
}) => {
  if (!paymentCustomer) return null;

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-[#080B10]/80 backdrop-blur-md p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4 overflow-y-auto">
      <div className="liquid-modal max-w-md w-full p-5 sm:p-6 text-[#F8FAFC] space-y-4 rounded-t-[28px] sm:rounded-2xl max-h-[90vh] overflow-y-auto">
        <div className="flex items-start justify-between pb-3 border-b border-white/[0.08]">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-full bg-[#6EE7B7]/15 border border-[#6EE7B7]/40 text-[#6EE7B7] flex items-center justify-center shrink-0">
              <IndianRupee className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-[#F8FAFC]">Receive Khata Payment</h2>
              <p className="text-[11px] text-[#A1AEBB] mt-0.5">
                Settlement for <strong className="text-[#F8FAFC]">{paymentCustomer.name}</strong>
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg"
            aria-label="Close payment modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-3.5 bg-[#FBBF24]/12 border border-[#FBBF24]/35 rounded-xl flex justify-between items-center">
          <div>
            <div className="text-[10.5px] uppercase tracking-wider text-[#FBBF24] font-semibold">
              Total Pending Due
            </div>
            <div className="text-[11px] text-[#A1AEBB] mt-0.5">Current Khata balance</div>
          </div>
          <div className="text-xl font-black font-mono text-[#FBBF24] tabular-nums">
            {formatMoney(paymentCustomer.outstanding_balance)}
          </div>
        </div>

        {paymentError && (
          <div className="p-2.5 rounded-xl bg-[#FB7185]/12 border border-[#FB7185]/35 text-[#FB7185] text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{paymentError}</span>
          </div>
        )}

        <form onSubmit={onSubmit} className="space-y-3.5 text-xs">
          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
              Allocation Target
            </label>
            <select
              value={selectedInvoiceId}
              onChange={(e) => {
                const val = e.target.value;
                if (val === "FIFO") {
                  setSelectedInvoiceId("FIFO");
                  setPaymentAmount(paymentCustomer.outstanding_balance.toFixed(2));
                } else {
                  const invId = Number(val);
                  setSelectedInvoiceId(invId);
                  const inv = customerOpenInvoices.find((i) => i.id === invId);
                  if (inv) {
                    setPaymentAmount(
                      Math.min(
                        getInvoiceOpenDue(inv),
                        paymentCustomer.outstanding_balance
                      ).toFixed(2)
                    );
                  }
                }
              }}
              disabled={loadingOpenInvoices}
              className="w-full px-3 py-2 bg-[#080B10]/85 border border-white/[0.14] rounded-xl text-xs text-[#F8FAFC] focus:outline-none focus:border-[#5EEAD4]"
            >
              <option value="FIFO">Oldest Invoices First (FIFO Auto-Allocation)</option>
              {customerOpenInvoices.map((inv) => (
                <option key={inv.id} value={inv.id}>
                  {inv.invoice_number} — Due ₹{getInvoiceOpenDue(inv).toFixed(2)} ({inv.payment_status})
                </option>
              ))}
            </select>
          </div>

          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB]">
                Amount Received (₹) *
              </label>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setPaymentAmount((paymentTargetMax * 0.5).toFixed(2))}
                  className="px-2 py-0.5 rounded-md bg-white/[0.06] border border-white/[0.12] text-[10px] text-[#A1AEBB] hover:text-[#F8FAFC]"
                >
                  50%
                </button>
                <button
                  type="button"
                  onClick={() => setPaymentAmount(paymentTargetMax.toFixed(2))}
                  className="px-2 py-0.5 rounded-md bg-[#6EE7B7]/12 border border-[#6EE7B7]/35 text-[10px] font-semibold text-[#6EE7B7]"
                >
                  Full Due
                </button>
              </div>
            </div>
            <div className="relative">
              <span className="absolute left-3 top-1/2 -translate-y-1/2 text-[#A1AEBB] font-bold">
                ₹
              </span>
              <input
                type="number"
                step="0.01"
                min="0.01"
                max={paymentTargetMax}
                required
                value={paymentAmount}
                onChange={(e) => setPaymentAmount(e.target.value)}
                className="w-full pl-7 pr-3 py-2 bg-[#080B10]/85 border border-white/[0.14] rounded-xl text-sm font-mono font-bold text-[#F8FAFC] tabular-nums focus:outline-none focus:border-[#5EEAD4]"
              />
            </div>
          </div>

          {(allocationPreview.lines.length > 0 || allocationPreview.legacyAmount > 0) && (
            <div className="p-2.5 rounded-xl bg-white/[0.03] border border-white/[0.08] space-y-1">
              <div className="text-[10px] uppercase tracking-wider font-semibold text-[#A1AEBB]">
                Allocation Preview
              </div>
              {allocationPreview.lines.map((line) => (
                <div key={line.label} className="flex items-center justify-between text-[11px]">
                  <span className="text-[#F8FAFC] font-medium">
                    {line.label}{" "}
                    <span className="text-[9px] text-[#5EEAD4]">({line.resultingStatus})</span>
                  </span>
                  <span className="font-mono text-[#6EE7B7]">₹{line.amount.toFixed(2)}</span>
                </div>
              ))}
              {allocationPreview.legacyAmount > 0 && (
                <div className="flex items-center justify-between text-[11px]">
                  <span className="text-[#A1AEBB]">Legacy Uninvoiced Balance</span>
                  <span className="font-mono text-[#6EE7B7]">
                    ₹{allocationPreview.legacyAmount.toFixed(2)}
                  </span>
                </div>
              )}
            </div>
          )}

          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
              Payment Mode
            </label>
            <div className="grid grid-cols-3 gap-2">
              {["CASH", "UPI", "BANK_TRANSFER"].map((method) => (
                <button
                  key={method}
                  type="button"
                  onClick={() => setPaymentMethod(method)}
                  className={`py-2 text-xs font-semibold rounded-xl border transition-all ${
                    paymentMethod === method
                      ? "bg-[#5EEAD4]/15 text-[#6EE7B7] border-[#5EEAD4]/40 font-bold"
                      : "border-white/[0.12] bg-[#080B10]/50 text-[#A1AEBB] hover:text-[#F8FAFC]"
                  }`}
                >
                  {method === "BANK_TRANSFER" ? "Bank" : method}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
              Notes / Receipt Reference (Optional)
            </label>
            <input
              type="text"
              placeholder="e.g. Paid via PhonePe / cash at counter"
              value={paymentNote}
              onChange={(e) => setPaymentNote(e.target.value)}
              className="w-full px-3 py-2 bg-[#080B10]/85 border border-white/[0.14] rounded-xl text-xs text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4]"
            />
          </div>

          <div className="pt-3 flex justify-end gap-2.5 border-t border-white/[0.08]">
            <button
              type="button"
              onClick={onClose}
              className="liquid-btn-secondary px-4 py-2 rounded-xl text-xs font-semibold"
            >
              {cancelLabel}
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="liquid-btn-primary px-5 py-2 rounded-xl text-xs font-bold disabled:opacity-50 flex items-center gap-1.5"
            >
              <IndianRupee className="w-3.5 h-3.5" />
              <span>{submitting ? "Recording..." : "Record Payment"}</span>
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body
  );
};
