import React from "react";
import { createPortal } from "react-dom";
import { AlertCircle, FolderPlus, X } from "lucide-react";
import { Category } from "../../types";

interface CategoryFormModalProps {
  isOpen: boolean;
  editingCategory: Category | null;
  catName: string;
  setCatName: (v: string) => void;
  catSection: string;
  setCatSection: (v: string) => void;
  catDesc: string;
  setCatDesc: (v: string) => void;
  submitting: boolean;
  error: string | null;
  onSubmit: (e: React.FormEvent) => void;
  onClose: () => void;
}

export const CategoryFormModal: React.FC<CategoryFormModalProps> = ({
  isOpen,
  editingCategory,
  catName,
  setCatName,
  catSection,
  setCatSection,
  catDesc,
  setCatDesc,
  submitting,
  error,
  onSubmit,
  onClose,
}) => {
  if (!isOpen) return null;

  return createPortal(
    <div className="fixed inset-0 z-50 bg-[#080B10]/80 backdrop-blur-md flex items-center justify-center p-4 overflow-y-auto">
      <div className="liquid-modal max-w-md w-full p-6 text-[#F8FAFC] space-y-4">
        <div className="flex items-start justify-between pb-3 border-b border-white/[0.08]">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-full bg-[#080B10] border border-[#5EEAD4]/40 text-[#6EE7B7] flex items-center justify-center shrink-0">
              <FolderPlus className="w-4 h-4" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-[#F8FAFC]">
                {editingCategory ? "Edit Category & Section" : "Add Category & Section"}
              </h3>
              <p className="text-[11px] text-[#A1AEBB] mt-0.5">
                Map shelf sections and group retail SKUs cleanly.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 text-[#A1AEBB] hover:text-[#F8FAFC] rounded-lg"
            aria-label="Close category modal"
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
              Category Name *
            </label>
            <input
              type="text"
              required
              autoFocus
              placeholder="e.g. Grains, Atta & Dals or Cold Drinks"
              value={catName}
              onChange={(e) => setCatName(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4]"
            />
          </div>

          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
              Store Section / Shelf / Aisle
            </label>
            <input
              type="text"
              placeholder="e.g. Aisle 1 - Staples or Refrigerator 2"
              value={catSection}
              onChange={(e) => setCatSection(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4]"
            />
          </div>

          <div>
            <label className="block text-[11px] font-semibold uppercase tracking-wider text-[#A1AEBB] mb-1.5">
              Description (Optional)
            </label>
            <textarea
              rows={2}
              placeholder="Notes about products in this category..."
              value={catDesc}
              onChange={(e) => setCatDesc(e.target.value)}
              className="w-full px-3 py-2 rounded-xl bg-[#080B10]/85 border border-white/[0.14] text-[#F8FAFC] placeholder-[#A1AEBB]/50 focus:outline-none focus:border-[#5EEAD4]"
            />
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
              {submitting ? "Saving..." : editingCategory ? "Save Changes" : "Create Category"}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body
  );
};
