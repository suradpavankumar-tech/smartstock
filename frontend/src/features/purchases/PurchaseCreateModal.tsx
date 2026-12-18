import React from "react";
import { createPortal } from "react-dom";
import { AlertCircle, Plus, Trash2, Truck, X } from "lucide-react";
import { Product, Supplier } from "../../types";
import { DraftOrderItem } from "./poHelpers";

interface PurchaseCreateModalProps {
  isOpen: boolean;
  suppliers: Supplier[];
  products: Product[];
  selectedSupplierId: number | undefined;
  orderDate: string;
  setOrderDate: (val: string) => void;
  expectedDeliveryDate: string;
  setExpectedDeliveryDate: (val: string) => void;
  orderItems: DraftOrderItem[];
  setOrderItems: (items: DraftOrderItem[]) => void;
  poNotes: string;
  setPoNotes: (val: string) => void;
  draftTotals: { subtotal: number; tax: number; grandTotal: number };
  createSubmitting: boolean;
  createError: string | null;
  formatMoney: (amount: number) => string;
  onSelectSupplier: (supIdStr: string) => void;
  onAddOrderItem: () => void;
  onOpenQuickSupplier: () => void;
  onSubmit: (e: React.FormEvent) => void;
  onClose: () => void;
}

export const PurchaseCreateModal: React.FC<PurchaseCreateModalProps> = ({
  isOpen,
  suppliers,
  products,
  selectedSupplierId,
  orderDate,
  setOrderDate,
  expectedDeliveryDate,
  setExpectedDeliveryDate,
  orderItems,
  setOrderItems,
  poNotes,
  setPoNotes,
  draftTotals,
  createSubmitting,
  createError,
  formatMoney,
  onSelectSupplier,
  onAddOrderItem,
  onOpenQuickSupplier,
  onSubmit,
  onClose,
}) => {
  if (!isOpen) return null;

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-[#080B10]/80 backdrop-blur-md p-0 sm:p-4 pb-[calc(1rem+env(safe-area-inset-bottom,0px))] sm:pb-4 overflow-y-auto">
      <div className="liquid-modal max-w-2xl w-full p-5 sm:p-6 text-[#F8FAFC] space-y-4 rounded-t-[28px] sm:rounded-2xl max-h-[90vh] overflow-y-auto">
        <div className="flex items-start justify-between pb-3 border-b border-white/[0.08]">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-full bg-[#080B10] border border-[#5EEAD4]/40 text-[#6EE7B7] flex items-center justify-center shrink-0">
              <Truck className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-[#F8FAFC]">Create Purchase Order</h3>
              <p className="text-[11px] text-[#A1AEBB] mt-0.5">
                Select supplier, add line items &amp; GST rates, then transmit via WhatsApp.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg"
            aria-label="Close create PO modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {createError && (
          <div className="p-2.5 rounded-xl bg-[#FB7185]/15 border border-[#FB7185]/35 text-[#FB7185] text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{createError}</span>
          </div>
        )}

        <form onSubmit={onSubmit} className="space-y-4 text-xs">
          <div>
            <div className="flex items-center justify-between mb-1.5">
              <label className="text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB]">
                Select Supplier *
              </label>
              <button
                type="button"
                onClick={onOpenQuickSupplier}
                className="text-[11px] text-[#6EE7B7] hover:underline flex items-center gap-1 font-semibold"
              >
                <Plus className="w-3 h-3" />
                <span>Quick Add Supplier</span>
              </button>
            </div>

            {suppliers.length === 0 ? (
              <div className="p-3 bg-[#FBBF24]/12 border border-[#FBBF24]/35 rounded-xl text-[#FBBF24] text-xs flex items-center justify-between">
                <span>No wholesale suppliers registered yet.</span>
                <button
                  type="button"
                  onClick={onOpenQuickSupplier}
                  className="liquid-btn-primary px-3 py-1.5 rounded-lg text-[11px] font-bold"
                >
                  + Add Supplier Now
                </button>
              </div>
            ) : (
              <select
                required
                value={selectedSupplierId || ""}
                onChange={(e) => onSelectSupplier(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-white/[0.14] bg-[#080B10]/85 text-[#F8FAFC] focus:outline-none focus:border-[#5EEAD4]"
              >
                <option value="" className="bg-[#111722] text-[#F8FAFC]">
                  -- Choose Supplier --
                </option>
                {suppliers.map((s) => (
                  <option key={s.id} value={s.id} className="bg-[#111722] text-[#F8FAFC]">
                    {s.name} {s.phone ? `(${s.phone})` : ""} · Lead {s.lead_time_days}d · Net{" "}
                    {s.payment_terms_days}d
                  </option>
                ))}
              </select>
            )}
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1">
                Order Date
              </label>
              <input
                type="date"
                value={orderDate}
                onChange={(e) => setOrderDate(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-white/[0.14] bg-[#080B10]/85 text-[#F8FAFC] tabular-nums [color-scheme:dark] focus:outline-none focus:border-[#5EEAD4]"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1">
                Expected Delivery (ETA)
              </label>
              <input
                type="date"
                value={expectedDeliveryDate}
                onChange={(e) => setExpectedDeliveryDate(e.target.value)}
                className="w-full px-3 py-2 rounded-xl border border-white/[0.14] bg-[#080B10]/85 text-[#F8FAFC] tabular-nums [color-scheme:dark] focus:outline-none focus:border-[#5EEAD4]"
              />
            </div>
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB]">
                Order Line Items ({orderItems.length})
              </span>
              <button
                type="button"
                onClick={onAddOrderItem}
                className="text-[#6EE7B7] font-semibold hover:underline flex items-center gap-1 text-xs"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>Add Item</span>
              </button>
            </div>

            {products.length === 0 ? (
              <div className="p-3 rounded-xl border border-dashed border-white/[0.15] text-center text-[#A1AEBB]">
                Add products in Products &amp; Categories before raising a PO.
              </div>
            ) : (
              <div className="space-y-1.5">
                <div className="hidden sm:grid sm:grid-cols-[1fr_76px_92px_68px_28px] gap-2 px-2.5 text-[10px] font-semibold uppercase tracking-wider text-[#A1AEBB]/80">
                  <span>Product</span>
                  <span className="text-right">Qty</span>
                  <span className="text-right">Cost ₹</span>
                  <span className="text-right">GST</span>
                  <span />
                </div>
                <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                  {orderItems.map((item, idx) => {
                    const lineVal =
                      (Number(item.quantity) || 0) *
                      (Number(item.cost) || 0) *
                      (1 + (Number(item.tax_rate_percent) || 0) / 100);
                    return (
                      <div
                        key={idx}
                        className="grid grid-cols-12 sm:grid-cols-[1fr_76px_92px_68px_28px] items-center gap-2 p-2.5 rounded-xl bg-[#080B10]/60 border border-white/[0.1]"
                      >
                        <div className="col-span-12 sm:col-span-1 min-w-0">
                          <select
                            value={item.product_id}
                            onChange={(e) => {
                              const pid = Number(e.target.value);
                              const prod = products.find((p) => p.id === pid);
                              const updated = [...orderItems];
                              updated[idx] = {
                                ...updated[idx],
                                product_id: pid,
                                ...(prod
                                  ? {
                                      cost: prod.purchase_cost,
                                      tax_rate_percent: prod.tax_rate_percent || 0,
                                    }
                                  : {}),
                              };
                              setOrderItems(updated);
                            }}
                            className="w-full px-2.5 py-1.5 rounded-lg border border-white/[0.12] bg-[#111722] text-[#F8FAFC] text-xs focus:outline-none focus:border-[#5EEAD4]"
                          >
                            {products.map((p) => (
                              <option key={p.id} value={p.id} className="bg-[#111722] text-[#F8FAFC]">
                                {p.name} ({p.unit})
                              </option>
                            ))}
                          </select>
                        </div>

                        <div className="col-span-4 sm:col-span-1">
                          <input
                            type="number"
                            step="0.1"
                            min="0.1"
                            title="Order quantity"
                            aria-label="Order quantity"
                            value={item.quantity}
                            onChange={(e) => {
                              const updated = [...orderItems];
                              updated[idx] = { ...updated[idx], quantity: Number(e.target.value) };
                              setOrderItems(updated);
                            }}
                            className="w-full px-2 py-1.5 rounded-lg border border-white/[0.12] bg-[#080B10]/90 text-[#F8FAFC] text-right font-mono tabular-nums focus:outline-none focus:border-[#5EEAD4]"
                          />
                        </div>

                        <div className="col-span-4 sm:col-span-1">
                          <input
                            type="number"
                            step="0.01"
                            min="0"
                            title="Unit cost ₹"
                            aria-label="Unit cost"
                            value={item.cost}
                            onChange={(e) => {
                              const updated = [...orderItems];
                              updated[idx] = { ...updated[idx], cost: Number(e.target.value) };
                              setOrderItems(updated);
                            }}
                            className="w-full px-2 py-1.5 rounded-lg border border-white/[0.12] bg-[#080B10]/90 text-[#F8FAFC] text-right font-mono tabular-nums focus:outline-none focus:border-[#5EEAD4]"
                          />
                        </div>

                        <div className="col-span-3 sm:col-span-1">
                          <select
                            value={item.tax_rate_percent}
                            title="GST rate %"
                            aria-label="GST rate"
                            onChange={(e) => {
                              const updated = [...orderItems];
                              updated[idx] = {
                                ...updated[idx],
                                tax_rate_percent: Number(e.target.value),
                              };
                              setOrderItems(updated);
                            }}
                            className="w-full px-1.5 py-1.5 rounded-lg border border-white/[0.12] bg-[#111722] text-[#F8FAFC] text-right font-mono focus:outline-none focus:border-[#5EEAD4]"
                          >
                            {[0, 5, 12, 18, 28].map((r) => (
                              <option key={r} value={r} className="bg-[#111722] text-[#F8FAFC]">
                                {r}%
                              </option>
                            ))}
                          </select>
                        </div>

                        <div className="col-span-1 flex items-center justify-end">
                          <button
                            type="button"
                            onClick={() => setOrderItems(orderItems.filter((_, i) => i !== idx))}
                            title="Remove item"
                            className="p-1 text-[#A1AEBB] hover:text-[#FB7185] transition-colors"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>

                        <div className="col-span-12 sm:col-span-full flex justify-between text-[10px] text-[#A1AEBB] px-0.5 tabular-nums">
                          <span>Qty × Unit ₹ × (1 + GST%)</span>
                          <span className="font-mono text-[#7DD3FC]">
                            Line: {formatMoney(lineVal)}
                          </span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </div>

          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1">
              Order Notes / Delivery Instructions (Optional)
            </label>
            <input
              type="text"
              placeholder="e.g. Morning delivery before 10 AM, fresh batch preferred"
              value={poNotes}
              onChange={(e) => setPoNotes(e.target.value)}
              className="w-full px-3 py-2 rounded-xl border border-white/[0.14] bg-[#080B10]/85 text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4]"
            />
          </div>

          {orderItems.length > 0 && (
            <div className="p-3 rounded-xl bg-white/[0.04] border border-white/[0.08] space-y-1 text-xs tabular-nums">
              <div className="flex justify-between text-[#A1AEBB]">
                <span>Subtotal ({orderItems.length} lines)</span>
                <span className="font-mono text-[#F8FAFC]">
                  {formatMoney(draftTotals.subtotal)}
                </span>
              </div>
              {draftTotals.tax > 0 && (
                <div className="flex justify-between text-[#A1AEBB]">
                  <span>Estimated GST</span>
                  <span className="font-mono text-[#F8FAFC]">{formatMoney(draftTotals.tax)}</span>
                </div>
              )}
              <div className="flex justify-between items-center pt-1.5 border-t border-white/[0.08] font-bold">
                <span className="text-[#F8FAFC]">Total Order Value</span>
                <span className="font-mono text-sm text-[#6EE7B7]">
                  {formatMoney(draftTotals.grandTotal)}
                </span>
              </div>
            </div>
          )}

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
              disabled={createSubmitting || suppliers.length === 0 || orderItems.length === 0}
              className="liquid-btn-primary px-5 py-2 rounded-xl text-xs font-bold disabled:opacity-50"
            >
              {createSubmitting ? "Creating..." : "Create & Transmit Order"}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body
  );
};
