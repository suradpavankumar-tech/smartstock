import React from "react";
import { createPortal } from "react-dom";
import { Check, CheckCircle, Copy, Mail, MessageCircle, Printer, Send, X } from "lucide-react";
import { PurchaseOrder } from "../../types";

interface PurchaseTransmitModalProps {
  transmittedPO: PurchaseOrder | null;
  supplierPhoneInput: string;
  setSupplierPhoneInput: (val: string) => void;
  supplierEmailInput: string;
  setSupplierEmailInput: (val: string) => void;
  copiedText: boolean;
  showTextPreview: boolean;
  setShowTextPreview: (val: boolean) => void;
  formatMoney: (amount: number) => string;
  getIndentMessage: (po: PurchaseOrder) => string;
  onSendWhatsApp: (po: PurchaseOrder, targetPhone?: string) => void;
  onSendEmail: (po: PurchaseOrder, targetEmail?: string) => void;
  onCopyMessage: (po: PurchaseOrder) => void;
  onOpenPrint: (po: PurchaseOrder) => void;
  onClose: () => void;
}

export const PurchaseTransmitModal: React.FC<PurchaseTransmitModalProps> = ({
  transmittedPO,
  supplierPhoneInput,
  setSupplierPhoneInput,
  supplierEmailInput,
  setSupplierEmailInput,
  copiedText,
  showTextPreview,
  setShowTextPreview,
  formatMoney,
  getIndentMessage,
  onSendWhatsApp,
  onSendEmail,
  onCopyMessage,
  onOpenPrint,
  onClose,
}) => {
  if (!transmittedPO) return null;

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-[#080B10]/80 backdrop-blur-md p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4 overflow-y-auto">
      <div className="liquid-modal max-w-lg w-full p-5 sm:p-6 text-[#F8FAFC] space-y-4 rounded-t-[28px] sm:rounded-2xl max-h-[90vh] overflow-y-auto">
        <div className="flex items-start justify-between pb-3 border-b border-white/[0.08]">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-full bg-[#6EE7B7]/15 border border-[#5EEAD4]/40 text-[#6EE7B7] flex items-center justify-center shrink-0">
              <CheckCircle className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-[#F8FAFC]">Purchase Order Created</h3>
              <p className="text-[11px] text-[#A1AEBB] mt-0.5">
                Order Ref:{" "}
                <span className="font-mono font-bold text-[#6EE7B7]">
                  {transmittedPO.po_number}
                </span>
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg"
            aria-label="Close transmission modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-3.5 rounded-xl bg-[#5EEAD4]/[0.08] border border-[#5EEAD4]/25 flex justify-between items-center text-xs">
          <div>
            <p className="text-[#F8FAFC] font-bold">{transmittedPO.supplier_name}</p>
            <p className="text-[11px] text-[#6EE7B7]">
              {transmittedPO.items.length} product line(s) ordered
            </p>
          </div>
          <div className="text-right tabular-nums">
            <p className="text-[10.5px] text-[#A1AEBB]">Order Value</p>
            <p className="text-base font-mono font-extrabold text-[#6EE7B7]">
              {formatMoney(transmittedPO.total_amount)}
            </p>
          </div>
        </div>

        <div className="space-y-3">
          <p className="text-xs font-semibold text-[#A1AEBB]">
            Transmit order directly to distributor sales representative:
          </p>

          <div className="p-3.5 rounded-xl border border-[#5EEAD4]/30 bg-[#080B10]/55 space-y-2.5">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5 text-xs font-bold text-[#F8FAFC]">
                <MessageCircle className="w-4 h-4 text-[#6EE7B7]" />
                <span>WhatsApp Direct Indent</span>
              </div>
              <span className="text-[9.5px] bg-[#6EE7B7]/15 text-[#6EE7B7] border border-[#6EE7B7]/35 px-2 py-0.5 rounded-md font-bold uppercase tracking-wider">
                Fastest
              </span>
            </div>

            <div>
              <label className="block text-[10.5px] uppercase tracking-wider font-semibold text-[#A1AEBB] mb-1">
                Supplier / Rep Mobile Number
              </label>
              <input
                type="tel"
                placeholder="+91 98450 12345 (blank picks contact in WhatsApp)"
                value={supplierPhoneInput}
                onChange={(e) => setSupplierPhoneInput(e.target.value)}
                className="w-full px-3 py-2 text-xs rounded-xl border border-white/[0.14] bg-[#080B10]/85 text-[#F8FAFC] placeholder-[#A1AEBB]/50 font-mono focus:outline-none focus:border-[#5EEAD4]"
              />
            </div>

            <button
              type="button"
              onClick={() => onSendWhatsApp(transmittedPO, supplierPhoneInput)}
              className="w-full py-2.5 px-3 liquid-btn-primary rounded-xl font-bold text-xs flex items-center justify-center gap-2"
            >
              <Send className="w-3.5 h-3.5" />
              <span>Transmit Indent via WhatsApp</span>
            </button>
          </div>

          <div className="p-3.5 rounded-xl border border-white/[0.1] bg-[#080B10]/45 space-y-2">
            <div className="flex items-center gap-1.5 text-xs font-bold text-[#F8FAFC]">
              <Mail className="w-4 h-4 text-[#7DD3FC]" />
              <span>Email Purchase Order</span>
            </div>
            <div className="flex gap-2">
              <input
                type="email"
                placeholder="distributor.orders@agency.com"
                value={supplierEmailInput}
                onChange={(e) => setSupplierEmailInput(e.target.value)}
                className="flex-1 px-3 py-2 text-xs rounded-xl border border-white/[0.14] bg-[#080B10]/85 text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4]"
              />
              <button
                type="button"
                onClick={() => onSendEmail(transmittedPO, supplierEmailInput)}
                className="liquid-btn-secondary px-3.5 py-2 text-xs font-bold rounded-xl text-[#7DD3FC] flex items-center gap-1.5"
              >
                <Send className="w-3.5 h-3.5" />
                <span>Send</span>
              </button>
            </div>
          </div>

          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => {
                onOpenPrint(transmittedPO);
                onClose();
              }}
              className="flex-1 py-2 px-3 liquid-btn-secondary rounded-xl text-xs font-semibold flex items-center justify-center gap-1.5"
            >
              <Printer className="w-3.5 h-3.5 text-[#7DD3FC]" />
              <span>Print Formal Indent</span>
            </button>

            <button
              type="button"
              onClick={() => onCopyMessage(transmittedPO)}
              className="px-3.5 py-2 liquid-btn-secondary rounded-xl text-xs font-semibold flex items-center gap-1.5"
            >
              {copiedText ? (
                <>
                  <Check className="w-3.5 h-3.5 text-[#6EE7B7]" />
                  <span className="text-[#6EE7B7]">Copied</span>
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5 text-[#A1AEBB]" />
                  <span>Copy Text</span>
                </>
              )}
            </button>
          </div>

          <div className="pt-1">
            <button
              type="button"
              onClick={() => setShowTextPreview(!showTextPreview)}
              className="text-[11px] text-[#7DD3FC] hover:underline"
            >
              {showTextPreview ? "Hide Message Preview" : "Show Formatted Indent Preview"}
            </button>

            {showTextPreview && (
              <pre className="mt-2 p-3 rounded-xl bg-[#080B10] text-[#F8FAFC]/90 text-[10.5px] whitespace-pre-wrap font-mono max-h-44 overflow-y-auto border border-white/[0.12]">
                {getIndentMessage(transmittedPO)}
              </pre>
            )}
          </div>
        </div>

        <div className="pt-3 border-t border-white/[0.08] flex justify-end">
          <button
            type="button"
            onClick={onClose}
            className="liquid-btn-secondary px-5 py-2 rounded-xl text-xs font-semibold"
          >
            Done
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
};
