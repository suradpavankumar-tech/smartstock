import React from "react";
import { createPortal } from "react-dom";
import { FileText, MessageCircle, Printer, X } from "lucide-react";
import { Business, PurchaseOrder, Supplier } from "../../types";
import { toLocalISODate } from "./poHelpers";

interface PurchasePrintModalProps {
  printPO: PurchaseOrder | null;
  business: Business | null;
  suppliers: Supplier[];
  onSendWhatsApp: (po: PurchaseOrder) => void;
  onClose: () => void;
}

export const PurchasePrintModal: React.FC<PurchasePrintModalProps> = ({
  printPO,
  business,
  suppliers,
  onSendWhatsApp,
  onClose,
}) => {
  if (!printPO) return null;

  const sup = suppliers.find((s) => s.id === printPO.supplier_id);

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-[#080B10]/85 backdrop-blur-md p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4 overflow-y-auto">
      <div className="liquid-modal max-w-3xl w-full max-h-[92vh] rounded-t-[28px] sm:rounded-2xl flex flex-col overflow-hidden">
        <div className="no-print px-5 py-3.5 border-b border-white/[0.1] flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <FileText className="w-4 h-4 text-[#6EE7B7]" />
            <span className="font-mono font-bold text-xs text-[#F8FAFC] uppercase tracking-wider">
              Purchase Order Indent: {printPO.po_number}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => window.print()}
              className="liquid-btn-primary px-3.5 py-1.5 text-xs font-bold rounded-xl flex items-center gap-1.5"
            >
              <Printer className="w-3.5 h-3.5" />
              <span>Print Document</span>
            </button>
            <button
              type="button"
              onClick={() => onSendWhatsApp(printPO)}
              className="liquid-btn-secondary px-3 py-1.5 text-xs font-semibold rounded-xl text-[#6EE7B7] flex items-center gap-1.5"
            >
              <MessageCircle className="w-3.5 h-3.5" />
              <span>WhatsApp</span>
            </button>
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg"
              aria-label="Close PO print preview"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        <div className="overflow-y-auto p-4 sm:p-5 bg-[#080B10]/40">
          <div
            id="printable-purchase-order"
            className="p-7 sm:p-8 text-[#0F172A] bg-[#FFFFFF] rounded-xl shadow-xl space-y-6"
          >
            <div className="flex justify-between items-start border-b-2 border-[#0F172A] pb-4">
              <div>
                <h1 className="text-xl font-black text-[#0F172A] tracking-tight">
                  {business?.name || "SmartStock Retail Store"}
                </h1>
                <p className="text-xs text-[#475569] mt-1">
                  {business?.address_line ? `${business.address_line}, ` : ""}
                  {business?.city || "Haveri"}, {business?.district || "Haveri"},{" "}
                  {business?.state || "Karnataka"} - {business?.pincode || "581110"}
                </p>
                <p className="text-xs text-[#475569]">
                  Phone:{" "}
                  <span className="font-semibold">{business?.phone || "+91 98450 XXXXX"}</span>
                  {business?.gstin && (
                    <span>
                      {" "}
                      • GSTIN: <span className="font-mono font-semibold">{business.gstin}</span>
                    </span>
                  )}
                </p>
              </div>

              <div className="text-right">
                <div className="inline-block bg-[#0F172A] text-[#FFFFFF] font-black px-3 py-1 rounded text-xs tracking-wider uppercase mb-1">
                  Purchase Order
                </div>
                <p className="text-xs font-mono font-bold text-[#1E293B]">
                  PO #: {printPO.po_number}
                </p>
                <p className="text-xs text-[#475569]">
                  Date: {printPO.order_date || toLocalISODate(new Date())}
                </p>
                <p className="text-xs text-[#475569]">
                  Status: <span className="font-bold">{printPO.status}</span>
                </p>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-6 p-3.5 bg-[#F8FAFC] rounded-lg border border-[#CBD5E1] text-xs">
              <div>
                <p className="text-[10px] font-bold text-[#64748B] uppercase tracking-wider mb-1">
                  Supplier / Vendor Details
                </p>
                <p className="font-bold text-sm text-[#0F172A]">{printPO.supplier_name}</p>
                {(printPO.supplier_phone || sup?.phone) && (
                  <p className="text-[#475569] mt-0.5">
                    Phone: {printPO.supplier_phone || sup?.phone}
                  </p>
                )}
                {(printPO.supplier_email || sup?.email) && (
                  <p className="text-[#475569]">
                    Email: {printPO.supplier_email || sup?.email}
                  </p>
                )}
                {sup?.gstin && <p className="text-[#475569] font-mono">GSTIN: {sup.gstin}</p>}
                {sup?.address && <p className="text-[#475569]">{sup.address}</p>}
              </div>

              <div>
                <p className="text-[10px] font-bold text-[#64748B] uppercase tracking-wider mb-1">
                  Delivery Destination / Ship To
                </p>
                <p className="font-bold text-sm text-[#0F172A]">
                  {business?.name || "SmartStock Retail Store"}
                </p>
                <p className="text-[#475569] mt-0.5">
                  {business?.address_line ? `${business.address_line}, ` : ""}
                  {business?.city || "Haveri"} - {business?.pincode || "581110"}
                </p>
                <p className="text-[#475569]">
                  Contact: {business?.phone || "+91 98450 XXXXX"}
                </p>
                <p className="text-[#475569]">
                  Expected Delivery:{" "}
                  <span className="font-semibold">
                    {printPO.expected_delivery_date || "Standard Lead Time"}
                  </span>
                </p>
              </div>
            </div>

            <div className="border border-[#CBD5E1] rounded-lg overflow-hidden">
              <table className="w-full text-left text-xs">
                <thead className="bg-[#F1F5F9] text-[#334155] font-bold border-b border-[#CBD5E1]">
                  <tr>
                    <th className="p-2.5 text-center w-10">#</th>
                    <th className="p-2.5">Item Description</th>
                    <th className="p-2.5 text-right w-20">Qty</th>
                    <th className="p-2.5 text-right w-24">Rate</th>
                    <th className="p-2.5 text-right w-16">GST</th>
                    <th className="p-2.5 text-right w-28">Amount</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0]">
                  {printPO.items.map((item, idx) => (
                    <tr key={item.id || idx}>
                      <td className="p-2.5 text-center text-[#64748B]">{idx + 1}</td>
                      <td className="p-2.5 font-medium">
                        <span className="font-bold text-[#0F172A]">{item.product_name}</span>
                        {item.unit && <span className="text-[#64748B] ml-1">({item.unit})</span>}
                      </td>
                      <td className="p-2.5 text-right font-bold">{item.quantity_ordered}</td>
                      <td className="p-2.5 text-right font-mono">
                        ₹{item.unit_cost.toFixed(2)}
                      </td>
                      <td className="p-2.5 text-right font-mono text-[#64748B]">
                        {item.tax_rate_percent || 0}%
                      </td>
                      <td className="p-2.5 text-right font-mono font-bold">
                        ₹{item.total_cost.toFixed(2)}
                      </td>
                    </tr>
                  ))}
                </tbody>
                <tfoot className="bg-[#F8FAFC] border-t-2 border-[#CBD5E1] text-xs font-bold">
                  {printPO.tax_amount > 0 && (
                    <tr className="border-b border-[#E2E8F0] font-normal text-[#475569]">
                      <td colSpan={4} className="p-2 text-right">
                        Subtotal: ₹{printPO.subtotal.toFixed(2)}
                      </td>
                      <td className="p-2 text-right">Tax:</td>
                      <td className="p-2 text-right font-mono">
                        ₹{printPO.tax_amount.toFixed(2)}
                      </td>
                    </tr>
                  )}
                  <tr>
                    <td colSpan={2} className="p-2.5 text-right text-[#475569]">
                      Items: {printPO.items.length}
                    </td>
                    <td className="p-2.5 text-right">
                      {printPO.items.reduce((sum, item) => sum + item.quantity_ordered, 0)}
                    </td>
                    <td colSpan={2} className="p-2.5 text-right text-[#475569]">
                      Total PO Value:
                    </td>
                    <td className="p-2.5 text-right font-mono text-sm text-[#065F46]">
                      ₹{printPO.total_amount.toFixed(2)}
                    </td>
                  </tr>
                </tfoot>
              </table>
            </div>

            <div className="grid grid-cols-2 gap-6 pt-3 items-end">
              <div className="text-xs text-[#475569] space-y-1">
                <p className="font-bold text-[#1E293B]">Terms &amp; Delivery Instructions:</p>
                <ul className="list-disc list-inside space-y-0.5 text-[11px]">
                  <li>Please deliver goods in sound sealed packaging.</li>
                  <li>Mention batch numbers &amp; expiry dates on Delivery Challan.</li>
                  <li>
                    Quote PO Number{" "}
                    <span className="font-mono font-bold text-[#0F172A]">{printPO.po_number}</span>{" "}
                    on all invoices.
                  </li>
                </ul>
              </div>

              <div className="text-right space-y-8">
                <p className="text-xs font-bold text-[#0F172A]">
                  For {business?.name || "SmartStock Retail Store"}
                </p>
                <div className="border-t border-[#94A3B8] inline-block pt-1 min-w-[180px] text-center">
                  <p className="text-[11px] text-[#475569] font-semibold">Authorized Signatory</p>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>,
    document.body
  );
};
