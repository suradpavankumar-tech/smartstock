import React from "react";
import { createPortal } from "react-dom";
import { AlertCircle, Pencil, Plus, X } from "lucide-react";
import { Category, Product } from "../../types";

interface ProductEditModalProps {
  isOpen: boolean;
  editingProduct: Product | null;
  categories: Category[];
  tData: (val: string) => string;
  name: string;
  setName: (v: string) => void;
  sku: string;
  setSku: (v: string) => void;
  barcode: string;
  setBarcode: (v: string) => void;
  categoryId: number | undefined;
  setCategoryId: (v: number | undefined) => void;
  unit: string;
  setUnit: (v: string) => void;
  cost: string;
  setCost: (v: string) => void;
  price: string;
  setPrice: (v: string) => void;
  threshold: string;
  setThreshold: (v: string) => void;
  tax: number;
  setTax: (v: number) => void;
  submitting: boolean;
  error: string | null;
  onOpenQuickCategory: () => void;
  onSubmit: (e: React.FormEvent) => void;
  onClose: () => void;
}

export const ProductEditModal: React.FC<ProductEditModalProps> = ({
  isOpen,
  editingProduct,
  categories,
  tData,
  name,
  setName,
  sku,
  setSku,
  barcode,
  setBarcode,
  categoryId,
  setCategoryId,
  unit,
  setUnit,
  cost,
  setCost,
  price,
  setPrice,
  threshold,
  setThreshold,
  tax,
  setTax,
  submitting,
  error,
  onOpenQuickCategory,
  onSubmit,
  onClose,
}) => {
  if (!isOpen || !editingProduct) return null;

  return createPortal(
    <div className="fixed inset-0 z-50 bg-[#080B10]/80 backdrop-blur-md flex items-center justify-center p-4 overflow-y-auto">
      <div className="liquid-modal max-w-lg w-full p-6 text-[#F8FAFC] space-y-4 max-h-[90vh] overflow-y-auto">
        <div className="flex items-start justify-between pb-3 border-b border-white/[0.08]">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-full bg-[#080B10] border border-[#7DD3FC]/40 text-[#7DD3FC] flex items-center justify-center shrink-0">
              <Pencil className="w-4 h-4" />
            </div>
            <div className="min-w-0">
              <h3 className="text-sm font-bold text-[#F8FAFC] truncate">
                Edit Product: {editingProduct.name}
              </h3>
              <p className="text-[11px] text-[#A1AEBB] mt-0.5">
                Update barcode, shelf category, pricing & reorder level.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg"
            aria-label="Close edit product modal"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {error && (
          <div className="p-2.5 rounded-xl bg-[#FB7185]/12 border border-[#FB7185]/35 text-[#FB7185] text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={onSubmit} className="space-y-3.5 text-xs">
          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
              Product Name *
            </label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] focus:outline-none focus:border-[#5EEAD4]"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
                SKU Code
              </label>
              <input
                type="text"
                value={sku}
                onChange={(e) => setSku(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] font-mono focus:outline-none focus:border-[#5EEAD4]"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
                Barcode
              </label>
              <input
                type="text"
                value={barcode}
                onChange={(e) => setBarcode(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] font-mono focus:outline-none focus:border-[#5EEAD4]"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <div className="flex items-center justify-between mb-1.5">
                <label className="text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB]">
                  Category & Section
                </label>
                <button
                  type="button"
                  onClick={onOpenQuickCategory}
                  className="text-[11px] text-[#6EE7B7] hover:underline flex items-center gap-0.5 font-semibold"
                >
                  <Plus className="w-3 h-3" /> Quick Add
                </button>
              </div>
              <select
                value={categoryId || ""}
                onChange={(e) => setCategoryId(e.target.value ? Number(e.target.value) : undefined)}
                className="w-full px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] focus:outline-none focus:border-[#5EEAD4]"
              >
                <option value="" className="bg-[#111722]">Uncategorized</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id} className="bg-[#111722]">
                    {tData(c.section_name)} - {tData(c.name)}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
                Unit of Measure
              </label>
              <select
                value={unit}
                onChange={(e) => setUnit(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] focus:outline-none focus:border-[#5EEAD4]"
              >
                <option value="piece" className="bg-[#111722]">Piece (pc)</option>
                <option value="kg" className="bg-[#111722]">Kilogram (kg)</option>
                <option value="g" className="bg-[#111722]">Gram (g)</option>
                <option value="packet" className="bg-[#111722]">Packet (pkt)</option>
                <option value="l" className="bg-[#111722]">Liter (L)</option>
                <option value="box" className="bg-[#111722]">Box</option>
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
                Cost Price (₹)
              </label>
              <input
                type="number"
                step="0.01"
                min="0"
                value={cost}
                onChange={(e) => setCost(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] font-mono tabular-nums focus:outline-none focus:border-[#5EEAD4]"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
                Selling Price (₹) *
              </label>
              <input
                type="number"
                step="0.01"
                min="0"
                required
                value={price}
                onChange={(e) => setPrice(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] font-mono font-bold tabular-nums focus:outline-none focus:border-[#5EEAD4]"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
                Min Threshold Alert
              </label>
              <input
                type="number"
                min="0"
                value={threshold}
                onChange={(e) => setThreshold(e.target.value)}
                className="w-full px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] font-mono tabular-nums focus:outline-none focus:border-[#5EEAD4]"
              />
            </div>
            <div>
              <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
                GST Rate %
              </label>
              <select
                value={tax}
                onChange={(e) => setTax(Number(e.target.value))}
                className="w-full px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] focus:outline-none focus:border-[#5EEAD4]"
              >
                <option value="0" className="bg-[#111722]">0% (Nil / Exempt)</option>
                <option value="5" className="bg-[#111722]">5% (Essentials)</option>
                <option value="12" className="bg-[#111722]">12% (Standard)</option>
                <option value="18" className="bg-[#111722]">18% (General Goods)</option>
                <option value="28" className="bg-[#111722]">28% (Luxury / Aerated)</option>
              </select>
            </div>
          </div>

          <div className="flex items-center justify-end gap-2.5 pt-3 border-t border-white/[0.08]">
            <button
              type="button"
              onClick={onClose}
              className="liquid-btn-secondary px-4 py-2 rounded-xl text-xs font-semibold"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="liquid-btn-primary px-5 py-2 rounded-xl text-xs font-bold disabled:opacity-50"
            >
              {submitting ? "Saving..." : "Save Changes"}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body
  );
};
