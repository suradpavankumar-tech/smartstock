import React, { useState, useEffect, useCallback } from "react";
import { createPortal } from "react-dom";
import { X, Printer, MessageCircle, FileText, RotateCcw, AlertCircle } from "lucide-react";
import { Customer, CustomerPayment, Invoice, Business, Role } from "../types";
import { api } from "../services/api";
import { buildWhatsAppUrl, openWhatsAppUrl, buildUpiPaymentLink } from "../utils/whatsapp";
import { getErrorMessage } from "../utils/errors";

interface KhataStatementModalProps {
  customer: Customer;
  business?: Business | null;
  userRole?: Role;
  onUpdated?: () => Promise<void> | void;
  onClose: () => void;
}

export const KhataStatementModal: React.FC<KhataStatementModalProps> = ({
  customer,
  business,
  userRole,
  onUpdated,
  onClose,
}) => {
  const [invoices, setInvoices] = useState<Invoice[]>([]);
  const [payments, setPayments] = useState<CustomerPayment[]>([]);
  const [loading, setLoading] = useState(true);
  const [isKannada, setIsKannada] = useState(false);
  const [activeTab, setActiveTab] = useState<"INVOICES" | "PAYMENTS">("INVOICES");
  const [reversingId, setReversingId] = useState<number | null>(null);
  const [reverseReason, setReverseReason] = useState("");
  const [actionBusy, setActionBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const storeName = business?.name || "Haveri Kirana & General Stores";
  const upiVpa = business?.upi_vpa;
  const canReverse = userRole === "OWNER" || userRole === "MANAGER";

  const refreshLedger = useCallback(async () => {
    setLoading(true);
    try {
      const [invData, payData] = await Promise.all([
        api.getCustomerInvoices(customer.id),
        api.getCustomerPayments(customer.id),
      ]);
      setInvoices(invData);
      setPayments(payData);
    } catch (err) {
      console.error("Failed to load customer ledger", err);
    } finally {
      setLoading(false);
    }
  }, [customer.id]);

  useEffect(() => {
    void refreshLedger();
  }, [refreshLedger]);

  const handleConfirmReverse = async (paymentId: number) => {
    setActionBusy(true);
    setActionError(null);
    try {
      await api.reverseCustomerPayment(
        customer.id,
        paymentId,
        reverseReason.trim() || undefined
      );
      setReversingId(null);
      setReverseReason("");
      await refreshLedger();
      await onUpdated?.();
    } catch (err: unknown) {
      setActionError(getErrorMessage(err, "Failed to reverse payment"));
    } finally {
      setActionBusy(false);
    }
  };

  const balance = customer.outstanding_balance || 0;

  const handleShareWhatsApp = () => {
    const dateStr = new Date().toLocaleDateString("en-IN", { dateStyle: "medium" });
    const lines: string[] = [];

    if (isKannada) {
      lines.push(`📖 *${storeName} - ಖಾತೆ ವಿವರ (KHATA STATEMENT)*`);
      lines.push(`👤 ಗ್ರಾಹಕರು: *${customer.name}*`);
      if (customer.phone) lines.push(`📞 ದೂರವಾಣಿ: ${customer.phone}`);
      lines.push(`📅 ದಿನಾಂಕ: ${dateStr}`);
      lines.push(`━━━━━━━━━━━━━━━━━━━━━`);
      lines.push(`*ಬಾಕಿ ಇರುವ ಮೊತ್ತ (Balance Due): ₹${balance.toFixed(2)}*`);
      lines.push(`━━━━━━━━━━━━━━━━━━━━━`);

      if (invoices.length > 0) {
        lines.push(`ಇತ್ತೀಚಿನ ಬಿಲ್ಲುಗಳು:`);
        invoices.slice(0, 5).forEach((inv, idx) => {
          const invDate = new Date(inv.created_at).toLocaleDateString("en-IN");
          lines.push(`${idx + 1}. ${inv.invoice_number} (${invDate}) — ₹${inv.total_amount.toFixed(2)} [${inv.payment_method}]`);
        });
        lines.push(`─────────────────────`);
      }

      if (upiVpa && balance > 0) {
        const upiUrl = buildUpiPaymentLink(upiVpa, storeName, balance, `Khata Settlement ${customer.name}`);
        lines.push(`GooglePay / PhonePe / Paytm ಮೂಲಕ ಪಾವತಿಸಲು ಲಿಂಕ್:`);
        lines.push(upiUrl);
        lines.push(``);
        lines.push(`UPI ID: *${upiVpa}*`);
      }
      lines.push(`━━━━━━━━━━━━━━━━━━━━━`);
      lines.push(`ಧನ್ಯವಾದಗಳು! — ${storeName}`);
    } else {
      lines.push(`📖 *${storeName} - KHATA ACCOUNT STATEMENT*`);
      lines.push(`👤 Customer: *${customer.name}*`);
      if (customer.phone) lines.push(`📞 Phone: ${customer.phone}`);
      lines.push(`📅 Date: ${dateStr}`);
      lines.push(`━━━━━━━━━━━━━━━━━━━━━`);
      lines.push(`*TOTAL OUTSTANDING BALANCE: ₹${balance.toFixed(2)}*`);
      lines.push(`━━━━━━━━━━━━━━━━━━━━━`);

      if (invoices.length > 0) {
        lines.push(`Recent Transactions:`);
        invoices.slice(0, 5).forEach((inv, idx) => {
          const invDate = new Date(inv.created_at).toLocaleDateString("en-IN");
          lines.push(`${idx + 1}. ${inv.invoice_number} (${invDate}) — ₹${inv.total_amount.toFixed(2)} [${inv.payment_method}]`);
        });
        lines.push(`─────────────────────`);
      }

      if (upiVpa && balance > 0) {
        const upiUrl = buildUpiPaymentLink(upiVpa, storeName, balance, `Khata Settlement ${customer.name}`);
        lines.push(`Click to pay via GooglePay / PhonePe / Paytm:`);
        lines.push(upiUrl);
        lines.push(``);
        lines.push(`Direct UPI ID: *${upiVpa}*`);
      }
      lines.push(`━━━━━━━━━━━━━━━━━━━━━`);
      lines.push(`Thank you for your business! — ${storeName}`);
    }

    const message = lines.join("\n");
    const url = buildWhatsAppUrl(customer.phone, message);
    if (url) openWhatsAppUrl(url);
    else window.open(`https://wa.me/?text=${encodeURIComponent(message)}`, "_blank", "noopener,noreferrer");
  };

  return createPortal(
    <div className="fixed inset-0 z-50 bg-[#080B10]/80 backdrop-blur-md flex items-end sm:items-center justify-center p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4 overflow-y-auto">
      <div className="liquid-modal max-w-lg w-full flex flex-col max-h-[90vh] rounded-t-[28px] sm:rounded-2xl overflow-hidden text-[#F8FAFC] printable-area">
        {/* Header */}
        <div className="px-6 py-4 border-b border-white/10 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-xl bg-[#FBBF24]/20 text-[#FBBF24] border border-[#FBBF24]/40 shadow-[0_0_12px_rgba(251,191,36,0.25)]">
              <FileText className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-[#F8FAFC]">
                Khata Ledger Statement
              </h2>
              <p className="text-xs text-[#A1AEBB]">
                {customer.name} {customer.phone ? `• ${customer.phone}` : ""}
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="p-1.5 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg active:scale-[0.98]"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Content */}
        <div className="p-6 overflow-y-auto space-y-4 flex-1 text-xs">
          {/* Outstanding Balance Banner */}
          <div className="p-4 rounded-2xl bg-[#FBBF24]/15 border border-[#FBBF24]/40 shadow-[0_0_15px_rgba(251,191,36,0.2)] flex items-center justify-between">
            <div>
              <span className="text-xs text-[#FBBF24] font-medium">
                Total Pending Due
              </span>
              <div className="text-2xl font-black text-[#FBBF24] drop-shadow-[0_0_8px_rgba(251,191,36,0.4)]">
                ₹{balance.toFixed(2)}
              </div>
            </div>
            <div className="flex items-center gap-1 text-[11px]">
              <button
                type="button"
                onClick={() => setIsKannada(false)}
                className={`px-2.5 py-1 rounded-lg font-bold transition-all ${!isKannada ? "bg-[#FBBF24] text-[#080B10]" : "liquid-pill text-[#A1AEBB]"}`}
              >
                English
              </button>
              <button
                type="button"
                onClick={() => setIsKannada(true)}
                className={`px-2.5 py-1 rounded-lg font-bold transition-all ${isKannada ? "bg-[#FBBF24] text-[#080B10]" : "liquid-pill text-[#A1AEBB]"}`}
              >
                ಕನ್ನಡ
              </button>
            </div>
          </div>

          {/* Ledger Tabs */}
          <div>
            <div className="flex items-center justify-between gap-2 mb-2.5">
              <div className="inline-flex rounded-xl bg-white/[0.04] border border-white/10 p-0.5 text-[11px]">
                <button
                  type="button"
                  onClick={() => setActiveTab("INVOICES")}
                  className={`px-3 py-1 rounded-lg font-bold transition-all ${
                    activeTab === "INVOICES"
                      ? "bg-[#5EEAD4]/20 text-[#6EE7B7] border border-[#5EEAD4]/35"
                      : "text-[#A1AEBB] hover:text-[#F8FAFC]"
                  }`}
                >
                  Invoices ({invoices.length})
                </button>
                <button
                  type="button"
                  onClick={() => setActiveTab("PAYMENTS")}
                  className={`px-3 py-1 rounded-lg font-bold transition-all ${
                    activeTab === "PAYMENTS"
                      ? "bg-[#5EEAD4]/20 text-[#6EE7B7] border border-[#5EEAD4]/35"
                      : "text-[#A1AEBB] hover:text-[#F8FAFC]"
                  }`}
                >
                  Payments & Allocations ({payments.length})
                </button>
              </div>
            </div>

            {actionError && (
              <div className="mb-2.5 p-2.5 rounded-xl bg-[#FB7185]/12 border border-[#FB7185]/35 text-[#FB7185] text-xs flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span>{actionError}</span>
              </div>
            )}

            {loading ? (
              <div className="p-6 text-center text-[#A1AEBB]">Loading ledger records...</div>
            ) : activeTab === "INVOICES" ? (
              invoices.length === 0 ? (
                <div className="p-6 text-center text-[#A1AEBB] border border-dashed border-white/20 rounded-2xl">
                  No past invoices linked to this customer account.
                </div>
              ) : (
                <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                  {invoices.map((inv) => {
                    const effectiveDue =
                      inv.status !== "COMPLETED"
                        ? 0
                        : (inv.credit_amount ?? 0) > 0
                        ? inv.credit_amount || 0
                        : inv.payment_method === "CREDIT" &&
                          (inv.payment_status === "DUE" || inv.payment_status === "PARTIAL")
                        ? Math.max(0, (inv.total_amount || 0) - (inv.paid_amount || 0))
                        : 0;
                    const badgeClass =
                      inv.payment_status === "PAID"
                        ? "bg-[#6EE7B7]/20 text-[#6EE7B7] border border-[#5EEAD4]/30"
                        : inv.payment_status === "PARTIAL"
                        ? "bg-[#7DD3FC]/20 text-[#7DD3FC] border border-[#7DD3FC]/30"
                        : inv.payment_status === "CANCELLED" || inv.status === "CANCELLED"
                        ? "bg-white/10 text-[#A1AEBB] border border-white/15"
                        : "bg-[#FBBF24]/20 text-[#FBBF24] border border-[#FBBF24]/30";

                    return (
                      <div
                        key={inv.id}
                        className="p-2.5 rounded-xl bg-white/[0.04] border border-white/10 flex justify-between items-center hover:bg-white/[0.08] transition-colors"
                      >
                        <div>
                          <div className="font-bold text-[#F8FAFC] flex items-center gap-1.5">
                            <span>{inv.invoice_number}</span>
                            <span className={`px-1.5 py-0.5 rounded text-[9px] font-bold ${badgeClass}`}>
                              {inv.status === "CANCELLED" ? "CANCELLED" : inv.payment_status}
                            </span>
                          </div>
                          <div className="text-[10px] text-[#A1AEBB]">
                            {new Date(inv.created_at).toLocaleDateString()} • {inv.payment_method}
                            {inv.paid_amount !== undefined && inv.paid_amount > 0 && inv.payment_status !== "PAID" && (
                              <> • Paid: ₹{inv.paid_amount.toFixed(2)}</>
                            )}
                          </div>
                        </div>
                        <div className="text-right">
                          <div className="font-bold text-[#F8FAFC] font-mono tabular-nums">
                            ₹{inv.total_amount.toFixed(2)}
                          </div>
                          {effectiveDue > 0 && (
                            <div className="text-[10px] text-[#FBBF24] font-semibold font-mono tabular-nums">
                              Due: ₹{effectiveDue.toFixed(2)}
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )
            ) : payments.length === 0 ? (
              <div className="p-6 text-center text-[#A1AEBB] border border-dashed border-white/20 rounded-2xl">
                No Khata payments recorded yet.
              </div>
            ) : (
              <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                {payments.map((pay) => (
                  <div
                    key={pay.id}
                    className={`p-3 rounded-xl border space-y-2 ${
                      pay.is_reversed
                        ? "bg-[#FB7185]/5 border-[#FB7185]/25 opacity-80"
                        : "bg-white/[0.04] border-white/10"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-1.5 font-bold text-[#F8FAFC]">
                          <span className="font-mono tabular-nums">
                            ₹{pay.amount.toFixed(2)}
                          </span>
                          <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-white/10 text-[#A1AEBB]">
                            {pay.payment_method}
                          </span>
                          {pay.is_reversed ? (
                            <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-[#FB7185]/20 text-[#FB7185] border border-[#FB7185]/35">
                              REVERSED
                            </span>
                          ) : (
                            <span className="px-1.5 py-0.5 rounded text-[9px] font-bold bg-[#6EE7B7]/15 text-[#6EE7B7] border border-[#5EEAD4]/30">
                              SETTLED
                            </span>
                          )}
                        </div>
                        <div className="text-[10px] text-[#A1AEBB] mt-0.5">
                          {new Date(pay.created_at).toLocaleString()}
                          {pay.reference_note ? ` • ${pay.reference_note}` : ""}
                        </div>
                      </div>
                      {!pay.is_reversed && canReverse && reversingId !== pay.id && (
                        <button
                          type="button"
                          onClick={() => {
                            setReversingId(pay.id);
                            setReverseReason("");
                            setActionError(null);
                          }}
                          className="px-2 py-1 rounded-lg bg-[#FB7185]/12 border border-[#FB7185]/30 text-[#FB7185] hover:bg-[#FB7185]/20 text-[10px] font-semibold flex items-center gap-1 shrink-0"
                        >
                          <RotateCcw className="w-3 h-3" />
                          <span>Reverse</span>
                        </button>
                      )}
                    </div>

                    {(pay.allocations.length > 0 || pay.unallocated_legacy_applied > 0) && (
                      <div className="flex flex-wrap gap-1.5 pt-1 border-t border-white/[0.06]">
                        {pay.allocations.map((alloc) => (
                          <span
                            key={alloc.id}
                            className="px-2 py-0.5 rounded-md bg-[#080B10]/60 border border-white/10 text-[10px] text-[#A1AEBB] font-mono"
                          >
                            {alloc.invoice_number || `INV #${alloc.invoice_id}`}: ₹
                            {alloc.allocated_amount.toFixed(2)}
                          </span>
                        ))}
                        {pay.unallocated_legacy_applied > 0 && (
                          <span className="px-2 py-0.5 rounded-md bg-[#080B10]/60 border border-white/10 text-[10px] text-[#FBBF24] font-mono">
                            Legacy balance: ₹{pay.unallocated_legacy_applied.toFixed(2)}
                          </span>
                        )}
                      </div>
                    )}

                    {pay.is_reversed && pay.reversed_reason && (
                      <div className="text-[10px] text-[#FB7185]">
                        Reversed: {pay.reversed_reason}
                      </div>
                    )}

                    {reversingId === pay.id && !pay.is_reversed && (
                      <div className="pt-2 border-t border-white/[0.08] space-y-2">
                        <input
                          type="text"
                          placeholder="Reason for reversal (optional)..."
                          value={reverseReason}
                          onChange={(e) => setReverseReason(e.target.value)}
                          className="w-full px-2.5 py-1.5 rounded-lg bg-[#080B10]/85 border border-white/[0.14] text-[11px] text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:outline-none focus:border-[#FB7185]"
                        />
                        <div className="flex justify-end gap-2">
                          <button
                            type="button"
                            onClick={() => setReversingId(null)}
                            disabled={actionBusy}
                            className="px-2.5 py-1 rounded-lg bg-white/[0.06] text-[10px] text-[#A1AEBB] hover:text-[#F8FAFC]"
                          >
                            Cancel
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleConfirmReverse(pay.id)}
                            disabled={actionBusy}
                            className="px-2.5 py-1 rounded-lg bg-[#FB7185]/20 border border-[#FB7185]/40 text-[10px] font-bold text-[#FB7185] disabled:opacity-50"
                          >
                            {actionBusy ? "Reversing..." : "Confirm Reverse"}
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="p-4 border-t border-white/10 flex flex-wrap items-center justify-between gap-2 no-print">
          <button
            onClick={() => window.print()}
            className="px-3.5 py-2 text-xs font-semibold rounded-xl liquid-btn-secondary flex items-center gap-1.5 active:scale-[0.98]"
          >
            <Printer className="w-3.5 h-3.5" />
            <span>Print Slip</span>
          </button>

          <div className="flex gap-2">
            <button
              onClick={onClose}
              className="px-4 py-2 text-xs font-semibold rounded-xl liquid-pill text-[#A1AEBB] hover:text-[#F8FAFC] active:scale-[0.98]"
            >
              Close
            </button>
            <button
              onClick={handleShareWhatsApp}
              className="px-4 py-2 text-xs font-bold rounded-xl liquid-btn-primary flex items-center gap-1.5 shadow-md active:scale-[0.98]"
            >
              <MessageCircle className="w-4 h-4" />
              <span>Share on WhatsApp</span>
            </button>
          </div>
        </div>
      </div>
    </div>,
    document.body
  );
};
