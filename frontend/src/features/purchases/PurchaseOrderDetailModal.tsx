import React from "react";
import { createPortal } from "react-dom";
import { FileText, MessageCircle, PackageCheck, Printer, X } from "lucide-react";
import { PurchaseOrder } from "../../types";
import { STATUS_CONFIG } from "./poHelpers";

interface PurchaseOrderDetailModalProps {
  detailPO: PurchaseOrder | null;
  formatMoney: (amount: number) => string;
  onClose: () => void;
  onSendWhatsApp: (po: PurchaseOrder) => void;
  onPrint: (po: PurchaseOrder) => void;
  onReceive: (po: PurchaseOrder) => void;
}

export const PurchaseOrderDetailModal: React.FC<PurchaseOrderDetailModalProps> = ({
  detailPO,
  formatMoney,
  onClose,
  onSendWhatsApp,
  onPrint,
  onReceive,
}) => {
  if (!detailPO) return null;

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-[#080B10]/80 backdrop-blur-md p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4 overflow-y-auto">
      <div className="liquid-modal max-w-2xl w-full p-5 sm:p-6 text-[#F8FAFC] space-y-5 rounded-t-[28px] sm:rounded-2xl max-h-[90vh] overflow-y-auto">
        <div className="flex items-start justify-between pb-3 border-b border-white/[0.08]">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-full bg-[#080B10] border border-[#5EEAD4]/40 text-[#6EE7B7] flex items-center justify-center shrink-0">
              <FileText className="w-4 h-4" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h2 className="text-sm font-mono font-bold text-[#F8FAFC]">{detailPO.po_number}</h2>
                <span
                  className={`px-2 py-0.5 rounded-md text-[10px] font-bold border ${
                    (STATUS_CONFIG[detailPO.status] || STATUS_CONFIG.ORDERED).badge
                  }`}
                >
                  {detailPO.status.replace("_", " ")}
                </span>
              </div>
              <p className="text-[11px] text-[#A1AEBB] mt-0.5">
                Supplier: <strong className="text-[#F8FAFC]">{detailPO.supplier_name}</strong> •
                Ordered {detailPO.order_date}
                {detailPO.expected_delivery_date
                  ? ` • ETA ${detailPO.expected_delivery_date}`
                  : ""}
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg"
            aria-label="Close PO details"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {detailPO.notes && (
          <div className="p-3 rounded-xl bg-white/[0.04] border border-white/[0.08] text-xs text-[#A1AEBB]">
            <span className="text-[10.5px] uppercase tracking-wider font-semibold text-[#7DD3FC] block mb-0.5">
              Procurement Notes
            </span>
            {detailPO.notes}
          </div>
        )}

        <div className="rounded-xl border border-white/[0.1] overflow-hidden bg-[#080B10]/45">
          <table className="w-full text-left text-xs">
            <thead className="bg-white/[0.04] border-b border-white/[0.08] text-[10.5px] uppercase tracking-wider text-[#A1AEBB]">
              <tr>
                <th className="px-3.5 py-2.5">Item</th>
                <th className="px-3 py-2.5 text-right">Ordered</th>
                <th className="px-3 py-2.5 text-right">Received</th>
                <th className="px-3 py-2.5 text-right">Unit Cost</th>
                <th className="px-3.5 py-2.5 text-right">Line Total</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06] tabular-nums">
              {detailPO.items.map((item) => {
                const fullyDone = item.quantity_received >= item.quantity_ordered;
                return (
                  <tr key={item.id}>
                    <td className="px-3.5 py-2.5">
                      <div className="font-semibold text-[#F8FAFC]">
                        {item.product_name || `Product #${item.product_id}`}
                      </div>
                      {item.tax_rate_percent > 0 && (
                        <div className="text-[10px] text-[#A1AEBB]">
                          GST {item.tax_rate_percent}%
                        </div>
                      )}
                    </td>
                    <td className="px-3 py-2.5 text-right text-[#A1AEBB]">
                      {item.quantity_ordered} {item.unit || ""}
                    </td>
                    <td
                      className={`px-3 py-2.5 text-right font-mono font-semibold ${
                        fullyDone ? "text-[#6EE7B7]" : "text-[#FBBF24]"
                      }`}
                    >
                      {item.quantity_received} {item.unit || ""}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-[#A1AEBB]">
                      {formatMoney(item.unit_cost)}
                    </td>
                    <td className="px-3.5 py-2.5 text-right font-mono font-bold text-[#F8FAFC]">
                      {formatMoney(item.total_cost)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <div className="p-3.5 rounded-xl bg-white/[0.03] border border-white/[0.08] space-y-1.5 text-xs tabular-nums">
          <div className="flex justify-between text-[#A1AEBB]">
            <span>Subtotal</span>
            <span className="font-mono text-[#F8FAFC]">{formatMoney(detailPO.subtotal)}</span>
          </div>
          {detailPO.tax_amount > 0 && (
            <div className="flex justify-between text-[#A1AEBB]">
              <span>GST Tax</span>
              <span className="font-mono text-[#F8FAFC]">{formatMoney(detailPO.tax_amount)}</span>
            </div>
          )}
          <div className="flex justify-between font-bold text-sm pt-1.5 border-t border-white/[0.08]">
            <span className="text-[#F8FAFC]">Total PO Value</span>
            <span className="font-mono text-[#6EE7B7]">{formatMoney(detailPO.total_amount)}</span>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2.5 pt-1">
          <button
            type="button"
            onClick={() => onSendWhatsApp(detailPO)}
            className="liquid-btn-secondary px-3.5 py-2 rounded-xl text-xs font-semibold text-[#6EE7B7] inline-flex items-center gap-1.5"
          >
            <MessageCircle className="w-3.5 h-3.5" />
            <span>WhatsApp Indent</span>
          </button>
          <button
            type="button"
            onClick={() => {
              const target = detailPO;
              onClose();
              onPrint(target);
            }}
            className="liquid-btn-secondary px-3.5 py-2 rounded-xl text-xs font-semibold inline-flex items-center gap-1.5"
          >
            <Printer className="w-3.5 h-3.5 text-[#7DD3FC]" />
            <span>Print Indent</span>
          </button>
          {detailPO.status !== "COMPLETED" && detailPO.status !== "CANCELLED" && (
            <button
              type="button"
              onClick={() => {
                const target = detailPO;
                onClose();
                onReceive(target);
              }}
              className="liquid-btn-primary px-4 py-2 rounded-xl text-xs font-bold inline-flex items-center gap-1.5"
            >
              <PackageCheck className="w-4 h-4" />
              <span>Receive Stock</span>
            </button>
          )}
        </div>
      </div>
    </div>,
    document.body
  );
};
