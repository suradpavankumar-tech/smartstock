import React from "react";
import { CheckCircle, MessageCircle, Printer, X } from "lucide-react";
import { Business, Invoice } from "../../types";
import { PrintableReceipt } from "../../components/common/PrintableReceipt";
import { openWhatsAppUrl } from "../../utils/whatsapp";

interface PosReceiptModalProps {
  completedInvoice: Invoice | null;
  business: Business | null;
  receiptWidth: 58 | 80;
  receiptPhoneInput: string;
  setReceiptPhoneInput: (val: string) => void;
  whatsappBillUrl: string | null;
  language: string;
  fastPrintLabel: string;
  newSaleLabel: string;
  onClose: () => void;
}

export const PosReceiptModal: React.FC<PosReceiptModalProps> = ({
  completedInvoice,
  business,
  receiptWidth,
  receiptPhoneInput,
  setReceiptPhoneInput,
  whatsappBillUrl,
  language,
  fastPrintLabel,
  newSaleLabel,
  onClose,
}) => {
  if (!completedInvoice) return null;

  const creditDueVal =
    completedInvoice.credit_amount !== undefined
      ? completedInvoice.credit_amount
      : completedInvoice.total_amount - (completedInvoice.paid_amount || 0);

  return (
    <div className="fixed inset-0 z-50 bg-[#080B10]/80 backdrop-blur-md flex items-end sm:items-center justify-center p-0 sm:p-4 overflow-y-auto pb-[calc(1rem+env(safe-area-inset-bottom,0px))]">
      <div className="liquid-modal max-w-md w-full p-5 sm:p-6 text-[#F8FAFC] space-y-4 rounded-t-[28px] sm:rounded-2xl max-h-[90vh] overflow-y-auto">
        <div className="flex items-center justify-between pb-3 border-b border-white/[0.08]">
          <div className="flex items-center gap-2 text-[#6EE7B7]">
            <CheckCircle className="w-5 h-5" />
            <span className="font-bold text-sm text-[#F8FAFC]">Sale Completed</span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg transition-colors"
            aria-label="Close invoice modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="bg-white/[0.04] p-3.5 rounded-xl border border-white/[0.1] text-xs space-y-1.5">
          <div className="flex justify-between">
            <span className="text-[#A1AEBB]">Invoice:</span>
            <span className="font-bold font-mono text-[#F8FAFC]">
              {completedInvoice.invoice_number}
            </span>
          </div>
          <div className="flex justify-between">
            <span className="text-[#A1AEBB]">Amount Billed:</span>
            <span className="font-bold text-[#6EE7B7] tabular-nums">
              ₹{completedInvoice.total_amount.toFixed(2)}
            </span>
          </div>
          {(completedInvoice.promo_discount_amount || 0) > 0 && (
            <div className="flex justify-between text-[#6EE7B7]">
              <span>Promo ({completedInvoice.promo_code}):</span>
              <span className="tabular-nums">
                -₹{(completedInvoice.promo_discount_amount || 0).toFixed(2)}
              </span>
            </div>
          )}
          {(completedInvoice.loyalty_discount_amount || 0) > 0 && (
            <div className="flex justify-between text-[#A78BFA]">
              <span>
                Loyalty Redeemed ({(completedInvoice.loyalty_points_redeemed || 0).toFixed(2)} pts):
              </span>
              <span className="tabular-nums">
                -₹{(completedInvoice.loyalty_discount_amount || 0).toFixed(2)}
              </span>
            </div>
          )}
          {(completedInvoice.loyalty_points_earned || 0) > 0 && (
            <div className="flex justify-between text-[#FBBF24]">
              <span>Loyalty Points Earned:</span>
              <span className="font-semibold tabular-nums">
                +{(completedInvoice.loyalty_points_earned || 0).toFixed(2)} pts
              </span>
            </div>
          )}
          {completedInvoice.payment_method === "CREDIT" && (
            <>
              <div className="flex justify-between text-[#6EE7B7] font-semibold">
                <span>Paid Now:</span>
                <span className="tabular-nums">
                  ₹{(completedInvoice.paid_amount || 0).toFixed(2)}
                </span>
              </div>
              <div className="flex justify-between text-[#FBBF24] font-bold">
                <span>Due on Khata:</span>
                <span className="tabular-nums">₹{creditDueVal.toFixed(2)}</span>
              </div>
            </>
          )}
          <div className="flex justify-between">
            <span className="text-[#A1AEBB]">Mode:</span>
            <span className="font-semibold text-[#F8FAFC]">
              {completedInvoice.payment_method} ({completedInvoice.payment_status})
            </span>
          </div>
        </div>

        <div
          className="max-h-60 overflow-y-auto border border-white/[0.18] rounded-xl p-2 shadow-inner [&>#printable-receipt]:!bg-[#FFFFFF]"
          style={{ backgroundColor: "#FFFFFF", color: "#000000" }}
        >
          <PrintableReceipt invoice={completedInvoice} business={business} paperWidth={receiptWidth} />
        </div>

        <div className="bg-[#6EE7B7]/[0.06] p-3 rounded-xl border border-[#6EE7B7]/25 space-y-2">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold text-[#F8FAFC] flex items-center gap-1.5">
              <MessageCircle className="w-3.5 h-3.5 text-[#6EE7B7]" />
              <span>{language === "kn" ? "ವಾಟ್ಸಾಪ್ ರಸೀದಿ ಕಳುಹಿಸಿ" : "Send WhatsApp Bill"}</span>
            </span>
          </div>
          <div className="flex gap-2">
            <input
              type="tel"
              placeholder={
                language === "kn" ? "10 ಅಂಕಿಯ ಮೊಬೈಲ್ ಸಂಖ್ಯೆ..." : "10-digit mobile number..."
              }
              value={receiptPhoneInput}
              onChange={(e) => setReceiptPhoneInput(e.target.value)}
              className="flex-1 px-3 py-1.5 bg-[#080B10]/85 border border-white/[0.14] rounded-xl text-xs font-mono text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:outline-none focus:border-[#5EEAD4]"
            />
            <button
              type="button"
              onClick={() => whatsappBillUrl && openWhatsAppUrl(whatsappBillUrl)}
              disabled={!receiptPhoneInput.trim()}
              className="liquid-btn-primary px-3.5 py-1.5 disabled:opacity-40 rounded-xl text-xs font-bold flex items-center gap-1.5 cursor-pointer"
            >
              <MessageCircle className="w-3.5 h-3.5" />
              <span>{language === "kn" ? "ಕಳುಹಿಸಿ" : "Share"}</span>
            </button>
          </div>
        </div>

        <div className="flex gap-2.5 pt-1">
          <button
            type="button"
            onClick={() => window.print()}
            className="liquid-btn-primary flex-1 py-2.5 rounded-xl font-bold text-xs flex items-center justify-center gap-1.5"
          >
            <Printer className="w-4 h-4" />
            <span>{fastPrintLabel}</span>
          </button>
          <button
            type="button"
            onClick={onClose}
            className="liquid-btn-secondary px-5 py-2.5 rounded-xl font-semibold text-xs"
          >
            {newSaleLabel}
          </button>
        </div>
      </div>
    </div>
  );
};
